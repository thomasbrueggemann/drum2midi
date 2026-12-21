import { pickFolder, stemName } from "./api";
import { safeName } from "./format";
import { song } from "./song.svelte";

type Part = { name: string; start: number; end: number; pick: boolean; state: "" | "working" | "done" | "failed" };

class Rehearsal {
  path = $state("");
  mode = $state<"mix" | "drums">("mix");
  parts = $state<Part[]>([]);
  folder = $state("");

  async open(path: string) {
    const found = await song.run<Part[]>("songs", { input: path }, "split");
    if (!found) return;
    this.path = path;
    this.folder = "";
    this.parts = found.map((p) => ({ ...p, pick: true, state: "" }));
    song.screen = "rehearsal";
  }
  /** One MIDI and one song file per ticked song. A failed song doesn't stop the rest. */
  async transcribe() {
    const folder = await pickFolder("Where should the MIDI files go?");
    if (!folder) return;
    this.folder = folder;
    const failed: string[] = [], used = new Set<string>();
    for (const p of this.parts.filter((p) => p.pick)) {
      p.state = "working";
      // Two songs with the same name each get their own file.
      const name = safeName(p.name) || "Song";
      let unique = name;
      for (let n = 2; used.has(unique.toLowerCase()); n++) unique = `${name} ${n}`;
      used.add(unique.toLowerCase());
      const base = `${folder}/${unique}`;
      const done = await song.run("transcribe", { input: this.path, mode: this.mode, start: p.start, end: p.end,
        out: `${base}.mid`, json: `${base}.json`, auto_sections: true }, "load");
      p.state = done ? "done" : "failed";
      if (!done) {
        if (!song.error) return; // cancelled
        failed.push(`${p.name}: ${song.error}`);
      }
    }
    if (failed.length) song.error = failed.join(" ");
    else song.notice = { text: "All songs are done", path: folder };
  }
  edit(p: Part) {
    return song.openRecording(this.path, this.mode, { start: p.start, end: p.end }, p.name);
  }
  get title() { return stemName(this.path); }
}
export const rehearsal = new Rehearsal();
