"""Cut the drummer's own kit out of a recording: a few single hits of every drum.

Hits rarely stand alone. Each is cut off before the next one, and for each drum the
least crowded ones are laid on top of each other: what they share is the drum itself,
what only some of them have is another drum sounding along, and that is turned down.
A cymbal is always cut short that way, so it rings on with noise of the same colour.
"""

from pathlib import Path

import numpy as np
from scipy.signal import istft, stft

from . import EngineError, io
from . import transcribe as detect

# Seconds a hit is kept, and how loud it is next to the others when each drum
# comes from a microphone of its own and the recording can't tell.
_DRUMS = {"kick": (0.40, 1.0), "snare": (0.40, 0.9), "tom_high": (0.55, 0.9),
          "tom_mid": (0.60, 0.9), "tom_floor": (0.70, 0.9), "hihat": (0.16, 0.35),
          "hihat_open": (0.45, 0.4), "ride": (0.90, 0.4), "crash": (1.60, 0.6)}
# A drum that was never found, made from one that was: (from, playback rate, level,
# seconds after which it is faded out). Toms are often all found as one, and open
# hats and rides not at all.
_STAND_INS = {"tom_high": [("tom_mid", 1.25, 1.0, None), ("tom_floor", 1.5, 1.0, None)],
              "tom_mid": [("tom_high", 0.8, 1.0, None), ("tom_floor", 1.2, 1.0, None)],
              "tom_floor": [("tom_mid", 0.75, 1.0, None), ("tom_high", 0.62, 1.0, None)],
              "hihat": [("ride", 1.5, 0.5, 0.08), ("crash", 1.6, 0.5, 0.08)],
              "hihat_open": [("crash", 1.5, 0.6, 0.45), ("ride", 1.4, 0.8, 0.45)],
              "ride": [("crash", 1.2, 0.6, None)]}
# In Hz. What is left of kick and snare rings on below this, a cymbal hardly does.
_LOWEST = {"hihat": 1500, "hihat_open": 1200, "ride": 600, "crash": 500}
_ROUNDS = 3        # different hits of one drum, so repeats don't sound like a machine
_COMPARED = 16
_LEAD = 0.004      # seconds kept before the hit
_WINDOW, _HOP = 1024, 128


