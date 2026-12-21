"""Note map and the type 1 MIDI writer."""

from pathlib import Path

import mido
import yaml

from . import EngineError
from .tempo_map import PPQ

CHANNEL = 9  # channel 10 as people count them
NOTE_TICKS = PPQ // 8
DEFAULT_NOTEMAP = Path(__file__).resolve().parent.parent / "notemap.yaml"
CLASSES = {"kick", "snare", "hihat", "hihat_open", "tom_high", "tom_mid",
           "tom_floor", "crash", "ride"}


def load_notemap(path=None) -> dict:
    """The built-in map, with any classes in the given file replacing it."""
    notemap = yaml.safe_load(DEFAULT_NOTEMAP.read_text(encoding="utf-8"))
    if path:
        try:
            custom = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as err:
            raise EngineError(f"Can't read note map {path}: {err}") from err
        if not isinstance(custom, dict):
            raise EngineError(f"Note map {path} must be a list of 'class: note' lines")
        for name, note in custom.items():
            if name not in CLASSES:
                raise EngineError(f"Unknown class '{name}' in {path}. "
                                  f"Use: {', '.join(sorted(CLASSES))}")
            if type(note) is not int or not 0 <= note <= 127:
                raise EngineError(f"Note for '{name}' in {path} must be 0-127")
        notemap.update(custom)
    return notemap


def _track(events, name, end_tick):
    """Absolute-tick events -> a track whose end is after every event."""
    track = mido.MidiTrack([mido.MetaMessage("track_name", name=name, time=0)])
    now = 0
    # Stable sort; note-offs go first so a repeated note isn't cut short.
    for tick, msg in sorted(events, key=lambda e: (e[0], e[1].type != "note_off")):
        track.append(msg.copy(time=tick - now))
        now = tick
    track.append(mido.MetaMessage("end_of_track", time=max(end_tick - now, 1)))
    return track


def write(path, hits, tempo_events, time_signatures, sections, end_tick, name="Drums"):
    """hits: dicts with tick, note, velocity. sections: dicts with tick, name."""
    meta = [(t, mido.MetaMessage("time_signature", numerator=n, denominator=d))
            for t, n, d in time_signatures]
    meta += [(t, mido.MetaMessage("set_tempo", tempo=us)) for t, us in tempo_events]
    meta += [(s["tick"], mido.MetaMessage("marker", text=s["name"])) for s in sections]

    notes, by_pitch = [], {}
    for hit in hits:
        by_pitch.setdefault(hit["note"], []).append(hit)
    for note, same in by_pitch.items():
        same.sort(key=lambda h: h["tick"])
        for hit, following in zip(same, same[1:] + [None]):
            off = hit["tick"] + NOTE_TICKS
            if following:
                off = max(min(off, following["tick"]), hit["tick"] + 1)
            notes.append((hit["tick"], mido.Message(
                "note_on", channel=CHANNEL, note=note, velocity=hit["velocity"])))
            notes.append((off, mido.Message(
                "note_off", channel=CHANNEL, note=note, velocity=0)))

    # latin-1 is MIDI's default text encoding; utf-8 is what DAWs read in practice.
    midi = mido.MidiFile(type=1, ticks_per_beat=PPQ, charset="utf-8")
    midi.tracks.append(_track(meta, "Tempo map", end_tick))
    midi.tracks.append(_track(notes, name, end_tick))
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    midi.save(path)
