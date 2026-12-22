// Plays the recording, the detected drums and a click in sync.
import { song } from "./song.svelte";
import type { ClipBar, Rendered } from "./types";

type Note = { cls: string; velocity: number; time: number };
type Cue = { at: number; play: (when: number, gain: number) => void; velocity: number; bus: "drums" | "click" };

/** Ticks -> seconds on the band's tempo map, so quantized hits sound where they'll land. */
export function tickToTime(r: Rendered, tick: number): number {
  const b = r.beats;
  let lo = 0, hi = b.length - 1;
  while (lo < hi - 1) {
    const mid = (lo + hi) >> 1;
    if (b[mid].tick <= tick) lo = mid; else hi = mid;
  }
  return b[lo].time + ((tick - b[lo].tick) / (b[hi].tick - b[lo].tick)) * (b[hi].time - b[lo].time);
}

class Player {
  media = new Audio();
  playing = $state(false);
  time = $state(0);
  rate = $state(1);
  recording = $state(1);
  drums = $state(0);
  click = $state(0);
  loop = $state<{ start: number; end: number } | null>(null);
  /** Play the drums with sounds from the recording, where there are any. */
  ownKit = $state(true);
  #ctx: AudioContext | null = null;
  #noise!: AudioBuffer;
  #buses!: Record<Cue["bus"], GainNode>;
  #from = 0;
  /** The pattern being played on its own, and how far into it we are. */
  clip = $state<{ id: string; time: number } | null>(null);
  #clipOut: GainNode | null = null;
  #turn = 0;
  #openHat: { gain: GainNode; at: number } | null = null;

