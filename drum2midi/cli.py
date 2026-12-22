"""Command line front end. All the work happens in engine.job.transcribe."""

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

from .engine import EngineError

STAGES = {"load": "Loading audio", "separate": "Separating the drums",
          "transcribe": "Finding hits", "beats": "Tracking beats",
          "sections": "Finding sections", "write": "Writing files",
          "prepare": "Reading stems", "train": "Training", "split": "Finding songs",
          "ideas": "Writing ideas"}


def seconds(text: str) -> float:
    """'62.5', '1:02.5' or '1:01:02.5' -> seconds"""
    try:
        parts = [float(p) for p in text.split(":")]
        if not 1 <= len(parts) <= 3 or any(not 0 <= p < float("inf") for p in parts):
            raise ValueError
    except ValueError:
        raise argparse.ArgumentTypeError(
            f"'{text}' is not a time; use 1:02.5 or 62.5") from None
    total = 0.0
    for p in parts:
        total = total * 60 + p
    return total


def stem(text: str):
    label, sep, path = text.partition("=")
    if not (label and sep and path):
        raise argparse.ArgumentTypeError(f"'{text}' should look like kick=kick.wav")
    return label.strip().lower(), path


def section(text: str):
    name, sep, at = text.rpartition("=")
    if not (name.strip() and sep):
        raise argparse.ArgumentTypeError(f"'{text}' should look like \"Verse 1=0:12\"")
    return {"name": name.strip(), "time": seconds(at)}


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="drum2midi",
        description="Turn recorded drums into a MIDI file whose tempo follows the band.")
    p.add_argument("input", nargs="?", metavar="INPUT",
                   help="recording (optional with --stem, where it only helps find the beat)")
    p.add_argument("--mode", choices=["mix", "drums", "stems"],
                   help="mix: full band; drums: drums only; stems: one file per mic "
                        "(default: stems if --stem is used, otherwise mix)")
    p.add_argument("--stem", type=stem, action="append", default=[], metavar="LABEL=FILE",
                   help="kick, snare, tom1..n (high to low), hh, oh, ride or room; "
                        "repeat a label to combine mics")
    p.add_argument("--start", type=seconds, default=0.0, metavar="TIME")
    p.add_argument("--end", type=seconds, metavar="TIME")
    p.add_argument("--section", type=section, action="append", default=[],
                   metavar="NAME=TIME", help='marker, e.g. "Verse 1=0:12", in recording time')
    p.add_argument("--split-sections", action="store_true",
                   help="also write one MIDI file per section")
    p.add_argument("--auto-sections", action="store_true",
                   help="find intro, verse, chorus... and mark them")
    p.add_argument("--quantize", type=float, default=0.0, metavar="0..1",
                   help="0 keeps the feel, 1 is a hard grid (default 0)")
    p.add_argument("--grid", type=int, default=16, help="grid for --quantize (default 16)")
    p.add_argument("--fixed-tempo", action="store_true",
                   help="one steady tempo instead of the tempo map")
    p.add_argument("--shift-downbeat", type=int, default=0, metavar="N",
                   help="move bar 1 by N beats")
    p.add_argument("--tempo-smoothing", type=float, default=10.0, metavar="N",
                   help="evens out the tempo map; 0 bends it to every stroke (default 10)")
    p.add_argument("--beats-per-bar", type=int, metavar="N", help="override the detected metre")
    speed = p.add_mutually_exclusive_group()
    speed.add_argument("--half-time", action="store_true", help="halve the detected tempo")
    speed.add_argument("--double-time", action="store_true", help="double the detected tempo")
    p.add_argument("--notemap", metavar="FILE", help="YAML file with different note numbers")
    p.add_argument("--out", metavar="FILE", help="MIDI file (default: INPUT's name + .mid)")
    p.add_argument("--json", metavar="FILE", help="also write beats and hits as JSON")
    p.add_argument("--click", metavar="FILE", help="click that follows the band (.mid or .wav)")
    p.add_argument("--backing", metavar="FILE", help="the song without drums (mix mode, .wav)")
    p.add_argument("--musicxml", metavar="FILE", help="drum chart for notation software")
    p.add_argument("--model", metavar="FILE", help="weights made with 'drum2midi finetune'")
    p.epilog = ("More commands, each with its own --help: " + ", ".join(COMMANDS))
    return p


def _load(path) -> dict:
    """A song.json written by --json."""
    try:
        result = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise EngineError(f"Can't read {path}: {err}") from err
    if not isinstance(result, dict) or "analysis" not in result:
        raise EngineError(f"{path} is not a song file made with --json")
    return result


