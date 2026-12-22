<script lang="ts">
  import Feel from "./panels/Feel.svelte";
  import Grid from "./panels/Grid.svelte";
  import Grooves from "./panels/Grooves.svelte";
  import Ideas from "./panels/Ideas.svelte";
  import Sections from "./panels/Sections.svelte";
  import Source from "./panels/Source.svelte";
  import Takes from "./panels/Takes.svelte";
  import { llm } from "./lib/llm.svelte";
  import { song } from "./lib/song.svelte";

  const TABS = { Grid, Sections, Grooves, Ideas, Feel, Takes, Source };
  const names = $derived((Object.keys(TABS) as (keyof typeof TABS)[]).filter((n) => n !== "Ideas" || llm.available));
  let tab = $state<keyof typeof TABS>("Grid");
  const Panel = $derived(song.rendered ? TABS[tab] : Source);
  function arrows(e: KeyboardEvent) {
    const by = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!by) return;
    tab = names[(names.indexOf(tab) + by + names.length) % names.length];
    document.getElementById(`tab-${tab}`)?.focus();
  }
</script>

<aside>
  {#if song.rendered}
    <div class="tabs" role="tablist" tabindex="-1" onkeydown={arrows}>
      {#each names as name}
        <button role="tab" id="tab-{name}" aria-selected={tab === name} tabindex={tab === name ? 0 : -1} aria-controls="panel" onclick={() => (tab = name)}>{name}</button>
      {/each}
    </div>
  {/if}
  <div class="panel" id="panel" role={song.rendered ? "tabpanel" : undefined} aria-labelledby={song.rendered ? `tab-${tab}` : undefined}><Panel /></div>
</aside>

<style>
  aside { display: flex; flex-direction: column; min-height: 0; background: var(--panel); border-left: 1px solid var(--line); }
  .tabs { display: flex; padding: 0 8px; border-bottom: 1px solid var(--line); }
  .tabs button { flex: 1 1 auto; padding: 0 3px; min-height: 38px; border-radius: 0; background: none; color: var(--soft); font-size: 12.5px; box-shadow: inset 0 0 0 transparent; }
  .tabs button:hover { color: var(--text); background: none; }
  .tabs button[aria-selected="true"] { color: var(--text); box-shadow: inset 0 -2px var(--accent); }
  .tabs button:focus-visible { outline-offset: -3px; }
  .panel { flex: 1; min-height: 0; overflow-y: auto; }
</style>
