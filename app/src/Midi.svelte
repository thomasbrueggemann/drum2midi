<script lang="ts">
  import Icon from "./lib/Icon.svelte";
  import Pattern from "./lib/Pattern.svelte";
  import { player } from "./lib/player.svelte";
  import { song } from "./lib/song.svelte";
  import Ideas from "./panels/Ideas.svelte";

  let { onclose }: { onclose: () => void } = $props();
  const ROW = 4, ID = "file";
  const r = $derived(song.rendered!);
  const steps = $derived(r.beats_per_bar * 4);
  const downs = $derived(r.beats.filter((b) => b.beat === 1));
  const drums = $derived([...new Set(r.hits.map((h) => h.class))]);
  const rows = $derived.by(() => {
    const step = r.ppq / 4, first = downs[0].tick;
    const barOf = (tick: number) => Math.max(downs.findLastIndex((d) => d.tick <= tick), 0);
    const out = Array.from({ length: Math.ceil((downs.length - 1) / ROW) }, (_, i) => ({
      from: i * ROW, bars: Math.min(ROW, downs.length - 1 - i * ROW), hits: [] as [string, number, number][],
      names: r.sections.filter((s) => Math.floor(barOf(s.tick) / ROW) === i).map((s) => `${s.name} from bar ${barOf(s.tick) + 1}`),
    }));
    for (const h of r.hits) {
      const at = Math.round((h.tick - first) / step), row = out[Math.floor(at / (steps * ROW))];
      if (at >= 0 && row) row.hits.push([h.class, at - row.from * steps, h.velocity]);
    }
    return out;
  });
  const playing = $derived(player.clip?.id === ID);
  /** Where playback is, in sixteenths from bar 1. */
  const at = $derived.by(() => {
    if (!playing) return null;
    const t = player.clip!.time, i = Math.max(r.beats.findLastIndex((b) => b.time <= t), 0), b = r.beats[i];
    return (b.tick - downs[0].tick) / (r.ppq / 4) + ((t - b.time) * b.bpm * 4) / 60;
  });
  function play() {
    if (playing) return player.stopClip();
    player.playClip(ID, r.hits.map((h) => ({ cls: h.class, velocity: h.velocity, time: h.time })), r.duration);
  }
</script>

<header>
  <button class="plain" onclick={onclose} aria-label="Back to start" title="Back to start"><Icon name="back" /></button>
  <input class="name" aria-label="Song name" bind:value={song.name} />
</header>
<main>
  <section aria-label="What's in the file">
    <div class="row">
      <button aria-pressed={playing} onclick={play}><Icon name={playing ? "pause" : "play"} />{playing ? "Stop" : "Play"}</button>
      <span class="soft num">{downs.length - 1} {downs.length === 2 ? "bar" : "bars"}, {r.median_bpm.toFixed(0)} BPM, {r.beats_per_bar}/4</span>
    </div>
    {#each rows as row}
      <div class="line">
        <span class="soft num">{row.from + 1}</span>
        <div class="stack">
          {#if row.names.length}<strong>{row.names.join(", ")}</strong>{/if}
          <Pattern hits={row.hits} beats={r.beats_per_bar} bars={row.bars} {drums} height={9} at={at === null ? null : at - row.from * steps} />
        </div>
      </div>
    {/each}
  </section>
  <aside><Ideas /></aside>
</main>

<style>
  header { display: flex; align-items: center; gap: 6px; padding: 8px 12px 8px 8px; background: var(--panel); border-bottom: 1px solid var(--line); }
  .name { flex: 1; border-color: transparent; background: none; font-weight: 600; font-size: 14px; }
  main { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) 336px; }
  section { overflow-y: auto; padding: 16px; display: flex; flex-direction: column; gap: 12px; }
  aside { overflow-y: auto; background: var(--panel); border-left: 1px solid var(--line); }
  .line { display: grid; grid-template-columns: 28px minmax(0, 1fr); align-items: end; }
  .stack { gap: 4px; }
</style>
