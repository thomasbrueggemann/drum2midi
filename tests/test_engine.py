import json
from pathlib import Path

import mido
import numpy as np
import pytest
import soundfile as sf

from drum2midi import cli
from drum2midi.engine import EngineError, beats, io, job, midi
from drum2midi.engine import transcribe as detect
from drum2midi.engine.transcribe import Hit

SR = io.SR


def thump(at, freq, length, amp=0.8, decay=0.05):
    """Decaying sines at the given seconds."""
    y = np.zeros(int(length * SR), dtype=np.float32)
    t = np.arange(int(0.2 * SR)) / SR
    for when, a in zip(at, np.broadcast_to(amp, len(at))):
        i = int(when * SR)
        note = a * np.sin(2 * np.pi * freq * t) * np.exp(-t / decay)
        y[i:i + len(note)] += note[: len(y) - i].astype(np.float32)
    return y


# --- beats

def test_shift_half_and_double():
    times, numbers = np.arange(9) * 0.5, np.array([3, 4, 1, 2, 3, 4, 1, 2, 3])
    _, n = beats.fix(times, numbers, shift=1)
    assert list(n) == [2, 3, 4, 1, 2, 3, 4, 1, 2]
    t, n = beats.fix(times, numbers, half_time=True)
    assert list(t) == [0, 1, 2, 3, 4] and n[1] == 1
    t, n = beats.fix(times, numbers, double_time=True)
    assert len(t) == 17 and t[1] == 0.25 and n[4] == 1


def test_instability():
    steady = np.arange(20) * 0.5
    assert beats.instability(steady) == 0
    wobbly = steady + np.where(np.arange(20) % 2, 0.12, 0)
    assert beats.instability(wobbly) > 0.5


# --- hits

def test_close_mic_finds_hits_with_exact_times():
    at = np.array([0.5, 1.0, 1.503, 2.117, 2.8])
    hits = detect.from_close_mic(thump(at, 60, 3.5), "kick")
    assert len(hits) == len(at)
    assert np.abs(np.array([h.time for h in hits]) - at).max() < 0.008


def test_noise_just_before_a_hit_does_not_hide_it():
    at = np.array([0.5, 1.0, 1.5])
    y = thump(at, 60, 2) + thump(at - 0.04, 60, 2, amp=0.03, decay=0.01)
    hits = detect.from_close_mic(y, "kick")
    assert np.abs(np.array([h.time for h in hits]) - at).max() < 0.008


def test_bleed_is_dropped_but_ghost_notes_stay():
    kick = [Hit(t, "kick", 0.9) for t in (1, 2, 3, 4)]
    snare = [Hit(t, "snare", 0.9) for t in (1.5, 2.5, 3.5)]
    ghost = Hit(1.75, "snare", 0.08)
    bleed = [Hit(t + 0.003, "snare", 0.1) for t in (1, 2)]
    kept = detect.drop_bleed({"kick": kick, "snare": snare + [ghost] + bleed})
    assert kept["kick"] == kick
    assert kept["snare"] == snare + [ghost]


def test_tom_labels_run_from_high_to_low():
    assert detect.stem_classes({"tom1": 0})["tom1"] == "tom_mid"
    assert detect.stem_classes({"tom1": 0, "tom2": 0}) == {
        "tom1": "tom_high", "tom2": "tom_floor"}
    assert detect.stem_classes({"tom10": 0, "tom2": 0, "tom1": 0}) == {
        "tom1": "tom_high", "tom2": "tom_mid", "tom10": "tom_floor"}


def test_velocity_keeps_ghost_notes_quiet():
    hits = [Hit(i, "snare", 0.5) for i in range(20)] + [Hit(30, "snare", 0.05)]
    v = detect.velocities(hits)
    assert v[0] > 100 and v[-1] < 35


def test_opposite_polarity_mics_do_not_cancel():
    y = thump([0.1], 200, 1)
    assert np.abs(io.combine_mics([y, -y])).max() > np.abs(y).max()


# --- files

def test_load_trims_and_resamples(tmp_path):
    path = tmp_path / "a.wav"
    sf.write(path, np.tile(thump([1.0], 100, 2)[:, None], 2)[:96000], 48000)
    audio = io.load(path, 0.5, 1.5)
    assert audio.shape == (2, SR)
    with pytest.raises(EngineError):
        io.load(path, 5, 6)


def test_midi_file_layout(tmp_path):
    out = tmp_path / "x.mid"
    hits = [{"tick": t, "note": 38, "velocity": 90} for t in (0, 20, 960)]
    midi.write(out, hits, [(0, 500000), (480, 400000)], [(0, 4, 4)],
               [{"tick": 960, "name": "Café"}], end_tick=960)
    m = mido.MidiFile(out, charset="utf-8")
    assert m.type == 1 and len(m.tracks) == 2 and m.ticks_per_beat == 480
    for track in m.tracks:  # nothing shares the end-of-track tick
        assert track[-1].type == "end_of_track" and track[-1].time > 0
    assert [x.text for x in m.tracks[0] if x.type == "marker"] == ["Café"]
    notes = [x for x in m.tracks[1] if x.type.startswith("note")]
    assert all(x.channel == 9 for x in notes)
    assert [x.type for x in notes] == ["note_on", "note_off"] * 3


