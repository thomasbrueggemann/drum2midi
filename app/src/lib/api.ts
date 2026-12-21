// Talks to the Python engine. In the desktop app messages go through Tauri; in
// a browser they go through a server running the same engine.
import { invoke, convertFileSrc, isTauri } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import { open, save } from "@tauri-apps/plugin-dialog";
import { revealItemInDir } from "@tauri-apps/plugin-opener";

export type Progress = { stage: string; fraction: number | null };
type Waiting = { resolve: (v: any) => void; reject: (e: Error) => void; progress?: (p: Progress) => void };

export class Cancelled extends Error {}
export const desktop = isTauri();
const waiting = new Map<number, Waiting>();
let next = 1;

function receive(line: string) {
  const m = JSON.parse(line);
  if (m.method === "progress") return waiting.get(m.params.id)?.progress?.(m.params);
  const w = waiting.get(m.id);
  if (!w) return;
  waiting.delete(m.id);
  if (!m.error) w.resolve(m.result);
  else w.reject(m.error.code === -32800 ? new Cancelled() : new Error(m.error.message));
}

function stopped() {
  for (const w of waiting.values()) w.reject(new Error("The engine stopped. Try again to restart it."));
  waiting.clear();
}

const ready: Promise<unknown> = desktop
  ? Promise.all([listen<string>("engine-message", (e) => receive(e.payload)), listen("engine-stopped", stopped)])
  : new Promise((resolve) => {
      const events = new EventSource("/engine/events");
      events.onopen = resolve;
      events.onmessage = (e) => receive(e.data);
      events.addEventListener("stopped", stopped);
    });

async function send(message: object) {
  await ready;
  const line = JSON.stringify(message);
  if (desktop) return invoke("engine_send", { line });
  const res = await fetch("/engine/send", { method: "POST", body: line });
  if (!res.ok) throw new Error("The engine can't be reached.");
}

export function request<T = any>(method: string, params: object, progress?: (p: Progress) => void) {
  const id = next++;
  const done = new Promise<T>((resolve, reject) => {
    waiting.set(id, { resolve, reject, progress });
    send({ jsonrpc: "2.0", id, method, params }).catch((e) => {
      waiting.delete(id);
      reject(e instanceof Error ? e : new Error(String(e)));
    });
  });
  return { id, done };
}
export const call = <T = any>(method: string, params: object) => request<T>(method, params).done;
export const cancel = (id: number) => call("cancel", { id });

export async function audioUrl(path: string) {
  if (!desktop) return `/engine/audio?path=${encodeURIComponent(path)}`;
  await invoke("allow_audio", { path });
  return convertFileSrc(path);
}

// --- choosing files. A browser can't hand over paths, so there we ask for them.

export type Ask = (title: string, suggestion: string) => Promise<string | null>;
let ask: Ask = async () => null;
export const setAsk = (fn: Ask) => (ask = fn);

const AUDIO = ["wav", "mp3", "aif", "aiff", "flac", "m4a", "ogg"];
const filter = (kind: "audio" | "song" | "midi" | "feel" | "model") =>
  ({ audio: [{ name: "Audio", extensions: AUDIO }], song: [{ name: "Song", extensions: ["json"] }],
     midi: [{ name: "MIDI", extensions: ["mid", "midi"] }], feel: [{ name: "Feel", extensions: ["json"] }],
     model: [{ name: "Model", extensions: ["pth"] }] })[kind];

export async function pickFiles(title: string, kind: Parameters<typeof filter>[0]): Promise<string[]> {
  if (desktop) return ((await open({ title, multiple: true, filters: filter(kind) })) as string[] | null) ?? [];
  return ((await ask(`${title} (paths, separated by ;)`, "")) ?? "").split(";").map((p) => p.trim()).filter(Boolean);
}
export async function pickFile(title: string, kind: Parameters<typeof filter>[0]): Promise<string | null> {
  return desktop ? open({ title, multiple: false, filters: filter(kind) }) : ask(title, "");
}
export async function pickFolder(title: string): Promise<string | null> {
  return desktop ? open({ title, directory: true }) : ask(title, "");
}
export async function pickSave(title: string, name: string, kind: Parameters<typeof filter>[0]): Promise<string | null> {
  return desktop ? save({ title, defaultPath: name, filters: filter(kind) }) : ask(title, name);
}
export const reveal = (path: string) => (desktop ? revealItemInDir(path) : Promise.resolve());

export const baseName = (path: string) => path.split(/[/\\]/).pop()!;
export const stemName = (path: string) => baseName(path).replace(/\.[^.]+$/, "");
