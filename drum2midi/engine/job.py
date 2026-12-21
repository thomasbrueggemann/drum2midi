"""The entry points: plain dicts in, plain dicts out."""

import json
import re
import shutil
import tempfile
from pathlib import Path

import numpy as np

from . import EngineError, beats, io, midi, separate, tempo_map
from . import transcribe as detect
from .tempo_map import PPQ

MODES = ("mix", "drums", "stems")
_STEM_LABEL = re.compile(r"kick|snare|tom\d*|hh|oh|ride|room")
_UNSTABLE = 0.10
SOURCE = {"input": None, "stems": {}, "mode": None, "start": 0.0, "end": None,
          "model": None, "workdir": None}
RENDER = {"quantize": 0.0, "grid": 16, "fixed_tempo": False, "beats_per_bar": None,
          "smoothing": 10.0,
          "shift_downbeat": 0, "half_time": False, "double_time": False,
          "sections": [], "notemap": None}
OUTPUT = {"out": None, "json": None, "split_sections": False, "auto_sections": False,
          "click_midi": None, "click_wav": None, "backing": None, "musicxml": None}
DEFAULTS = {**SOURCE, **RENDER, **OUTPUT}


def transcribe(job: dict, progress=None) -> dict:
    """Run a whole job and write its files: analyze, render, export.

    job:
      input            path of the recording (optional in stems mode)
      stems            label -> path, or list of paths for several mics on one drum
      mode             "mix", "drums" or "stems"
      start, end       range in seconds of the recording
      model            path of fine-tuned ADTOF weights
      workdir          folder that keeps the separated drums and backing track

      quantize, grid   strength 0..1 and grid (16 = sixteenth notes)
      smoothing        how much to even out the tempo map; 0 follows every stroke
      beats_per_bar    overrides the detected metre
      fixed_tempo, shift_downbeat, half_time, double_time
      sections         [{"name", "time"}], time in seconds of the recording
      notemap          path of a YAML file that replaces notes

      out, json        MIDI and JSON paths; only `out` is required
      auto_sections    find the sections instead of taking them from `sections`
      split_sections   also write one MIDI file per section
      click_midi, click_wav, backing, musicxml   optional extra files

    `progress`, if given, is called with (stage, fraction or None).
    """
    unknown = set(job) - set(DEFAULTS)
    if unknown:
        raise EngineError(f"Unknown job options: {', '.join(sorted(unknown))}")
    job = {**DEFAULTS, **job}
    if not job["out"]:
        raise EngineError("No output path given")
    if job["split_sections"] and not (job["sections"] or job["auto_sections"]):
        raise EngineError("Splitting needs at least one section")
    _check_render(job)
    report = progress or (lambda stage, fraction=None: None)

    with tempfile.TemporaryDirectory() as scratch:
        source = {k: job[k] for k in SOURCE}
        if job["backing"] and not job["workdir"]:
            source["workdir"] = scratch
        analysis = analyze(source, progress)
        options = {k: job[k] for k in RENDER}
        if job["auto_sections"]:
            report("sections")
            options["sections"] = find_sections(analysis, options)
        report("write")
        result = render(analysis, options)
        result["outputs"] = export(result, {k: job[k] for k in OUTPUT if k != "auto_sections"})
    if job["json"]:
        _write_json(job["json"], result)
    return result


def analyze(source: dict, progress=None) -> dict:
    """The slow part: audio -> hits and beats, before any correction.

    The returned dict is all `render` needs, so edits never touch audio again.
    """
    source = _check_source(source)
    report = progress or (lambda stage, fraction=None: None)
    report("load")
    hits, times, numbers, beat_source, duration, files = _listen(source, report)
    return {
        "source": {**source, "workdir": source["workdir"] and str(source["workdir"])},
        "duration": duration,
        "beat_source": beat_source,
        "files": files,
        "beats": [{"time": round(float(t), 5), "beat": int(n)} for t, n in zip(times, numbers)],
        "hits": [{"time": round(float(h.time), 5), "class": h.cls, "velocity": v}
                 for h, v in zip(hits, detect.velocities(hits))],
    }


def find_sections(analysis: dict, options: dict | None = None) -> list:
    """Named sections, in recording time, ready to use as the `sections` option."""
    from . import structure

    source = analysis["source"]
    start = source["start"]
    if source["input"]:
        audio = io.mono(io.load(source["input"], start, source["end"]))
    else:
        paths = [p for v in source["stems"].values() for p in ([v] if isinstance(v, str) else v)]
        audio = io.mix([io.normalize(io.mono(io.load(p, start, source["end"]))) for p in paths])
    plain = render(analysis, {**(options or {}), "sections": []})
    return [{"name": s["name"], "time": s["time"] + start}
            for s in structure.sections(audio, plain["downbeats"])]


