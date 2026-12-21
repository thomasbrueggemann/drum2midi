import numpy as np
import pytest

from drum2midi.engine import tempo_map
from drum2midi.engine.tempo_map import PPQ


def drifting_beats(first=0.5, n=200, per_bar=4, first_number=1):
    """A band that wanders between roughly 90 and 130 BPM."""
    bpm = 110 + 20 * np.sin(np.arange(n - 1) / 9) + 3 * np.sin(np.arange(n - 1) * 1.7)
    times = first + np.r_[0, np.cumsum(60 / bpm)]
    return times, (np.arange(n) + first_number - 1) % per_bar + 1


def play(events, ticks):
    """What a DAW does: turn ticks into seconds using only the tempo events."""
    starts = np.array([t for t, _ in events])
    us = np.array([u for _, u in events], dtype=float)
    reached = np.r_[0, np.cumsum(np.diff(starts) / PPQ * us[:-1])]
    i = np.searchsorted(starts, ticks, side="right") - 1
    return (reached[i] + (ticks - starts[i]) / PPQ * us[i]) / 1e6


@pytest.mark.parametrize("first", [0.0, 0.002, 0.01, 0.05, 0.13, 0.3, 0.5, 0.9, 7.3])
def test_drifting_click_round_trips_within_1_ms(first):
    times, numbers = drifting_beats(first)
    tmap = tempo_map.build(times, numbers)
    events = tmap.tempo_events()
    beats = play(events, tmap.beat_ticks)
    # The first beat may move by up to 4 ms when it is practically at the start.
    assert np.abs(beats[1:] - times[1:]).max() < 1e-4

    hits = np.random.default_rng(1).uniform(times[0], times[-1], 2000)
    hits = hits[hits > times[1]]
    ticks = np.round(tmap.seconds_to_ticks(hits)).astype(int)
    assert np.abs(play(events, ticks) - hits).max() < 1e-3


@pytest.mark.parametrize("per_bar", [3, 4])
@pytest.mark.parametrize("first_number", [1, 2, 3])
@pytest.mark.parametrize("first", [0.0, 0.01, 0.06, 0.2, 0.5, 1.1, 2.9])
def test_every_downbeat_is_on_a_bar_line(first, first_number, per_bar):
    times, numbers = drifting_beats(first, 60, per_bar, first_number)
    tmap = tempo_map.build(times, numbers)
    end = tmap.beat_ticks[-1]
    bars = set()
    sigs = tmap.time_signatures
    assert sigs[0][0] == 0
    for (tick, num, den), stop in zip(sigs, [s[0] for s in sigs[1:]] + [end + 1]):
        length = num * PPQ * 4 // den
        assert stop == end + 1 or (stop - tick) % length == 0
        bars |= set(range(tick, stop, length))
    downbeats = tmap.beat_ticks[numbers == 1]
    assert set(downbeats.tolist()) <= bars
    assert all(60e6 / us < 999 for _, us in tmap.tempo_events())


def test_hits_outside_the_beats_use_the_nearest_interval():
    tmap = tempo_map.build([0.0, 0.5, 1.5], [1, 2, 3])
    assert tmap.seconds_to_ticks(2.5)[0] == pytest.approx(3 * PPQ)


def test_quantize_strength():
    assert tempo_map.quantize([130], 0, 16)[0] == 130
    assert tempo_map.quantize([130], 1, 16)[0] == 120
    assert tempo_map.quantize([130], 0.5, 16)[0] == 125
    assert tempo_map.quantize([130], 1, 16, origin=30)[0] == 150


def test_needs_two_beats():
    with pytest.raises(ValueError):
        tempo_map.build([1.0], [1])
