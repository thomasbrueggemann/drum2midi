"""Find sections and give them likely names. The names are guesses to edit."""

import numpy as np

from .io import SR

_KERNEL = 8  # bars compared on each side of a possible boundary


def sections(y: np.ndarray, downbeats: list) -> list:
    """[{"name", "time"}] with times on downbeats."""
    import librosa

    starts = np.array(downbeats)
    if len(starts) < 12:
        return [{"name": "Part A", "time": float(starts[0])}] if len(starts) else []

    hop = 2048
    spec = np.abs(librosa.stft(y, n_fft=4096, hop_length=hop))
    chroma = librosa.feature.chroma_stft(S=spec**2, sr=SR)
    mel = librosa.feature.melspectrogram(S=spec**2, sr=SR, n_mels=64)
    timbre = librosa.feature.mfcc(S=librosa.power_to_db(mel), n_mfcc=13)
    loud = librosa.power_to_db(mel.sum(axis=0))
    frames = np.clip((np.r_[starts, 2 * starts[-1] - starts[-2]] * SR / hop).astype(int),
                     0, spec.shape[1])

    def per_bar(x):
        return np.array([x[..., a:max(b, a + 1)].mean(axis=-1)
                         for a, b in zip(frames[:-1], frames[1:])])

    energy = per_bar(loud)
    z = lambda m: (m - m.mean(axis=0)) / (m.std(axis=0) + 1e-6)
    features = np.hstack([z(per_bar(chroma)) / np.sqrt(12), z(per_bar(timbre)) / np.sqrt(13),
                          z(energy[:, None])])

    cuts = [0, *_boundaries(features), len(starts)]
    means = np.array([features[a:b].mean(axis=0) for a, b in zip(cuts, cuts[1:])])
    labels = _group(means)
    # Neighbours that sound alike are one section.
    keep = [i for i in range(len(labels)) if i == 0 or labels[i] != labels[i - 1]]
    labels, cuts = labels[keep], [cuts[i] for i in keep] + [cuts[-1]]
    levels = np.array([energy[a:b].mean() for a, b in zip(cuts, cuts[1:])])
    lengths = np.diff(cuts)
    return [{"name": name, "time": float(starts[c])}
            for name, c in zip(_names(labels, levels, lengths), cuts)]


def _group(means) -> np.ndarray:
    """Label sections that sound alike with the same number."""
    from scipy.cluster.hierarchy import fcluster, linkage

    n = len(means)
    if n < 4:
        return np.arange(n)
    distance = np.linalg.norm(means[:, None] - means[None], axis=2)
    tree = linkage(means, "ward")
    best, best_score = np.arange(n), -1.0
    # Only a short song is likely to have just two kinds of section.
    for k in range(2 if n < 6 else 3, min(n - 1, 7) + 1):
        labels = fcluster(tree, k, "maxclust")
        if len(set(labels)) < 2:
            continue
        # How much closer each section is to its own kind than to the next one.
        scores = []
        for i in range(n):
            own = (labels == labels[i]) & (np.arange(n) != i)
            if not own.any():
                scores.append(0.0)
                continue
            a = distance[i, own].mean()
            b = min(distance[i, labels == l].mean() for l in set(labels) - {labels[i]})
            scores.append((b - a) / max(a, b))
        # Neighbours were split because they differ, so grouping them is a bad sign.
        score = np.mean(scores) - 0.5 * np.mean(labels[1:] == labels[:-1])
        if score > best_score:
            best, best_score = labels, score
    return best


def _boundaries(features) -> list:
    """Bars where what follows differs most from what came before."""
    n = len(features)
    distance = np.linalg.norm(features[:, None] - features[None], axis=2)
    novelty = np.zeros(n)
    for i in range(3, n - 3):
        k = min(_KERNEL, i, n - i)
        before, after = slice(i - k, i), slice(i, i + k)
        novelty[i] = (distance[before, after].mean()
                      - (distance[before, before].mean() + distance[after, after].mean()) / 2)
    limit = novelty[novelty > 0].mean() + 0.5 * novelty.std() if (novelty > 0).any() else 1
    picked = []
    for i in np.argsort(-novelty):
        if novelty[i] < limit:
            break
        if all(abs(i - p) >= 6 for p in picked):
            picked.append(int(i))
    return sorted(picked)


def _names(labels, levels, lengths) -> list:
    labels = list(labels)
    n = len(labels)
    repeated = {l for l in labels if labels.count(l) > 1}
    kinds = {}
    if repeated:
        chorus = max(repeated, key=lambda l: np.mean([levels[i] for i in range(n) if labels[i] == l]))
        kinds[chorus] = "Chorus"
        rest = repeated - {chorus}
        if rest:
            verse = max(rest, key=lambda l: sum(lengths[i] for i in range(n) if labels[i] == l))
            kinds[verse] = "Verse"
    names, seen, others = [], {}, []
    for i, label in enumerate(labels):
        kind = kinds.get(label)
        if kind is None:
            if i == 0:
                kind = "Intro"
            elif i == n - 1:
                kind = "Outro"
            elif label in repeated:
                if label not in others:
                    others.append(label)
                kind = "Part " + chr(65 + others.index(label))
            else:
                kind = "Bridge"
        seen[kind] = seen.get(kind, 0) + 1
        names.append((kind, seen[kind]))
    return [f"{k} {i}" if seen[k] > 1 else k for k, i in names]
