"""JSON-RPC 2.0 over stdin/stdout, one message per line, for the desktop app.

Requests run in child processes: "heavy" ones one at a time, quick ones in a
second child, so edits stay instant during an analysis. `cancel` stops the
heavy child for real instead of waiting for a model to finish.

Notifications sent while a request runs:
  {"method": "progress", "params": {"id", "stage", "fraction"}}
"""

import hashlib
import json
import multiprocessing as mp
import os
import shutil
import signal
import subprocess
import sys
import threading
from pathlib import Path
from queue import Queue

CANCELLED, ENGINE_ERROR, INTERNAL = -32800, -32000, -32603
_KEEP_WORKDIRS = 6


def cache_dir() -> Path:
    if os.environ.get("DRUM2MIDI_CACHE"):
        return Path(os.environ["DRUM2MIDI_CACHE"])
    if sys.platform == "darwin":
        return Path.home() / "Library/Caches/drum2midi"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "drum2midi"
    return Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "drum2midi"


def _workdir(key) -> Path:
    """A folder for one recording's generated audio; old ones are cleaned up."""
    work = cache_dir() / "work"
    name = hashlib.sha1(json.dumps(key, sort_keys=True).encode()).hexdigest()[:16]
    (work / name).mkdir(parents=True, exist_ok=True)
    os.utime(work / name)
    for old in sorted(work.iterdir(), key=lambda p: -p.stat().st_mtime)[_KEEP_WORKDIRS:]:
        shutil.rmtree(old, ignore_errors=True)
    return work / name


# --- methods. Each gets its params and a progress callback.

def _hello(p, progress):
    # Also loads what edits need, so calling this at launch makes the first one fast.
    from .engine import click, feel, ideas, job, library, notation, report, variations  # noqa: F401
    return {"name": "drum2midi", "protocol": 1}


def _open(p, progress):
    from .engine import preview
    if p.get("stems"):
        return preview.open_stems(p["stems"], _workdir(p["stems"]))
    path = Path(p["input"])
    # A changed file gets a fresh decoded copy.
    stat = path.stat() if path.is_file() else None
    key = {"input": str(path.resolve()), "size": stat and stat.st_size, "mtime": stat and stat.st_mtime}
    return preview.open_recording(path, _workdir(key) if stat else None)


def _analyze(p, progress):
    from .engine import job
    source = dict(p["source"])
    source["workdir"] = str(_workdir(source))
    return job.analyze(source, progress)


def _sections(p, progress):
    from .engine import job
    progress("sections")
    return job.find_sections(p["analysis"], p.get("options"))


def _songs(p, progress):
    from .engine import rehearsal
    progress("split")
    return rehearsal.songs(p["input"])


def _finetune(p, progress):
    from .engine import finetune
    return finetune.train(p["songs"], p["out"], p.get("epochs", 12), progress=progress)


def _transcribe(p, progress):
    from .engine import job
    return job.transcribe(p, progress)["outputs"]


def _render(p, progress):
    from .engine import job
    result = job.render(p["analysis"], p.get("options"))
    del result["analysis"]  # the caller just sent it
    return result


def _export(p, progress):
    from .engine import job
    return job.export(job.render(p["analysis"], p.get("options")), p["files"])


def _load(p, progress):
    from .engine import EngineError, job
    try:
        saved = json.loads(Path(p["path"]).read_text(encoding="utf-8"))
        analysis, options = saved["analysis"], saved["options"]
        job.render(analysis, options)
    except (OSError, ValueError, KeyError, TypeError) as err:
        raise EngineError(f"{Path(p['path']).name} is not a drum2midi song file") from err
    analysis["files"] = {k: f for k, f in analysis["files"].items() if Path(f).is_file()}
    return {"analysis": analysis, "options": options}


def _song(p):
    from .engine import job
    return job.render(p["analysis"], p.get("options"))


def _grooves(p, progress):
    from .engine import library
    found = library.find(_song(p))
    show = lambda b: {"bar": b.index, "time": b.time, "bpm": round(b.bpm, 1), "beats": b.beats,
                      "hits": [[h["class"], h["step"], h["velocity"]] for h in b.hits]}
    return {"grooves": [{**show(g["best"]), "times_played": len(g["bars"])}
                        for g in found["grooves"]],
            "fills": [show(b) for b in found["fills"]]}