def render(analysis: dict, options: dict | None = None) -> dict:
    """The fast part: apply corrections and place everything on the tempo map."""
    unknown = set(options or {}) - set(RENDER)
    if unknown:
        raise EngineError(f"Unknown render options: {', '.join(sorted(unknown))}")
    opts = {**RENDER, **(options or {})}
    _check_render(opts)
    notemap = midi.load_notemap(opts["notemap"])
    times, numbers = beats.fix(
        beats.smooth([b["time"] for b in analysis["beats"]], opts["smoothing"]),
        [b["beat"] for b in analysis["beats"]],
        opts["shift_downbeat"], opts["half_time"], opts["double_time"], opts["beats_per_bar"])
    tmap = tempo_map.build(times, numbers)
    duration = analysis["duration"]
    start = analysis["source"]["start"]

    if opts["fixed_tempo"]:
        tempos = [(0, round(60e6 / tmap.median_bpm))]
    else:
        tempos = tmap.tempo_events()
    return {
        "source": analysis["source"],
        "options": opts,
        "range": {"start": start, "end": start + duration},
        "duration": duration,
        "ppq": PPQ,
        "beat_source": analysis["beat_source"],
        "beats_per_bar": tmap.beats_per_bar,
        "median_bpm": round(tmap.median_bpm, 3),
        "end_tick": int(np.ceil(tmap.seconds_to_ticks(duration)[0])),
        "tempos": [{"tick": t, "us_per_beat": us} for t, us in tempos],
        "time_signatures": [
            {"tick": t, "numerator": n, "denominator": d}
            for t, n, d in tmap.time_signatures],
        "beats": [
            {"time": round(float(t), 5), "tick": int(k), "beat": int(n), "bpm": round(float(b), 3)}
            for t, k, n, b in zip(tmap.beat_times, tmap.beat_ticks,
                                  tmap.beat_numbers, tmap.beat_bpms)],
        "downbeats": [round(float(t), 5) for t in tmap.beat_times[tmap.beat_numbers == 1]],
        "sections": _place_sections(opts["sections"], start, tmap, duration),
        "hits": _place_hits(analysis["hits"], tmap, notemap, opts),
        # Kept so a saved project can be reopened and edited without new analysis.
        "analysis": analysis,
    }


def export(result: dict, files: dict) -> dict:
    """Write whichever files are asked for. Returns the paths written."""
    from . import click, notation

    tempos = [(t["tick"], t["us_per_beat"]) for t in result["tempos"]]
    signatures = [(s["tick"], s["numerator"], s["denominator"])
                  for s in result["time_signatures"]]
    written = {"midi": None, "json": None, "sections": []}
    if files.get("out"):
        midi.write(files["out"], result["hits"], tempos, signatures,
                   result["sections"], result["end_tick"])
        written["midi"] = str(files["out"])
    if files.get("split_sections") and files.get("out"):
        written["sections"] = _write_sections(
            files["out"], result["hits"], tempos, signatures,
            result["sections"], result["end_tick"])
    if files.get("click_midi"):
        click.write_midi(files["click_midi"], result)
        written["click_midi"] = str(files["click_midi"])
    if files.get("click_wav"):
        click.write_wav(files["click_wav"], result)
        written["click_wav"] = str(files["click_wav"])
    if files.get("backing"):
        made = result["analysis"]["files"].get("backing")
        if not made or not Path(made).is_file():
            raise EngineError("A drumless backing track needs a full band mix as input")
        Path(files["backing"]).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(made, files["backing"])
        written["backing"] = str(files["backing"])
    if files.get("musicxml"):
        notation.write(files["musicxml"], result)
        written["musicxml"] = str(files["musicxml"])
    if files.get("json"):
        written["json"] = str(files["json"])
        _write_json(files["json"], {**result, "outputs": written})
    return written


def _write_json(path, result):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")


def _check_source(source: dict) -> dict:
    unknown = set(source) - set(SOURCE)
    if unknown:
        raise EngineError(f"Unknown source options: {', '.join(sorted(unknown))}")
    job = {**SOURCE, **source}
    job["mode"] = job["mode"] or ("stems" if job["stems"] else "mix")
    if job["mode"] not in MODES:
        raise EngineError(f"Mode must be one of: {', '.join(MODES)}")
    if job["mode"] == "stems":
        if not job["stems"]:
            raise EngineError("Stems mode needs at least one stem")
        for label in job["stems"]:
            if not _STEM_LABEL.fullmatch(label):
                raise EngineError(f"Unknown stem label '{label}'. "
                                  "Use kick, snare, tom1..n, hh, oh, ride or room")
        if set(job["stems"]) == {"room"}:
            raise EngineError("A room mic is only used for beat tracking; "
                              "add a close mic or overheads")
    elif job["stems"]:
        raise EngineError("Stems can only be used in stems mode")
    elif not job["input"]:
        raise EngineError("No input recording given")
    if job["start"] < 0 or (job["end"] is not None and job["end"] <= job["start"]):
        raise EngineError("The end of the range must come after its start")
    return job


def _check_render(job: dict):
    if not 0 <= job["quantize"] <= 1:
        raise EngineError("Quantize strength must be between 0 and 1")
    if job["grid"] < 1:
        raise EngineError("Grid must be a positive number such as 8, 16 or 24")
    if job["smoothing"] < 0:
        raise EngineError("Tempo smoothing can't be negative")
    if job["beats_per_bar"] is not None and not 1 <= job["beats_per_bar"] <= 16:
        raise EngineError("Beats per bar must be between 1 and 16")


