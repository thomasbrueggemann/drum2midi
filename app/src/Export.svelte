<script lang="ts">
  import { onMount } from "svelte";
  import { baseName, pickFolder } from "./lib/api";
  import { safeName } from "./lib/format";
  import { song } from "./lib/song.svelte";
  let { onclose }: { onclose: () => void } = $props();
  let dialog: HTMLDialogElement;
  let folder = $state(localStorage.getItem("export-folder") ?? "");
  const backing = $derived(!!song.analysis?.files.backing);
  let want = $state({ split: false, click_midi: false, click_wav: false, backing: false, musicxml: false });
  let working = $state(false);
  onMount(() => dialog.showModal());

  async function choose() { folder = (await pickFolder("Where should the files go?")) ?? folder; }
  async function write() {
    if (!folder) await choose();
    if (!folder) return;
    working = true;
    localStorage.setItem("export-folder", folder);
    const base = `${folder}/${safeName(song.name) || "Song"}`;
    const files = {
      out: `${base}.mid`, json: `${base}.json`, split_sections: want.split && song.options.sections.length > 0,
      ...(want.click_midi && { click_midi: `${base} - Click.mid` }), ...(want.click_wav && { click_wav: `${base} - Click.wav` }),
      ...(want.backing && backing && { backing: `${base} - No drums.wav` }), ...(want.musicxml && { musicxml: `${base}.musicxml` }),
    };
    const done = await song.quick<{ midi: string }>("export", { ...song.payload, files });
    working = false;
    if (done) { song.saved = true; song.notice = { text: `Exported ${baseName(done.midi)}`, path: done.midi }; }
    dialog.close();
  }
</script>

<dialog bind:this={dialog} {onclose} aria-labelledby="export-title">
  <div class="group">
    <h2 id="export-title">Export {song.name}</h2>
    <p class="soft">The MIDI file carries the {song.options.fixed_tempo ? "steady tempo" : "tempo map"} and section markers. In a new LUNA session, drop it at the very start of the timeline and choose Use Tempo Map. A song file you can reopen here is saved next to it.</p>
  </div>
  <div class="group">
    <h2>Also write</h2>
    <label class="check"><input type="checkbox" bind:checked={want.split} disabled={!song.options.sections.length} />One MIDI file per section{#if !song.options.sections.length}<span class="soft">(no sections yet)</span>{/if}</label>
    <label class="check"><input type="checkbox" bind:checked={want.click_wav} />Click that follows the band, as audio</label>
    <label class="check"><input type="checkbox" bind:checked={want.click_midi} />The same click as MIDI</label>
    <label class="check"><input type="checkbox" bind:checked={want.backing} disabled={!backing} />The song without drums{#if !backing}<span class="soft">(needs a full band mix)</span>{/if}</label>
    <label class="check"><input type="checkbox" bind:checked={want.musicxml} />Drum chart (MusicXML)</label>
  </div>
  <div class="group">
    <div class="row"><span class="grow cut" title={folder}>{folder || "No folder chosen"}</span><button onclick={choose}>Folder…</button></div>
    <div class="row"><span class="grow"></span><button onclick={() => dialog.close()}>Cancel</button><button class="primary" onclick={write} disabled={working}>{working ? "Exporting" : "Export"}</button></div>
  </div>
</dialog>
