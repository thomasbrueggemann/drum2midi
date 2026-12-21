"""madmom beats and downbeats, plus fixes for when it picks the wrong ones."""

import warnings

import numpy as np
from scipy.linalg import solveh_banded

from . import EngineError
from .io import normalize

FPS = 100


def track(y: np.ndarray):
    """(beat times in seconds, position in the bar with 1 = downbeat)"""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from madmom.audio.signal import Signal
        from madmom.features.downbeats import (
            DBNDownBeatTrackingProcessor, RNNDownBeatProcessor)

        signal = Signal((normalize(y) * 32767).astype(np.int16), sample_rate=44100)
        activations = RNNDownBeatProcessor()(signal)
        found = DBNDownBeatTrackingProcessor(beats_per_bar=[3, 4], fps=FPS)(activations)
    if len(found) < 2:
        return np.empty(0), np.empty(0, dtype=int)
    either = activations.max(axis=1)
    times = np.array([_subframe_peak(either, round(t * FPS)) for t in found[:, 0]]) / FPS
    return times, found[:, 1].astype(int)


def _subframe_peak(a, i):
    """Fit a parabola through the peak: 10 ms steps would make the tempo jitter."""
    if not 0 < i < len(a) - 1:
        return float(i)
    left, mid, right = a[i - 1], a[i], a[i + 1]
    curve = left - 2 * mid + right
    if mid < left or mid < right or curve >= 0:
        return float(i)
    return i + float(np.clip(0.5 * (left - right) / curve, -0.5, 0.5))


def smooth(times, amount=10.0):
    """Even out beat-to-beat jitter while following real tempo changes.

    Raw beats stick to whatever was hit there, so the grid would bend to every
    stroke and hide the drummer's feel. This finds the steadiest tempo curve
    that stays close to them; no beat moves further than 20 ms. 0 turns it off.
    """
    times = np.asarray(times, dtype=float)
    n = len(times)
    if amount <= 0 or n < 5:
        return times
    # Least squares on position plus change of tempo: (I + amount * D'D) x = times,
    # with D the second difference, solved as a banded system.
    main, off = np.full(n, 6.0), np.full(n - 1, -4.0)
    main[[1, -2]], off[[0, -1]] = 5, -2
    main[[0, -1]] = 1
    bands = np.zeros((3, n))
    bands[2], bands[1, 1:], bands[0, 2:] = 1 + amount * main, amount * off, amount
    fitted = solveh_banded(bands, times)
    fitted = times + np.clip(fitted - times, -0.02, 0.02)
    return np.maximum(fitted, 0) if np.all(np.diff(np.maximum(fitted, 0)) > 0) else times


def center(times, hit_times):
    """Shift all beats by the tracker's constant lead or lag against the hits.

    It tends to run a few milliseconds early, which would make every drum look
    late. Only the one typical offset goes; single hits keep their own timing.
    """
    times, hit_times = np.asarray(times, dtype=float), np.sort(hit_times)
    if not len(times) or len(hit_times) < 8:
        return times
    right = np.clip(np.searchsorted(hit_times, times), 1, len(hit_times) - 1)
    gaps = np.stack([hit_times[right - 1] - times, hit_times[right] - times])
    gap = gaps[np.abs(gaps).argmin(axis=0), np.arange(len(times))]
    gap = gap[np.abs(gap) < 0.04]
    if len(gap) < 8:
        return times
    return np.maximum(times + np.clip(np.median(gap), -0.02, 0.02), 0)


def instability(times) -> float:
    """Share of beats whose length jumps more than 15% from the one before."""
    if len(times) < 4:
        return 1.0
    gaps = np.diff(times)
    change = np.abs(np.log(gaps[1:] / gaps[:-1]))
    return float(np.mean(change > np.log(1.15)))


def fix(times, numbers, shift=0, half_time=False, double_time=False,
        beats_per_bar=None):
    """Apply the manual corrections. `shift` moves bar 1 later by N beats."""
    if half_time and double_time:
        raise EngineError("Choose half time or double time, not both")
    times = np.asarray(times, dtype=float)
    per_bar = beats_per_bar or int(max(numbers))
    first = int(np.argmax(np.asarray(numbers) == 1)) if 1 in numbers else 0
    if double_time:
        middles = (times[:-1] + times[1:]) / 2
        times = np.sort(np.r_[times, middles])
        first *= 2
    elif half_time:
        times = times[first % 2::2]
        first //= 2
    if len(times) < 2:
        raise EngineError("Too few beats in this range for that correction")
    numbers = (np.arange(len(times)) - first - shift) % per_bar + 1
    return times, numbers
