"""New bars in the drummer's style, built only from what he really played.

For one of his grooves, every hit is kept as often as he kept it himself, with
timing and dynamics drawn from his own hits at that spot in the bar.
"""

from collections import defaultdict
from pathlib import Path

import numpy as np

from . import EngineError, library
from .bars import Bar


def make(result: dict, groove=0, count=4, length=4, looseness=0.5, fills=True, seed=0) -> list:
    """`count` variations of `length` bars on the groove with that index.

    looseness 0 stays on the bar he plays most; 1 uses everything he ever did
    in this groove as often as he did it.
    """
    found = library.find(result)
    if not found["grooves"]:
        raise EngineError("No repeated groove found to vary")
    if not 0 <= groove < len(found["grooves"]):
        raise EngineError(f"This song has {len(found['grooves'])} grooves")
    source = found["grooves"][groove]
    pool = defaultdict(list)
    for bar in source["bars"]:
        for h in bar.hits:
            pool[h["class"], h["step"]].append(h)
    best, total = source["best"], len(source["bars"])
    rng = np.random.default_rng(seed)

    out = []
    for _ in range(count):
        clip = []
        for i in range(length):
            if fills and i == length - 1 and found["fills"]:
                fill = found["fills"][rng.integers(len(found["fills"]))]
                clip.append(Bar(i + 1, 0, best.beats, 0, best.bpm, list(fill.hits)))
                continue
            hits = []
            for (cls, step), played in sorted(pool.items()):
                often = min(len(played) / total, 1.0)
                usual = 1.0 if (cls, step) in best.pattern else 0.0
                # The backbone stays: what he nearly always plays is never dropped.
                chance = 1.0 if often > 0.85 else usual + (often - usual) * looseness
                if rng.random() < chance:
                    hits.append(dict(played[rng.integers(len(played))]))
            clip.append(Bar(i + 1, 0, best.beats, 0, best.bpm, hits))
        out.append(clip)
    return out


def write(result: dict, folder, song: str, notemap=None, **options) -> list:
    paths = []
    for i, clip in enumerate(make(result, **options), 1):
        groove = options.get("groove", 0) + 1
        path = Path(folder) / f"{song} - Groove {groove:02d} variation {i}.mid"
        library.write_clip(path, clip, clip[0].bpm, notemap)
        paths.append(str(path))
    return paths
