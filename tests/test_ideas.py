"""LLM-written parts, with a stand-in for the Claude Code and Codex command lines."""

import json
import os
import sys
import time

import mido
import pytest

from drum2midi.engine import EngineError, bars, ideas, llm
from test_extras import song
from test_sidecar import Client, analysis  # noqa: F401  (a fixture)

posix_only = pytest.mark.skipif(sys.platform == "win32", reason="the stand-in is a script")
BEAT = {"id": "A", "rows": [{"drum": "kick", "steps": "X.......x......."},
                            {"drum": "snare", "steps": "....x..g....X..."},
                            {"drum": "hihat_open", "steps": "x...x...x...x..."}]}


def idea(bar_count=4, **change):
    return {"name": "Wide open", "description": "Open hats.", "patterns": [BEAT],
            "order": ["A"] * bar_count, **change}


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Installs a program that notes how it was called and gives the answer it's told to."""
    folder = tmp_path / "bin"
    folder.mkdir()
    monkeypatch.setattr(llm, "_folders", lambda: [])
    monkeypatch.setenv("PATH", str(folder))

    def install(name, body):
        path = folder / name
        path.write_text(f"#!{sys.executable}\nimport json, os, sys, time\n"
                        f"seen = {str(tmp_path / 'seen.json')!r}\n"
                        "json.dump({'args': sys.argv[1:], 'input': sys.stdin.read(), 'pid': os.getpid(),"
                        " 'key': os.environ.get('ANTHROPIC_API_KEY'), 'cwd': os.getcwd()}, open(seen, 'w'))\n"
                        + body)
        path.chmod(0o755)
        return tmp_path / "seen.json"
    return install


def answers(monkeypatch, *made):
    asked = {}

    def ask(system, prompt, schema, provider=None):
        asked.update(prompt=prompt, schema=schema)
        return {"ideas": list(made)}
    monkeypatch.setattr(llm, "ask", ask)
    return asked


def test_the_prompt_shows_the_chosen_part_as_a_form(monkeypatch):
    asked = answers(monkeypatch, idea())
    ideas.write(song(late_snare=0.01), "a bigger chorus", count=1, length=4,
                part={"start": 1, "end": 17, "name": "Verse"})
    text = asked["prompt"]
    assert "120 BPM, 4/4" in text and "a bigger chorus" in text
    assert "'Verse', 8 bars" in text  # bars 1-8 of 16
    assert "\nkick       x.......x.......\n" in text
    order = next(l for l in text.splitlines() if l.startswith("Order: ")).split()[1:]
    assert len(order) == 8 and order.count(order[7]) == 1  # bar 8 is the fill


def test_an_idea_is_played_with_the_drummers_feel(monkeypatch, tmp_path):
    answers(monkeypatch, idea())
    [made] = ideas.write(song(late_snare=0.02), "open up", count=1, length=4)
    assert len(made["bars"]) == 4 and made["name"] == "Wide open"
    hits = [h for b in made["bars"] for h in b.hits]
    late = [h["offset"] for h in hits if h["class"] == "snare" and h["step"] == 4]
    assert all(10 < o < 30 for o in late)  # he plays it 20 ms, or 19 ticks, late
    level = {s: [h["velocity"] for h in hits if h["class"] == "snare" and h["step"] == s]
             for s in (4, 7, 12)}
    assert max(level[7]) < min(level[4]) < max(level[12])
    ideas.save(tmp_path / "idea.mid", made["bars"])
    notes = [m.note for m in mido.MidiFile(tmp_path / "idea.mid") if m.type == "note_on"]
    assert len(notes) == len(hits) and {36, 38, 46} == set(notes)


def test_answers_that_do_not_fit_are_left_out(monkeypatch):
    short = {**BEAT, "rows": [{"drum": "kick", "steps": "x..."}]}
    cowbell = {**BEAT, "rows": [{"drum": "cowbell", "steps": "x" * 16}]}
    bad = [idea(3), idea(order=["A", "A", "B", "A"]), idea(patterns=[short]),
           idea(patterns=[cowbell]), {"name": "Empty"}]
    answers(monkeypatch, *bad, idea())
    assert len(ideas.write(song(), "x", count=6, length=4)) == 1
    answers(monkeypatch, *bad)
    with pytest.raises(EngineError, match="didn't fit"):
        ideas.write(song(), "x", count=5, length=4)
    with pytest.raises(EngineError, match="no complete bars"):
        ideas.write(song(), "x", part={"start": 900, "end": 901})
    with pytest.raises(EngineError, match="what the new part"):
        ideas.write(song(), "  ")


