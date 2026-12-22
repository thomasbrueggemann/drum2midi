import { pickFile, pickFiles } from "./api";
import { llm } from "./llm.svelte";
import { player } from "./player.svelte";
import { song } from "./song.svelte";
import type { Mode } from "./types";

export async function openDropped(paths: string[]) {
  player.loop = null;
  if (paths.length === 1) {
    if (llm.available && /\.midi?$/i.test(paths[0])) return song.openMidi(paths[0]);
    if (paths[0].toLowerCase().endsWith(".json")) return song.openSaved(paths[0]);
    // A bounce called "Drum Bus" or "Drums" is a drums-only track.
    return song.openRecording(paths[0], /\bdrums?\b/i.test(paths[0].split(/[/\\]/).pop()!) ? "drums" : "mix");
  }
  if (paths.length) return song.openStems(paths);
}
export async function chooseRecording(mode: Mode) {
  const path = await pickFile("Choose a recording", "audio");
  if (path) await song.openRecording(path, mode);
}
export async function chooseStems() {
  const paths = await pickFiles("Choose all kit stems", "audio");
  if (paths.length) await song.openStems(paths);
}
export async function chooseMidi() {
  const path = await pickFile("Choose a MIDI file with drums", "midi");
  if (path) await song.openMidi(path);
}
export async function chooseSaved() {
  const path = await pickFile("Open a saved song", "song");
  if (path) await song.openSaved(path);
}
