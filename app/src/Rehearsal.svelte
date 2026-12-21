<script lang="ts">
  import Icon from "./lib/Icon.svelte";
  import TimeInput from "./lib/TimeInput.svelte";
  import { clock } from "./lib/format";
  import { rehearsal as r } from "./lib/rehearsal.svelte";
  import { song } from "./lib/song.svelte";
  const picked = $derived(r.parts.filter((p) => p.pick).length);
</script>

<div class="page">
  <div class="inner">
    <div class="row top">
      <button class="plain" onclick={() => (song.screen = "start")} disabled={!!song.busy} aria-label="Back to start"><Icon name="back" /></button>
      <h1 class="grow cut">{r.title}</h1>
    </div>
    {#if r.parts.length}
      <p class="soft">{r.parts.length} {r.parts.length === 1 ? "song" : "songs"} found by listening for pauses. Rename them, fix the times, and untick what you don't need.</p>
      <div class="table">
        <table>
          <thead><tr><th><span class="hide">Include</span></th><th>Name</th><th>Start</th><th>End</th><th class="right">Length</th><th></th></tr></thead>
          <tbody>
            {#each r.parts as p}
              <tr class={{ off: !p.pick }}>
                <td><input type="checkbox" bind:checked={p.pick} aria-label="Include {p.name}" disabled={!!song.busy} /></td>
                <td><input class="name" bind:value={p.name} aria-label="Song name" disabled={!!song.busy} /></td>
                <td><TimeInput label="Start" value={p.start} max={p.end - 1} onchange={(v) => (p.start = v)} disabled={!!song.busy} /></td>
                <td><TimeInput label="End" value={p.end} min={p.start + 1} onchange={(v) => (p.end = v)} disabled={!!song.busy} /></td>
                <td class="num right">{clock(p.end - p.start, 0)}</td>
                <td class="right">
                  {#if p.state === "working" && song.busy}<span class="soft">Working</span>
                  {:else if p.state === "done"}<span class="good">Done</span>
                  {:else if p.state === "failed"}<span class="error">Failed</span>
                  {:else}<button class="plain" onclick={() => r.edit(p)} disabled={!!song.busy}>Open</button>{/if}
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
      <div class="row end">
        <label for="kind">This is a</label>
        <select id="kind" bind:value={r.mode} disabled={!!song.busy}><option value="mix">full band mix</option><option value="drums">drums-only recording</option></select>
        <span class="grow"></span>
        <button class="primary" onclick={() => r.transcribe()} disabled={!!song.busy || !picked}>Transcribe {picked} {picked === 1 ? "song" : "songs"}</button>
      </div>
    {:else}
      <p>No stretch of playing longer than a minute was found. Open the file as a full band mix and select the part you want instead.</p>
    {/if}
  </div>
</div>

<style>
  .page { flex: 1; overflow: auto; padding: 24px 24px 130px; }
  .inner { max-width: 760px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
  .top { margin-left: -34px; }
  .table { border-top: 1px solid var(--line); }
  table { width: 100%; border-collapse: collapse; }
  th { text-align: left; font-weight: 500; color: var(--soft); padding: 8px 6px; }
  td { padding: 4px 6px; border-top: 1px solid var(--line); height: 40px; }
  .right { text-align: right; }
  .off { color: var(--soft); }
  .name { width: 100%; border-color: transparent; background: none; }
  .good { color: var(--good); }
  .hide { position: absolute; clip-path: inset(50%); }
  .end { position: sticky; bottom: -130px; padding: 12px 0; /* sits below the page padding */ background: var(--bg); }
  @media (max-width: 860px) { .top { margin-left: 0; } }
</style>
