"""Talks to a real sidecar process the way the app does."""

import json
import os
import subprocess
import sys
import time

import numpy as np
import pytest
import soundfile as sf


class Client:
    def __init__(self, cache):
        # DRUM2MIDI_ENGINE points at a bundled engine, to test an installer's contents.
        bundled = os.environ.get("DRUM2MIDI_ENGINE")
        self.p = subprocess.Popen(
            [bundled] if bundled else [sys.executable, "-m", "drum2midi.sidecar"], encoding="utf-8",
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            env={**os.environ, "DRUM2MIDI_CACHE": str(cache)})
        self.n = 0

    def send(self, method, **params):
        self.n += 1
        self.p.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self.n, "method": method, "params": params},
            ensure_ascii=False) + "\n")
        self.p.stdin.flush()
        return self.n

    def wait(self, request_id):
        while True:
            message = json.loads(self.p.stdout.readline())
            if message.get("id") == request_id:
                return message

    def call(self, method, **params):
        return self.wait(self.send(method, **params))


@pytest.fixture
def client(tmp_path):
    c = Client(tmp_path / "cache")
    yield c
    c.p.stdin.close()
    assert c.p.wait(10) == 0


@pytest.fixture
def analysis():
    beats = [{"time": 0.4 + i * 0.5, "beat": i % 4 + 1} for i in range(33)]
    hits = [{"time": b["time"], "class": "kick" if b["beat"] % 2 else "snare", "velocity": 100}
            for b in beats]
    hits += [{"time": b["time"] + d, "class": "hihat", "velocity": 70}
             for b in beats for d in (0, 0.25)]
    return {"source": {"input": "x.wav", "stems": {}, "mode": "drums", "start": 0, "end": None,
                       "model": None, "workdir": None},
            "duration": 17.0, "beat_source": "drums", "files": {}, "beats": beats, "hits": hits}


def test_render_export_and_reopen(client, analysis, tmp_path):
    options = {"shift_downbeat": 1, "sections": [{"name": "Verse", "time": 4}]}
    result = client.call("render", analysis=analysis, options=options)["result"]
    assert result["beats"][1]["beat"] == 1 and len(result["hits"]) == 99
    files = {"out": str(tmp_path / "s.mid"), "json": str(tmp_path / "s.json"),
             "musicxml": str(tmp_path / "s.musicxml"), "click_midi": str(tmp_path / "c.mid"),
             "click_wav": str(tmp_path / "c.wav")}
    written = client.call("export", analysis=analysis, options=options, files=files)["result"]
    assert written["midi"] == files["out"]
    assert all((tmp_path / f).stat().st_size > 100 for f in
               ("s.mid", "s.json", "s.musicxml", "c.mid", "c.wav"))
    reopened = client.call("load", path=files["json"])["result"]
    assert reopened["analysis"] == analysis
    assert reopened["options"]["shift_downbeat"] == 1


def test_extras(client, analysis, tmp_path):
    grooves = client.call("grooves", analysis=analysis)["result"]
    assert grooves["grooves"][0]["times_played"] == 8 and not grooves["fills"]
    clips = client.call("library", analysis=analysis, folder=str(tmp_path), song="S")["result"]
    assert len(clips) == 1
    made = client.call("variations", analysis=analysis, count=2, length=2)["result"]
    assert len(made) == 2 and len(made[0]) == 2
    report = client.call("report", analysis=analysis)["result"]
    assert report["median_bpm"] == pytest.approx(120, abs=0.1)
    feel = client.call("feel", analysis=analysis, out=str(tmp_path / "f.json"))["result"]
    assert abs(feel["classes"]["snare"]["4"]["offset_ms"]) < 1.1
    applied = client.call("apply_feel", feel=str(tmp_path / "f.json"),
                          input=clips[0]["path"], out=str(tmp_path / "felt.mid"))["result"]
    assert applied["changed"] == 12


def test_errors_are_readable(client):
    assert "not found" in client.call("open", input="/nope.wav")["error"]["message"]
    assert client.call("nonsense")["error"]["code"] == -32601
    assert "song file" in client.call("load", path="/nope.json")["error"]["message"]


def test_cancel_stops_at_once_and_the_next_job_works(client, tmp_path):
    path = tmp_path / "long.wav"
    sf.write(path, np.random.default_rng(0).normal(0, 0.1, 44100 * 240), 44100)
    job = client.send("analyze", source={"input": str(path), "mode": "drums"})
    time.sleep(2)
    began = time.time()
    client.send("cancel", id=job)
    assert client.wait(job)["error"]["code"] == -32800
    assert time.time() - began < 1
    opened = client.call("open", input=str(path))["result"]
    assert opened["duration"] == pytest.approx(240) and len(opened["peaks"]) == 24000


def test_transcribes_an_mp3_with_an_unusual_name(client, tmp_path):
    """The whole engine: ffmpeg, transcription model, beat tracker and MIDI."""
    import imageio_ffmpeg
    rng, y = np.random.default_rng(0), np.zeros(44100 * 16)
    t = np.arange(8000) / 44100
    kick = np.sin(2 * np.pi * (55 * t + 6 * (1 - np.exp(-t * 40)))) * np.exp(-t * 18)
    snare = rng.normal(0, 0.35, 8000) * np.exp(-t * 25) + 0.4 * np.sin(2 * np.pi * 190 * t) * np.exp(-t * 30)
    for i in range(30):
        at = int((0.5 + i * 0.5) * 44100)
        y[at:at + 8000] += snare if i % 2 else kick
    wav, mp3 = tmp_path / "a.wav", tmp_path / "Übung – 1.mp3"
    sf.write(wav, y * 0.7, 44100)
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(wav), str(mp3)], check=True)
    opened = client.call("open", input=str(mp3))["result"]
    assert opened["duration"] == pytest.approx(16, abs=0.1)
    result = client.call("analyze", source={"input": str(mp3), "mode": "drums"})["result"]
    # The model knows real kits, so only the noisy snare passes for a drum.
    snares = np.array([h["time"] for h in result["hits"] if h["class"] == "snare"])
    assert len(snares) == 15
    assert np.abs(snares - np.arange(1, 16)).max() < 0.03
    assert len(result["beats"]) > 20
    out, saved = tmp_path / "Übung.mid", tmp_path / "Übung.json"
    client.call("export", analysis=result, options={}, files={"out": str(out), "json": str(saved)})
    assert out.stat().st_size > 100
    assert client.call("load", path=str(saved))["result"]["analysis"]["source"]["input"] == str(mp3)
