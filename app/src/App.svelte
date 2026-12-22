<script lang="ts">
  import { onMount } from "svelte";
  import Export from "./Export.svelte";
  import Inspector from "./Inspector.svelte";
  import Midi from "./Midi.svelte";
  import Rehearsal from "./Rehearsal.svelte";
  import Start from "./Start.svelte";
  import Timeline from "./Timeline.svelte";
  import Transport from "./Transport.svelte";
  import Icon from "./lib/Icon.svelte";
  import { baseName, call, desktop, pickSave, reveal, setAsk } from "./lib/api";
  import { llm } from "./lib/llm.svelte";
  import { openDropped } from "./lib/open";
  import { player } from "./lib/player.svelte";
  import { song } from "./lib/song.svelte";
  import { safeName } from "./lib/format";

  const STAGES: Record<string, string> = {
    load: "Loading audio", separate: "Separating the drums", transcribe: "Finding hits", beats: "Tracking beats",
    sections: "Finding sections", split: "Finding songs", prepare: "Reading stems", train: "Training", write: "Writing files", ideas: "Writing ideas",
  };
  let exporting = $state(false);
  let dropping = $state(false);
  let now = $state(Date.now());
  let question = $state<{ title: string; value: string; answer: (v: string | null) => void } | null>(null);
  let dialog = $state<HTMLDialogElement>();

  // Only used in a browser, which can't tell us where a chosen file lives.
  setAsk((title, value) => new Promise((answer) => (question = { title, value, answer })));
  $effect(() => { if (question) dialog?.showModal(); });
  function answer(value: string | null) {
    question?.answer(value);
    question = null;
  }

  onMount(() => {
    // Load the engine now, so it's ready by the time it's needed.
    call("hello", {}).catch((e) => (song.error = e.message));
    const timer = setInterval(() => (now = Date.now()), 1000);
    let stop = () => {};
    if (desktop) import("@tauri-apps/api/webview").then(async ({ getCurrentWebview }) => {
      stop = await getCurrentWebview().onDragDropEvent(({ payload }) => {
        dropping = payload.type === "enter" || payload.type === "over";
        if (payload.type === "drop" && !song.busy && leave()) openDropped(payload.paths);
      });
    });
    return () => { clearInterval(timer); stop(); };
  });

  const leave = () => {
    if (!song.saved) return confirm("Close this song? Your changes since the last save will be lost.");
    // Ideas aren't part of the saved song; each is saved on its own.
    return song.ideas.every((i) => i.saved) || confirm("Close this song? The ideas you haven't saved as MIDI will be lost.");
  };
  function close() {
    if (!leave()) return;
    player.media.pause();
    player.stopClip();
    player.loop = null;
    song.saved = true;
    song.screen = "start";
  }
  async function save() {
    if (!song.analysis) return;
    const path = await pickSave("Save song", `${safeName(song.name)}.json`, "song");
    if (path && (await song.quick("export", { ...song.payload, files: { json: path } }))) {
      song.saved = true;
      song.notice = { text: `Saved ${baseName(path)}`, path };
    }
  }
  function keys(e: KeyboardEvent) {
    const typing = (e.target as HTMLElement).closest("input:not([type=range]):not([type=checkbox]), select, textarea, dialog");
    if (typing || (song.screen !== "song" && song.screen !== "midi")) return;
    if (song.screen === "midi" && e.code !== "Space") return;
    const command = e.metaKey || e.ctrlKey;
    if (e.code === "Space" && !(e.target as HTMLElement).closest("button")) player.clip ? player.stopClip() : song.screen === "song" && player.toggle();
    else if (command && e.key.toLowerCase() === "z") e.shiftKey ? song.redo() : song.undo();
    else if (command && e.key === "s") save();
    else if (command && e.key === "e" && song.rendered) exporting = true;
    else return;
    e.preventDefault();
  }
</script>

<svelte:window onkeydown={keys} />

