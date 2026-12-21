<script lang="ts">
  import { baseName, pickFile, pickSave, stemName } from "../lib/api";
  import { safeName, signed } from "../lib/format";
  import { song } from "../lib/song.svelte";
  import { DRUMS } from "../lib/types";

  type Cell = { offset_ms: number; spread_ms: number; velocity: number; count: number };
  type Template = { name: string; bars: number; beats_per_bar: number; classes: Record<string, Record<string, Cell>> };
  let own = $state.raw<Template | null>(null);
  let other = $state("");
  let amount = $state(1);
  $effect(() => { song.rendered; song.quick<Template>("feel", { ...song.payload, name: song.name }).then((t) => (own = t)); });

  const rows = $derived(own ? DRUMS.filter((d) => own!.classes[d.id]).map((d) => ({ ...d, cells: own!.classes[d.id] })) : []);
  const steps = $derived((own?.beats_per_bar ?? 4) * 4);
  const place = (s: number) => { const part = s % 4; return `${Math.floor(s / 4) + 1}${["", "e", "&", "a"][part]}`; };
  const total = (cells: Record<string, Cell>) => {
    const all = Object.values(cells), n = all.reduce((s, c) => s + c.count, 0);
    return all.reduce((s, c) => s + c.offset_ms * c.count, 0) / n;
  };
  async function save() {
    const out = await pickSave("Save this feel", `${safeName(song.name)} feel.json`, "feel");
    if (out && (await song.quick("feel", { ...song.payload, name: song.name, out }))) song.notice = { text: `Saved ${baseName(out)}`, path: out };
  }
  async function apply() {
    const input = await pickFile("Choose the MIDI file to change", "midi");
    const out = input && (await pickSave("Save the new MIDI file", `${stemName(input)} with feel.mid`, "midi"));
    if (!out) return;
    const done = await song.quick<{ changed: number }>("apply_feel", { ...(other ? { feel: other } : { template: own }), input, out, amount });
    if (done) song.notice = { text: `Placed ${done.changed} notes in ${baseName(out)}`, path: out };
  }
</script>

{#if own}
  <div class="group">
    <h2>Ahead of or behind the beat</h2>
    <p class="soft">Milliseconds per sixteenth, from {own.bars} bars. Orange is early, blue is late, and pale means rarely played there.</p>
    <div class="heat">
      {#each rows as d}
        <span class="cut">{d.name}</span>
        <div class="cells" style:grid-template-columns="repeat({steps}, 1fr)">
          {#each { length: steps } as _, s}
            {const c = $derived(d.cells[s])}
            <i class={{ beat: s % 4 === 0 }} title={c ? `${d.name} on ${place(s)}: ${signed(c.offset_ms)} ms, velocity ${Math.round(c.velocity)}, ${c.count} hits` : `${d.name} on ${place(s)}: not played`}
              style:background={c ? `color-mix(in oklab, #787d82, ${c.offset_ms < 0 ? "#f2884b" : "#58a6f5"} ${Math.min(Math.abs(c.offset_ms) * 6, 100)}%)` : null}
              style:opacity={c ? Math.min(0.3 + (c.count / own.bars) * 1.2, 1) : null}></i>
          {/each}
        </div>
        <span class="num right">{signed(total(d.cells))}</span>
      {/each}
    </div>
    <button onclick={save}>Save this feel…</button>
  </div>
{/if}
<div class="group">
  <h2>Give other MIDI this feel</h2>
  <div class="row"><span class="grow cut">{other ? baseName(other) : "From this song"}</span>
    {#if other}<button onclick={() => (other = "")}>Use this song</button>{/if}<button onclick={async () => (other = (await pickFile("Choose a saved feel", "feel")) ?? other)}>Choose…</button></div>
  <div class="field"><label for="amount">Amount</label><span class="num soft">{Math.round(amount * 100)}%</span><input id="amount" type="range" min="0" max="1" step="0.1" bind:value={amount} /></div>
  <button onclick={apply} disabled={!own && !other}>Choose a MIDI file…</button>
</div>

<style>
  .heat { display: grid; grid-template-columns: 62px 1fr 36px; gap: 4px 8px; align-items: center; font-size: 12px; }
  .cells { display: grid; gap: 1px; height: 16px; }
  .cells i { background: #24272a; border-radius: 2px; }
  .cells .beat:not(:first-child) { margin-left: 2px; }
  .right { text-align: right; }
</style>