def cmd_batch(p, argv):
    """split a whole rehearsal into songs and make one MIDI file per song"""
    p.add_argument("input")
    p.add_argument("--mode", choices=["mix", "drums"], default="mix")
    p.add_argument("--out-dir", default=".")
    p.add_argument("--min-length", type=seconds, default=60.0, help="shortest song (default 60)")
    p.add_argument("--list", action="store_true", help="only show the songs")
    args = p.parse_args(argv)
    from .engine import rehearsal
    from .engine.job import transcribe
    songs = rehearsal.songs(args.input, min_length=args.min_length)
    for s in songs:
        print(f"{s['name']:8} {s['start'] // 60:3.0f}:{s['start'] % 60:04.1f} - "
              f"{s['end'] // 60:.0f}:{s['end'] % 60:04.1f}")
    if not songs:
        print("No songs found; try a shorter --min-length")
    for s in [] if args.list else songs:
        base = Path(args.out_dir) / f"{Path(args.input).stem} - {s['name']}"
        try:
            transcribe({"input": args.input, "mode": args.mode, "start": s["start"],
                        "end": s["end"], "out": f"{base}.mid", "json": f"{base}.json"}, _progress())
            print(f"Wrote   {base}.mid")
        except EngineError as err:  # one bad song shouldn't stop the rest
            print(f"{s['name']}: {err}", file=sys.stderr)


