"""Hit detection: ADTOF for a kit, onset detection for close mics.

A hit is (time in seconds, class, strength). Strength is the peak level in the
frequency band where that drum lives, so it follows how hard it was played.
"""

import contextlib
import functools
import io as stdio
import re
from typing import NamedTuple

import numpy as np
from scipy.ndimage import maximum_filter1d, minimum_filter1d
from scipy.signal import butter, sosfilt

from . import EngineError
from .io import SR, normalize

# ADTOF's five outputs, in order.
MODEL_CLASSES = ["kick", "snare", "tom_mid", "hihat", "crash"]
BANDS = {"kick": (30, 150), "snare": (150, 5000), "tom": (60, 500),
         "hihat": (6000, 16000), "crash": (4000, 16000), "ride": (4000, 16000)}

_HOP = 49  # envelope step in samples; divides 44100 exactly
_RATE = SR // _HOP  # 900 envelope values per second
_HOLD = 9
# How far below a mic's loud hits a real hit can still be, in dB. Snares get the
# most room because of ghost notes; a quiet tom hit is nearly always bleed.
_GATE_DB = {"kick": 20, "snare": 32, "tom": 14, "hihat": 25, "ride": 25}
_PRIMARY_DB = 15  # loud enough to be certain which drum it was
_SAME_HIT_S = 0.025
# Tom mics hear everything and toms ring along, so they need more convincing.
_BLEED_MARGIN_DB = {"tom": 10}
_USUAL_MARGIN_DB = 6


class Hit(NamedTuple):
    time: float
    cls: str
    strength: float


def band_for(cls):
    return BANDS.get(cls) or BANDS[cls.split("_")[0]]


