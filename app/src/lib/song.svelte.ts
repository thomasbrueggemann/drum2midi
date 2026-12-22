// The open song and everything that can happen to it.
import { Cancelled, audioUrl, baseName, call, cancel, request, stemName, type Progress } from "./api";
import { guessLabels } from "./labels";
import { DEFAULTS, type Analysis, type Hit, type Idea, type Kit, type Mode, type Options, type Preview, type Rendered, type Section } from "./types";

type Stem = { path: string; label: string | null };
type Edit = { hits: Hit[]; options: Options };

class Song {
  screen = $state<"start" | "song" | "rehearsal" | "midi">("start");
  name = $state("");
  input = $state<string | null>(null);
  stems = $state<Stem[]>([]);
  mode = $state<Mode>("mix");
  model = $state<string | null>(null);
  range = $state<{ start: number; end: number }>({ start: 0, end: 0 });

  preview = $state.raw<Preview | null>(null);
  url = $state("");
  analysis = $state.raw<Analysis | null>(null);
  options = $state.raw<Options>(DEFAULTS);
  rendered = $state.raw<Rendered | null>(null);
  selected = $state.raw<Set<Hit>>(new Set());
  ideas = $state.raw<Idea[]>([]);
  /** The drummer's own sounds, once they are cut from the recording. */
  kit = $state.raw<(Kit & { sound: AudioBuffer }) | null>(null);

  busy = $state<(Progress & { id: number; since: number }) | null>(null);
  error = $state("");
  notice = $state<{ text: string; path?: string } | null>(null);
  saved = $state(true);
  #undo = $state.raw<Edit[]>([]);
  #redo = $state.raw<Edit[]>([]);
  #turn = 0;

  canUndo = $derived(this.#undo.length > 0);
  canRedo = $derived(this.#redo.length > 0);
  /** Seconds in the recording where the analysed range starts. */
  offset = $derived(this.analysis?.source.start ?? 0);

  /** Run a long request with progress; returns null if cancelled or failed. */
  async run<T>(method: string, params: object, stage: string): Promise<T | null> {
    if (this.busy) return null;
    this.error = "";
    this.notice = null;
    const job = request<T>(method, params, (p) => {
      if (this.busy) this.busy = { ...this.busy, stage: p.stage, fraction: p.fraction };
    });
    this.busy = { id: job.id, stage, fraction: null, since: Date.now() };
    try {
      return await job.done;
    } catch (e) {
      if (!(e instanceof Cancelled)) this.error = (e as Error).message;
      return null;
    } finally {
      this.busy = null;
    }
  }
  stop() {
    if (this.busy) cancel(this.busy.id).catch(() => {});
  }
  /** Run something quick, showing its error if it fails. */
  async quick<T>(method: string, params: object): Promise<T | null> {
    this.error = "";
    try {
      return await call<T>(method, params);
    } catch (e) {
      this.error = (e as Error).message;
      return null;
    }
  }

  #reset() {
    this.analysis = this.rendered = this.kit = null;
    this.options = DEFAULTS;
    this.ideas = [];
    this.selected = new Set();
    this.#undo = this.#redo = [];
    this.saved = true;
  }

  async openRecording(path: string, mode: Mode, range?: { start: number; end: number }, name?: string) {
    const preview = await this.run<Preview>("open", { input: path }, "load");
    if (!preview) return;
    this.#reset();
    Object.assign(this, { input: path, stems: [], mode, name: name ?? stemName(path) });
    await this.#show(preview, range);
  }

  async openStems(paths: string[]) {
    const labels = guessLabels(paths.map(baseName));
    const stems = paths.map((path, i) => ({ path, label: labels[i] }));
    const preview = await this.run<Preview>("open", { stems: { all: paths } }, "load");
    if (!preview) return;
    this.#reset();
    const folder = paths[0].split(/[/\\]/).slice(0, -1).filter((p) => !/^(exported files|stems|audio)$/i.test(p)).pop();
    Object.assign(this, { input: null, stems, mode: "stems", name: folder ?? "Kit" });
    await this.#show(preview);
  }

  async #show(preview: Preview, range?: { start: number; end: number }) {
    this.url = await audioUrl(preview.audio);
    this.preview = preview;
    this.range = range ?? { start: 0, end: preview.duration };
    this.screen = "song";
  }

  async openSaved(path: string) {
    const saved = await this.quick<{ analysis: Analysis; options: Options }>("load", { path });
    if (!saved) return;
    const { source } = saved.analysis;
    const all = Object.values(source.stems).flat();
    const preview = await this.run<Preview>("open", source.input && source.mode !== "stems"
      ? { input: source.input } : { stems: { all } }, "load");
    if (!preview) return;
    this.#reset();
    Object.assign(this, {
      input: source.input, mode: source.mode, model: source.model, name: stemName(path),
      stems: Object.entries(source.stems).flatMap(([label, p]) => [p].flat().map((path) => ({ path, label }))),
    });
    await this.#show(preview, { start: source.start, end: source.start + saved.analysis.duration });
    this.analysis = saved.analysis;
    this.options = { ...DEFAULTS, ...saved.options };
    await this.render();
    this.#cutKit();
  }

