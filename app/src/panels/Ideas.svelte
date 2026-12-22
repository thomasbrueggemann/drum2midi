<script lang="ts" module>
  // Kept outside the panel, so switching tabs doesn't lose what was typed.
  const form = $state({ request: "", from: "song", first: 1, last: 8, length: 16, count: 3, provider: "" });
</script>

<script lang="ts">
  import { onDestroy } from "svelte";
  import Icon from "../lib/Icon.svelte";
  import Pattern from "../lib/Pattern.svelte";
  import { baseName, pickSave } from "../lib/api";
  import { safeName } from "../lib/format";
  import { llm } from "../lib/llm.svelte";
  import { player } from "../lib/player.svelte";
  import { song } from "../lib/song.svelte";
  import type { Idea } from "../lib/types";

  type Part = { id: string; name: string; start: number; end: number };
  const ROW = 4; // bars drawn next to each other
  onDestroy(() => player.stopClip());

  const parts = $derived.by(() => {
    const r = song.rendered!;
    const list: Part[] = r.sections.map((s, i) => ({ id: `s${i}`, name: s.name, start: s.time, end: r.sections[i + 1]?.time ?? r.duration }));
    if (player.loop) list.unshift({ id: "loop", name: "The part being looped", start: player.loop.start - song.offset, end: player.loop.end - song.offset });
    const downs = r.downbeats, first = Math.min(Math.max(form.first || 1, 1), downs.length);
    list.push({ id: "bars", name: "Some of the bars", start: downs[first - 1], end: downs[Math.max(form.last || first, first)] ?? r.duration });
    return list;
  });
  const part = $derived(parts.find((p) => p.id === form.from));
  const provider = $derived(llm.providers.find((p) => p.id === form.provider) ?? llm.providers[0]);

  async function write() {
    if (!form.request.trim() || !provider || song.busy) return;
    const { count, length, request } = form;
    const made = await song.run<Omit<Idea, "id">[]>("ideas", { ...song.payload, request, count, length, provider: provider.id,
      part: part && { name: part.id === "loop" || part.id === "bars" ? "" : part.name, start: part.start, end: part.end } }, "ideas");
    if (!made) return;
    // New ones go on top; earlier ones stay until they are removed.
    song.ideas = [...made.map((idea) => ({ ...idea, id: crypto.randomUUID() })), ...song.ideas];
    if (made.length < count) song.notice = { text: `Only ${made.length} of ${count} ideas fit the grid` };
  }
  const steps = (idea: Idea) => idea.bars[0].beats * 4;
  const drums = (idea: Idea) => [...new Set(idea.bars.flatMap((b) => b.hits.map((h) => h[0])))];
  function rows(idea: Idea) {
    const out = [];
    for (let from = 0; from < idea.bars.length; from += ROW) {
      const bars = idea.bars.slice(from, from + ROW);
      out.push({ from, bars: bars.length, hits: bars.flatMap((b, i) => b.hits.map(([c, s, v]) => [c, s + i * steps(idea), v] as [string, number, number])) });
    }
    return out;
  }
  async function save(idea: Idea) {
    const out = await pickSave("Save this idea", `${safeName(song.name)} - ${safeName(idea.name)}.mid`, "midi");
    if (!out || !(await song.quick("save_idea", { bars: idea.bars, out, notemap: song.options.notemap }))) return;
    song.ideas = song.ideas.map((i) => (i.id === idea.id ? { ...i, saved: true } : i));
    song.notice = { text: `Saved ${baseName(out)}`, path: out };
  }
  function remove(idea: Idea) {
    if (player.clip?.id === idea.id) player.stopClip();
    song.ideas = song.ideas.filter((i) => i.id !== idea.id);
  }
</script>

<form class="group" onsubmit={(e) => { e.preventDefault(); write(); }}>
  <div class="field"><label for="from">Start from</label>
    <select id="from" value={part?.id ?? "song"} onchange={(e) => (form.from = e.currentTarget.value)}>
      <option value="song">The whole song</option>{#each parts as p (p.id)}<option value={p.id}>{p.name}</option>{/each}
    </select></div>
  {#if part?.id === "bars"}
    <div class="field"><label for="first">Bars</label>
      <span class="row"><input id="first" type="number" min="1" max={song.rendered!.downbeats.length} aria-label="First bar" bind:value={form.first} />to<input type="number" min="1" max={song.rendered!.downbeats.length} aria-label="Last bar" bind:value={form.last} /></span></div>
  {/if}
  <label class="stack request" for="request">What should the new part be like?
    <textarea id="request" rows="4" bind:value={form.request} placeholder="A chorus for this verse. Same style, but it opens up and is more aggressive."
      onkeydown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); write(); } }}></textarea></label>
  <div class="field"><label for="length">Length</label><select id="length" bind:value={form.length}>{#each [2, 4, 8, 16, 32] as n}<option value={n}>{n} bars</option>{/each}</select></div>
  <div class="field"><label for="count">Ideas</label><select id="count" bind:value={form.count}>{#each [1, 2, 3, 4, 5] as n}<option value={n}>{n}</option>{/each}</select></div>
  {#if llm.providers.length > 1}
    <div class="field"><label for="provider">Written by</label><select id="provider" value={provider?.id} onchange={(e) => (form.provider = e.currentTarget.value)}>{#each llm.providers as p}<option value={p.id}>{p.name}</option>{/each}</select></div>
  {/if}
  <button class="primary" disabled={!provider || !form.request.trim() || !!song.busy}>{form.count === 1 ? "Write an idea" : `Write ${form.count} ideas`}</button>
  <p class="soft">Sends the drum pattern and section names as text to {provider?.name ?? "the model"}, never the recording. Takes about a minute.</p>
</form>
{#each song.ideas as idea (idea.id)}
  {const playing = $derived(player.clip?.id === idea.id)}
  <div class="group idea">
    <div class="row"><h2 class="grow">{idea.name}</h2>
      <button class="plain" onclick={() => remove(idea)} aria-label="Remove {idea.name}" title="Remove"><Icon name="close" /></button></div>
    <p class="soft">{idea.description}</p>
    <div class="stack rows">
      {#each rows(idea) as row}
        {const spot = $derived(player.stepOf(idea.id, idea.bars))}
        <Pattern hits={row.hits} beats={idea.bars[0].beats} bars={row.bars} drums={drums(idea)} height={6} at={spot === null ? null : spot - row.from * steps(idea)} />
      {/each}
    </div>
    <div class="row"><button class="grow" aria-pressed={playing} onclick={() => player.toggleBars(idea.id, idea.bars)}><Icon name={playing ? "pause" : "play"} />{playing ? "Stop" : "Play"}</button>
      <button onclick={() => save(idea)}>Save MIDI…</button></div>
  </div>
{/each}

<style>
  .request { gap: 6px; }
  .field select { max-width: 190px; }
  .field input { width: 60px; }
  .rows { gap: 4px; }
  .idea p { user-select: text; -webkit-user-select: text; }
  .idea .row:first-child { margin-right: -7px; }
</style>
