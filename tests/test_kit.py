"""Cutting single hits out of a recording, with a made-up drummer whose sounds are known."""

from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from drum2midi.engine import EngineError, io, kit
from test_sidecar import Client


def _sound(cls, rng):
    t = np.arange(int(0.5 * io.SR)) / io.SR
    noise = rng.normal(size=len(t))
    high = np.diff(noise, prepend=[0, 0, 0], n=3) / 5  # little of it is low
    return {"kick": 0.8 * np.sin(2 * np.pi * 60 * t) * np.exp(-t * 12),
            "snare": 0.6 * np.sin(2 * np.pi * 200 * t) * np.exp(-t * 20) + 0.1 * noise * np.exp(-t * 20),
            "hihat": 0.1 * high * np.exp(-t * 40),
            "crash": 0.15 * high * np.exp(-t * 5)}[cls]


@pytest.fixture
def song(tmp_path):
    """A straight rock beat at 120 BPM: a hat on every eighth, so kick and snare never are alone."""
    rng = np.random.default_rng(1)
    hits = []
    for i in range(64):
        hits.append((i * 0.25, "crash" if i % 16 == 0 else "hihat"))
        if i % 4 == 0:
            hits.append((i * 0.25, "kick"))
        elif i % 4 == 2:
            hits.append((i * 0.25, "snare"))
    audio = np.zeros(int(17 * io.SR))
    for time, cls in hits:
        at, sound = int((time + 0.1) * io.SR), _sound(cls, rng)
        audio[at:at + len(sound)] += sound
    sf.write(tmp_path / "drums.wav", audio * 0.6, io.SR)
    return {"source": {"input": str(tmp_path / "drums.wav"), "stems": {}, "mode": "drums",
                       "start": 0, "end": None, "model": None, "workdir": None},
            "duration": 17.0, "beat_source": "drums", "files": {}, "beats": [],
            "hits": [{"time": t + 0.1, "class": c, "velocity": 100} for t, c in hits]}


def _share(sound, low, high):
    """How much of a sound's energy is between two frequencies."""
    power = np.abs(np.fft.rfft(io.mono(sound))) ** 2
    f = np.fft.rfftfreq(sound.shape[1], 1 / io.SR)
    return power[(f >= low) & (f < high)].sum() / power.sum()


def test_each_drum_sounds_like_itself(song):
    made = kit.sounds(song)
    assert set(made) == {"kick", "snare", "hihat", "crash"}
    assert _share(made["kick"][0][0], 0, 120) > 0.9
    assert _share(made["snare"][0][0], 120, 20000) > 0.9
    for cymbal in ("hihat", "crash"):
        assert _share(made[cymbal][0][0], 2000, 22050) > 0.9
    assert made["crash"][0][0].shape[1] > 1.5 * io.SR  # rings on after the next hit


def test_a_sound_ends_before_the_next_hit(song):
    for sound, _ in kit.sounds(song)["kick"]:
        assert sound.shape[1] <= 0.25 * io.SR


def test_kit_file_holds_every_drum_and_stand_ins(song, tmp_path):
    made = kit.cut(song, tmp_path / "out")
    audio, sr = sf.read(made["audio"])
    assert sr == io.SR and 0.85 < np.abs(audio).max() <= 1
    for drum in made["drums"].values():
        assert 1 <= len(drum["hits"]) <= 3
        for start, length, velocity in drum["hits"]:
            part = audio[round(start * sr):round((start + length) * sr)]
            assert np.abs(part).max() > 0.01 and velocity == 100
    assert made["drums"]["ride"]["hits"] == made["drums"]["crash"]["hits"]
    assert made["drums"]["ride"]["rate"] != 1
    assert "tom_mid" not in made["drums"]  # no tom to make one from


def test_close_mics(song, tmp_path):
    rng = np.random.default_rng(2)
    for cls in ("kick", "snare"):
        mic = np.zeros(int(17 * io.SR))
        for h in song["hits"]:
            if h["class"] == cls:
                at, sound = int(h["time"] * io.SR), _sound(cls, rng)
                mic[at:at + len(sound)] += 0.1 * sound
        sf.write(tmp_path / f"{cls}.wav", mic, io.SR)
    song["source"].update(input=None, mode="stems", stems={
        "kick": [str(tmp_path / "kick.wav")], "snare": str(tmp_path / "snare.wav")})
    made = kit.sounds(song)
    assert set(made) == {"kick", "snare"}
    assert max(np.abs(s).max() for s, _ in made["kick"]) == pytest.approx(1.0, abs=0.01)


def test_nothing_to_cut(song, tmp_path):
    assert kit.cut({**song, "beat_source": "midi"}, tmp_path) is None
    assert kit.cut({**song, "hits": []}, tmp_path) is None
    song["source"]["mode"] = "mix"  # and the separated drums were cleaned up
    with pytest.raises(EngineError, match="Transcribe again"):
        kit.cut(song, tmp_path)


def test_few_and_late_hits(song):
    song["hits"] = [h for h in song["hits"] if h["class"] != "kick"][:3] + \
        [{"time": 16.99, "class": "kick", "velocity": 90}]
    made = kit.sounds(song)
    assert "kick" not in made and "hihat" in made


def test_sidecar_writes_only_into_its_cache(song, tmp_path):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    song["source"]["workdir"] = str(elsewhere)
    client = Client(tmp_path / "cache")
    made = client.call("kit", analysis=song)["result"]
    client.p.stdin.close()
    assert client.p.wait(10) == 0
    assert (tmp_path / "cache") in Path(made["audio"]).parents
    assert not list(elsewhere.iterdir())