def _library(p, progress):
    from .engine import library, midi
    return library.export(_song(p), p["folder"], p["song"],
                          midi.load_notemap((p.get("options") or {}).get("notemap")))


def _variations(p, progress):
    from .engine import midi, variations
    settings = {k: p[k] for k in ("groove", "count", "length", "looseness", "fills", "seed") if k in p}
    result = _song(p)
    if p.get("folder"):
        notemap = midi.load_notemap((p.get("options") or {}).get("notemap"))
        return variations.write(result, p["folder"], p["song"], notemap, **settings)
    return [_show_clip(clip) for clip in variations.make(result, **settings)]


def _show_clip(clip):
    return [{"beats": b.beats, "bpm": round(b.bpm, 1),
             "hits": [[h["class"], h["step"], h["velocity"], h["offset"]] for h in b.hits]}
            for b in clip]


def _open_midi(p, progress):
    from .engine import midi_in
    return midi_in.read(p["path"])


def _providers(p, progress):
    from .engine import llm
    return llm.available()


def _ideas(p, progress):
    from .engine import ideas
    settings = {k: p[k] for k in ("count", "length", "part", "provider") if k in p}
    return [{**idea, "bars": _show_clip(idea["bars"])}
            for idea in ideas.write(_song(p), p["request"], progress=progress, **settings)]


def _save_idea(p, progress):
    from .engine import ideas, midi
    from .engine.bars import Bar
    clip = [Bar(i, 0, b["beats"], 0, b["bpm"],
                [dict(zip(("class", "step", "velocity", "offset"), h)) for h in b["hits"]])
            for i, b in enumerate(p["bars"], 1)]
    ideas.save(p["out"], clip, midi.load_notemap(p.get("notemap")))
    return {"out": p["out"]}


def _kit(p, progress):
    from .engine import kit
    source = p["analysis"]["source"]
    folder = Path(source.get("workdir") or "")
    if folder.parent != cache_dir() / "work" or not folder.is_dir():
        # A song file from elsewhere doesn't get to say where to write.
        folder = _workdir({k: v for k, v in source.items() if k != "workdir"})
    return kit.cut(p["analysis"], folder)


def _report(p, progress):
    from .engine import report
    if p.get("other"):
        other = _load({"path": p["other"]}, progress)
        return report.compare(_song(p), _song(other))
    return report.curve(_song(p))


def _feel(p, progress):
    from .engine import feel
    template = feel.measure([_song(p)], p.get("name", "Feel"))
    if p.get("out"):
        Path(p["out"]).write_text(json.dumps(template, indent=1), encoding="utf-8")
    return template


def _apply_feel(p, progress):
    from .engine import EngineError, feel
    template = p.get("template")
    if not template:
        try:
            template = json.loads(Path(p["feel"]).read_text(encoding="utf-8"))
        except (OSError, ValueError) as err:
            raise EngineError(f"Can't read {p['feel']}") from err
    return {"changed": feel.apply(template, p["input"], p["out"], p.get("amount", 1.0)),
            "out": p["out"]}


HEAVY = {"open": _open, "analyze": _analyze, "sections": _sections, "songs": _songs,
         "finetune": _finetune, "transcribe": _transcribe, "ideas": _ideas, "kit": _kit}
LIGHT = {"hello": _hello, "render": _render, "export": _export, "load": _load,
         "grooves": _grooves, "library": _library, "variations": _variations,
         "report": _report, "feel": _feel, "apply_feel": _apply_feel,
         "providers": _providers, "save_idea": _save_idea, "open_midi": _open_midi}


# --- processes

def _work(pipe, methods):
    """Child process: run one request at a time."""
    if sys.platform != "win32":
        os.setpgid(0, 0)  # so that _kill reaches the programs started from here
    if sys.stderr is None:  # a Windows app without a console has no output at all
        sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")
    else:
        os.dup2(2, 1)  # anything a library prints must not end up in the protocol
    while True:
        try:
            request_id, method, params = pipe.recv()
        except (EOFError, KeyboardInterrupt):
            return

        def progress(stage, fraction=None):
            pipe.send(("progress", request_id, {"stage": stage, "fraction": fraction}))
        try:
            pipe.send(("result", request_id, methods[method](params, progress)))
        except Exception as err:
            from .engine import EngineError
            expected = isinstance(err, EngineError)
            if not expected:
                import traceback
                traceback.print_exc()
            message = str(err) if expected else f"Something went wrong: {type(err).__name__}: {err}"
            pipe.send(("error", request_id, (ENGINE_ERROR if expected else INTERNAL, message)))


