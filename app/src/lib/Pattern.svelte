<script lang="ts">
  import { DRUMS } from "./types";
  /** `drums` keeps lanes that this pattern leaves empty; `at` draws a playhead at that sixteenth. */
  let { hits, beats, bars = 1, drums = [], height = 8, at = null }: { hits: [string, number, number, ...number[]][]; beats: number; bars?: number;
    drums?: string[]; height?: number; at?: number | null } = $props();
  const used = $derived(DRUMS.filter((d) => drums.includes(d.id) || hits.some((h) => h[0] === d.id)));
  const steps = $derived(beats * 4 * bars);
</script>

<svg viewBox="0 0 {steps * 10} {Math.max(used.length, 1) * 9}" preserveAspectRatio="none" style:height="{Math.max(used.length, 1) * height}px" role="img"
  aria-label={used.map((d) => `${d.name} ${hits.filter((h) => h[0] === d.id).length}`).join(", ")}>
  {#each { length: steps / 4 } as _, b}<rect x={b * 40} y="0" width={b % beats ? 0.6 : 1.4} height="100%" fill="#4b5157" />{/each}
  {#each hits as [cls, step, velocity]}
    <rect x={step * 10 + 1} y={used.findIndex((d) => d.id === cls) * 9 + 1} width="8" height="7" rx="1.5" fill={used.find((d) => d.id === cls)?.color} opacity={0.3 + 0.7 * (velocity / 127)} />
  {/each}
  {#if at !== null && at >= 0 && at < steps}<line x1={at * 10} x2={at * 10} y1="0" y2="100%" stroke="#fff" stroke-width="2" vector-effect="non-scaling-stroke" />{/if}
</svg>

<style>svg { display: block; width: 100%; background: var(--bg); border-radius: 4px; }</style>
