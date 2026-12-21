<script lang="ts">
  import { DRUMS } from "./types";
  let { hits, beats, bars = 1 }: { hits: [string, number, number, ...number[]][]; beats: number; bars?: number } = $props();
  const used = $derived(DRUMS.filter((d) => hits.some((h) => h[0] === d.id)));
  const steps = $derived(beats * 4 * bars);
</script>

<svg viewBox="0 0 {steps * 10} {Math.max(used.length, 1) * 9}" preserveAspectRatio="none" style:height="{Math.max(used.length, 1) * 8}px" role="img"
  aria-label={used.map((d) => `${d.name} ${hits.filter((h) => h[0] === d.id).length}`).join(", ")}>
  {#each { length: steps / 4 } as _, b}<rect x={b * 40} y="0" width={b % beats ? 0.6 : 1.4} height="100%" fill="#4b5157" />{/each}
  {#each hits as [cls, step, velocity]}
    <rect x={step * 10 + 1} y={used.findIndex((d) => d.id === cls) * 9 + 1} width="8" height="7" rx="1.5" fill={used.find((d) => d.id === cls)?.color} opacity={0.3 + 0.7 * (velocity / 127)} />
  {/each}
</svg>

<style>svg { display: block; width: 100%; background: var(--bg); border-radius: 4px; }</style>
