<script lang="ts">
  import { onMount, untrack } from "svelte";
  import WaveSurfer from "wavesurfer.js";
  import Regions, { type Region } from "wavesurfer.js/plugins/regions";
  import Icon from "./lib/Icon.svelte";
  import { player, tickToTime } from "./lib/player.svelte";
  import { song } from "./lib/song.svelte";
  import { DRUMS, type Hit } from "./lib/types";

  const TOP = 46, TEMPO = 58, VELOCITY = 54, WAVE = 92;
  let waveBox: HTMLDivElement, topCanvas: HTMLCanvasElement, canvas: HTMLCanvasElement;
  let width = $state(800), height = $state(400);
  let pps = $state(100), scroll = $state(0);
  let ws: WaveSurfer, region: Region | undefined;
  type Drag = { kind: "move" | "marquee" | "velocity"; x0: number; y0: number; x: number; y: number; hit?: Hit; keep?: Set<Hit> };
  let drag = $state.raw<Drag | null>(null);

  const r = $derived(song.rendered);
  const hits = $derived(song.analysis?.hits ?? []);
  const laneTop = TEMPO, laneHeight = $derived(Math.max((height - TEMPO - VELOCITY) / DRUMS.length, 14));
  const minPps = $derived(width / (song.preview?.duration || 1));
  const X = (t: number) => (t + song.offset) * pps - scroll;      // range time -> px
  const T = (x: number) => (x + scroll) / pps - song.offset;      // px -> range time
  const laneY = (cls: string) => laneTop + (DRUMS.findIndex((d) => d.id === cls) + 0.5) * laneHeight;

  onMount(() => {
    width = canvas.parentElement!.clientWidth;
    const regions = Regions.create();
    ws = WaveSurfer.create({
      container: waveBox, media: player.media, url: song.url, peaks: [song.preview!.peaks], duration: song.preview!.duration,
      height: WAVE, waveColor: "#858c92", progressColor: "#c9ced2", cursorColor: "#fff", cursorWidth: 1,
      minPxPerSec: pps, autoScroll: true, autoCenter: false, hideScrollbar: false, plugins: [regions], dragToSeek: false,
    });
    ws.on("scroll", (_a, _b, left) => (scroll = left));
    // Zooming redraws later, so the scroll asked for may have been cut short by
    // the old width. Ask again once the new width is there, and draw the hits at
    // the scale the waveform really has.
    ws.on("redrawcomplete", () => {
      // The peaks cover the engine's length, whatever length the player reports.
      const real = ws.getWrapper().scrollWidth / song.preview!.duration;
      if (Number.isFinite(real) && real > 0 && Math.abs(real - pps) > 1e-3) pps = real;
      if (wanted !== null) { ws.setScroll(Math.max(wanted * pps - wantedX, 0)); wanted = null; }
      scroll = ws.getScroll();
    });
    ws.on("ready", () => {
      zoomTo(Math.max(minPps, Math.min(song.analysis ? 100 : minPps, 400)));
      region = regions.addRegion({ id: "range", start: song.range.start, end: song.range.end, color: "#e3b6601f", drag: false, resize: true, minLength: 1 });
      // The range covers the whole recording at first: let drags and clicks through to the waveform, but keep its edges.
      region.element!.style.pointerEvents = "none";
      region.element!.querySelectorAll<HTMLElement>("[part~=region-handle]").forEach((h) => (h.style.pointerEvents = "all"));
      regions.enableDragSelection({ color: "#e3b6601f" });
      if (song.range.start > 0) player.seek(song.range.start);
    });
    // Dragging over the waveform draws a new range; there is only ever one.
    regions.on("region-created", (made) => {
      if (made.id === "range") return;
      const { start, end } = made;
      made.remove();
      if (end - start >= 1) { setRange(start, end); player.seek(start); }
    });
    regions.on("region-updated", (changed) => { if (changed.id === "range") setRange(changed.start, changed.end); });
    const size = new ResizeObserver(() => {
      const fitted = pps <= minPps * 1.001;
      width = canvas.parentElement!.clientWidth;
      height = canvas.parentElement!.clientHeight;
      // The waveform always fills its space, so the rest has to as well.
      if (ws.getDuration() && (fitted || pps < minPps)) zoomTo(minPps);
    });
    size.observe(canvas.parentElement!);
    return () => { size.disconnect(); player.media.pause(); ws.destroy(); };
  });
  const setRange = (start: number, end: number) => (song.range = { start: Math.max(start, 0), end: Math.min(end, song.preview!.duration) });
  $effect(() => { const { start, end } = song.range; if (region && (region.start !== start || region.end !== end)) region.setOptions({ start, end }); });
  // Show the analysed part up close once there is something to see.
  let shown: unknown = null;
  $effect(() => { if (r && shown !== song.analysis?.beats) { shown = song.analysis?.beats; untrack(() => { if (player.time < song.offset || player.time > song.offset + r.duration) player.seek(song.offset); }); untrack(() => zoomTo(Math.max(pps, 100), 0, song.offset)); } });

  let wanted: number | null = null, wantedX = 0;
  function zoomTo(next: number, anchorX = width / 2, time = (anchorX + scroll) / pps) {
    pps = Math.min(Math.max(next, minPps), 1200);
    [wanted, wantedX] = [time, anchorX];
    ws.zoom(pps);
    ws.setScroll(Math.max(time * pps - anchorX, 0));
    scroll = ws.getScroll();
  }
  function wheel(e: WheelEvent) {
    e.preventDefault();
    if (e.ctrlKey || e.metaKey) zoomTo(pps * Math.exp(-e.deltaY * 0.01), e.offsetX);
    else ws.setScroll(Math.max(scroll + (e.deltaX || e.deltaY), 0));
  }

  // --- drawing

  function prepare(c: HTMLCanvasElement, w: number, h: number) {
    const dpr = devicePixelRatio;
    if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
    const g = c.getContext("2d")!;
    g.setTransform(dpr, 0, 0, dpr, 0, 0);
    g.clearRect(0, 0, w, h);
    g.font = '11px "Inter Variable", system-ui';
    return g;
  }
  function playhead(g: CanvasRenderingContext2D, h: number) {
    g.fillStyle = "#fff";
    g.fillRect(Math.round(player.time * pps - scroll), 0, 1, h);
  }

  $effect(() => {
    if (!topCanvas) return;
    const g = prepare(topCanvas, width, TOP);
    if (r) {
      r.sections.forEach((s, i) => {
        const a = X(s.time), b = X(r.sections[i + 1]?.time ?? r.duration);
        if (b < 0 || a > width) return;
        g.fillStyle = i % 2 ? "#2d3135" : "#383d42";
        g.beginPath();
        g.roundRect(a + 1, 3, Math.max(b - a - 2, 2), 19, 4);
        g.fill();
        g.save();
        g.clip();
        g.fillStyle = "#eceded";
        g.fillText(s.name, Math.max(a, 0) + 7, 16);
        g.restore();
      });
      let bar = 0, last = -99;
      for (const b of r.beats) {
        if (b.beat === 1) bar++;
        const x = X(b.time);
        if (x < -30 || x > width) continue;
        g.fillStyle = b.beat === 1 ? "#a9afb4" : "#50565b";
        g.fillRect(Math.round(x), b.beat === 1 ? 30 : 39, 1, TOP);
        if (b.beat === 1 && x - last > 34) { g.fillText(String(bar), x + 4, 39); last = x; }
      }
    } else {
      const step = [1, 2, 5, 10, 15, 30, 60, 120, 300].find((s) => s * pps > 60) ?? 600;
      g.fillStyle = "#a9afb4";
      for (let t = Math.floor(scroll / pps / step) * step; t * pps - scroll < width; t += step) {
        const x = t * pps - scroll;
        g.fillRect(Math.round(x), 34, 1, 12);
        g.fillText(`${Math.floor(t / 60)}:${String(t % 60).padStart(2, "0")}`, x + 4, 42);
      }
    }
    playhead(g, TOP);
  });

  $effect(() => {
    if (!canvas) return;
    const g = prepare(canvas, width, height);
    const bottom = laneTop + laneHeight * DRUMS.length;
    DRUMS.forEach((_, i) => {
      g.fillStyle = i % 2 ? "#191b1d" : "#1d1f22";
      g.fillRect(0, laneTop + i * laneHeight, width, laneHeight);
    });
    if (!r) return;
    for (const b of r.beats) {
      const x = Math.round(X(b.time));
      if (x < 0 || x > width || (b.beat !== 1 && pps * 60 / b.bpm < 12)) continue;
      g.fillStyle = b.beat === 1 ? "#4b5157" : "#2b2f33";
      g.fillRect(x, 0, 1, height);
    }
    drawTempo(g);
    const moved = drag?.kind === "move" ? { dt: (drag.x - drag.x0) / pps, lane: dragLane() } : null;
    const lift = drag?.kind === "velocity" ? Math.round((drag.y0 - drag.y) * 1.5) : 0;
    for (const h of hits) {
      const on = song.selected.has(h);
      const x = X(h.time + (on && moved ? moved.dt : 0));
      if (x < -10 || x > width + 10) continue;
      const cls = on && moved?.lane ? moved.lane : h.class;
      const v = Math.min(Math.max(h.velocity + (on ? lift : 0), 1), 127) / 127;
      const color = DRUMS.find((d) => d.id === cls)?.color ?? "#999";
      const size = 4 + v * (laneHeight - 8);
      const w = Math.min(Math.max(pps / 18, 3), 8);
      g.globalAlpha = 0.45 + 0.55 * v;
      g.fillStyle = color;
      g.beginPath();
      g.roundRect(x, laneY(cls) - size / 2, w, size, 2);
      g.fill();
      g.fillRect(x, height - 3 - v * (VELOCITY - 10), on ? 3 : 2, v * (VELOCITY - 10));
      g.globalAlpha = 1;
      if (on) { g.strokeStyle = "#fff"; g.lineWidth = 1.5; g.beginPath(); g.roundRect(x - 2, laneY(cls) - size / 2 - 2, w + 4, size + 4, 3); g.stroke(); }
    }
    if (song.options.quantize && pps > 50) {
      g.fillStyle = "#ffffffb0"; // where quantizing puts each hit
      for (const h of r.hits) { const x = X(tickToTime(r, h.tick)); if (x > 0 && x < width) g.fillRect(x, laneY(h.class) - laneHeight / 2 + 2, 1, laneHeight - 4); }
    }
    g.fillStyle = "#35393d";
    g.fillRect(0, TEMPO - 1, width, 1);
    g.fillRect(0, bottom, width, 1);
    g.fillStyle = "#161719b8"; // outside the analysed range
    if (X(0) > 0) g.fillRect(0, 0, X(0), height);
    if (X(r.duration) < width) g.fillRect(X(r.duration), 0, width, height);
    if (drag?.kind === "marquee") {
      g.fillStyle = "#e3b66022"; g.strokeStyle = "#e3b660"; g.lineWidth = 1;
      g.beginPath(); g.rect(drag.x0, drag.y0, drag.x - drag.x0, drag.y - drag.y0); g.fill(); g.stroke();
    }
    playhead(g, height);
  });

  function drawTempo(g: CanvasRenderingContext2D) {
    const b = r!.beats, fixed = song.options.fixed_tempo;
    const all = b.map((x) => x.bpm), mid = r!.median_bpm;
    const reach = Math.max(6, ...all.map((v) => Math.min(Math.abs(v - mid), 40)));
    const y = (v: number) => TEMPO / 2 - ((Math.min(Math.max(v, mid - 40), mid + 40) - mid) / reach) * (TEMPO / 2 - 8);
    g.fillStyle = "#3a3f44";
    g.fillRect(0, Math.round(y(mid)), width, 1);
    g.strokeStyle = "#e3b660"; g.lineWidth = 1.5; g.beginPath();
    let started = false;
    for (const beat of b) {
      const x = X(beat.time);
      if (x < -200 || x > width + 200) continue;
      const v = y(fixed ? mid : beat.bpm);
      started ? g.lineTo(x, v) : g.moveTo(x, v);
      started = true;
    }
    g.stroke();
  }

  // --- editing

  const inLanes = (y: number) => y >= laneTop && y < laneTop + laneHeight * DRUMS.length;
  const laneAt = (y: number) => DRUMS[Math.min(Math.max(Math.floor((y - laneTop) / laneHeight), 0), DRUMS.length - 1)].id;
  /** The drum a dragged hit would change to; only for a single hit, so a group keeps its drums. */
  function dragLane() { return drag && song.selected.size === 1 && Math.abs(drag.y - drag.y0) > laneHeight / 2 ? laneAt(drag.y) : null; }
  function hitAt(x: number, y: number): Hit | undefined {
    const lane = inLanes(y) ? laneAt(y) : null;
    let best: Hit | undefined, d = 9;
    for (const h of hits) {
      if (lane && h.class !== lane) continue;
      const gap = Math.abs(X(h.time) + 3 - x);
      if (gap < d) [best, d] = [h, gap];
    }
    return best;
  }
  function down(e: PointerEvent) {
    if (!r || e.button) return;
    canvas.focus({ preventScroll: true });
    const { offsetX: x, offsetY: y } = e;
    if (y < TEMPO) return player.seek(T(x) + song.offset);
    canvas.setPointerCapture(e.pointerId);
    const hit = hitAt(x, y);
    if (hit) {
      const set = new Set(e.shiftKey ? song.selected : song.selected.has(hit) ? song.selected : []);
      e.shiftKey && set.has(hit) ? set.delete(hit) : set.add(hit);
      song.selected = set;
      if (set.has(hit) && inLanes(y)) player.audition(hit.class, hit.velocity);
      drag = { kind: inLanes(y) ? "move" : "velocity", x0: x, y0: y, x, y, hit };
    } else drag = { kind: "marquee", x0: x, y0: y, x, y, keep: e.shiftKey ? song.selected : new Set() };
  }
  function move(e: PointerEvent) {
    if (!drag) { canvas.style.cursor = r && e.offsetY > TEMPO && hitAt(e.offsetX, e.offsetY) ? "pointer" : "default"; return; }
    drag = { ...drag, x: e.offsetX, y: e.offsetY };
    if (drag.kind === "marquee") {
      const [a, b] = [Math.min(drag.x0, drag.x), Math.max(drag.x0, drag.x)], [c, d] = [Math.min(drag.y0, drag.y), Math.max(drag.y0, drag.y)];
      song.selected = new Set([...drag.keep!, ...hits.filter((h) => X(h.time) + 6 >= a && X(h.time) <= b && laneY(h.class) >= c && laneY(h.class) <= d)]);
    }
  }
  function up() {
    if (!drag) return;
    const d = drag, dx = d.x - d.x0, lane = dragLane();
    drag = null;
    if (d.kind === "move" && (Math.abs(dx) > 2 || lane)) song.changeSelected((h) => ({ ...h, time: h.time + (Math.abs(dx) > 2 ? dx / pps : 0), class: lane ?? h.class }));
    if (d.kind === "velocity" && Math.abs(d.y - d.y0) > 1) song.changeSelected((h) => ({ ...h, velocity: h.velocity + Math.round((d.y0 - d.y) * 1.5) }));
  }
  function add(e: MouseEvent) {
    if (!r || !inLanes(e.offsetY) || hitAt(e.offsetX, e.offsetY)) return;
    const time = T(e.offsetX);
    if (time < 0 || time > r.duration) return;
    song.addHit({ time, class: laneAt(e.offsetY), velocity: 96 });
    player.audition(laneAt(e.offsetY), 96);
  }
  function keys(e: KeyboardEvent) {
    if (!r) return;
    const step = e.shiftKey ? 0.001 : 0.01;
    if (e.key === "Delete" || e.key === "Backspace") song.deleteSelected();
    else if (e.key === "Escape") song.selected = new Set();
    else if (e.key === "a" && (e.metaKey || e.ctrlKey)) song.selected = new Set(hits);
    else if (e.key === "ArrowLeft") song.changeSelected((h) => ({ ...h, time: h.time - step }));
    else if (e.key === "ArrowRight") song.changeSelected((h) => ({ ...h, time: h.time + step }));
    else if (e.key === "ArrowUp") song.changeSelected((h) => ({ ...h, velocity: h.velocity + 4 }));
    else if (e.key === "ArrowDown") song.changeSelected((h) => ({ ...h, velocity: h.velocity - 4 }));
    else if (e.key === "[" || e.key === "]") {
      const now = hits.findIndex((h) => song.selected.has(h));
      const from = now < 0 ? hits.findIndex((h) => h.time + song.offset >= player.time) : now + (e.key === "]" ? 1 : -1);
      const hit = hits[Math.min(Math.max(from, 0), hits.length - 1)];
      if (hit) { song.selected = new Set([hit]); player.seek(hit.time + song.offset); player.audition(hit.class, hit.velocity); }
    } else return;
    e.preventDefault();
  }
