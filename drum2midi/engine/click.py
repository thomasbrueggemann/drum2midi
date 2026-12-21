"""A click that follows the band, as MIDI and as audio."""

import numpy as np

from . import io, midi

HIGH, LOW = 76, 77  # General MIDI wood blocks


def write_midi(path, result):
    """Same tempo map as the drums, so both files line up."""
    clicks = [{"tick": b["tick"], "note": HIGH if b["beat"] == 1 else LOW,
               "velocity": 115 if b["beat"] == 1 else 85} for b in result["beats"]]
    midi.write(path, clicks, [(t["tick"], t["us_per_beat"]) for t in result["tempos"]],
               [(s["tick"], s["numerator"], s["denominator"])
                for s in result["time_signatures"]],
               result["sections"], result["end_tick"], name="Click")


def write_wav(path, result):
    """Clicks at the recorded beat times, to play next to the recording."""
    out = np.zeros(int(np.ceil(result["duration"] * io.SR)), dtype=np.float32)
    t = np.arange(int(0.03 * io.SR)) / io.SR
    for beat in result["beats"]:
        down = beat["beat"] == 1
        tone = np.sin(2 * np.pi * (1760 if down else 1175) * t) * np.exp(-t / 0.006)
        at = int(beat["time"] * io.SR)
        room = min(len(tone), len(out) - at)
        if room > 0:
            out[at:at + room] += (0.8 if down else 0.5) * tone[:room].astype(np.float32)
    io.save(path, out[None])