<div class="app">
  {#if song.screen === "start"}
    <Start />
  {:else if song.screen === "rehearsal"}
    <Rehearsal />
  {:else if song.screen === "midi"}
    <Midi onclose={close} />
  {:else}
    <header>
      <button class="plain" onclick={close} aria-label="Back to start" title="Back to start"><Icon name="back" /></button>
      <input class="name" aria-label="Song name" bind:value={song.name} />
      {#if song.analysis}
        <button class="plain" onclick={() => song.undo()} disabled={!song.canUndo} aria-label="Undo" title="Undo"><Icon name="undo" /></button>
        <button class="plain" onclick={() => song.redo()} disabled={!song.canRedo} aria-label="Redo" title="Redo"><Icon name="redo" /></button>
        <button onclick={save}>Save</button>
        <button class="primary" onclick={() => (exporting = true)} disabled={!song.rendered}>Export</button>
      {/if}
    </header>
    <main>
      <section aria-label="Timeline"><Timeline /><Transport /></section>
      <Inspector />
    </main>
  {/if}

  {#if song.busy || song.error || song.notice}
    <div class="status" role="status">
      {#if song.busy}
        <span>{STAGES[song.busy.stage] ?? song.busy.stage}</span>
        <div class={["bar", song.busy.fraction === null && "unknown"]}><i style:width="{(song.busy.fraction ?? 0.3) * 100}%"></i></div>
        <span class="num soft">{Math.max(0, Math.round((now - song.busy.since) / 1000))}s</span>
        <button onclick={() => song.stop()}>Cancel</button>
      {:else if song.error}
        <span class="error grow">{song.error}</span>
        <button class="plain" onclick={() => (song.error = "")} aria-label="Dismiss"><Icon name="close" /></button>
      {:else if song.notice}
        <span class="grow cut">{song.notice.text}</span>
        {#if song.notice.path && desktop}<button onclick={() => reveal(song.notice!.path!)}>Show file</button>{/if}
        <button class="plain" onclick={() => (song.notice = null)} aria-label="Dismiss"><Icon name="close" /></button>
      {/if}
    </div>
  {/if}
</div>

{#if exporting}<Export onclose={() => (exporting = false)} />{/if}
{#if dropping}<div class="drop">Drop a recording, a set of kit stems{llm.available ? ", a MIDI file" : ""} or a saved song</div>{/if}
{#if question}
  <dialog bind:this={dialog} onclose={() => answer(null)}>
    <form class="group" onsubmit={(e) => { e.preventDefault(); answer(question!.value || null); }}>
      <label class="stack">{question.title}<input bind:value={question.value} /></label>
      <div class="row"><span class="grow"></span><button type="button" onclick={() => answer(null)}>Cancel</button><button class="primary">OK</button></div>
    </form>
  </dialog>
{/if}

<style>
  .app { height: 100%; display: flex; flex-direction: column; }
  header { display: flex; align-items: center; gap: 6px; padding: 8px 12px 8px 8px; background: var(--panel); border-bottom: 1px solid var(--line); }
  .name { flex: 1; border-color: transparent; background: none; font-weight: 600; font-size: 14px; }
  main { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr) 336px; }
  section { display: flex; flex-direction: column; min-width: 0; min-height: 0; }
  .status { position: fixed; left: 16px; bottom: 68px; display: flex; align-items: center; gap: 12px; width: min(520px, calc(100vw - 32px));
    padding: 8px 8px 8px 14px; min-height: 46px; background: var(--raised); border: 1px solid #454a50; border-radius: 9px; box-shadow: 0 10px 28px #0009; user-select: text; -webkit-user-select: text; z-index: 5; }
  .bar { flex: 1; height: 4px; border-radius: 2px; background: var(--bg); overflow: hidden; }
  .bar i { display: block; height: 100%; background: var(--accent); border-radius: 2px; transition: width 250ms; }
  .unknown i { animation: slide 1.4s ease-in-out infinite alternate; }
  @keyframes slide { from { transform: translateX(0); } to { transform: translateX(233%); } }
  @media (prefers-reduced-motion: reduce) { .unknown i { animation: none; } }
  .drop { position: fixed; inset: 12px; display: grid; place-items: center; border: 2px dashed var(--accent); border-radius: 12px; background: #161719e6; font-size: 18px; font-weight: 600; pointer-events: none; z-index: 10; }
</style>
