<script lang="ts">
  import { pickFile, stemName } from "../lib/api";
  import { signed } from "../lib/format";
  import { player } from "../lib/player.svelte";
  import { song } from "../lib/song.svelte";

  type Curve = { median_bpm: number; steadiness_bpm: number; drift_bpm: number; bars: { bar: number; time: number; bpm: number }[]; sections: { name: string; time: number; bpm: number }[] };
  type Both = { a: Curve; b: Curve; same_length: boolean; sections: { name: string; a: number; b: number; difference: number }[] };
  let other = $state("");
  let one = $state.raw<Curve | null>(null), both = $state.raw<Both | null>(null);
  let at = $state<number | null>(null);

  $effect(() => {
    song.rendered;
    if (other) song.quick<Both>("report", { ...song.payload, other }).then((r) => { if (r) { both = r; one = r.a; } else other = ""; });
    else song.quick<Curve>("report", song.payload).then((r) => { one = r; both = null; });
  });
  const W = 304, H = 130;
  const curves = $derived(both ? [both.a, both.b] : one ? [one] : []);
  const smooth = (c: Curve) => c.bars.map((_, i) => { const near = c.bars.slice(Math.max(i - 1, 0), i + 2); return near.reduce((s, b) => s + b.bpm, 0) / near.length; });
  const lines = $derived(curves.map(smooth));
  // One odd bar at the end shouldn't flatten the rest of the chart.
  const sorted = $derived(lines.flat().sort((a, b) => a - b));
  const low = $derived(Math.floor(sorted[Math.floor(sorted.length * 0.02)] - 1)), high = $derived(Math.ceil(sorted[Math.ceil(sorted.length * 0.98) - 1] + 1));
  const longest = $derived(Math.max(...lines.map((l) => l.length), 2));
  const x = (i: number) => (i / (longest - 1)) * W;
  const y = (v: number) => H - ((Math.min(Math.max(v, low), high) - low) / (high - low)) * H;
  const COLORS = ["#e3b660", "#6fb5f2"];
  const drift = (c: Curve) => Math.abs(c.drift_bpm) < 0.5 ? "Holds its tempo from start to end." : `${c.drift_bpm > 0 ? "Speeds up" : "Slows down"} by ${Math.abs(c.drift_bpm).toFixed(1)} BPM from start to end.`;
</script>

{#if one}
  <div class="group">
    <h2>Tempo by bar</h2>
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="chart" onpointerleave={() => (at = null)} onpointermove={(e) => (at = Math.min(Math.round((e.offsetX / W) * (longest - 1)), longest - 1))}>
      <svg width={W} height={H} role="img" aria-label="Tempo per bar between {low} and {high} BPM">
        {#each [low, (low + high) / 2, high] as v}<line x1="0" x2={W} y1={y(v)} y2={y(v)} stroke="#35393d" />{/each}
        {#each lines as line, n}<polyline points={line.map((v, i) => `${x(i)},${y(v)}`).join(" ")} fill="none" stroke={COLORS[n]} stroke-width="1.75" stroke-linejoin="round" />{/each}
        {#if at !== null}<line x1={x(at)} x2={x(at)} y1="0" y2={H} stroke="#a9afb4" />{/if}
      </svg>
      <div class="row soft num scale"><span class="grow">{low} to {high} BPM</span>
        <span>{at === null ? "" : `Bar ${at + 1}: ${lines.map((l) => l[at!]?.toFixed(1) ?? "–").join(" / ")}`}</span></div>
    </div>
    {#if both}<div class="stack key"><span><i style:background={COLORS[0]}></i>{song.name}: {both.a.median_bpm.toFixed(1)} BPM</span><span><i style:background={COLORS[1]}></i>{stemName(other)}: {both.b.median_bpm.toFixed(1)} BPM</span></div>{/if}
    <p>{drift(one)} Bars vary by {one.steadiness_bpm.toFixed(1)} BPM.</p>
    {#if both && !both.same_length}<p class="soft">The takes have different numbers of bars, so the same bar number may not be the same moment.</p>{/if}
  </div>
  <div class="group">
    <h2>By section</h2>
    {#if both ? both.sections.length : one.sections.length}
      <table class="num"><tbody>
        {#if both}{#each both.sections as s}<tr><td>{s.name}</td><td>{s.a.toFixed(1)}</td><td>{s.b.toFixed(1)}</td><td>{signed(s.difference)}</td></tr>{/each}
        {:else}{#each one.sections as s}<tr><td><button class="plain" onclick={() => player.seek(s.time + song.offset)}>{s.name}</button></td><td>{s.bpm.toFixed(1)}</td><td>{signed(s.bpm - one.median_bpm)}</td></tr>{/each}{/if}
      </tbody></table>
    {:else}<p class="soft">{both ? "Give both takes the same section names to compare them part by part." : "Add sections to see which parts rush or drag."}</p>{/if}
  </div>
{/if}
<div class="group">
  <h2>Compare with another take</h2>
  <div class="row"><span class="grow cut soft">{other ? stemName(other) : "Uses a song you saved here"}</span>
    {#if other}<button onclick={() => (other = "")}>Remove</button>{/if}
    <button onclick={async () => (other = (await pickFile("Choose the other take", "song")) ?? other)}>Choose…</button></div>
</div>

<style>
  svg { display: block; overflow: visible; pointer-events: none; }
  .chart { width: 304px; }
  .scale { padding-top: 6px; font-size: 12px; pointer-events: none; }
  .key { gap: 2px; } .key i { display: inline-block; width: 12px; height: 3px; border-radius: 2px; margin-right: 7px; vertical-align: middle; }
  table { width: 100%; border-collapse: collapse; } td { padding: 3px 0; text-align: right; } td:first-child { text-align: left; }
  td button { margin-left: -7px; min-height: 24px; color: var(--text); }
</style>
