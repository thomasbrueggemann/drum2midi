"""Asks a language model through a command line the user has installed and logged in to.

No keys are kept or read here: Claude Code and Codex use their own login, so a
subscription is enough.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import EngineError

NAMES = {"claude": "Claude Code", "codex": "Codex"}
_TIMEOUT = 15 * 60


def _folders() -> list:
    """Where the command lines get installed. An app started from the Finder or
    the Start menu doesn't get the PATH a terminal has."""
    home = Path.home()
    if sys.platform == "win32":
        return [home / ".local/bin", Path(os.environ.get("APPDATA", home)) / "npm"]
    return [home / ".local/bin", home / ".claude/local", Path("/opt/homebrew/bin"),
            Path("/usr/local/bin"), home / ".npm-global/bin", home / ".bun/bin",
            home / ".volta/bin"]


def _path() -> str:
    return os.pathsep.join([os.environ.get("PATH", ""), *map(str, _folders())])


def available() -> list:
    """The providers installed here, as [{"id", "name"}]."""
    return [{"id": p, "name": name} for p, name in NAMES.items() if shutil.which(p, path=_path())]


def ask(system: str, prompt: str, schema: dict, provider=None) -> dict:
    """One answer that follows the JSON schema. The model gets no tools."""
    provider = provider or next((p["id"] for p in available()), None)
    if provider is None:
        raise EngineError("Install Claude Code or Codex and log in to it first")
    if provider not in NAMES:
        raise EngineError(f"Unknown provider '{provider}'. Use: {', '.join(NAMES)}")
    program = shutil.which(provider, path=_path())
    if not program:
        raise EngineError(f"{NAMES[provider]} isn't installed")
    # An empty folder, so no project's instructions or files get involved.
    with tempfile.TemporaryDirectory() as folder:
        return (_claude if provider == "claude" else _codex)(
            program, system, prompt, schema, folder)


def _run(command, text, folder):
    # Claude Code would bill an API key it finds here instead of using the login.
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}
    try:
        return subprocess.run(
            command, input=text, cwd=folder, env={**env, "PATH": _path()}, capture_output=True,
            encoding="utf-8", errors="replace", timeout=_TIMEOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as err:
        raise EngineError("No answer after 15 minutes. Try again, or ask for less") from err
    except OSError as err:
        raise EngineError(f"Can't start {command[0]}: {err}") from err


def _claude(program, system, prompt, schema, folder) -> dict:
    # Safe mode leaves out the user's own hooks, plugins and instructions but,
    # unlike --bare, keeps their login and their choice of model.
    done = _run([program, "-p", "--safe-mode", "--strict-mcp-config", "--tools", "",
                 "--no-session-persistence", "--output-format", "json",
                 "--json-schema", json.dumps(schema), "--system-prompt", system], prompt, folder)
    try:
        answer = json.loads(done.stdout)
    except ValueError:
        raise _failed("claude", done.stderr or done.stdout) from None
    if answer.get("is_error") or not isinstance(answer.get("structured_output"), dict):
        raise _failed("claude", answer.get("result") or answer.get("subtype"))
    return answer["structured_output"]


def _codex(program, system, prompt, schema, folder) -> dict:
    rules, out = Path(folder) / "schema.json", Path(folder) / "answer.json"
    rules.write_text(json.dumps(schema), encoding="utf-8")
    done = _run([program, "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
                 "--skip-git-repo-check", "--sandbox", "read-only", "--color", "never",
                 "--output-schema", str(rules), "--output-last-message", str(out), "-"],
                f"{system}\n\n{prompt}", folder)
    try:
        answer = json.loads(out.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise _failed("codex", done.stderr or done.stdout) from None
    if not isinstance(answer, dict):
        raise _failed("codex", "")
    return answer


def _failed(provider, message) -> EngineError:
    name, message = NAMES[provider], str(message or "").strip()
    low = message.lower()
    if any(s in low for s in ("not logged in", "/login", "401", "unauthorized")):
        login = "claude auth login" if provider == "claude" else "codex login"
        return EngineError(f"{name} isn't logged in. Run '{login}' in a terminal, then try again")
    if "unknown option" in low or "unexpected argument" in low:
        return EngineError(f"This version of {name} is too old. Update it, then try again")
    last = message.splitlines()[-1][:300] if message else "it gave no usable answer"
    return EngineError(f"{name}: {last}")
