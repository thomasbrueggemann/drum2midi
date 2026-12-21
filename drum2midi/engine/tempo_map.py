"""Beats -> tempo events, and seconds <-> ticks.

Tick 0 is always second 0 of the selected range, so the MIDI lines up with the
audio when both are placed at the same spot in a DAW. The stretch before the
first tracked beat becomes a lead-in with its own tempo and time signature,
chosen so that every tracked downbeat falls on a bar line.
"""

from dataclasses import dataclass

import numpy as np

PPQ = 480
# A first beat closer to the start than this is moved onto it.
_MIN_LEAD_S = 0.004


@dataclass
class TempoMap:
    anchor_times: np.ndarray  # seconds; first is always 0, the rest are beats
    anchor_ticks: np.ndarray
    beat_times: np.ndarray
    beat_ticks: np.ndarray
    beat_numbers: np.ndarray  # 1 = downbeat
    beats_per_bar: int
    time_signatures: list  # (tick, numerator, denominator)

    @property
    def beat_bpms(self) -> np.ndarray:
        """Tempo from each beat to the next; the last beat repeats the one before."""
        bpm = 60.0 / np.diff(self.beat_times)
        return np.append(bpm, bpm[-1])

    @property
    def median_bpm(self) -> float:
        return float(60.0 / np.median(np.diff(self.beat_times)))

    def tempo_events(self) -> list:
        """(tick, microseconds per quarter note) at every anchor.

        Each tempo is computed from where the previous rounded ones actually
        ended, so rounding to whole microseconds never adds up.
        """
        events, reached = [], 0.0
        for i in range(len(self.anchor_times) - 1):
            quarters = (self.anchor_ticks[i + 1] - self.anchor_ticks[i]) / PPQ
            us = round((self.anchor_times[i + 1] * 1e6 - reached) / quarters)
            events.append((int(self.anchor_ticks[i]), int(us)))
            reached += us * quarters
        return events

    def seconds_to_ticks(self, seconds) -> np.ndarray:
        """Linear between anchors; the nearest interval continues past the ends."""
        return _interp(seconds, self.anchor_times, self.anchor_ticks)

    def ticks_to_seconds(self, ticks) -> np.ndarray:
        return _interp(ticks, self.anchor_ticks, self.anchor_times)


def _interp(x, xs, ys) -> np.ndarray:
    x = np.atleast_1d(np.asarray(x, dtype=float))
    i = np.clip(np.searchsorted(xs, x, side="right") - 1, 0, len(xs) - 2)
    slope = (ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i])
    return ys[i] + (x - xs[i]) * slope


def _lead_in(lead_s: float, beat_s: float):
    """Length of the lead-in as (numerator, denominator) of a time signature.

    Whole beats where possible; a first beat very close to the start gets a
    fraction of a beat instead, so the lead-in tempo stays near the real one.
    """
    beats = lead_s / beat_s
    if beats >= 0.7:
        return round(beats), 4
    denominator = 4
    while denominator < 64 and 4 / denominator > beats * 1.42:
        denominator *= 2
    return 1, denominator


def build(beat_times, beat_numbers) -> TempoMap:
    times = np.asarray(beat_times, dtype=float).copy()
    numbers = np.asarray(beat_numbers, dtype=int)
    if len(times) < 2:
        raise ValueError("a tempo map needs at least two beats")
    if times[0] < 0 or np.any(np.diff(times) <= 0):
        raise ValueError("beat times must be positive and increasing")

    per_bar = int(numbers.max())
    pickup = int((1 - numbers[0]) % per_bar)  # beats before the first downbeat
    if times[0] < _MIN_LEAD_S:
        times[0] = 0.0

    signatures = []
    if times[0] == 0.0:
        lead_ticks, whole, tick = 0, pickup, 0
    else:
        num, den = _lead_in(times[0], times[1] - times[0])
        lead_ticks = num * PPQ * 4 // den
        if den == 4:
            whole, tick = num + pickup, 0
        else:
            signatures.append((0, num, den))
            whole, tick = pickup, lead_ticks
    # A short first bar absorbs whatever doesn't fill complete bars.
    if whole % per_bar:
        signatures.append((tick, whole % per_bar, 4))
        tick += (whole % per_bar) * PPQ
    signatures.append((tick, per_bar, 4))

    ticks = lead_ticks + np.arange(len(times)) * PPQ
    has_lead = times[0] > 0
    return TempoMap(
        anchor_times=np.r_[0.0, times] if has_lead else times,
        anchor_ticks=np.r_[0, ticks] if has_lead else ticks,
        beat_times=times,
        beat_ticks=ticks,
        beat_numbers=numbers,
        beats_per_bar=per_bar,
        time_signatures=signatures,
    )


def quantize(ticks, strength: float, grid: int, origin: int = 0) -> np.ndarray:
    """Pull ticks toward the nearest 1/grid note, counted from `origin`."""
    ticks = np.asarray(ticks, dtype=float)
    step = PPQ * 4 / grid
    nearest = origin + np.round((ticks - origin) / step) * step
    return ticks + (nearest - ticks) * strength
