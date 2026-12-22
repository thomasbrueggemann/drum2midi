"""Read a MIDI file's drums as an analysis, as if they had been found in a recording."""

import math

import mido
from mido.midifiles.meta import KeySignatureError

from . import EngineError, bars
from .feel import GM_CLASSES


def read(path) -> dict:
    """{"analysis", "options", "skipped"}: the first two are what `job.render` needs.

    Markers become sections. `skipped` counts notes that aren't General MIDI drums.
    """
    source = _open(path)
    if source.type == 2:
        raise EngineError("MIDI files with separate songs in them (type 2) aren't supported")
    tempos, metres, markers, notes = [(0, 500000)], [(0, 4, 4)], [], []
    for track in source.tracks:
        now = 0
        for msg in track:
            now += msg.time
            if msg.type == "set_tempo":
                tempos.append((now, msg.tempo))
            elif msg.type == "time_signature":
                metres.append((now, msg.numerator, msg.denominator))
            elif msg.type == "marker" and msg.text.strip():
                markers.append((now, msg.text.strip()))
            elif msg.type == "note_on" and msg.velocity:
                notes.append((now, msg.channel, msg.note, msg.velocity))
    # Drums belong on channel 10, but many programs export a drum clip on channel 1.
    notes = [n for n in notes if n[1] == 9] or notes
    hits = sorted((t, GM_CLASSES[note], v) for t, _, note, v in notes if note in GM_CLASSES)
    if not hits:
        raise EngineError("No General MIDI drum notes in that file")

    ppq, seconds = source.ticks_per_beat, _clock(tempos, source.ticks_per_beat)
    first, beats = _metre(metres, ppq)
    early = ppq / bars.STEPS_PER_BEAT / 2  # a note this close before a bar line leads it
    count = max(math.floor((hits[-1][0] + early - first) / (beats * ppq)) + 1, 1)
    # Whole beats back to the start, and on to the bar line after the last note.
    counted = range(-(first // ppq), count * beats + 1)
    end = seconds(first + count * beats * ppq)
    return {
        "analysis": {
            "source": {"input": str(path), "stems": {}, "mode": "drums", "start": 0.0,
                       "end": None, "model": None, "workdir": None},
            "duration": round(end, 5), "beat_source": "midi", "files": {},
            "beats": [{"time": round(seconds(first + i * ppq), 5), "beat": i % beats + 1}
                      for i in counted],
            "hits": [{"time": round(seconds(t), 5), "class": c, "velocity": v}
                     for t, c, v in hits]},
        # The file's tempo is exact, so there is nothing to smooth.
        "options": {"smoothing": 0,
                    "sections": [{"name": name, "time": round(seconds(t), 5)}
                                 for t, name in sorted(markers) if seconds(t) < end]},
        "skipped": len(notes) - len(hits)}


def _open(path):
    problem = None
    for charset in ("utf-8", "latin-1"):  # names are latin-1 in older files
        try:
            return mido.MidiFile(path, charset=charset, clip=True)
        except UnicodeDecodeError as err:
            problem = err
        except (OSError, EOFError, ValueError, LookupError, KeySignatureError) as err:
            problem = err
            break
    raise EngineError(f"Can't read {path}: {problem or 'not a MIDI file'}") from problem


def _clock(tempos, ppq):
    """A function from ticks to seconds."""
    changes, reached = [], 0.0
    # The last of several tempos at one tick counts; the sort keeps their order.
    for tick, us in sorted(tempos, key=lambda t: t[0]):
        if changes:
            reached += (tick - changes[-1][0]) * changes[-1][2]
        changes.append((tick, reached, us / 1e6 / ppq))

    def seconds(tick):
        at, start, length = next(c for c in reversed(changes) if c[0] <= tick)
        return start + (tick - at) * length
    return seconds


def _metre(metres, ppq):
    """(tick of the first full bar, quarter notes per bar). Only a lead-in may differ."""
    kept = []
    for tick, num, den in sorted(metres, key=lambda m: m[0]):
        if kept and kept[-1][0] == tick:
            kept.pop()
        if not kept or kept[-1][1:] != (num, den):
            kept.append((tick, num, den))
    first, num, den = kept[-1]
    beats = num * 4 / den
    if beats != int(beats) or not 1 <= beats <= 16:
        raise EngineError(f"{num}/{den} isn't supported: a bar has to be whole quarter notes")
    if first > 2 * beats * ppq:
        raise EngineError("The time signature changes along the way, which isn't supported. "
                          "Export the part you want to work with as its own MIDI file")
    return first, int(beats)