def envelope(y: np.ndarray, band) -> np.ndarray:
    """Level of one frequency band, about one value per millisecond.

    Both the filter and the peak hold only look back in time, so the level never
    rises before the drum was actually hit.
    """
    sos = butter(2, band, btype="bandpass", fs=SR, output="sos")
    y = np.abs(sosfilt(sos, y))
    y = y[: len(y) // _HOP * _HOP].reshape(-1, _HOP).max(axis=1)
    if not len(y):
        return np.zeros(1)
    # Hold peaks for a few ms so the level doesn't dip at every zero crossing.
    return maximum_filter1d(y, _HOLD, origin=_HOLD // 2)


def locate(env: np.ndarray, t: float, before=0.030, after=0.030):
    """Exact attack time and peak level of a hit that is roughly at `t`.

    The model and onset detector work in 10 ms steps, which is coarse enough to
    blur a drummer's feel.
    """
    lo = max(int((t - before) * _RATE), 0)
    hi = min(int((t + after) * _RATE) + 1, len(env))
    if hi - lo < 3:
        return t, float(env[min(lo, len(env) - 1)])
    win = env[lo:hi]
    peak = int(np.argmax(win))
    floor = float(win[: peak + 1].min())
    if win[peak] < 2 * floor:  # no clear attack in this band; trust the detector
        return t, float(win[peak])
    threshold = floor + 0.2 * (win[peak] - floor)
    below = np.nonzero(win[:peak] < threshold)[0]
    start = below[-1] + 1 if len(below) else 0
    return (lo + start) / _RATE, float(win[peak])


@functools.lru_cache(maxsize=2)
def load_model(weights=None):
    """ADTOF with its own weights, or fine-tuned ones."""
    import adtof_pytorch as adtof

    model = adtof.create_frame_rnn_model(adtof.calculate_n_bins())
    model.eval()
    # The package prints while loading, which would corrupt a stdio sidecar.
    with contextlib.redirect_stdout(stdio.StringIO()):
        try:
            return adtof.load_pytorch_weights(
                model, str(weights or adtof.get_default_weights_path()), strict=True)
        except Exception as err:
            raise EngineError(f"Can't load the model {weights}: {err}") from err


def spectrogram(y: np.ndarray) -> np.ndarray:
    """What ADTOF listens to: (frames, bins) at 100 frames per second."""
    from adtof_pytorch.audio import create_adtof_processor

    proc = create_adtof_processor()
    return proc.apply_filterbank(proc.compute_stft(normalize(y))).T


def from_model(y: np.ndarray, weights=None) -> list:
    """Transcribe a mono drum recording with ADTOF."""
    import adtof_pytorch as adtof
    import torch

    y = normalize(y)
    if np.abs(y).max() < 1e-5:
        return []
    spec = spectrogram(y)
    with torch.no_grad():
        activations = load_model(weights)(torch.from_numpy(spec)[None, :, :, None]).numpy()
    peaks = adtof.PeakPicker(fps=100).pick(activations, labels=range(5))[0]

    hits = []
    for i, cls in enumerate(MODEL_CLASSES):
        env = envelope(y, band_for(cls))
        hits += [Hit(*_flip(locate(env, t), cls)) for t in peaks[i]]
    return sorted(hits)


def _flip(located, cls):
    time, strength = located
    return time, cls, strength


def stem_classes(labels) -> dict:
    """Close-mic label -> class. Toms are numbered from high to low."""
    toms = sorted((l for l in labels if re.fullmatch(r"tom\d*", l)),
                  key=lambda l: int(l[3:] or 1))
    names = {1: ["tom_mid"], 2: ["tom_high", "tom_floor"]}.get(
        len(toms), ["tom_high"] + ["tom_mid"] * (len(toms) - 2) + ["tom_floor"])
    classes = dict(zip(toms, names))
    for label, cls in (("kick", "kick"), ("snare", "snare"), ("hh", "hihat"),
                       ("ride", "ride")):
        if label in labels:
            classes[label] = cls
    return classes


def from_close_mic(y: np.ndarray, cls: str) -> list:
    """Attacks in a single close mic, all labelled as the same class.

    An attack is a fast rise in level. Quiet ones are still in here; whether
    they are soft hits or bleed is for `drop_bleed` to decide.
    """
    env = envelope(y, band_for(cls))
    if env.max() < 1e-5:
        return []
    level = 20 * np.log10(env + 1e-7)
    look_back = int(0.030 * _RATE)
    # Lowest level in the 30 ms leading up to each point.
    before = minimum_filter1d(level, look_back, origin=(look_back - 1) // 2)
    rising = (level - before > 8) & (level > level.max() - 45)
    starts = np.nonzero(np.diff(np.r_[False, rising].astype(int)) == 1)[0]

    hits = []
    for i in starts:
        hit = Hit(*_flip(locate(env, i / _RATE, before=0.015, after=0.030), cls))
        if not hits or hit.time - hits[-1].time >= 0.045:
            hits.append(hit)
        elif hit.strength > 2 * hits[-1].strength:
            hits[-1] = hit  # what came just before was the pedal or a stick, not the hit
        # Anything else this close is ringing; no roll is this fast.
    return hits


def drop_bleed(by_label: dict) -> dict:
    """Remove attacks that are another drum heard through this mic.

    Levels are in dB relative to each mic's own loud hits, so mic gain doesn't
    matter. How much of drum B leaks into mic A is measured from the recording:
    whatever A usually shows when B is hit. Only a hit well above that counts.
    """
    tracks = {}
    for label, hits in by_label.items():
        if not hits:
            continue
        level = 20 * np.log10([max(h.strength, 1e-9) for h in hits])
        # The loudest hits are the drum itself even if most attacks are bleed.
        level -= np.median(np.sort(level)[-max(3, len(hits) // 50):])
        tracks[label] = (np.array([h.time for h in hits]), level)

    kept = {label: [] for label in by_label}
    for label, (times, level) in tracks.items():
        family = by_label[label][0].cls.split("_")[0]
        margin = _BLEED_MARGIN_DB.get(family, _USUAL_MARGIN_DB)
        keep = level > -_GATE_DB[family]
        for other, (other_times, other_level) in tracks.items():
            sure = other_level > -_PRIMARY_DB
            if other == label or not sure.any():
                continue
            other_times, other_level = other_times[sure], other_level[sure]
            nearest = np.abs(times[:, None] - other_times[None, :]).argmin(axis=1)
            together = np.abs(times - other_times[nearest]) < _SAME_HIT_S
            difference = level - other_level[nearest]
            # A low percentile, as some of these are both drums played at once.
            leak = np.percentile(difference[together], 25) if together.sum() >= 4 else -20
            keep &= ~(together & (difference < min(leak, -10) + margin))
        kept[label] = [h for h, k in zip(by_label[label], keep) if k]
    return kept


def from_stems(stems: dict, weights=None) -> list:
    """stems: label -> mono audio. Room mics are for beat tracking only."""
    classes = stem_classes(stems)
    close = drop_bleed({l: from_close_mic(stems[l], c) for l, c in classes.items()})
    hits = [h for found in close.values() for h in found]
    if "oh" in stems:
        covered = {c.split("_")[0] for c in classes.values()}
        rides = np.array([h.time for h in hits if h.cls == "ride"])
        for h in from_model(stems["oh"], weights):
            if h.cls.split("_")[0] in covered:
                continue  # the close mic knows better
            if h.cls == "crash" and len(rides) and np.abs(rides - h.time).min() < 0.04:
                continue  # already there as a ride hit
            hits.append(h)
    return sorted(hits)


def velocities(hits: list) -> list:
    """Strength -> 1-127 per class, relative to that class's loud hits.

    Using the 95th percentile instead of the maximum keeps one freak hit from
    pushing everything else down. Ghost notes 20 dB below land around 28.
    """
    loud = {}
    for cls in {h.cls for h in hits}:
        loud[cls] = max(np.percentile([h.strength for h in hits if h.cls == cls], 95), 1e-9)
    return [int(np.clip(round(112 * (h.strength / loud[h.cls]) ** 0.6), 1, 127))
            for h in hits]