def cmd_feel(p, argv):
    """learn the drummer's timing and dynamics, or apply them to another MIDI file"""
    p.add_argument("action", choices=["learn", "apply"])
    p.add_argument("files", nargs="+", help="learn: song.json files; apply: one MIDI file")
    p.add_argument("--feel", required=True, metavar="FILE", help="the template to write or use")
    p.add_argument("--amount", type=float, default=1.0, metavar="0..1")
    p.add_argument("--out", metavar="FILE", help="apply: the new MIDI file")
    args = p.parse_args(argv)
    from .engine import feel
    if args.action == "learn":
        template = feel.measure([_load(f) for f in args.files], Path(args.feel).stem)
        Path(args.feel).write_text(json.dumps(template, indent=1), encoding="utf-8")
        print(f"Learned from {template['bars']} bars\nWrote   {args.feel}")
        return
    if len(args.files) != 1:
        p.error("apply takes one MIDI file")
    try:
        template = json.loads(Path(args.feel).read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise EngineError(f"Can't read {args.feel}: {err}") from err
    out = args.out or f"{Path(args.files[0]).stem} - {Path(args.feel).stem}.mid"
    n = feel.apply(template, args.files[0], out, args.amount)
    print(f"Moved   {n} notes\nWrote   {out}")


def cmd_library(p, argv):
    """cut a song into groove and fill clips for EZdrummer"""
    p.add_argument("song", help="song.json")
    p.add_argument("--out-dir", default="Grooves")
    args = p.parse_args(argv)
    from .engine import library
    for c in library.export(_load(args.song), args.out_dir, Path(args.song).stem):
        print(f"Wrote   {c['path']}  (bar {c['bar']}, played {c['times_played']}x)")


def cmd_variations(p, argv):
    """make new bars in the style of one of the song's grooves"""
    p.add_argument("song", help="song.json")
    p.add_argument("--groove", type=int, default=1, help="1 is the most played")
    p.add_argument("--count", type=int, default=4)
    p.add_argument("--bars", type=int, default=4)
    p.add_argument("--looseness", type=float, default=0.5, metavar="0..1")
    p.add_argument("--no-fills", action="store_true")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out-dir", default="Variations")
    args = p.parse_args(argv)
    from .engine import variations
    for path in variations.write(
            _load(args.song), args.out_dir, Path(args.song).stem, groove=args.groove - 1,
            count=args.count, length=args.bars, looseness=args.looseness,
            fills=not args.no_fills, seed=args.seed):
        print(f"Wrote   {path}")


def cmd_ideas(p, argv):
    """have an LLM write new parts from what the drummer played (Claude Code or Codex)"""
    p.add_argument("song", help="song.json, or any MIDI file with drums")
    p.add_argument("request", help='such as "a chorus that opens up and hits harder"')
    p.add_argument("--from", dest="part", metavar="SECTION",
                   help="the section to start from (default: the whole song)")
    p.add_argument("--count", type=int, default=3)
    p.add_argument("--bars", type=int, default=16)
    p.add_argument("--provider", choices=["claude", "codex"],
                   help="default: the first one installed")
    p.add_argument("--out-dir", default="Ideas")
    args = p.parse_args(argv)
    from .engine import ideas, job, midi_in
    if Path(args.song).suffix.lower() in (".mid", ".midi"):
        opened = midi_in.read(args.song)
        song = job.render(opened["analysis"], opened["options"])
    else:
        song = _load(args.song)
    part = None
    if args.part:
        sections = song["sections"]
        i = next((i for i, s in enumerate(sections)
                  if s["name"].lower() == args.part.lower()), None)
        if i is None:
            raise EngineError(f"No section '{args.part}'. This song has: "
                              f"{', '.join(s['name'] for s in sections) or 'no sections'}")
        end = sections[i + 1]["time"] if i + 1 < len(sections) else song["duration"]
        part = {"name": sections[i]["name"], "start": sections[i]["time"], "end": end}
    made = ideas.write(song, args.request, args.count, args.bars, part, args.provider, _progress())
    for i, idea in enumerate(made, 1):
        name = re.sub(r'[/\\:*?"<>|\x00-\x1f]', "-", idea["name"])
        path = Path(args.out_dir) / f"{Path(args.song).stem} - Idea {i} {name}.mid"
        ideas.save(path, idea["bars"])
        print(f"{idea['name']}: {idea['description']}\nWrote   {path}")


def cmd_compare(p, argv):
    """show where the band rushes or drags, in one take or between two"""
    p.add_argument("takes", nargs="+", help="one or two song.json files")
    args = p.parse_args(argv)
    if len(args.takes) > 2:
        p.error("compare takes one or two songs")
    from .engine import report
    songs = [_load(t) for t in args.takes]
    for path, song in zip(args.takes, songs):
        c = report.curve(song)
        print(f"{Path(path).stem}: {c['median_bpm']} BPM, wanders by {c['steadiness_bpm']}, "
              f"{c['drift_bpm']:+} from start to end")
        if len(songs) == 1:
            for s in c["sections"]:
                print(f"  {s['name']:14} {s['bpm']:6.1f}")
    if len(songs) == 2:
        both = report.compare(*songs)
        for s in both["sections"]:
            print(f"  {s['name']:14} {s['a']:6.1f} -> {s['b']:6.1f}  {s['difference']:+.1f}")
        if not both["same_length"]:
            print("  The takes have different numbers of bars, so bars may not line up.")


def cmd_finetune(p, argv):
    """teach the model this drummer's kit from close-mic stems"""
    p.add_argument("config", help="YAML: a list of songs, each with 'stems' and 'targets'")
    p.add_argument("--out", default="drummer.pth")
    p.add_argument("--epochs", type=int, default=12)
    args = p.parse_args(argv)
    import yaml
    from .engine import finetune
    try:
        songs = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as err:
        raise EngineError(f"Can't read {args.config}: {err}") from err
    if not isinstance(songs, list) or not all(isinstance(s, dict) and s.get("stems") for s in songs):
        raise EngineError(f"{args.config} should be a list of songs with 'stems' and 'targets'")
    r = finetune.train(songs, args.out, args.epochs, progress=_progress())
    for drum in r["before"]:
        print(f"{drum:6} {r['before'][drum]:.3f} -> {r['after'][drum]:.3f}")
    print(f"Wrote   {args.out}" if r["improved"] else
          "No improvement on the held-out parts, so nothing was saved")


COMMANDS = {"batch": cmd_batch, "feel": cmd_feel, "library": cmd_library,
            "variations": cmd_variations, "ideas": cmd_ideas, "compare": cmd_compare, "finetune": cmd_finetune}


def _progress():
    """Print each stage once, with the time since the start."""
    began, shown = time.perf_counter(), []

    def progress(stage, fraction=None):
        if shown[-1:] != [stage]:
            shown.append(stage)
            print(f"{time.perf_counter() - began:6.1f}s  {STAGES[stage]}", file=sys.stderr)
    return progress


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    try:
        if argv and argv[0] in COMMANDS:
            run = COMMANDS[argv[0]]
            run(argparse.ArgumentParser(prog=f"drum2midi {argv[0]}", description=run.__doc__),
                argv[1:])
            return 0
        return transcribe_command(argv)
    except EngineError as err:
        print(f"drum2midi: {err}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


def transcribe_command(argv) -> int:
    p = parser()
    args = p.parse_args(argv)
    if not args.input and not args.stem:
        p.error("give a recording or at least one --stem")
    stems = {}
    for label, path in args.stem:
        stems.setdefault(label, []).append(path)
    job = {
        "input": args.input, "stems": stems, "mode": args.mode,
        "start": args.start, "end": args.end, "quantize": args.quantize, "grid": args.grid,
        "fixed_tempo": args.fixed_tempo, "shift_downbeat": args.shift_downbeat,
        "half_time": args.half_time, "double_time": args.double_time,
        "sections": args.section, "split_sections": args.split_sections,
        "notemap": args.notemap, "json": args.json, "auto_sections": args.auto_sections,
        "smoothing": args.tempo_smoothing, "beats_per_bar": args.beats_per_bar, "model": args.model,
        "backing": args.backing, "musicxml": args.musicxml,
        "out": args.out or (Path(args.input).stem if args.input else "drums") + ".mid",
    }

    if args.click:
        job["click_wav" if args.click.lower().endswith(".wav") else "click_midi"] = args.click

    began = time.perf_counter()
    from .engine.job import transcribe
    result = transcribe(job, _progress())
    took = time.perf_counter() - began
    counts = Counter(h["class"] for h in result["hits"])
    bpms = [b["bpm"] for b in result["beats"]]
    print(f"{took:6.1f}s  Done: {result['duration']:.1f}s of audio", file=sys.stderr)
    print(f"Tempo   {result['median_bpm']:.1f} BPM median, {min(bpms):.1f}-{max(bpms):.1f}, "
          f"{result['beats_per_bar']}/4, beats from {result['beat_source']}")
    print("Hits    " + (", ".join(f"{n} {c}" for c, n in counts.most_common()) or "none"))
    if args.auto_sections:
        print("Parts   " + ", ".join(f"{s['name']} {s['time']:.0f}s" for s in result["sections"]))
    for paths in result["outputs"].values():
        for path in [paths] if isinstance(paths, str) else paths or []:
            print(f"Wrote   {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