</script>

<div class="timeline">
  <div class="gutter" style:padding-top="{TOP}px">
    <div class="soft wave" style:height="{WAVE}px">
      <span>Zoom</span>
      <span class="zoom"><button class="plain" onclick={() => zoomTo(pps / 1.6)} aria-label="Zoom out"><Icon name="minus" /></button><button class="plain" onclick={() => zoomTo(pps * 1.6)} aria-label="Zoom in"><Icon name="plus" /></button></span>
    </div>
    <div class="soft" style:height="{TEMPO}px">Tempo</div>
    {#each DRUMS as d}<div class="lane" style:height="{laneHeight}px"><i style:background={d.color}></i>{d.name}</div>{/each}
    <div class="soft">Velocity</div>
  </div>
  <div class="tracks">
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
    <canvas bind:this={topCanvas} style:height="{TOP}px" onwheel={wheel} title={r ? "Click to move the playhead. Double-click a beat to start the bar there." : ""}
      onclick={(e) => player.seek((e.offsetX + scroll) / pps)} ondblclick={(e) => r && song.barStartsAt(T(e.offsetX))}></canvas>
    <div class="surfer" bind:this={waveBox} style:height="{WAVE}px"></div>
    <div class="roll">
      <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
      <canvas bind:this={canvas} tabindex="0" aria-label="Detected hits. Bracket keys step through hits, arrow keys move them and change velocity, Delete removes them."
        onwheel={wheel} onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={() => (drag = null)} ondblclick={add} onkeydown={keys}></canvas>
      {#if !r}
        <div class="empty"><p>{song.busy ? "The hits appear here when the analysis is done." : "Drag over the waveform to pick a section, or keep the whole recording. Then press Transcribe."}</p></div>
      {/if}
    </div>
  </div>
</div>

<style>
  .timeline { flex: 1; min-height: 0; display: grid; grid-template-columns: 92px minmax(0, 1fr); }
  .gutter { background: var(--panel); border-right: 1px solid var(--line); font-size: 12px; overflow: hidden; }
  .gutter > div { padding: 6px 10px; }
  .gutter .wave { display: flex; flex-direction: column; gap: 4px; }
  .zoom { display: flex; margin-left: -7px; }
  .gutter .lane { display: flex; align-items: center; gap: 7px; padding-block: 0; white-space: nowrap; }
  .lane i { width: 8px; height: 8px; border-radius: 2px; flex: none; }
  .tracks { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
  canvas { display: block; width: 100%; flex: none; touch-action: none; }
  .surfer { flex: none; background: #121315; border-block: 1px solid var(--line); overflow: hidden; }
  .roll { position: relative; flex: 1; min-height: 0; overflow: hidden; }
  .roll canvas { position: absolute; inset: 0; height: 100%; }
  .roll canvas:focus-visible { outline: 1px solid #8a7443; outline-offset: -1px; }
  .empty { position: absolute; inset: 0; display: grid; place-items: center; padding: 24px; text-align: center; pointer-events: none; }
  .empty p { max-width: 42ch; font-size: 14px; text-wrap: balance; }
</style>