def test_a_silent_bar_can_be_shown():
    empty = bars.Bar(1, 0, 4, 0, 120, [])
    assert ideas._grid(empty, {}) == ["(silence)"]


@posix_only
def test_claude_uses_the_login_and_gets_no_tools(fake, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "would-be-billed")
    seen = fake("claude", "print(json.dumps({'is_error': False, 'structured_output': {'a': 1}}))")
    assert llm.available() == [{"id": "claude", "name": "Claude Code"}]
    assert llm.ask("Rules", "Übung", {"type": "object"}) == {"a": 1}
    call = json.loads(seen.read_text())
    assert call["input"] == "Übung" and call["key"] is None
    assert call["args"][call["args"].index("--tools") + 1] == ""
    assert "--safe-mode" in call["args"] and "--bare" not in call["args"]
    assert os.path.realpath(call["cwd"]) != os.path.realpath(os.getcwd())


@posix_only
def test_codex_answers_through_a_file(fake):
    seen = fake("codex", "a = sys.argv\nopen(a[a.index('--output-last-message') + 1], 'w').write('{\"a\": 2}')")
    assert llm.ask("Rules", "Do it", {"type": "object"}, "codex") == {"a": 2}
    call = json.loads(seen.read_text())
    assert call["input"] == "Rules\n\nDo it" and "read-only" in call["args"]


@posix_only
@pytest.mark.parametrize("body, message", [
    ("print(json.dumps({'is_error': True, 'result': 'Not logged in · Please run /login'}))", "claude auth login"),
    ("print(json.dumps({'is_error': True, 'result': 'You have hit your session limit'}))", "session limit"),
    ("print(json.dumps({'is_error': False, 'result': 'no'}))", "Claude Code: no"),
    ("sys.exit(\"error: unknown option '--safe-mode'\")", "too old")])
def test_problems_are_readable(fake, body, message):
    fake("claude", body)
    with pytest.raises(EngineError, match=message):
        llm.ask("s", "p", {})


def test_nothing_installed(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "_folders", lambda: [])
    monkeypatch.setenv("PATH", str(tmp_path))
    assert llm.available() == []
    with pytest.raises(EngineError, match="Install Claude Code or Codex"):
        llm.ask("s", "p", {})


@posix_only
def test_the_app_gets_ideas_saves_one_and_can_cancel(fake, analysis, tmp_path):  # noqa: F811
    seen = fake("claude", f"print(json.dumps({{'structured_output': {{'ideas': [{idea(2)!r}]}}}}))")
    client = Client(tmp_path / "cache")
    try:
        assert client.call("providers")["result"][0]["id"] == "claude"
        ask = {"analysis": analysis, "request": "louder", "count": 1, "length": 2, "provider": "claude"}
        [made] = client.call("ideas", **ask)["result"]
        assert [len(b["hits"]) for b in made["bars"]] == [9, 9]
        out = tmp_path / "idea.mid"
        client.call("save_idea", bars=made["bars"], out=str(out))
        assert mido.MidiFile(out).length == pytest.approx(4, abs=0.1)

        # The saved file can be opened again, as a start for more.
        opened = client.call("open_midi", path=str(out))["result"]
        assert len(opened["analysis"]["hits"]) == 18
        again = {**ask, "analysis": opened["analysis"], "options": opened["options"]}
        assert len(client.call("ideas", **again)["result"]) == 1

        seen.unlink()
        fake("claude", "time.sleep(60)")
        job = client.send("ideas", **ask)
        while not (seen.is_file() and seen.read_text().endswith("}")):
            time.sleep(0.05)
        client.send("cancel", id=job)
        assert client.wait(job)["error"]["code"] == -32800
        # The model must not go on writing, and using up the plan, on its own.
        pid = json.loads(seen.read_text())["pid"]
        for _ in range(50):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            pytest.fail("the command line is still running")
    finally:
        client.p.stdin.close()
        assert client.p.wait(10) == 0
