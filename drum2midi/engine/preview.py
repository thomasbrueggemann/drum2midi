"""What a UI needs to show and play a recording."""

from pathlib import Path

import numpy as np

from . import EngineError, io

PEAKS_PER_SECOND = 100


# Only a WAV plays with exactly the length the engine measured. A web view takes
# an MP3's length from its header (minutes off for some files) and counts a FLAC
# in whole packets (up to 90 ms too long), so the waveform, the audio and the
# hits would drift apart. Everything else is played from a decoded WAV.
PLAYABLE = {".wav"}
LOSSY = {".mp3", ".m4a", ".ogg", ".aac", ".opus"}


def open_recording(path, workdir=None) -> dict:
    """Waveform peaks of one file, and a file to play with exactly those samples."""
    audio = io.load(path)
    play = str(path)
    if Path(path).suffix.lower() not in PLAYABLE and workdir is not None:
        decoded = Path(workdir) / "decoded.wav"
        if not decoded.is_file():
            # 16 bits is plenty for a lossy source and halves the size.
            _save_wav(decoded, audio, "PCM_16" if Path(path).suffix.lower() in LOSSY else "PCM_24")
        play = str(decoded)
    return _describe(io.mono(audio), play)


def _save_wav(path, audio, subtype):
    """Write through a temporary name, so a cancelled job leaves no half file."""
    import soundfile as sf
    tmp = Path(path).with_name("writing.wav")
    sf.write(tmp, np.clip(audio, -1, 1).T, io.SR, subtype=subtype, format="WAV")
    tmp.replace(path)


def open_stems(stems: dict, workdir) -> dict:
    """Peaks of all stems together, plus a mix of them to play."""
    signals = []
    for paths in stems.values():
        for p in [paths] if isinstance(paths, (str, Path)) else paths:
            signals.append(io.mono(io.load(p)))
    if not signals:
        raise EngineError("Add at least one stem")
    mix = io.normalize(io.mix([io.normalize(s) for s in signals]))
    return _describe(mix, io.save(Path(workdir) / "stems.wav", mix[None]))


def _describe(y, audio) -> dict:
    step = io.SR // PEAKS_PER_SECOND
    padded = np.pad(np.abs(y), (0, -len(y) % step)).reshape(-1, step).max(axis=1)
    top = float(padded.max()) or 1.0
    return {"audio": audio, "duration": len(y) / io.SR, "peaks_per_second": PEAKS_PER_SECOND,
            "peaks": [round(float(p), 3) for p in padded / max(top, 1e-5)]}
