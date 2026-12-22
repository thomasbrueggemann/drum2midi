<script lang="ts">
  import { pickFile } from "./lib/api";
  import { llm } from "./lib/llm.svelte";
  import { chooseMidi, chooseRecording, chooseSaved, chooseStems } from "./lib/open";
  import { rehearsal } from "./lib/rehearsal.svelte";
  import { song } from "./lib/song.svelte";

  llm.look();
  const CHOICES = $derived([
    { name: "Full band mix", text: "The drums are separated from the rest first.", go: () => chooseRecording("mix") },
    { name: "Drums only", text: "A drum bus, or a take with nothing else on it.", go: () => chooseRecording("drums") },
    { name: "Kit stems", text: "One file per mic. Gives the most accurate kick, snare and toms.", go: chooseStems },
    { name: "Whole rehearsal", text: "One long recording, split into songs.", go: async () => {
      const path = await pickFile("Choose a rehearsal recording", "audio");
      if (path) rehearsal.open(path);
    } },
    ...(llm.available ? [{ name: "MIDI file", text: "Drums you already have as MIDI. Claude writes new parts from them.", go: chooseMidi }] : []),
  ]);
</script>

<div class="start">
  <div>
    <h1>What did you record?</h1>
    <ul class="list">
      {#each CHOICES as c}
        <li><button onclick={c.go} disabled={!!song.busy}><strong>{c.name}</strong><span class="soft">{c.text}</span></button></li>
      {/each}
    </ul>
    <p class="soft">Or drop files anywhere in this window. <button class="link" onclick={chooseSaved} disabled={!!song.busy}>Open a saved song</button></p>
  </div>
</div>

<style>
  .start { flex: 1; display: grid; place-items: center; padding: 32px; overflow: auto; }
  .start > div { width: min(520px, 100%); }
  ul { margin: 20px 0 18px; border-top: 1px solid var(--line); }
  li { border-bottom: 1px solid var(--line); }
  li button { width: 100%; padding: 14px 12px; border-radius: 0; background: none; display: grid; grid-template-columns: 136px 1fr; justify-items: start; text-align: left; white-space: normal; align-items: baseline; }
  li button:hover:not(:disabled) { background: var(--panel); }
  li button:focus-visible { outline-offset: -2px; }
  strong { font-size: 14px; font-weight: 600; }
  .link { display: inline; padding: 0; min-height: 0; background: none !important; color: var(--accent); text-decoration: underline; text-underline-offset: 3px; text-decoration-color: #e3b66077; }
  .link:hover:not(:disabled) { text-decoration-color: currentColor; }
</style>
