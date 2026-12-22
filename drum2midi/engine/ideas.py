"""New parts written by a language model from what the drummer played.

The model reads and writes drum grids as text, one sign per sixteenth. It only
decides which drum is hit where and how hard; the exact timing and loudness come
from the drummer's own feel, so an idea sits like the rest of the song.
"""

import re

import numpy as np

from . import EngineError, bars, feel, library, llm
from .tempo_map import PPQ

DRUMS = ("crash", "ride", "hihat_open", "hihat", "tom_high", "tom_mid", "tom_floor",
         "snare", "kick")
LENGTHS, COUNTS = range(1, 33), range(1, 7)
_SAME = 0.9          # bars this alike share a letter, so a part reads as a form
_MOST_PATTERNS = 40
_LEVELS = {"g": 0.4, "x": 1.0, "X": 1.25}  # times the drum's usual velocity

SYSTEM = """You are a drummer and arranger. You write drum parts for a band, based on what \
their own drummer played.

Drums are written as grids, one row per drum and one sign per sixteenth note:
. nothing   g ghost note, very soft   x normal hit   X accent
Drums: kick, snare, hihat (closed), hihat_open, ride, crash, tom_high, tom_mid, tom_floor.

The grids you get were transcribed from a live recording, so they aren't perfect. Kick and \
snare are reliable. Every hi-hat is written as closed, even where it was played open, every \
cymbal may be written as crash, and toms and soft notes can be missing. Read through that to \
what the drummer meant.

What you write must be playable by one person with two hands and two feet: at most two of \
snare, toms, cymbals and hi-hat at the same moment, and never closed and open hi-hat together. \
Make it music, not a loop: let the part develop, use small changes between bars, and put fills \
where a drummer would, usually leading into a new phrase. Keep the drummer's habits, such as \
where the kick falls and how the snare is used, unless the request says otherwise. When asked \
for several ideas, make each a clearly different answer to the request."""


def write(result: dict, request: str, count=3, length=16, part=None, provider=None,
          progress=None) -> list:
    """`count` ideas of `length` bars for a request in plain words.

    part      {"start", "end", "name"} in seconds of the range: what to start
              from. The whole song if left out.
    provider  "claude" or "codex"; the first one installed if left out.

    Returns [{"name", "description", "bars": [Bar]}]. An idea that doesn't fit
    the grid is left out, so there can be fewer than asked for.
    """
    if not (request or "").strip():
        raise EngineError("Say what the new part should be like")
    if count not in COUNTS or length not in LENGTHS:
        raise EngineError(f"Ask for 1 to {COUNTS[-1]} ideas of 1 to {LENGTHS[-1]} bars")
    played = bars.cut(result)
    if part:
        # A bar whose start was moved a little by the tempo map still counts.
        played = [b for b in played if part["start"] - 0.1 <= b.time < part["end"] - 0.1]
    if not any(b.hits for b in played):
        raise EngineError("There are no complete bars with hits in that part")
    usual = _usual(result)
    beats, bpm = played[0].beats, float(np.median([b.bpm for b in played]))
    if progress:
        progress("ideas")
    answer = llm.ask(SYSTEM, prompt(result, played, usual, bpm, request, count, length, part),
                     schema(count, length, beats), provider)
    template = feel.measure([result])
    made = []
    for idea in (answer.get("ideas") or [])[:count]:
        grid = _read(idea, length, beats)
        if grid:
            made.append({"name": str(idea["name"]).strip()[:80] or f"Idea {len(made) + 1}",
                         "description": str(idea["description"]).strip(),
                         "bars": _play(grid, beats, bpm, usual, template, seed=len(made))})
    if not made:
        raise EngineError("The answer didn't fit the grid. Try again")
    return made


def save(path, clip: list, notemap=None):
    library.write_clip(path, clip, clip[0].bpm, notemap)


def schema(count, length, beats) -> dict:
    """What an answer looks like: a few one-bar patterns and the order to play them in."""
    def thing(**properties):
        return {"type": "object", "properties": properties, "required": list(properties),
                "additionalProperties": False}

    def many(items, least=1, most=None):
        return {"type": "array", "items": items, "minItems": least,
                **({"maxItems": most} if most else {})}
    text = {"type": "string"}
    row = thing(drum={"type": "string", "enum": list(DRUMS)},
                steps={"type": "string",
                       "pattern": "^[.gxX]{%d}$" % (beats * bars.STEPS_PER_BEAT)})
    idea = thing(name=text, description=text,
                 patterns=many(thing(id=text, rows=many(row))),
                 order=many(text, length, length))
    return thing(ideas=many(idea, count, count))


