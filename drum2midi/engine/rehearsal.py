"""Find the songs in one long rehearsal recording."""

import subprocess
from pathlib import Path

import numpy as np

from . import EngineError, io

_RATE = 8000
_STEP_S = 0.5
_LONGEST_SONG_S = 540


def loudness(path) -> np.ndarray:
    """Level in dB for every half second, read as a stream so length doesn't matter."""
    if not Path(path).is_file():
        raise EngineError(f"File not found: {path}")
    cmd = io.ffmpeg(path, "-ac", "1", "-ar", str(_RATE))
    block = int(_RATE * _STEP_S) * 4
    levels = []
    with subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE) as p:
        while chunk := p.stdout.read(block):
            x = np.frombuffer(chunk[: len(chunk) // 4 * 4], dtype="<f4")
            if len(x):
                levels.append(10 * np.log10(np.mean(x**2) + 1e-10))
        reason = p.stderr.read().decode(errors="replace").strip()
    if not levels:
        raise EngineError(f"Can't read {Path(path).name}: {reason or 'no audio'}")
    return np.array(levels)


def songs(path, min_length=60.0, min_gap=4.0) -> list:
    """[{"name", "start", "end"}]: long stretches of playing between quiet gaps."""
    return _songs(loudness(path), min_length, min_gap)


def _songs(levels, min_length, min_gap) -> list:
    quiet, loud = np.percentile(levels, [5, 90])
    if loud - quiet < 10:  # no real pauses: it's one song
        return [{"name": "Song 1", "start": 0.0, "end": len(levels) * _STEP_S}]
    # Talking and noodling sit well below the whole band playing.
    playing = levels > max(loud - 14, quiet + 5)
    edges = np.flatnonzero(np.diff(np.r_[0, playing.astype(int), 0]))
    runs = [list(r) for r in edges.reshape(-1, 2)]
    merged = []
    for run in runs:
        if merged and (run[0] - merged[-1][1]) * _STEP_S < min_gap:
            merged[-1][1] = run[1]
        else:
            merged.append(run)
    found = []
    for a, b in [part for run in merged for part in _split_long(levels, *run)]:
        if (b - a) * _STEP_S >= min_length:
            # Keep the count-in and the last cymbal.
            start, end = max(a * _STEP_S - 2, 0), min(b * _STEP_S + 4, len(levels) * _STEP_S)
            found.append({"name": f"Song {len(found) + 1}", "start": start, "end": end})
    return found


def _split_long(levels, a, b) -> list:
    """Cut stretches too long for one song at their quietest moment.

    Bands often roll from one song into the next without a real pause.
    """
    side = int(150 / _STEP_S)
    if (b - a) * _STEP_S < _LONGEST_SONG_S:
        return [(a, b)]
    calm = np.convolve(levels[a:b], np.ones(9) / 9, mode="same")
    middle = calm[side:-side]
    if middle.min() > np.median(calm) - 4:
        return [(a, b)]
    cut = a + side + int(np.argmin(middle))
    return _split_long(levels, a, cut) + _split_long(levels, cut, b)