def _kill(process):
    """Stop a worker and what it started: an LLM's command line would carry on alone."""
    if not process.is_alive():
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass  # it has only just started and has no group yet
    process.kill()


class _Worker:
    """A child process with a queue in front of it."""

    def __init__(self, methods, send):
        self.methods, self.send = methods, send
        self.queue, self.lock = Queue(), threading.Lock()
        self.process = self.current = None
        self.dropped = set()
        self.killed = False
        threading.Thread(target=self._run, daemon=True).start()

    def submit(self, request):
        self.queue.put(request)

    def cancel(self, request_id) -> bool:
        with self.lock:
            if self.current == request_id:
                self.killed = True
                _kill(self.process)
                return True
            if any(r[0] == request_id for r in list(self.queue.queue)):
                self.dropped.add(request_id)
                return True
            return False

    def stop(self):
        if self.process:
            _kill(self.process)

    def _start(self):
        self.pipe, child = mp.get_context("spawn").Pipe()
        self.process = mp.get_context("spawn").Process(
            target=_work, args=(child, self.methods), daemon=True)
        self.process.start()
        child.close()

    def _run(self):
        while True:
            request = self.queue.get()
            request_id = request[0]
            with self.lock:
                if request_id in self.dropped:
                    self.dropped.discard(request_id)
                    self.send(_error(request_id, CANCELLED, "Cancelled"))
                    continue
                if not self.process or not self.process.is_alive():
                    self._start()
                self.current = request_id
                self.killed = False
            self.send(self._answer(request))

    def _answer(self, request):
        request_id = request[0]
        try:
            self.pipe.send(request)
            while True:
                kind, _, body = self.pipe.recv()
                if kind == "progress":
                    self.send({"jsonrpc": "2.0", "method": "progress",
                               "params": {"id": request_id, **body}})
                    continue
                with self.lock:
                    self.current = None
                if kind == "result":
                    return {"jsonrpc": "2.0", "id": request_id, "result": body}
                return _error(request_id, *body)
        except (EOFError, OSError):
            with self.lock:
                self.current = None
                self.process.join()
                killed = self.killed
                self.process = None
            if killed:
                return _error(request_id, CANCELLED, "Cancelled")
            return _error(request_id, INTERNAL, "The engine stopped unexpectedly")


def _error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def serve(lines, write):
    """Handle requests from an iterable of lines until it ends."""
    lock = threading.Lock()

    def send(message):
        with lock:
            write(json.dumps(message, ensure_ascii=False) + "\n")

    heavy, light = _Worker(HEAVY, send), _Worker(LIGHT, send)
    try:
        for line in lines:
            if not line.strip():
                continue
            try:
                request = json.loads(line)
                method, request_id = request["method"], request.get("id")
                params = request.get("params") or {}
            except (ValueError, KeyError, TypeError, AttributeError):
                send(_error(None, -32700, "Not a JSON-RPC request"))
                continue
            if method == "cancel":
                done = heavy.cancel(params.get("id")) or light.cancel(params.get("id"))
                send({"jsonrpc": "2.0", "id": request_id, "result": done})
            elif method in HEAVY:
                heavy.submit((request_id, method, params))
            elif method in LIGHT:
                light.submit((request_id, method, params))
            else:
                send(_error(request_id, -32601, f"Unknown method '{method}'"))
    finally:
        heavy.stop()
        light.stop()


def main():
    mp.freeze_support()
    # Workers inherit stdin, and on Windows a new one hangs if it gets a pipe this
    # process is waiting on. So read from a private copy and give them an empty one.
    requests = os.fdopen(os.dup(0), encoding="utf-8")
    empty = os.open(os.devnull, os.O_RDONLY)
    os.dup2(empty, 0)
    os.close(empty)
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")

    def write(text):
        sys.stdout.write(text)
        sys.stdout.flush()
    serve(requests, write)


if __name__ == "__main__":
    main()
