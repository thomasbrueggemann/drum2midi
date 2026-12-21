import subprocess

import mido
import imageio_ffmpeg
import numpy as np
import pytest

from drum2midi.engine import EngineError, bars, feel, finetune, job, library, notation
from drum2midi.engine import rehearsal, report, structure, variations


def song(bar_count=16, fill_bars=(8,), late_snare=0.0, seed=0):
    """A rock beat at 120 BPM with a tom fill, as `render` returns it."""
    rng = np.random.default_rng(seed)
    beats = [{"time": 1 + i * 0.5, "beat": i % 4 + 1} for i in range(bar_count * 4 + 1)]
    hits = []
    for b in range(bar_count):
        at = 1 + b * 2
        if b + 1 in fill_bars:
            hits += [(at + i * 0.125, "tom_mid" if i > 7 else "snare", 100) for i in range(16)]
            continue
        hits += [(at, "kick", 110), (at + 1, "kick", 105)]
        hits += [(at + 0.5 + late_snare, "snare", 115), (at + 1.5 + late_snare, "snare", 112)]
        hits += [(at + i * 0.25, "hihat", 90 if i % 2 == 0 else 55) for i in range(8)]
        if rng.random() < 0.5:
            hits.append((at + 0.875, "snare", 25))
    analysis = {
        "source": {"input": "x", "stems": {}, "mode": "drums", "start": 0.0, "end": None,
                   "model": None, "workdir": None},
        "duration": 2.0 + bar_count * 2, "beat_source": "drums", "files": {}, "beats": beats,
        "hits": [{"time": t, "class": c, "velocity": v} for t, c, v in sorted(hits)]}
    return job.render(analysis, {"sections": [{"name": "Verse", "time": 1}]})


def test_bars_hold_every_hit_once():
    cut = bars.cut(song())
    assert len(cut) == 16
    assert sum(len(b.hits) for b in cut) == len(song()["hits"])
    assert ("snare", 4) in cut[0].pattern


def test_library_separates_groove_from_fill():
    found = library.find(song())
    assert len(found["grooves"][0]["bars"]) == 15
    assert [b.index for b in found["fills"]] == [8]


def test_feel_is_measured_and_applied(tmp_path):
    template = feel.measure([song(late_snare=0.02)])
    assert template["classes"]["snare"]["4"]["offset_ms"] == pytest.approx(20, abs=1.5)
    assert abs(template["classes"]["kick"]["0"]["offset_ms"]) < 1.5

    straight = mido.MidiFile(ticks_per_beat=960)
    track = mido.MidiTrack()
    straight.tracks.append(track)
    for _ in range(16):  # a stiff snare on every second beat
        track.append(mido.Message("note_on", channel=9, note=38, velocity=100, time=960))
        track.append(mido.Message("note_off", channel=9, note=38, velocity=0, time=120))
        track.append(mido.MetaMessage("text", text="x", time=840))
    straight.save(tmp_path / "in.mid")
    assert feel.apply(template, tmp_path / "in.mid", tmp_path / "out.mid") == 16
    now, starts = 0.0, []
    for msg in mido.MidiFile(tmp_path / "out.mid"):
        now += msg.time
        if msg.type == "note_on" and msg.velocity:
            starts.append(now)
    late = np.array(starts) - (0.5 + np.arange(16))
    assert late.mean() == pytest.approx(0.02, abs=0.003)

    feel.apply(template, tmp_path / "in.mid", tmp_path / "same.mid", amount=0)
    assert [m.time for m in mido.MidiFile(tmp_path / "same.mid").tracks[0]] == \
        [m.time for m in straight.tracks[0]] + [0]
    with pytest.raises(EngineError):
        feel.check({"type": "other"})


def test_variations_keep_the_backbone():
    clips = variations.make(song(), count=5, length=4, looseness=1.0)
    for clip in clips:
        for bar in clip[:-1]:
            assert {("kick", 0), ("snare", 4), ("kick", 8), ("snare", 12)} <= bar.pattern
        assert any(c == "tom_mid" for c, _ in clip[-1].pattern)
    assert len({frozenset(b.pattern for b in c) for c in clips}) > 1  # ghost notes differ


def test_tempo_report():
    one = report.curve(song())
    assert one["median_bpm"] == pytest.approx(120, abs=0.05)
    both = report.compare(song(), song())
    assert set(both["difference_bpm"]) == {0} and both["sections"][0]["difference"] == 0


def test_chart_measures_add_up():
    root = notation.build(song())
    measures = root.findall("part/measure")
    for m in measures:
        beats = None
        length = sum(int(n.findtext("duration")) for n in m.findall("note")
                     if n.find("chord") is None)
        beats = m.findtext("attributes/time/beats") or beats
        assert length % notation.DIV == 0
        if m is not measures[0]:
            assert length == 4 * notation.DIV
    assert any(d.findtext("direction-type/rehearsal") == "Verse" for d in root.iter("direction"))
    assert any(n.get("parentheses") for n in root.iter("notehead"))


def test_chart_triplets_only_on_clear_evidence():
    assert notation._snap([0, 160, 320]) == [0, 4, 8]
    assert notation._snap([0, 118, 245, 362]) == [0, 3, 6, 9]
    assert notation._snap([0, 250]) == [0, 6]


def test_rehearsal_split():
    talk, loud = np.full(60, -45.0), np.full(400, -10.0)
    found = rehearsal._songs(np.r_[talk, loud, talk, np.full(20, -10.0), talk, loud, talk], 60, 4)
    assert len(found) == 2
    assert found[0]["start"] == 28 and found[0]["end"] == 234
    long = np.r_[np.full(700, -10.0), np.full(12, -24.0), np.full(700, -10.0), talk, talk]
    assert len(rehearsal._songs(long, 60, 4)) == 2


def test_sections_find_a_repeating_form():
    sr, bar = 44100, 2.0
    t = np.arange(int(bar * sr)) / sr

    def part(freqs, level):
        return np.tile(level * sum(np.sin(2 * np.pi * f * t) for f in freqs), 8)
    quiet, loud = part((220, 262, 330), 0.05), part((196, 294, 392, 1568, 3136), 0.25)
    y = np.concatenate([quiet, loud, quiet, loud]).astype(np.float32)
    found = structure.sections(y, list(np.arange(32) * bar))
    assert [s["time"] for s in found] == [0, 16, 32, 48]
    assert [s["name"] for s in found] == ["Verse 1", "Chorus 1", "Verse 2", "Chorus 2"]


def test_matching_pairs_each_hit_once():
    assert finetune.matches([1, 1.01, 2], [1.0, 2.02, 3]) == 2


def test_compressed_recording_plays_the_decoded_samples(tmp_path):
    # A web view can get an MP3's length wrong, so the UI plays what the engine decoded.
    from drum2midi.engine import io, preview
    wav, mp3 = tmp_path / "a.wav", tmp_path / "a.mp3"
    io.save(wav, np.random.default_rng(0).uniform(-0.3, 0.3, (2, io.SR * 3)).astype(np.float32))
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-i", str(wav), str(mp3)], check=True)
    work = tmp_path / "work"
    work.mkdir()
    opened = preview.open_recording(mp3, work)
    assert opened["audio"].endswith("decoded.wav")
    played = io.load(opened["audio"])
    assert played.shape[1] / io.SR == pytest.approx(opened["duration"], abs=1e-6)
    assert np.abs(played - io.load(mp3)).max() < 1e-4  # 16-bit copy of the same samples
    assert preview.open_recording(wav, work)["audio"] == str(wav)
