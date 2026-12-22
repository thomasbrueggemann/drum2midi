<script lang="ts">
  import { onDestroy, untrack } from "svelte";
  import Icon from "../lib/Icon.svelte";
  import Pattern from "../lib/Pattern.svelte";
  import { pickFolder } from "../lib/api";
  import { safeName } from "../lib/format";
  import { player } from "../lib/player.svelte";
  import { song } from "../lib/song.svelte";
  import type { ClipBar } from "../lib/types";

  type Clip = { bar: number; time: number; bpm: number; beats: number; hits: [string, number, number][]; times_played?: number };
  type Made = ClipBar[];
  const NAME = "variation ";
  onDestroy(() => player.stopClip());
  let found = $state.raw<{ grooves: Clip[]; fills: Clip[] } | null>(null);
  let chosen = $state(0), looseness = $state(0.5), length = $state(4), fills = $state(true), seed = $state(0);
  let made = $state.raw<Made[]>([]);
  let showAll = $state(false);

  $effect(() => {
    song.rendered; // look again after every edit
    forget();
    song.quick<typeof found>("grooves", song.payload).then((f) => { found = f; if (f && chosen >= f.grooves.length) chosen = 0; });
  });
  const settings = $derived({ groove: chosen, count: 3, length, looseness, fills });
  function forget() {
    made = [];
    untrack(() => { if (player.clip?.id.startsWith(NAME)) player.stopClip(); });
  }
  async function vary() {
    seed++;
    forget();
    made = (await song.quick<Made[]>("variations", { ...song.payload, ...settings, seed })) ?? [];
  }
  async function write(method: "library" | "variations", extra = {}) {
    const folder = await pickFolder("Where should the clips go?");
    if (!folder) return;
    const done = await song.quick<unknown[]>(method, { ...song.payload, ...extra, folder, song: safeName(song.name) });
    if (done) song.notice = { text: `Wrote ${done.length} clips`, path: folder };
  }
  /** Play the spot in the recording where a clip comes from. */
  function hear(c: Clip) {
    const start = c.time + song.offset;
    player.loop = { start, end: start + (c.beats * 60) / c.bpm };
    player.seek(start);
    if (!player.playing) player.toggle();
  }
  const flat = (clip: Made) => clip.flatMap((b, i) => b.hits.map(([c, s, v]) => [c, s + i * b.beats * 4, v] as [string, number, number]));
</script>

{#if !found}
  <div class="group soft">Looking for grooves</div>
{:else if !found.grooves.length && !found.fills.length}
  <div class="group"><p>No complete bars yet. Check where bar 1 starts in Grid.</p></div>
{:else}
  <div class="group">
    <div class="row"><h2 class="grow">Grooves</h2><button onclick={() => write("library")}>Save as clips…</button></div>
    {#each found.grooves.slice(0, showAll ? undefined : 5) as g, i}
      <div class={["clip", chosen === i && "chosen"]}>
        <div class="row"><label class="check grow"><input type="radio" name="groove" checked={chosen === i} onchange={() => { chosen = i; forget(); }} />Groove {i + 1}</label>
          <span class="soft num">{g.times_played}× from bar {g.bar}</span><button class="plain" onclick={() => hear(g)}>Hear it</button></div>
        <Pattern hits={g.hits} beats={g.beats} />
      </div>
    {/each}
    {#if found.grooves.length > 5}<button class="plain" onclick={() => (showAll = !showAll)}>{showAll ? "Show fewer" : `Show all ${found.grooves.length}`}</button>{/if}
  </div>
  {#if found.grooves.length}
    <div class="group">
      <h2>Variations on groove {chosen + 1}</h2>
      <p class="soft">New bars built only from hits he really played in this groove.</p>
      <div class="field"><label for="loose">How far from the original</label><span class="num soft">{Math.round(looseness * 100)}%</span><input id="loose" type="range" min="0" max="1" step="0.1" bind:value={looseness} /></div>
      <div class="field"><label for="bars">Length</label><select id="bars" bind:value={length}>{#each [1, 2, 4, 8] as n}<option value={n}>{n} {n === 1 ? "bar" : "bars"}</option>{/each}</select></div>
      <label class="check"><input type="checkbox" bind:checked={fills} disabled={!found.fills.length} />End with one of his fills</label>
      <div class="row"><button class="grow" onclick={vary}>{made.length ? "Make three more" : "Make three variations"}</button>
        {#if made.length}<button onclick={() => write("variations", { ...settings, seed })}>Save…</button>{/if}</div>
      {#each made as clip, i}
        {const id = $derived(NAME + (i + 1))}
        {const playing = $derived(player.clip?.id === id)}
        <div class="clip"><div class="row"><span class="grow">Variation {i + 1}</span>
          <button class="plain" aria-pressed={playing} aria-label="{playing ? 'Stop' : 'Play'} {id}" onclick={() => player.toggleBars(id, clip)}><Icon name={playing ? "pause" : "play"} />{playing ? "Stop" : "Play"}</button></div>
          <Pattern hits={flat(clip)} beats={clip[0].beats} bars={clip.length} at={player.stepOf(id, clip)} /></div>
      {/each}
    </div>
  {/if}
  {#if found.fills.length}
    <div class="group"><h2>Fills</h2>
      {#each found.fills as f}<div class="clip"><div class="row"><span class="grow num">Bar {f.bar}</span><button class="plain" onclick={() => hear(f)}>Hear it</button></div><Pattern hits={f.hits} beats={f.beats} /></div>{/each}
    </div>
  {/if}
{/if}

<style>
  .clip { display: flex; flex-direction: column; gap: 4px; }
  .chosen label { font-weight: 600; }
  input[type="radio"] { margin: 0; }
</style>
