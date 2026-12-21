<script lang="ts">
  import { player } from "../lib/player.svelte";
  import { song } from "../lib/song.svelte";
  import { DRUMS } from "../lib/types";

  const o = $derived(song.options);
  const r = $derived(song.rendered!);
  const counts = $derived(DRUMS.map((d) => ({ ...d, n: song.analysis!.hits.filter((h) => h.class === d.id).length })).filter((d) => d.n));
  const speed = $derived(o.half_time ? "half" : o.double_time ? "double" : "normal");
  const picked = $derived([...song.selected]);
  const same = $derived(picked.length && picked.every((h) => h.class === picked[0].class) ? picked[0].class : "");
  const average = $derived(Math.round(picked.reduce((s, h) => s + h.velocity, 0) / (picked.length || 1)));
  const setSpeed = (s: string) => song.set({ half_time: s === "half", double_time: s === "double", shift_downbeat: 0 });
</script>

{#if picked.length}
  <div class="group">
    <h2>{picked.length === 1 ? "Selected hit" : `${picked.length} selected hits`}</h2>
    <div class="field"><label for="cls">Drum</label>
      <select id="cls" value={same} onchange={(e) => { const c = e.currentTarget.value; song.changeSelected((h) => ({ ...h, class: c })); }}>
        {#if !same}<option value="" disabled>Mixed</option>{/if}{#each DRUMS as d}<option value={d.id}>{d.name}</option>{/each}</select></div>
    <div class="field"><label for="vel">Velocity</label><span class="num">{average}</span>
      <input id="vel" type="range" min="1" max="127" value={average} onchange={(e) => { const by = +e.currentTarget.value - average; song.changeSelected((h) => ({ ...h, velocity: h.velocity + by })); }} /></div>
    <button onclick={() => song.deleteSelected()}>Delete</button>
  </div>
{/if}

<div class="group">
  <div class="row tempo"><strong class="num">{r.median_bpm.toFixed(1)}</strong><span class="soft">BPM, {r.beats_per_bar}/4</span></div>
  <div class="field"><span>Bar 1</span>
    <span class="row"><button onclick={() => song.set({ shift_downbeat: o.shift_downbeat - 1 })}>Beat earlier</button><button onclick={() => song.set({ shift_downbeat: o.shift_downbeat + 1 })}>Beat later</button></span></div>
  <button onclick={() => song.barStartsAt(player.time - song.offset)}>Start a bar at the playhead</button>
  <div class="field"><span>Tempo</span>
    <div class="segments">{#each [["half", "Half"], ["normal", "As found"], ["double", "Double"]] as [id, name]}<button aria-pressed={speed === id} onclick={() => setSpeed(id)}>{name}</button>{/each}</div></div>
  <div class="field"><label for="metre">Beats per bar</label>
    <select id="metre" value={o.beats_per_bar ?? ""} onchange={(e) => song.set({ beats_per_bar: +e.currentTarget.value || null })}>
      <option value="">As found</option>{#each [2, 3, 4, 5, 6, 7] as n}<option value={n}>{n}</option>{/each}</select></div>
</div>

<div class="group">
  <h2>Tempo map</h2>
  <div class="field"><label for="smooth">Smoothing</label><span class="soft">{o.smoothing === 0 ? "Follows every stroke" : o.smoothing < 5 ? "Tight" : o.smoothing < 40 ? "Natural" : "Very even"}</span>
    <input id="smooth" type="range" min="0" max="10" step="1" disabled={o.fixed_tempo} value={Math.round(Math.log2(o.smoothing + 1) * 1.45)}
      onchange={(e) => { const v = +e.currentTarget.value; song.set({ smoothing: v === 5 ? 10 : Math.round((2 ** (v / 1.45) - 1) * 10) / 10 }); }} /></div>
  <label class="check"><input type="checkbox" checked={o.fixed_tempo} onchange={(e) => song.set({ fixed_tempo: e.currentTarget.checked })} />One steady tempo for practice</label>
</div>

<div class="group">
  <h2>Quantize</h2>
  <div class="field"><label for="quant">Strength</label><span class="num soft">{o.quantize === 0 ? "Off" : `${Math.round(o.quantize * 100)}%`}</span>
    <input id="quant" type="range" min="0" max="1" step="0.05" value={o.quantize} onchange={(e) => song.set({ quantize: +e.currentTarget.value })} /></div>
  <div class="field"><label for="grid">Grid</label>
    <select id="grid" value={o.grid} disabled={!o.quantize} onchange={(e) => song.set({ grid: +e.currentTarget.value })}>
      {#each [[8, "Eighths"], [12, "Eighth triplets"], [16, "Sixteenths"], [24, "Sixteenth triplets"], [32, "32nds"]] as [n, name]}<option value={n}>{name}</option>{/each}</select></div>
</div>

<div class="group">
  <h2>Hits</h2>
  <ul class="list">
    {#each counts as d}
      <li><button class="plain" onclick={() => (song.selected = new Set(song.analysis!.hits.filter((h) => h.class === d.id)))} title="Select all">
        <i style:background={d.color}></i><span class="grow">{d.name}</span><span class="num">{d.n}</span></button></li>
    {/each}
  </ul>
  <p class="soft">Double-click a lane to add a hit. Drag to move it, or press Delete to remove it.</p>
</div>

<style>
  .tempo { align-items: baseline; }
  .tempo strong { font-size: 22px; font-weight: 600; letter-spacing: -0.015em; }
  li button { width: 100%; justify-content: flex-start; text-align: left; margin-inline: -7px; width: calc(100% + 14px); }
  i { width: 8px; height: 8px; border-radius: 2px; }
</style>