  /** A MIDI file has nothing to transcribe or fix; it's only a start for new parts. */
  async openMidi(path: string) {
    const opened = await this.quick<{ analysis: Analysis; options: Partial<Options>; skipped: number }>("open_midi", { path });
    if (!opened) return;
    const options = { ...DEFAULTS, ...opened.options };
    const rendered = await this.quick<Rendered>("render", { analysis: opened.analysis, options });
    if (!rendered) return;
    this.#reset();
    Object.assign(this, { input: path, stems: [], mode: "drums", name: stemName(path), analysis: opened.analysis, options, rendered });
    this.notice = opened.skipped ? { text: `Left out ${opened.skipped} ${opened.skipped === 1 ? "note that isn't a General MIDI drum" : "notes that aren't General MIDI drums"}` } : null;
    this.screen = "midi";
  }

  stemMap(): Record<string, string[]> {
    const map: Record<string, string[]> = {};
    for (const s of this.stems) if (s.label) (map[s.label] ??= []).push(s.path);
    return map;
  }

  async analyze() {
    const whole = this.preview!.duration;
    const { start, end } = this.range;
    const analysis = await this.run<Analysis>("analyze", {
      source: {
        input: this.mode === "stems" ? null : this.input, mode: this.mode, model: this.model,
        stems: this.mode === "stems" ? this.stemMap() : {}, start, end: end >= whole - 0.01 ? null : end,
      },
    }, "load");
    if (!analysis) return;
    // Sections are in recording time, so they survive a new analysis.
    this.options = { ...this.options, shift_downbeat: 0, half_time: false, double_time: false };
    this.analysis = analysis;
    this.selected = new Set();
    this.#undo = this.#redo = [];
    this.saved = false;
    await this.render();
    this.#cutKit();
  }

  /** Runs on the side: until it's done, or if it can't be done, the built-in sounds play. */
  async #cutKit() {
    const { analysis } = this, beats = analysis?.beats; // edits keep the beats, a new analysis doesn't
    this.kit = null;
    try {
      const made = await call<(Kit & { audio: string }) | null>("kit", { analysis });
      if (!made) return;
      const file = await fetch(await audioUrl(made.audio));
      if (!file.ok) throw new Error("Your kit's sound can't be loaded");
      const sound = await new OfflineAudioContext(2, 1, 44100).decodeAudioData(await file.arrayBuffer());
      if (this.analysis?.beats === beats) this.kit = { ...made, sound };
    } catch (e) {
      if (this.analysis?.beats === beats) this.notice = { text: (e as Error).message };
    }
  }

  async render() {
    const turn = ++this.#turn;
    const result = await this.quick<Rendered>("render", { analysis: this.analysis, options: this.options });
    if (result && turn === this.#turn) this.rendered = result;
  }

  // --- edits, all undoable

  #remember() {
    this.#undo = [...this.#undo.slice(-199), { hits: this.analysis!.hits, options: this.options }];
    this.#redo = [];
    this.saved = false;
  }
  #restore(from: Edit[], to: Edit[]): [Edit[], Edit[]] {
    const edit = from[from.length - 1];
    to = [...to, { hits: this.analysis!.hits, options: this.options }];
    this.analysis = { ...this.analysis!, hits: edit.hits };
    this.options = edit.options;
    this.selected = new Set();
    this.saved = false;
    this.render();
    return [from.slice(0, -1), to];
  }
  undo() { if (this.canUndo) [this.#undo, this.#redo] = this.#restore(this.#undo, this.#redo); }
  redo() { if (this.canRedo) [this.#redo, this.#undo] = this.#restore(this.#redo, this.#undo); }

  set(change: Partial<Options>) {
    this.#remember();
    this.options = { ...this.options, ...change };
    return this.render();
  }
  setSections(sections: Section[]) {
    return this.set({ sections: [...sections].sort((a, b) => a.time - b.time) });
  }
  addHit(hit: Hit) {
    this.#remember();
    this.#hits([...this.analysis!.hits, hit]);
    this.selected = new Set([hit]);
  }
  /** Replace every selected hit; the new ones stay selected. */
  changeSelected(change: (h: Hit) => Hit) {
    if (!this.selected.size) return;
    this.#remember();
    const now = new Set<Hit>();
    this.#hits(this.analysis!.hits.map((h) => {
      if (!this.selected.has(h)) return h;
      const c = change(h);
      const fixed = { ...c, time: Math.min(Math.max(c.time, 0), this.analysis!.duration),
        velocity: Math.round(Math.min(Math.max(c.velocity, 1), 127)) };
      now.add(fixed);
      return fixed;
    }));
    this.selected = now;
  }
  deleteSelected() {
    if (!this.selected.size) return;
    this.#remember();
    this.#hits(this.analysis!.hits.filter((h) => !this.selected.has(h)));
    this.selected = new Set();
  }
  #hits(hits: Hit[]) {
    this.analysis = { ...this.analysis!, hits: hits.sort((a, b) => a.time - b.time) };
    this.render();
  }
  /** Make the beat nearest to a time (in the range) the first of its bar. */
  barStartsAt(time: number) {
    const beats = this.rendered!.beats;
    const near = beats.reduce((a, b) => (Math.abs(b.time - time) < Math.abs(a.time - time) ? b : a));
    if (near.beat !== 1) this.set({ shift_downbeat: this.options.shift_downbeat + near.beat - 1 });
  }

  /** What every request about the finished song needs. */
  get payload() {
    return { analysis: this.analysis, options: this.options };
  }
}

export const song = new Song();
