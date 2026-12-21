"""Works out the next version from the commits since the last release.

  version.py next NOTES.md   print the version, write the release notes
  version.py set 1.2.3       put the version into the files that need it
"""
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMMIT = re.compile(r"(\w+)(\([^)]*\))?(!)?: (.+)")
HEADINGS = {"feat": "New", "fix": "Fixed", "perf": "Faster"}


def plan(last, messages):
    """(next version, release notes); the version is None if nothing calls for a release."""
    found, breaking = {}, False
    for message in messages:
        subject = message.strip().split("\n")[0]
        match = COMMIT.fullmatch(subject)
        if not match:
            continue
        kind, _, bang, text = match.groups()
        breaks = bool(bang) or "\nBREAKING CHANGE: " in message
        breaking |= breaks
        if kind in HEADINGS or breaks:
            heading = "Breaking" if breaks else HEADINGS[kind]
            found.setdefault(heading, []).append(f"- {text[0].upper()}{text[1:]}")
    notes = "\n\n".join(f"### {h}\n\n" + "\n".join(found[h])
                        for h in ("Breaking", *HEADINGS.values()) if h in found)
    if not found:
        return None, notes
    if last is None:
        return "0.1.0", notes
    major, minor, patch = map(int, last.split("."))
    if breaking and major:
        return f"{major + 1}.0.0", notes
    if breaking or "New" in found:
        return f"{major}.{minor + 1}.0", notes
    return f"{major}.{minor}.{patch + 1}", notes


def _git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True,
                          encoding="utf-8").stdout


def _next(notes_path):
    tags = [t[1:] for t in _git("tag", "--merged", "HEAD", "--list", "v*").split()
            if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    last = max(tags, key=lambda t: tuple(map(int, t.split("."))), default=None)
    log = _git("log", "--format=%B%x00", f"v{last}..HEAD" if last else "HEAD")
    version, notes = plan(last, log.split("\0"))
    if version is None:
        sys.exit(f"Nothing to release since {last or 'the start'}: no feat, fix or perf commits")
    Path(notes_path).write_text(notes + "\n", encoding="utf-8")
    print(version)


def _set(version):
    (ROOT / "version.txt").write_text(version + "\n", encoding="utf-8")
    package = ROOT / "app/package.json"
    data = json.loads(package.read_text(encoding="utf-8"))
    data["version"] = version
    package.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    {"next": _next, "set": _set}[sys.argv[1]](sys.argv[2])
