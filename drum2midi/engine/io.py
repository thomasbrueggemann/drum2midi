"""Load audio, trim it to a range, resample to 44.1 kHz.

Audio inside the engine is float32 with shape (channels, samples).
"""

import subprocess
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf
import soxr

from . import EngineError

SR = 44100
_SOUNDFILE_TYPES = {".wav", ".flac", ".aif", ".aiff", ".ogg"}


def load(path, start: float = 0.0, end: float | None = None) -> np.ndarray:
    path = Path(path)
    if not path.is_file():
        raise EngineError(f"File not found: {path}")
    if path.suffix.lower() in _SOUNDFILE_TYPES:
        audio, sr = _read_soundfile(path, start, end)
    else:
        audio, sr = _read_ffmpeg(path, start, end), SR
    if audio.shape[1] == 0:
        raise EngineError(f"No audio in the selected range of {path.name}")
    if sr != SR:
        audio = soxr.resample(audio.T, sr, SR).T
    return np.ascontiguousarray(audio, dtype=np.float32)


def _read_soundfile(path, start, end):
    try:
        with sf.SoundFile(path) as f:
            first = min(round(start * f.samplerate), f.frames)
            last = f.frames if end is None else min(round(end * f.samplerate), f.frames)
            f.seek(first)
            data = f.read(max(last - first, 0), dtype="float32", always_2d=True)
            return data.T, f.samplerate
    except sf.LibsndfileError as err:
        raise EngineError(f"Can't read {path.name}: {err}") from err


def ffmpeg(path, *output) -> list:
    """Command that decodes a file to stdout, with the ffmpeg that is installed along."""
    return [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-nostdin",
            "-i", str(Path(path).resolve()), "-vn", *output, "-f", "f32le", "-"]


def _read_ffmpeg(path, start, end):
    # Decode from the top and drop what's outside: seeking in an MP3 is not exact.
    trim = f"aresample={SR},atrim=start_sample={round(start * SR)}"
    if end is not None:
        trim += f":end_sample={round(end * SR)}"
    cmd = ffmpeg(path, "-af", trim, "-ac", "2", "-ar", str(SR))
    try:
        out = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, check=True).stdout
    except subprocess.CalledProcessError as err:
        reason = err.stderr.decode(errors="replace").strip()
        raise EngineError(f"Can't read {path.name}: {reason}") from err
    return np.frombuffer(out, dtype="<f4").reshape(-1, 2).T


def save(path, audio: np.ndarray) -> str:
    """Write a 24-bit WAV, turned down only if it would clip."""
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    sf.write(path, (audio / max(peak, 1.0)).T, SR, subtype="PCM_24")
    return str(path)


def mono(audio: np.ndarray) -> np.ndarray:
    return audio.mean(axis=0)


def normalize(audio: np.ndarray, peak: float = 0.9) -> np.ndarray:
    top = float(np.abs(audio).max())
    return audio * (peak / top) if top > 1e-5 else audio


def mix(signals: list) -> np.ndarray:
    """Sum mono signals, padding the shorter ones with silence."""
    out = np.zeros(max(len(s) for s in signals), dtype=np.float32)
    for s in signals:
        out[: len(s)] += s
    return out


def combine_mics(signals: list) -> np.ndarray:
    """Mix several mics on one drum, e.g. snare top and bottom.

    Those two see the skin move in opposite directions, so a mic that is out of
    phase with the first one is flipped instead of cancelling it.
    """
    first = signals[0]
    aligned = [first]
    for s in signals[1:]:
        n = min(len(first), len(s))
        aligned.append(-s if np.dot(first[:n], s[:n]) < 0 else s)
    return mix(aligned)