  constructor() {
    this.media.preload = "auto";
    this.media.addEventListener("play", () => { this.stopClip(); this.playing = true; this.#from = this.media.currentTime; this.#tick(); });
    this.media.addEventListener("pause", () => { this.playing = false; this.time = this.media.currentTime; this.#hush(); });
    this.media.addEventListener("seeked", () => { this.#from = this.media.currentTime; this.time = this.media.currentTime; this.#hush(); });
  }

  async toggle() {
    if (this.playing) return this.media.pause();
    this.#audio();
    await this.#ctx!.resume();
    if (this.loop && (this.media.currentTime < this.loop.start || this.media.currentTime >= this.loop.end)) this.seek(this.loop.start);
    await this.media.play();
  }
  seek(t: number) {
    this.media.currentTime = Math.max(0, Math.min(t, song.preview?.duration ?? t));
    this.time = this.media.currentTime;
  }
  setRate(r: number) { this.rate = this.media.playbackRate = r; this.media.preservesPitch = true; this.#hush(); this.#from = this.media.currentTime; }
  setLevel(which: "recording" | "drums" | "click", v: number) {
    this[which] = v;
    if (which === "recording") this.media.volume = v;
    else if (this.#ctx) this.#buses[which].gain.value = v;
  }
  /** One hit on its own, for feedback while editing. */
  audition(cls: string, velocity: number) {
    this.#audio();
    this.#ctx!.resume();
    this.#drum(cls, this.#ctx!.currentTime + 0.01, velocity / 127, this.#ctx!.destination);
  }

  /** Play notes that aren't in the recording, over and over until stopped. */
  async playClip(id: string, notes: Note[], length: number) {
    this.stopClip();
    this.media.pause();
    this.#audio();
    const ctx = this.#ctx!, out = (this.#clipOut = new GainNode(ctx, { gain: 0.8 }));
    out.connect(new DynamicsCompressorNode(ctx, { threshold: -6, ratio: 8 })).connect(ctx.destination);
    this.clip = { id, time: 0 };
    await ctx.resume();
    if (this.#clipOut !== out) return; // stopped while the sound was starting
    const sorted = [...notes].sort((a, b) => a.time - b.time), start = ctx.currentTime + 0.05;
    let next = 0;
    const tick = () => {
      if (this.#clipOut !== out) return;
      const now = ctx.currentTime;
      for (; sorted.length; next++) {
        const note = sorted[next % sorted.length];
        const when = start + Math.floor(next / sorted.length) * length + note.time;
        if (when > now + 0.15) break;
        // After a pause in drawing, such as a hidden window, skip what was missed.
        if (when > now - 0.05) this.#drum(note.cls, Math.max(when, now), note.velocity / 127, out);
      }
      this.clip = { id, time: Math.max(now - start, 0) % length };
      requestAnimationFrame(tick);
    };
    tick();
  }
  /** Start or stop a few bars, at the tempo of the first one. */
  toggleBars(id: string, bars: ClipBar[]) {
    if (this.clip?.id === id) return this.stopClip();
    const step = 15 / bars[0].bpm, steps = bars[0].beats * 4, ticks = song.rendered!.ppq / 4;
    this.playClip(id, bars.flatMap((b, i) => b.hits.map(([cls, s, velocity, offset]) =>
      ({ cls, velocity, time: Math.max((i * steps + s + offset / ticks) * step, 0) }))), bars.length * steps * step);
  }
  /** Where those bars are, in sixteenths from the first one. */
  stepOf(id: string, bars: ClipBar[]) {
    return this.clip?.id === id ? (this.clip.time * bars[0].bpm * 4) / 60 : null;
  }
  stopClip() {
    this.#clipOut?.disconnect();
    this.#clipOut = null;
    this.clip = null;
  }

  #audio() {
    if (this.#ctx) return;
    const ctx = (this.#ctx = new AudioContext({ latencyHint: "interactive" }));
    const limit = new DynamicsCompressorNode(ctx, { threshold: -6, ratio: 8 });
    limit.connect(ctx.destination);
    this.#buses = { drums: new GainNode(ctx, { gain: this.drums }), click: new GainNode(ctx, { gain: this.click }) };
    this.#buses.drums.connect(limit);
    this.#buses.click.connect(limit);
    this.#noise = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
    const d = this.#noise.getChannelData(0);
    for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  }
  /** Drop what was scheduled ahead by swapping the buses. */
  #hush() {
    if (!this.#ctx) return;
    for (const key of ["drums", "click"] as const) {
      const old = this.#buses[key];
      const fresh = new GainNode(this.#ctx, { gain: this[key] });
      const out = new DynamicsCompressorNode(this.#ctx, { threshold: -6, ratio: 8 });
      fresh.connect(out).connect(this.#ctx.destination);
      old.disconnect();
      this.#buses[key] = fresh;
    }
  }

  #tick = () => {
    if (!this.playing) return;
    const now = this.media.currentTime;
    this.time = now;
    if (this.loop && now >= this.loop.end) this.seek(this.loop.start);
    else if (this.#ctx && song.rendered && !this.media.seeking) {
      const until = now + 0.15 * this.rate;
      if (until > this.#from) {
        this.#schedule(song.rendered, this.#from, until, now);
        this.#from = until;
      }
    }
    requestAnimationFrame(this.#tick);
  };

  #schedule(r: Rendered, from: number, until: number, now: number) {
    const ctx = this.#ctx!, shift = song.offset;
    const when = (t: number) => ctx.currentTime + Math.max(0, (t - now) / this.rate);
    if (this.drums > 0) for (const h of r.hits) {
      const t = (song.options.quantize ? tickToTime(r, h.tick) : h.time) + shift;
      if (t >= from && t < until) this.#drum(h.class, when(t), h.velocity / 127, this.#buses.drums);
    }
    if (this.click > 0) for (const b of r.beats) {
      const t = b.time + shift;
      if (t >= from && t < until) this.#tone(b.beat === 1 ? 1760 : 1175, b.beat === 1 ? 1760 : 1175, 0.03, when(t), 0.5, this.#buses.click);
    }
  }

  #drum(cls: string, at: number, v: number, out: AudioNode) {
    if (this.ownKit && this.#sample(cls, at, v, out)) return;
    const loud = v ** 1.5;
    if (cls === "kick") this.#tone(150, 48, 0.22, at, loud, out);
    else if (cls === "snare") { this.#tone(240, 170, 0.1, at, loud * 0.5, out); this.#hiss(1800, 0.16, at, loud * 0.6, out); }
    else if (cls.startsWith("tom")) {
      const f = { tom_high: 190, tom_mid: 140, tom_floor: 95 }[cls] ?? 140;
      this.#tone(f * 1.4, f, 0.3, at, loud * 0.8, out);
    } else this.#hiss(...({ hihat: [8000, 0.05], hihat_open: [7500, 0.3], ride: [6000, 0.45], crash: [4500, 0.9] } as Record<string, [number, number]>)[cls] ?? [7000, 0.1], at, loud * 0.4, out);
  }
  #sample(cls: string, at: number, v: number, out: AudioNode) {
    const ctx = this.#ctx!, kit = song.kit, drum = kit?.drums[cls];
    if (!kit || !drum) return false;
    const [from, length, velocity] = drum.hits[this.#turn++ % drum.hits.length];
    const level = drum.level * ((v * 127) / velocity) ** 1.5, gain = new GainNode(ctx, { gain: level });
    if (drum.fade) {
      gain.gain.setValueAtTime(level, at + drum.fade * 0.3);
      gain.gain.linearRampToValueAtTime(0, at + drum.fade);
    }
    // Closing the hats ends an open one.
    if (cls === "hihat" && this.#openHat && this.#openHat.at < at) this.#openHat.gain.gain.setTargetAtTime(0, at, 0.015);
    if (cls === "hihat_open" || cls === "hihat") this.#openHat = null;
    let to: AudioNode = gain;
    if (cls === "hihat_open") {
      const choke = new GainNode(ctx);
      this.#openHat = { gain: choke, at };
      to = gain.connect(choke);
    }
    to.connect(out);
    const src = new AudioBufferSourceNode(ctx, { buffer: kit.sound, playbackRate: drum.rate });
    src.connect(gain);
    src.start(Math.max(at - kit.lead / drum.rate, ctx.currentTime), from, length);
    return true;
  }
  #tone(from: number, to: number, length: number, at: number, level: number, out: AudioNode) {
    const ctx = this.#ctx!, osc = new OscillatorNode(ctx, { frequency: from }), gain = new GainNode(ctx, { gain: 0 });
    osc.frequency.setValueAtTime(from, at);
    osc.frequency.exponentialRampToValueAtTime(to, at + length * 0.4);
    gain.gain.setValueAtTime(level, at);
    gain.gain.exponentialRampToValueAtTime(0.001, at + length);
    osc.connect(gain).connect(out);
    osc.start(at);
    osc.stop(at + length);
  }
  #hiss(cutoff: number, length: number, at: number, level: number, out: AudioNode) {
    const ctx = this.#ctx!, src = new AudioBufferSourceNode(ctx, { buffer: this.#noise });
    const high = new BiquadFilterNode(ctx, { type: "highpass", frequency: cutoff }), gain = new GainNode(ctx, { gain: 0 });
    gain.gain.setValueAtTime(level, at);
    gain.gain.exponentialRampToValueAtTime(0.001, at + length);
    src.connect(high).connect(gain).connect(out);
    src.start(at, Math.random() * 0.1);
    src.stop(at + length);
  }
}

export const player = new Player();
