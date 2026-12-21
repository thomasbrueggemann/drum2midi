"""Where the band rushes or drags, alone or against another take."""

import numpy as np

from . import EngineError, bars


def curve(result: dict) -> dict:
    cut = bars.cut(result)
    if len(cut) < 4:
        raise EngineError("A tempo report needs at least four complete bars")
    bpm = np.array([b.bpm for b in cut])
    x = np.arange(len(bpm))
    slope = np.polyfit(x, bpm, 1)[0] * (len(bpm) - 1)
    sections = []
    marks = result["sections"]
    for i, s in enumerate(marks):
        end = marks[i + 1]["tick"] if i + 1 < len(marks) else float("inf")
        inside = [b.bpm for b in cut if s["tick"] <= b.tick < end]
        if inside:
            sections.append({"name": s["name"], "time": s["time"],
                             "bpm": round(float(np.mean(inside)), 2)})
    return {"median_bpm": round(float(np.median(bpm)), 2),
            "steadiness_bpm": round(float(np.std(bpm)), 2),
            "drift_bpm": round(float(slope), 2),
            "bars": [{"bar": b.index, "time": round(b.time, 3), "bpm": round(b.bpm, 2)}
                     for b in cut],
            "sections": sections}


def compare(a: dict, b: dict) -> dict:
    """Two takes of one song, bar by bar, or section by section where names match."""
    one, two = curve(a), curve(b)
    n = min(len(one["bars"]), len(two["bars"]))
    diff = [round(two["bars"][i]["bpm"] - one["bars"][i]["bpm"], 2) for i in range(n)]
    other = {s["name"]: s["bpm"] for s in two["sections"]}
    return {"a": one, "b": two, "difference_bpm": diff,
            "same_length": len(one["bars"]) == len(two["bars"]),
            "sections": [{"name": s["name"], "a": s["bpm"], "b": other[s["name"]],
                          "difference": round(other[s["name"]] - s["bpm"], 2)}
                         for s in one["sections"] if s["name"] in other]}