def test_custom_notemap(tmp_path):
    path = tmp_path / "ez.yaml"
    path.write_text("snare: 40\n")
    assert midi.load_notemap(path)["snare"] == 40
    assert midi.load_notemap(path)["kick"] == 36
    path.write_text("snar: 40\n")
    with pytest.raises(EngineError):
        midi.load_notemap(path)


# --- the whole job, with beat tracking faked so no model is needed

@pytest.fixture
def stems_job(tmp_path, monkeypatch):
    times = 0.3 + np.arange(17) * 0.5
    monkeypatch.setattr(beats, "track", lambda y: (times, np.arange(17) % 4 + 1))
    sf.write(tmp_path / "k.wav", thump(times[::2], 60, 9), SR)
    sf.write(tmp_path / "s.wav", thump(times[1::2], 300, 9), SR)
    return {"stems": {"kick": str(tmp_path / "k.wav"), "snare": [str(tmp_path / "s.wav")]},
            "out": str(tmp_path / "o.mid"), "json": str(tmp_path / "o.json")}


def test_job_round_trip(stems_job):
    result = job.transcribe(stems_job)
    assert json.load(open(stems_job["json"])) == result
    assert len(result["hits"]) == 17
    # The time a DAW would play each note at is the time it was recorded at.
    now, played = 0.0, []
    for msg in mido.MidiFile(stems_job["out"]):
        now += msg.time
        if msg.type == "note_on":
            played.append(now)
    assert np.abs(np.array(played) - [h["time"] for h in result["hits"]]).max() < 1e-3


def test_job_fixed_tempo_keeps_positions(stems_job):
    free = job.transcribe(stems_job)
    fixed = job.transcribe({**stems_job, "fixed_tempo": True})
    assert [h["tick"] for h in free["hits"]] == [h["tick"] for h in fixed["hits"]]
    tempos = [m for m in mido.MidiFile(stems_job["out"]).tracks[0] if m.type == "set_tempo"]
    assert len(tempos) == 1


def test_job_sections(stems_job, tmp_path):
    result = job.transcribe({**stems_job, "split_sections": True, "sections": [
        {"name": "Chorus/1", "time": 4.1}, {"name": "Intro", "time": 0},
        {"name": "Too late", "time": 60}]})
    assert [s["name"] for s in result["sections"]] == ["Intro", "Chorus/1"]
    assert result["sections"][1]["time"] == pytest.approx(4.3, abs=5e-3)  # on the bar
    files = result["outputs"]["sections"]
    assert [Path(f).name for f in files] == ["01 Intro.mid", "02 Chorus-1.mid"]
    count = sum(m.type == "note_on" for f in files for m in mido.MidiFile(f).tracks[1])
    assert count == len(result["hits"])


@pytest.mark.parametrize("bad", [
    {"stems": {"cowbell": "x.wav"}}, {"stems": {"room": "x.wav"}}, {"mode": "drums"},
    {"input": "a.wav", "start": 5, "end": 3}, {"input": "a.wav", "quantize": 2},
    {"input": "a.wav", "typo": 1}, {"input": "missing.wav"},
])
def test_job_rejects(bad, tmp_path):
    with pytest.raises(EngineError):
        job.transcribe({"out": str(tmp_path / "o.mid"), **bad})


def test_cli_parsing(capsys):
    assert cli.seconds("1:02.5") == 62.5
    assert cli.section("Verse 1=0:12") == {"name": "Verse 1", "time": 12}
    assert cli.main(["missing.wav"]) == 1
    assert "not found" in capsys.readouterr().err


# --- tempo map corrections

def test_center_removes_only_the_constant_offset():
    times = np.arange(40) * 0.5 + 1
    played = times + 0.007 + np.random.default_rng(0).normal(0, 0.003, 40)
    assert np.abs(beats.center(times, played) - times - 0.007).max() < 0.0015
    assert np.array_equal(beats.center(times, played[:3]), times)


def test_smoothing_removes_jitter_but_follows_the_band():
    bpm = 110 + 12 * np.sin(np.arange(499) / 25)
    real = 1 + np.r_[0, np.cumsum(60 / bpm)]
    heard = real + np.random.default_rng(0).normal(0, 0.006, 500)
    smooth = beats.smooth(heard)
    assert np.abs(smooth - real).mean() < 0.6 * np.abs(heard - real).mean()
    assert np.std(60 / np.diff(smooth) - bpm) < 0.3 * np.std(60 / np.diff(heard) - bpm)
    assert np.abs(smooth - heard).max() <= 0.0201
    assert np.array_equal(beats.smooth(heard, 0), heard)
    steady = np.arange(9) * 0.5  # an already even tempo is left alone
    assert np.allclose(beats.smooth(steady), steady)
