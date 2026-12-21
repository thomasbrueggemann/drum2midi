export const LABELS = ["kick", "snare", "tom1", "tom2", "tom3", "tom4", "hh", "oh", "ride", "room"];
export const LABEL_NAMES: Record<string, string> = {
  kick: "Kick", snare: "Snare", tom1: "Tom 1 (highest)", tom2: "Tom 2", tom3: "Tom 3", tom4: "Tom 4",
  hh: "Hi-hat", oh: "Overheads", ride: "Ride", room: "Room (beat only)",
};

/** Guess which drum each mic is on from its file name. */
export function guessLabels(names: string[]): (string | null)[] {
  const guesses = names.map((raw) => {
    const n = raw.toLowerCase().replace(/\.[^.]+$/, "").replace(/[_\-.]+/g, " ");
    if (/\b(hi ?hat|hh|hat)s?\b/.test(n)) return "hh";
    if (/\b(kick|bd|bass ?drum|kik)\b/.test(n)) return "kick";
    if (/\b(snare|sn|sd|snr)\b/.test(n)) return "snare";
    if (/\b(overheads?|ohs?|oh ?[lr])\b/.test(n)) return "oh";
    if (/\bride\b/.test(n)) return "ride";
    if (/\b(room|ambience|amb)\b/.test(n)) return "room";
    if (/\b(floor|low|lo)\b.*\btom\b|\btom\b.*\b(floor|low|lo)\b|\bft\b/.test(n)) return "tom:3";
    if (/\b(mid|middle)\b.*\btom\b|\btom\b.*\bmid/.test(n)) return "tom:2";
    if (/\b(hi|high|rack)\b.*\btom\b|\btom\b.*\b(hi|high|rack)\b/.test(n)) return "tom:1";
    const numbered = /\btom ?(\d)\b/.exec(n);
    return numbered ? `tom:${numbered[1]}` : /\btom\b/.test(n) ? "tom:1" : null;
  });
  // Number the toms that are there from high to low, without gaps.
  const toms = [...new Set(guesses.filter((g) => g?.startsWith("tom:")))].sort();
  return guesses.map((g) => (g?.startsWith("tom:") ? `tom${toms.indexOf(g) + 1}` : g));
}
