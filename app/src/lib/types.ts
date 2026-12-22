export type Mode = "mix" | "drums" | "stems";
export type Hit = { time: number; class: string; velocity: number };
export type Beat = { time: number; tick: number; beat: number; bpm: number };
export type Section = { name: string; time: number };
export type Source = {
  input: string | null; stems: Record<string, string[]>; mode: Mode;
  start: number; end: number | null; model: string | null; workdir?: string | null;
};
export type Analysis = {
  source: Source; duration: number; beat_source: string; files: Record<string, string>;
  beats: { time: number; beat: number }[]; hits: Hit[];
};
export type Options = {
  quantize: number; grid: number; fixed_tempo: boolean; beats_per_bar: number | null;
  smoothing: number; shift_downbeat: number; half_time: boolean; double_time: boolean;
  sections: Section[]; notemap: string | null;
};
export type Rendered = {
  duration: number; ppq: number; beats_per_bar: number; median_bpm: number; beats: Beat[];
  downbeats: number[]; sections: (Section & { tick: number })[];
  hits: (Hit & { tick: number; note: number })[];
};
export type Preview = { audio: string; duration: number; peaks: number[]; peaks_per_second: number };

/** Hits are drum, sixteenth in the bar, velocity, and ticks away from that sixteenth. */
export type ClipBar = { beats: number; bpm: number; hits: [string, number, number, number][] };
export type Idea = { id: string; name: string; description: string; bars: ClipBar[]; saved?: boolean };

/** Single hits cut from the recording: where each starts in the audio, how long it is and how hard it was played. */
export type Kit = {
  lead: number;
  drums: Record<string, { hits: [number, number, number][]; rate: number; level: number; fade: number | null }>;
};

export const DEFAULTS: Options = {
  quantize: 0, grid: 16, fixed_tempo: false, beats_per_bar: null, smoothing: 10,
  shift_downbeat: 0, half_time: false, double_time: false, sections: [], notemap: null,
};

// Top to bottom as drawn: cymbals above, feet below, like a drum chart.
export const DRUMS = [
  { id: "crash", name: "Crash", color: "#f291bb" },
  { id: "ride", name: "Ride", color: "#dba6f0" },
  { id: "hihat_open", name: "Open hat", color: "#c3dd85" },
  { id: "hihat", name: "Hi-hat", color: "#8fd07c" },
  { id: "tom_high", name: "High tom", color: "#62d0c4" },
  { id: "tom_mid", name: "Mid tom", color: "#54b8d6" },
  { id: "tom_floor", name: "Floor tom", color: "#6b9df0" },
  { id: "snare", name: "Snare", color: "#f0c65c" },
  { id: "kick", name: "Kick", color: "#f27a66" },
];
export const colorOf = (id: string) => DRUMS.find((d) => d.id === id)?.color ?? "#999";
export const nameOf = (id: string) => DRUMS.find((d) => d.id === id)?.name ?? id;
