import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "version", Path(__file__).parent.parent / "packaging/version.py")
version = importlib.util.module_from_spec(spec)
spec.loader.exec_module(version)


@pytest.mark.parametrize("last, messages, expected", [
    (None, ["feat: a"], "0.1.0"),
    ("0.1.0", ["fix: a", "docs: b"], "0.1.1"),
    ("0.1.9", ["fix: a", "feat(app): b"], "0.2.0"),
    ("0.2.0", ["feat!: a"], "0.3.0"),
    ("1.2.3", ["fix!: a"], "2.0.0"),
    ("1.2.3", ["fix: a\n\nBREAKING CHANGE: b"], "2.0.0"),
    ("1.2.3", ["docs: a", "tidy up", ""], None),
])
def test_next_version(last, messages, expected):
    assert version.plan(last, messages)[0] == expected


def test_release_notes():
    notes = version.plan("0.1.0", ["fix: one", "chore: hidden", "feat: two"])[1]
    assert notes == "### New\n\n- Two\n\n### Fixed\n\n- One"
