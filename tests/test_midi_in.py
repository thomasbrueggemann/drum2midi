import mido
import pytest

from drum2midi.engine import EngineError, bars, job, midi_in
from test_extras import song


def write(path, notes, meta=(), ppq=960, channel=9, charset="latin-1"):
    """notes: (beat, note, velocity); meta: (beat, message)."""
    events = [(b, mido.Message("note_on", note=n, velocity=v, channel=channel)) for b, n, v in notes]
    events += [(b + 0.1, mido.Message("note_off", note=n, channel=channel)) for b, n, _ in notes]
    track, now = mido.MidiTrack(), 0
    for beat, msg in sorted([*meta, *events], key=lambda e: e[0]):
        tick = round(beat * ppq)
        track.append(msg.copy(time=tick - now))
        now = tick
    out = mido.MidiFile(type=0, ticks_per_beat=ppq, charset=charset)
    out.tracks.append(track)
    out.save(path)
    return path


def opened(path):
    got = midi_in.read(path)
    return job.render(got["analysis"], got["options"]), got["skipped"]


def shape(result):
    return [sorted((h["class"], h["step"], h["velocity"]) for h in b.hits) for b in bars.cut(result)]


def test_our_own_export_comes_back_the_same(tmp_path):
    # Its first second is a lead-in with a time signature of its own.
    before = song(late_snare=0.02)
    job.export(before, {"out": tmp_path / "s.mid"})
    after, skipped = opened(tmp_path / "s.mid")
    assert skipped == 0 and shape(after)[:16] == shape(before)[:16]
    assert after["median_bpm"] == pytest.approx(before["median_bpm"], abs=0.01)
    assert [s["name"] for s in after["sections"]] == ["Verse"]
    assert after["sections"][0]["time"] == pytest.approx(before["sections"][0]["time"], abs=1e-3)


def test_a_short_clip_from_a_daw(tmp_path):
    # One bar on channel 1, no tempo, another resolution, a latin-1 name, an unknown note.
    path = write(tmp_path / "c.mid", [(0, 36, 100), (1, 38, 110), (2, 36, 90), (3, 40, 120), (3.5, 90, 80)],
                 [(0, mido.MetaMessage("track_name", name="Schlagzeug für Übung"))], channel=0)
    result, skipped = opened(path)
    assert skipped == 1 and result["median_bpm"] == 120 and result["duration"] == 2
    assert shape(result) == [[("kick", 0, 100), ("kick", 8, 90), ("snare", 4, 110), ("snare", 12, 120)]]


def test_tempo_changes_and_metre(tmp_path):
    meta = [(0, mido.MetaMessage("time_signature", numerator=6, denominator=8)),
            (0, mido.MetaMessage("set_tempo", tempo=500000)), (3, mido.MetaMessage("set_tempo", tempo=1000000))]
    result, _ = opened(write(tmp_path / "t.mid", [(0, 36, 100), (3, 36, 100), (5.98, 49, 100)], meta))
    assert result["beats_per_bar"] == 3 and result["duration"] == pytest.approx(7.5)  # the crash leads bar 3
    assert [round(b.time, 3) for b in bars.cut(result)] == [0, 1.5, 4.5]


@pytest.mark.parametrize("make, message", [
    (lambda p: write(p, [(0, 36, 9)], [(0, mido.MetaMessage("time_signature", numerator=7, denominator=8))]), "7/8"),
    (lambda p: write(p, [(0, 36, 9)], [(40, mido.MetaMessage("time_signature", numerator=3, denominator=4))]), "changes along"),
    (lambda p: write(p, [(0, 90, 9)]), "No General MIDI"),
    (lambda p: p.write_bytes(b"not midi at all"), "Can't read"),
    (lambda p: None, "Can't read")])
def test_files_that_cannot_be_used_say_why(tmp_path, make, message):
    make(tmp_path / "x.mid")
    with pytest.raises(EngineError, match=message):
        midi_in.read(tmp_path / "x.mid")