def cut(analysis: dict, folder) -> dict | None:
    """Writes kit.wav into the folder and says where each drum is in it.

    {"audio": path, "lead": seconds before the stroke in every sound,
     "drums": {class: {"hits": [[start, length, velocity]],
                       "rate": 1.0, "level": 1.0, "fade": None}}}
    Drums that can't be had from the recording are left out. None if the
    analysis has no audio, as when it came from a MIDI file.
    """
    made = sounds(analysis)
    if not made:
        return None
    drums, pieces, at = {}, [], 0
    silence = np.zeros((2, io.SR // 100), dtype=np.float32)
    for cls, hits in made.items():
        drums[cls] = {"hits": [], "rate": 1.0, "level": 1.0, "fade": None}
        for sound, velocity in hits:
            drums[cls]["hits"].append([at / io.SR, sound.shape[1] / io.SR, velocity])
            pieces += [sound, silence]
            at += sound.shape[1] + silence.shape[1]
    for cls, options in _STAND_INS.items():
        source = next((o for o in options if o[0] in made), None)
        if cls not in drums and source:
            drums[cls] = {"hits": drums[source[0]]["hits"], "rate": source[1],
                          "level": source[2], "fade": source[3]}
    audio = np.concatenate(pieces, axis=1)
    path = io.save(Path(folder) / "kit.wav", audio * (0.9 / max(np.abs(audio).max(), 1e-5)))
    return {"audio": path, "lead": _LEAD, "drums": drums}


def sounds(analysis: dict) -> dict:
    """{class: [(audio, velocity)]}, best hit first."""
    hits = analysis["hits"]
    made = {}
    for classes, audio, own_mic in _sources(analysis):
        for cls in classes:
            found = _drum(cls, audio, hits)
            if found and own_mic:
                top = max(np.abs(s).max() for s, _ in found)
                found = [(s * (_DRUMS[cls][1] / max(top, 1e-5)), v) for s, v in found]
            if found:
                made[cls] = found
    return made


def _sources(analysis):
    """[(classes to take from it, stereo audio, is it a close mic)]"""
    source, present = analysis["source"], {h["class"] for h in analysis["hits"]}
    start, end = source["start"], source["end"]
    if analysis["beat_source"] == "midi":
        return []
    if source["mode"] == "stems":
        out, names = [], detect.stem_classes(source["stems"])
        for label, paths in source["stems"].items():
            paths = [paths] if isinstance(paths, (str, Path)) else paths
            classes = {names[label]} if label in names else \
                {"hihat", "hihat_open", "crash", "ride"} - set(names.values()) if label == "oh" else set()
            if classes & present:
                y = io.combine_mics([io.mono(io.load(p, start, end)) for p in paths])
                out.append((classes & present, np.stack([y, y]), True))
        return out
    drums = analysis["files"].get("drums")
    if drums and Path(drums).is_file():
        audio = io.load(drums)  # already cut to the range
    elif source["mode"] == "drums":
        audio = io.load(source["input"], start, end)
    else:
        raise EngineError("The separated drums are gone. Transcribe again to hear your own kit")
    return [(present & set(_DRUMS), audio if len(audio) == 2 else np.repeat(audio[:1], 2, axis=0), False)]


def _drum(cls, audio, hits) -> list:
    lead, size = round(_LEAD * io.SR), round((_LEAD + _DRUMS[cls][0]) * io.SR)
    times = np.array([h["time"] for h in hits])
    clips, ends, chosen = [], [], []
    for h in _least_crowded(cls, hits, audio.shape[1] / io.SR - _DRUMS[cls][0]):
        later = times[times > h["time"] + 0.03]
        free = min(later.min() - h["time"] - 0.006, _DRUMS[cls][0]) if len(later) else _DRUMS[cls][0]
        at, end = max(round(h["time"] * io.SR) - lead, 0), lead + round(free * io.SR)
        clip = np.zeros((2, size))
        clip[:, :end] = audio[:, at:at + end]
        clip[:, end - lead:end] *= np.linspace(1, 0, lead)  # no click where it is cut off
        clips.append(clip)
        ends.append(end)
        chosen.append(h)
    if not clips:
        return []

    spectra = np.stack([stft(c, io.SR, nperseg=_WINDOW, noverlap=_WINDOW - _HOP)[2] for c in clips])
    if cls in _LOWEST:
        bins = np.arange(spectra.shape[2]) * io.SR / _WINDOW
        spectra *= np.clip(bins / _LOWEST[cls] * 2 - 1, 0, 1)[None, None, :, None]
    loud = np.abs(spectra).mean(axis=1)
    frames = np.arange(loud.shape[2])
    known = np.array([max((e - _WINDOW // 4) // _HOP, 1) for e in ends])  # frames before the cut
    # Compare them at the same loudness, taken from the stroke itself.
    stroke = max(min(known.min(), round(0.05 * io.SR / _HOP)), 1)
    power = np.maximum(np.sqrt((loud[:, :, :stroke] ** 2).sum(axis=(1, 2))), 1e-9)
    level = loud / power[:, None, None]
    level[np.broadcast_to(frames >= known[:, None], (len(clips), len(frames)))[:, None, :]
          .repeat(level.shape[1], axis=1)] = np.nan
    last = int(np.sort(known)[-min(3, len(known))])  # as far as three of them reach
    shared = np.nanmedian(level[:, :, :last], axis=0)
    excess = [float(np.nanmean(np.maximum(m[:, :last] - shared, 0))) for m in level]

    made = []
    # One that had to be cut much shorter than the best would stand out.
    long = [i for i in np.argsort(excess) if cls in _LOWEST or ends[i] >= 0.7 * max(ends)]
    for i in long[:_ROUNDS]:
        upto = min(int(known[i]), last)
        spectrum = spectra[i].copy()
        if len(clips) >= 4:
            spectrum[:, :, :upto] *= np.minimum(
                1.25 * shared[:, :upto] * power[i] / np.maximum(loud[i][:, :upto], 1e-9), 1.0)
        end, soft = ends[i], 2
        if cls in _LOWEST:
            _ring(spectrum, upto, seed=int(i))
            end, soft = size, 3
        _, sound = istft(spectrum, io.SR, nperseg=_WINDOW, noverlap=_WINDOW - _HOP)
        sound = sound[:, :end]
        fade, out = np.ones(sound.shape[1]), sound.shape[1] // soft
        fade[:lead // 2] = np.linspace(0, 1, lead // 2)
        fade[-out:] = np.cos(np.linspace(0, np.pi / 2, out)) ** 2
        made.append(((sound * fade).astype(np.float32), int(chosen[i]["velocity"])))
    return made


def _ring(spectrum, start, seed):
    """Let a cymbal die away from the frame where the recording has to be left."""
    count = spectrum.shape[2] - start
    if count <= 0:
        return
    heard = np.abs(spectrum[:, :, :start])
    tail = slice(max(start - 12, 0), start)
    colour = heard[:, :, tail].mean(axis=2)
    colour = np.apply_along_axis(np.convolve, 1, colour, np.ones(5) / 5, mode="same")
    # How fast it was dying already, within what cymbals do.
    whole = np.log(np.maximum(heard.sum(axis=(0, 1)), 1e-9))
    since = np.arange(min(8, start - 1), start)
    slope = np.polyfit(since, whole[since], 1)[0] if len(since) > 8 else -0.01
    slope = float(np.clip(slope, -0.03, -0.004))
    # The spectrum of real noise, so that overlapping windows fit together.
    noise = np.random.default_rng(seed).normal(size=(2, (start + count) * _HOP))
    noise = stft(noise, io.SR, nperseg=_WINDOW, noverlap=_WINDOW - _HOP)[2][:, :, start:start + count]
    noise /= np.abs(noise).mean()
    spectrum[:, :, start:] = colour[:, :, None] * np.exp(slope * np.arange(1, count + 1)) * noise


def _least_crowded(cls, hits, latest) -> list:
    """The strong hits of a drum with the least going on around them."""
    times = np.array([h["time"] for h in hits])
    others = np.array([h["class"] != cls for h in hits])
    rings = np.array([h["class"] in ("crash", "ride", "hihat_open") for h in hits])
    level = np.array([h["velocity"] for h in hits], dtype=float)
    clash = np.array([_clash(cls, h["class"]) for h in hits])
    own = [i for i in np.flatnonzero(~others) if times[i] <= latest]
    if not own:
        return []
    strong = np.percentile(level[own], 40)
    long = _DRUMS[cls][0]

    def crowd(i):
        gap = times - times[i]
        together = (level * clash)[(np.abs(gap) < 0.03) & others].sum() / 100
        following = gap[gap >= 0.03]
        soon = max(1 - following.min() / long, 0) if len(following) else 0
        ringing = level[(gap < -0.03) & (gap > -0.8) & rings].sum() / 200
        return 2 * together + 1.5 * soon + ringing
    return [hits[i] for i in sorted((i for i in own if level[i] >= strong), key=crowd)[:_COMPARED]]


def _clash(a, b) -> float:
    """How hard the second drum is to get out of a hit of the first."""
    cymbals = ("hihat", "hihat_open", "ride", "crash")
    if a in cymbals:
        return 1.5 if b in cymbals else 0.3 if b == "kick" else 1.0  # a kick is filtered out
    return 1.0