def prompt(result, played, usual, bpm, request, count, length, part=None) -> str:
    beats = played[0].beats
    lines = [f"Tempo {bpm:.0f} BPM, {beats}/4, so every bar has "
             f"{beats * bars.STEPS_PER_BEAT} sixteenths."]
    if result["sections"]:
        lines.append("The song's parts: " + ", ".join(s["name"] for s in result["sections"]) + ".")
    name = f"the part called {part['name']!r}" if part and part.get("name") else \
        "a part of the song" if part else "the whole song"
    patterns, order = _letters(played)
    lines += ["", f"This is what the drummer played in {name}, {len(played)} bars. "
              "Bars that are nearly the same share a pattern.", ""]
    for label, bar in patterns:
        lines += [f"Pattern {label}", *_grid(bar, usual), ""]
    lines.append("Order: " + " ".join(order))
    if "?" in order:
        lines.append("(? is a bar that was played only once and is left out here.)")
    lines += ["", "The request:", request.strip(), "",
              f"Write {count} {'idea' if count == 1 else 'ideas'} of exactly {length} "
              f"{'bar' if length == 1 else 'bars'}. For each, give the one-bar patterns it uses "
              f"and `order`, a list of {length} pattern ids, one for each bar. Leave out rows of "
              "drums a pattern doesn't use. Give each idea a short name, and a description of one "
              "or two plain sentences that tells a drummer what is different about it."]
    return "\n".join(lines)


def _letters(played):
    """Group bars that are nearly the same: [(label, Bar)], and the label of every bar."""
    groups = []
    for bar in played:
        group = next((g for g in groups
                      if bars.similarity(bar.pattern, g[0].pattern) >= _SAME), None)
        if group is None:
            groups.append([bar])
        else:
            group.append(bar)
    kept = sorted(sorted(groups, key=lambda g: -len(g))[:_MOST_PATTERNS], key=lambda g: g[0].index)
    label = {bar.index: f"P{i}" for i, group in enumerate(kept, 1) for bar in group}
    return ([(label[g[0].index], g[0]) for g in kept],
            [label.get(b.index, "?") for b in played])


def _usual(result) -> dict:
    """The normal velocity of every drum in this song."""
    played = {}
    for h in result["hits"]:
        played.setdefault(h["class"], []).append(h["velocity"])
    # A drum that was only ever tapped still needs room for ghost notes below it.
    return {c: max(float(np.median(v)), 60.0) for c, v in played.items()}


def _usual_for(usual, cls) -> float:
    return usual.get(cls) or usual.get(cls.split("_")[0]) or 95.0


def _grid(bar, usual) -> list:
    rows = []
    for cls in DRUMS:
        signs = ["."] * (bar.beats * bars.STEPS_PER_BEAT)
        for h in bar.hits:
            if h["class"] == cls:
                level = h["velocity"] / _usual_for(usual, cls)
                signs[h["step"]] = "g" if level < 0.6 else "X" if level > 1.15 else "x"
        if set(signs) != {"."}:
            rows.append(f"{cls:<11}{''.join(signs)}")
    return rows or ["(silence)"]


def _read(idea, length, beats):
    """An answer as one {drum: signs} for each bar, or None if it doesn't fit."""
    fits = re.compile("[.gxX]{%d}" % (beats * bars.STEPS_PER_BEAT))
    try:
        patterns = {p["id"]: {r["drum"]: r["steps"] for r in p["rows"]} for p in idea["patterns"]}
        grid = [patterns[i] for i in idea["order"]]
        idea["name"], idea["description"]
        good = len(grid) == length and all(
            drum in DRUMS and fits.fullmatch(signs) for p in grid for drum, signs in p.items())
    except (KeyError, TypeError):
        return None
    return grid if good and any(s.strip(".") for p in grid for s in p.values()) else None


def _play(grid, beats, bpm, usual, template, seed=0) -> list:
    """Signs -> hits, placed and weighed the way this drummer does it."""
    rng = np.random.default_rng(seed)
    ticks = bpm * PPQ / 60000  # per millisecond
    clip = []
    for i, pattern in enumerate(grid):
        bar = bars.Bar(i + 1, i * beats * PPQ, beats, i * beats * 60 / bpm, bpm)
        for cls, signs in pattern.items():
            for step, sign in enumerate(signs):
                if sign == ".":
                    continue
                offset, cell = 0.0, feel.lookup(template, cls, step)
                if cell:
                    offset = rng.normal(cell["offset_ms"], cell["spread_ms"] / 2) * ticks
                velocity = _usual_for(usual, cls) * _LEVELS[sign] * rng.normal(1, 0.04)
                bar.hits.append({"step": step, "class": cls,
                                 "offset": int(np.clip(offset, -bars.STEP / 3, bars.STEP / 3)),
                                 "velocity": int(np.clip(round(velocity), 1, 127))})
        bar.hits.sort(key=lambda h: h["step"])
        clip.append(bar)
    return clip
