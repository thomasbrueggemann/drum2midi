<script lang="ts">
  import Icon from "./lib/Icon.svelte";
  import { clock } from "./lib/format";
  import { player } from "./lib/player.svelte";
  import { song } from "./lib/song.svelte";

  const place = $derived.by(() => {
    const r = song.rendered;
    if (!r) return null;
    const t = player.time - song.offset;
    let bar = 0, beat = 0;
    for (const b of r.beats) {
      if (b.time > t + 0.01) break;
      if (b.beat === 1) bar++;
      beat = b.beat;
    }
    return bar ? `Bar ${bar}, beat ${beat}` : null;
  });
  const levels = $derived([["recording", "Recording"], ...(song.rendered ? [["drums", "MIDI drums"], ["click", "Click"]] : [])] as ["recording" | "drums" | "click", string][]);
  function loop() {
    if (player.loop) return void (player.loop = null);
    // Loop the section under the playhead, or the analysed range.
    const s = song.rendered?.sections ?? [], t = player.time - song.offset + 0.02;
    const i = s.findLastIndex((x) => x.time <= t);
    const end = song.analysis ? song.analysis.duration : 0;
    player.loop = i >= 0 ? { start: s[i].time + song.offset, end: (s[i + 1]?.time ?? end) + song.offset } : { ...song.range };
  }
</script>

<div class="transport">
  <button class="plain" onclick={() => player.seek(player.loop?.start ?? song.range.start)} aria-label="Go to start" title="Go to start"><Icon name="start" /></button>
  <button class="play" onclick={() => player.toggle()} aria-label={player.playing ? "Pause" : "Play"}><Icon name={player.playing ? "pause" : "play"} /></button>
  <button class="plain" aria-pressed={!!player.loop} onclick={loop} aria-label="Loop this section" title="Loop this section"><Icon name="loop" /></button>
  <div class="where num"><strong>{clock(player.time)}</strong>{#if place}<span class="soft">{place}</span>{/if}</div>
  {#each levels as [key, name]}
    <label class="level"><span class="soft">{name}</span>
      <input type="range" min="0" max="1" step="0.05" value={player[key]} oninput={(e) => player.setLevel(key, +e.currentTarget.value)} /></label>
    {#if key === "drums" && song.kit}
      <button class="plain kit" aria-pressed={player.ownKit} onclick={() => (player.ownKit = !player.ownKit)}
        title={player.ownKit ? "MIDI drums sound like the recorded kit. Click for the built-in sounds, which stand out more" : "MIDI drums use the built-in sounds. Click for the recorded kit"}>Own kit</button>
    {/if}
  {/each}
  <select aria-label="Playback speed" value={player.rate} onchange={(e) => player.setRate(+e.currentTarget.value)}>
    {#each [0.5, 0.75, 1, 1.25] as r}<option value={r}>{r * 100}%</option>{/each}
  </select>
</div>

<style>
  .transport { display: flex; align-items: center; gap: 8px; padding: 8px 12px; min-height: 52px; background: var(--panel); border-top: 1px solid var(--line); }
  .transport > :global(button), select { flex: none; }
  select { width: 76px; }
  .play { width: 36px; height: 36px; border-radius: 50%; padding: 0; background: var(--text); color: var(--bg); }
  .play:hover:not(:disabled) { background: #fff; }
  .play:active:not(:disabled) { background: #cfd2d4; }
  .where { display: flex; flex-direction: column; line-height: 1.3; flex: 0 1 108px; min-width: 84px; margin: 0 auto 0 6px; white-space: nowrap; }
  .where span { font-size: 12px; }
  .level { display: flex; align-items: center; gap: 8px; white-space: nowrap; }
  .level input { width: clamp(36px, 6vw, 84px); min-width: 0; }
  @media (max-width: 1080px) { .transport { gap: 5px; padding-inline: 10px; } .level { gap: 5px; font-size: 12px; } .level input { width: 34px; } .transport > .kit { font-size: 12px; padding: 0 6px; } select { width: 68px; } }
</style>
