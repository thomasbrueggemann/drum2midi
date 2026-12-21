import { pickFile, pickFiles } from "./api";
import { song } from "./song.svelte";
import type { Mode } from "./types";

export async function openDropped(paths: string[]) {
  if (paths.length === 1) {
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
export async function chooseSaved() {
  const path = await pickFile("Open a saved song", "song");
  if (path) await song.openSaved(path);
}
