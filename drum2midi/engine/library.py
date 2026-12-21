"""Cut a song into grooves and fills and save them as clips for EZdrummer."""

import re
from pathlib import Path

from . import EngineError, bars, midi
from .tempo_map import PPQ

_SAME_GROOVE = 0.6


def find(result: dict) -> dict:
    """{"grooves": [{"bars": [Bar], "best": Bar}], "fills": [Bar]}

    Grooves are groups of similar bars, most played first. A fill is a bar that
    matches no groove, sits next to one, and is busy on snare or toms.
    """
    played = [b for b in bars.cut(result) if len(b.hits) >= 3]
    groups = []
    for bar in played:
        scored = [(bars.similarity(bar.pattern, g[0].pattern), g) for g in groups]
        score, group = max(scored, key=lambda s: s[0], default=(0, None))
        if score >= _SAME_GROOVE:
            group.append(bar)
        else:
            groups.append([bar])
    grooves, loners = [], []
    for group in groups:
        if len(group) < 2:
            loners += group
            continue
        # The bar most like all the others is the cleanest example.
        best = max(group, key=lambda b: sum(
            bars.similarity(b.pattern, o.pattern) for o in group))
        grooves.append({"bars": group, "best": best})
    grooves.sort(key=lambda g: -len(g["bars"]))

    busy = [_busyness(g["best"]) for g in grooves]
    usual = max(busy) if busy else 0
    fills = [b for b in loners if _busyness(b) >= max(4, usual + 1)
             or sum(h["class"].startswith("tom") for h in b.hits) >= 3]
    return {"grooves": grooves, "fills": sorted(fills, key=lambda b: b.index)}


def _busyness(bar) -> int:
    return sum(h["class"] == "snare" or h["class"].startswith("tom") for h in bar.hits)


def write_clip(path, bar_list, bpm, notemap=None):
    """Bars as one clip at a fixed tempo, with the played timing kept."""
    notemap = notemap or midi.load_notemap()
    hits, start = [], 0
    for bar in bar_list:
        for h in bar.hits:
            hits.append({"tick": max(start + h["step"] * bars.STEP + h["offset"], 0),
                         "note": notemap[h["class"]], "velocity": h["velocity"]})
        start += bar.beats * PPQ
    unique = {(h["tick"], h["note"]): h for h in hits}
    midi.write(path, list(unique.values()), [(0, round(60e6 / bpm))],
               [(0, bar_list[0].beats, 4)], [], start)


def export(result: dict, folder, song: str, notemap=None) -> list:
    """Write every groove and fill. Returns what was written, for a listing."""
    found = find(result)
    if not found["grooves"] and not found["fills"]:
        raise EngineError("No complete bars to cut into grooves")
    song = re.sub(r'[/\\:*?"<>|\x00-\x1f]', "-", song)
    written = []
    entries = [("Groove", [g["best"]], len(g["bars"])) for g in found["grooves"]]
    entries += [("Fill", [b], 1) for b in found["fills"]]
    numbers = {"Groove": 0, "Fill": 0}
    for kind, clip, count in entries:
        numbers[kind] += 1
        bpm = clip[0].bpm
        path = Path(folder) / f"{kind}s" / f"{song} - {kind} {numbers[kind]:02d} ({bpm:.0f} BPM).mid"
        write_clip(path, clip, bpm, notemap)
        written.append({"path": str(path), "kind": kind.lower(), "bar": clip[0].index,
                        "bpm": round(bpm, 1), "times_played": count})
    return written
