<script lang="ts">
  import Icon from "../lib/Icon.svelte";
  import TimeInput from "../lib/TimeInput.svelte";
  import { clock } from "../lib/format";
  import { player } from "../lib/player.svelte";
  import { song } from "../lib/song.svelte";
  import type { Section } from "../lib/types";

  const list = $derived(song.options.sections);
  async function find() {
    if (list.length && !confirm("Replace the sections you have now?")) return;
    const found = await song.run<Section[]>("sections", song.payload, "sections");
    if (found) song.setSections(found);
  }
  const change = (i: number, c: Partial<Section>) => song.setSections(list.map((s, k) => (k === i ? { ...s, ...c } : s)));
</script>

<div class="group">
  {#if list.length}
    <ul class="list">
      {#each list as s, i}
        <li class="row">
          <button class="plain" onclick={() => player.seek(s.time)} aria-label="Go to {s.name}" title="Go to {s.name}"><Icon name="play" /></button>
          <input class="grow" aria-label="Section name" value={s.name} onchange={(e) => e.currentTarget.value.trim() && change(i, { name: e.currentTarget.value.trim() })} />
          <TimeInput label="Start of {s.name}" value={s.time} max={song.range.end} onchange={(time) => change(i, { time })} />
          <button class="plain" onclick={() => song.setSections(list.filter((_, k) => k !== i))} aria-label="Remove {s.name}"><Icon name="close" /></button>
        </li>
      {/each}
    </ul>
  {:else}
    <p>Sections become named markers in the MIDI file, so you can loop a chorus in LUNA.</p>
  {/if}
  <button onclick={() => song.setSections([...list, { name: `Section ${list.length + 1}`, time: player.time }])}>Add at the playhead ({clock(player.time)})</button>
  <button onclick={find} disabled={!!song.busy}>Find sections</button>
  <p class="soft">Names are guesses from what repeats and how loud it is. Markers snap to the nearest bar line.</p>
</div>

<style>li { padding: 3px 0; gap: 4px; }</style>
