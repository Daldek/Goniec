"""What a tag must fit before a release is made of it."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).parents[2] / "scripts"
CHANGELOG = """# Changelog

## [Unreleased]

### Added

- Not yet.

## [0.2.0] - 2027-02-01

### Added

- Charts.

## [0.1.0] - 2027-01-04

### Added

- Stations.
"""


@pytest.fixture(autouse=True)
def scripts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(SCRIPTS))


@pytest.mark.parametrize(
    ("version", "expected"),
    [("0.2.0", "### Added\n\n- Charts.\n"), ("0.1.0", "### Added\n\n- Stations.\n")],
)
def test_the_notes_are_the_section_of_the_version(version: str, expected: str) -> None:
    from release import notes

    assert notes(CHANGELOG, version) == expected


@pytest.mark.parametrize("version", ["0.3.0", "0x2.0", "Unreleased"])
def test_a_version_without_a_dated_section_is_no_release(version: str) -> None:
    from release import notes

    with pytest.raises(ValueError, match="no dated section"):
        notes(CHANGELOG, version)


def test_a_tag_of_another_version_is_refused(tmp_path: Path) -> None:
    made = subprocess.run(
        [sys.executable, SCRIPTS / "release.py", "v99.0.0", tmp_path],
        capture_output=True,
        text=True,
        check=False,
    )

    assert made.returncode == 1
    assert "the tag v99.0.0 is not v" in made.stderr
    assert not list(tmp_path.iterdir())
