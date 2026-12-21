"""Teach the transcription model our own drummer's kit, from our own stems.

Close mics say exactly when kick, snare and toms were hit. Those times become
the answers for the overheads, drum bus or full mix of the same take. There are
no close mics for cymbals, so for hi-hat and crash the model is only held to
what it already does.
"""

import copy
from pathlib import Path

import numpy as np

from . import EngineError, io
from . import transcribe as detect

_FPS = 100
_CHUNK = 800  # frames: 8 seconds
_FAMILY = {"kick": 0, "snare": 1, "tom": 2}
_TOLERANCE_S = 0.03
_MAY_DROP = 0.01  # a gain on one drum must not cost another


def train(songs: list, out, epochs=12, held_out=0.2, progress=None) -> dict:
    """Fine-tune on `songs` and save the weights to `out` if they are better.

    songs: [{"stems": {label: path(s)}, "targets": [paths of mixes of that take]}]

    The last part of every song is never trained on. The report compares the
    model before and after on those parts only.
    """
    import torch

    report = progress or (lambda stage, fraction=None: None)
    train_set, test_set = [], []
    for i, song in enumerate(songs):
        report("prepare", i / len(songs))
        for spec, labels, mask, hits, split in _prepare(song, held_out):
            train_set.append((spec[:split], labels[:split], mask))
            late = {f: t[t >= split / _FPS] - split / _FPS for f, t in hits.items()}
            test_set.append((spec[split:], late))

    original = detect.load_model()
    model = copy.deepcopy(original)
    before = _score(original, test_set)

    # Only the recurrent and output layers learn. The early layers hear sounds
    # in general, and a few songs are not enough to improve them.
    for name, p in model.named_parameters():
        p.requires_grad = "conv" not in name.lower()
    chunks = []
    for spec, labels, mask in train_set:
        with torch.no_grad():
            teacher = original(torch.from_numpy(spec)[None, :, :, None])[0].numpy()
        target = np.where(mask, labels, teacher).astype(np.float32)
        weight = np.where(mask, 1.0, 0.5) * np.where(target > 0.4, 4.0, 1.0)
        for a in range(0, len(spec) - _CHUNK // 2, _CHUNK // 2):
            chunks.append(tuple(_pad(x[a:a + _CHUNK]) for x in
                                (spec, target, weight.astype(np.float32))))
    if not chunks:
        raise EngineError("These songs are too short to learn from")

    optimizer = torch.optim.Adam([p for p in model.parameters() if p.requires_grad], lr=2e-4)
    rng = np.random.default_rng(0)
    best, best_f, history = None, _mean(before), []
    for epoch in range(epochs):
        model.train()
        for m in model.modules():  # keep the original normalisation statistics
            if isinstance(m, torch.nn.modules.batchnorm._BatchNorm):
                m.eval()
        order = rng.permutation(len(chunks))
        for n, start in enumerate(range(0, len(order), 8)):
            report("train", (epoch + start / len(order)) / epochs)
            batch = [chunks[i] for i in order[start:start + 8]]
            x, y, w = (torch.from_numpy(np.stack(part)) for part in zip(*batch))
            # Levels differ between mixes; don't let it learn one loudness.
            gain = torch.from_numpy(rng.uniform(0.8, 1.2, (len(x), 1, 1)).astype(np.float32))
            predicted = model((x * gain)[..., None]).clamp(1e-6, 1 - 1e-6)
            loss = (torch.nn.functional.binary_cross_entropy(predicted, y, reduction="none") * w).mean()
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
        model.eval()
        score = _score(model, test_set)
        history.append(round(_mean(score), 4))
        worse = any(score[f] < before[f] - _MAY_DROP for f in before)
        if _mean(score) > best_f and not worse:
            best, best_f, after = copy.deepcopy(model.state_dict()), _mean(score), score

    result = {"songs": len(songs), "before": before, "history": history, "improved": best is not None,
              "after": after if best else before, "model": None}
    if best is not None:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        torch.save(best, out)
        result["model"] = str(out)
    return result


def _prepare(song, held_out):
    if not song.get("targets"):
        raise EngineError("Each song needs at least one mix to learn from")
    stems = {}
    for label, paths in song["stems"].items():
        paths = [paths] if isinstance(paths, (str, Path)) else paths
        stems[label] = io.combine_mics([io.mono(io.load(p)) for p in paths])
    classes = detect.stem_classes(stems)
    close = detect.drop_bleed({l: detect.from_close_mic(stems[l], c) for l, c in classes.items()})
    families = {c.split("_")[0] for c in classes.values()} & set(_FAMILY)
    if not families:
        raise EngineError("Learning needs close mics for kick, snare or toms")
    hits = {f: np.array(sorted(h.time for found in close.values() for h in found
                               if h.cls.split("_")[0] == f)) for f in families}
    mask = np.array([any(_FAMILY[f] == i for f in families) for i in range(5)])
    for target in song["targets"]:
        spec = detect.spectrogram(io.mono(io.load(target))).astype(np.float32)
        labels = np.zeros((len(spec), 5), dtype=np.float32)
        for f, times in hits.items():
            frames = np.round(times * _FPS).astype(int)
            frames = frames[frames < len(spec)]
            for shift, value in ((-1, 0.5), (1, 0.5), (0, 1.0)):  # the hit itself wins
                at = np.clip(frames + shift, 0, len(spec) - 1)
                labels[at, _FAMILY[f]] = np.maximum(labels[at, _FAMILY[f]], value)
        yield spec, labels, mask, hits, int(len(spec) * (1 - held_out))


def _pad(x):
    return np.pad(x, ((0, _CHUNK - len(x)), (0, 0)))


def _score(model, test_set) -> dict:
    """F-score per drum: 1 means every hit found and nothing invented."""
    import adtof_pytorch as adtof
    import torch

    counts = {}
    for spec, truth in test_set:
        with torch.no_grad():
            activations = model(torch.from_numpy(spec)[None, :, :, None]).numpy()
        peaks = adtof.PeakPicker(fps=_FPS).pick(activations, labels=range(5))[0]
        for family, times in truth.items():
            found = np.array(peaks[_FAMILY[family]])
            c = counts.setdefault(family, [0, 0, 0])
            c[0] += matches(times, found)
            c[1] += len(times)
            c[2] += len(found)
    return {f: round(2 * hit / max(real + found, 1), 4) for f, (hit, real, found) in counts.items()}


def matches(a, b, tolerance=_TOLERANCE_S) -> int:
    """How many times in `a` have their own partner in `b`."""
    i = j = n = 0
    while i < len(a) and j < len(b):
        if abs(a[i] - b[j]) <= tolerance:
            n, i, j = n + 1, i + 1, j + 1
        elif a[i] < b[j]:
            i += 1
        else:
            j += 1
    return n


def _mean(score) -> float:
    return float(np.mean(list(score.values())))
