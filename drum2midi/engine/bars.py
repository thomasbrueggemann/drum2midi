"""Cut a rendered result into bars; the basis for feel, library, variations and charts."""

from dataclasses import dataclass, field

from .tempo_map import PPQ

STEPS_PER_BEAT = 4
STEP = PPQ // STEPS_PER_BEAT


@dataclass
class Bar:
    index: int       # counted from 1, like a DAW counts the tracked bars
    tick: int
    beats: int
    time: float
    bpm: float
    hits: list = field(default_factory=list)  # dicts: step, offset (ticks), class, velocity

    @property
    def pattern(self) -> frozenset:
        return frozenset((h["class"], h["step"]) for h in self.hits)


def cut(result: dict) -> list:
    """Complete bars only, from downbeat to downbeat.

    A hit just before a bar line belongs to the beat it anticipates, so it goes
    to the next bar with a negative offset.
    """
    beats = result["beats"]
    downs = [i for i, b in enumerate(beats) if b["beat"] == 1]
    per_bar = result["beats_per_bar"]
    bars = []
    for a, b in zip(downs, downs[1:]):
        if b - a == per_bar:
            length = beats[b]["time"] - beats[a]["time"]
            bars.append(Bar(len(bars) + 1, beats[a]["tick"], per_bar, beats[a]["time"],
                            60 * per_bar / length))
    if not bars:
        return []
    by_tick = {bar.tick: bar for bar in bars}
    length = per_bar * PPQ
    origin = bars[0].tick
    for h in result["hits"]:
        step = round((h["tick"] - origin) / STEP)
        bar = by_tick.get(origin + step * STEP // length * length)
        if bar:
            on_grid = origin + step * STEP
            bar.hits.append({"step": (on_grid - bar.tick) // STEP,
                             "offset": h["tick"] - on_grid,
                             "class": h["class"], "velocity": h["velocity"]})
    return bars


def similarity(a: frozenset, b: frozenset) -> float:
    """1 = the same hits, 0 = nothing in common. Kick and snare count double."""
    def weigh(pattern):
        return sum(2 if cls in ("kick", "snare") else 1 for cls, _ in pattern)
    return weigh(a & b) / weigh(a | b) if a | b else 1.0
