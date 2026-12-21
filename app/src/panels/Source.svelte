<script lang="ts">
  import TimeInput from "../lib/TimeInput.svelte";
  import { baseName, pickFile, pickFiles, pickSave } from "../lib/api";
  import { clock } from "../lib/format";
  import { LABELS, LABEL_NAMES } from "../lib/labels";
  import { song } from "../lib/song.svelte";
  import { nameOf, type Mode } from "../lib/types";

  const MODES: [Mode, string][] = [["mix", "Full band mix"], ["drums", "Drums only"]];
  const labelled = $derived(song.stems.filter((s) => s.label && s.label !== "room").length);
  const ready = $derived(song.mode !== "stems" || labelled > 0);
  const whole = $derived(song.range.start <= 0.01 && song.range.end >= (song.preview?.duration ?? 0) - 0.01);

  type Trained = { improved: boolean; before: Record<string, number>; after: Record<string, number>; model: string | null };
  let trained = $state.raw<Trained | null>(null);
  async function train() {
    const targets = await pickFiles("Choose mixes of this same take: drum bus, overheads, full mix", "audio");
    if (!targets.length) return;
    const out = await pickSave("Save the trained model", "our-drummer.pth", "model");
    if (!out) return;
    trained = await song.run<Trained>("finetune", { songs: [{ stems: song.stemMap(), targets }], out }, "prepare");
    if (trained?.model) song.model = trained.model;
  }
  function again() {
    if (!song.analysis || song.saved || confirm("Transcribe again? This replaces the hits, including your edits.")) song.analyze();
  }
</script>

{#if song.mode === "stems"}
  <div class="group">
    <h2>Which mic is which?</h2>
    <ul class="list">
      {#each song.stems as stem}
        <li class="row"><span class="grow cut" title={stem.path}>{baseName(stem.path)}</span>
          <select aria-label="Drum for {baseName(stem.path)}" bind:value={stem.label}>
            <option value={null}>Don't use</option>
            {#each LABELS as l}<option value={l}>{LABEL_NAMES[l]}</option>{/each}
          </select></li>
      {/each}
    </ul>
    <p class="soft">Two mics on one drum can share a label.{#if !song.stems.some((s) => s.label === "oh")} Cymbals come from the overheads, so add those if you have them.{/if}</p>
  </div>
{:else}
  <div class="group">
    <h2>What's on this recording?</h2>
    <div class="segments">{#each MODES as [id, name]}<button aria-pressed={song.mode === id} onclick={() => (song.mode = id)}>{name}</button>{/each}</div>
  </div>
{/if}

<div class="group">
  <h2>Part to transcribe</h2>
  <div class="row">
    <TimeInput label="Start" value={song.range.start} max={song.range.end - 1} onchange={(v) => (song.range.start = v)} />
    <span class="soft">to</span>
    <TimeInput label="End" value={song.range.end} min={song.range.start + 1} max={song.preview?.duration} onchange={(v) => (song.range.end = v)} />
    <span class="grow"></span>
    <button onclick={() => (song.range = { start: 0, end: song.preview!.duration })} disabled={whole}>Whole song</button>
  </div>
  <button class="primary big" onclick={again} disabled={!!song.busy || !ready}>
    {song.analysis ? "Transcribe again" : "Transcribe"} {whole ? "" : clock(song.range.end - song.range.start, 0)}</button>
  {#if !ready}<p class="soft">Give at least one mic a label first.</p>{/if}
</div>

<div class="group">
  <h2>Transcription model</h2>
  <div class="row"><span class="grow cut">{song.model ? baseName(song.model) : "Standard"}</span>
    {#if song.model}<button onclick={() => (song.model = null)}>Use standard</button>{/if}
    <button onclick={async () => (song.model = (await pickFile("Choose a trained model", "model")) ?? song.model)}>Choose…</button></div>
  {#if song.mode === "stems"}
    <p class="soft">Your close mics show exactly when each drum was hit. Training uses that to teach the model your kit, so it does better on recordings without close mics.</p>
    <button onclick={train} disabled={!!song.busy || !ready}>Train on this take…</button>
  {/if}
  {#if trained}
    <p>{trained.improved ? "The trained model did better on a part of the song it never heard, and is now selected." : "Training didn't improve on the standard model without losing accuracy somewhere, so nothing was saved. More songs may help."}</p>
    <table class="num"><tbody>{#each Object.keys(trained.before) as d}
      <tr><td>{d === "tom" ? "Toms" : nameOf(d)}</td><td>{(trained.before[d] * 100).toFixed(1)}%</td><td>{trained.improved ? `${(trained.after[d] * 100).toFixed(1)}%` : ""}</td></tr>{/each}</tbody></table>
  {/if}
</div>

<style>
  li { padding: 3px 0; }
  li select { width: 132px; }
  .big { min-height: 34px; }
  td { padding: 2px 16px 2px 0; }
</style>