def _listen(job, report):
    """Everything that needs audio: hits, beats and where the beats came from."""
    start, end = job["start"], job["end"]
    files = {}
    if job["mode"] == "stems":
        stems = {}
        for label, paths in job["stems"].items():
            paths = [paths] if isinstance(paths, (str, Path)) else paths
            stems[label] = io.combine_mics([io.mono(io.load(p, start, end)) for p in paths])
        report("transcribe")
        hits = detect.from_stems(stems, job["model"])
        if "room" in stems:
            sources = [("room", stems["room"])]
        else:
            sources = [("stems", io.mix([io.normalize(s) for s in stems.values()]))]
        if job["input"]:
            sources.append(("input", io.mono(io.load(job["input"], start, end))))
        duration = max(len(s) for s in stems.values()) / io.SR
    else:
        audio = io.load(job["input"], start, end)
        duration = audio.shape[1] / io.SR
        drums = audio
        if job["mode"] == "mix":
            report("separate", 0.0)
            drums, rest = separate.split(audio, lambda f: report("separate", f))
            if job["workdir"]:
                files = {"drums": io.save(Path(job["workdir"]) / "drums.wav", drums),
                         "backing": io.save(Path(job["workdir"]) / "backing.wav", rest)}
        report("transcribe")
        hits = detect.from_model(io.mono(drums), job["model"])
        sources = [("drums", io.mono(drums))]
        if job["mode"] == "mix":
            sources.append(("mix", io.mono(audio)))

    report("beats")
    best = None
    for name, signal in sources:
        times, numbers = beats.track(signal)
        score = beats.instability(times)
        if best is None or score < best[0]:
            best = (score, times, numbers, name)
        if score <= _UNSTABLE:
            break
    _, times, numbers, name = best
    if len(times) < 2:
        raise EngineError("No steady beat found in this range; try a longer one")
    times = beats.center(times, [h.time for h in hits if h.cls in ("kick", "snare")])
    return hits, times, numbers, name, duration, files


def _place_hits(hits, tmap, notemap, opts):
    ticks = tmap.seconds_to_ticks([h["time"] for h in hits]) if hits else np.empty(0)
    if opts["quantize"]:
        ticks = tempo_map.quantize(ticks, opts["quantize"], opts["grid"],
                                   origin=int(tmap.beat_ticks[0]))
    placed = {}
    for hit, tick in zip(hits, ticks):
        if hit["class"] not in notemap:
            raise EngineError(f"Unknown drum '{hit['class']}'")
        note, tick = notemap[hit["class"]], max(int(round(tick)), 0)
        velocity = int(np.clip(hit["velocity"], 1, 127))
        entry = {"time": hit["time"], "tick": tick, "class": hit["class"],
                 "note": note, "velocity": velocity}
        # Quantizing can put two hits on one spot; a drum can only sound once.
        same = placed.get((tick, note))
        if same is None or velocity > same["velocity"]:
            placed[tick, note] = entry
    return sorted(placed.values(), key=lambda h: (h["tick"], h["note"]))


def _place_sections(wanted, start, tmap, duration):
    """Section starts as ticks in the output, pulled onto the nearest bar line.

    Times are typed by ear, so one within a beat of a bar line means that bar.
    """
    downbeats = tmap.beat_ticks[tmap.beat_numbers == 1]
    sections = []
    for s in sorted(wanted, key=lambda s: s["time"]):
        time = s["time"] - start
        if time >= duration:
            continue
        if time <= 0:
            tick = 0
            # Only the section already playing when the range starts counts.
            sections = []
        else:
            tick = int(round(tmap.seconds_to_ticks(time)[0]))
            if len(downbeats):
                nearest = int(downbeats[np.argmin(np.abs(downbeats - tick))])
                if abs(nearest - tick) <= PPQ:
                    tick = nearest
        sections.append({"name": s["name"], "tick": tick,
                         "time": round(float(tmap.ticks_to_seconds(tick)[0]), 5)})
    return sections


def _write_sections(out, hits, tempos, signatures, sections, end_tick):
    """One file per section, with its notes at their place in the song.

    Every file keeps the whole tempo map, so all of them line up when dropped
    at the same spot. A note played slightly early stays with the bar it leads.
    """
    early = PPQ // 8
    starts = [max(s["tick"] - early, 0) for s in sections]
    ends = [*starts[1:], None]
    paths = []
    for i, (section, lo, hi) in enumerate(zip(sections, starts, ends), 1):
        inside = [h for h in hits if h["tick"] >= lo and (hi is None or h["tick"] < hi)]
        name = re.sub(r'[/\\:*?"<>|\x00-\x1f]', "-", section["name"])
        path = Path(out).parent / f"{i:02d} {name}.mid"
        stop = end_tick if hi is None else sections[i]["tick"]
        midi.write(path, inside, [t for t in tempos if t[0] < stop],
                   [t for t in signatures if t[0] < stop], [section], stop)
        paths.append(str(path))
    return paths
