"""What a tag must fit before a release is made of it."""

from __future__ import annotations

import shutil
import subprocess
import sys
import zipfile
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

## [0.1.1] - 2027-01-05

### Added

### Fixed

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


def test_a_section_without_an_entry_is_no_release() -> None:
    from release import notes

    with pytest.raises(ValueError, match="no entry"):
        notes(CHANGELOG, "0.1.1")


def run(scripts: Path, *arguments: object) -> subprocess.CompletedProcess[str]:
    """Run the script; without the byte code, which a new repository does not ignore."""
    command = [sys.executable, "-B", str(scripts / "release.py")]
    command += map(str, arguments)
    return subprocess.run(command, capture_output=True, text=True, check=False)


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    """A repository with a version ready for its tag."""
    root = tmp_path / "repository"
    shutil.copytree(SCRIPTS, root / "scripts", ignore=lambda *_: ["__pycache__"])
    (root / "goniec").mkdir()
    (root / "goniec" / "metadata.txt").write_text("[general]\nversion=0.1.0\n")
    (root / "pyproject.toml").write_text('[project]\nversion = "0.1.0"\n')
    (root / "CHANGELOG.md").write_text(CHANGELOG)
    commit(root)
    return root


def commit(root: Path) -> None:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.org"]
    for command in (["init", "-q"], ["add", "."], [*identity, "commit", "-qm", "a"]):
        subprocess.run(["git", *command], cwd=root, check=True)


def test_a_release_is_of_what_is_committed(repository: Path, tmp_path: Path) -> None:
    place = tmp_path / "dist"
    made = run(repository / "scripts", "v0.1.0", place)
    assert made.returncode == 0, made.stderr
    packed = zipfile.ZipFile(place / "goniec-0.1.0.zip")
    assert b"version=0.1.0" in packed.read("goniec/metadata.txt")
    assert (place / "notes.md").read_text() == "### Added\n\n- Stations.\n"

    (repository / "goniec" / "forgotten.py").touch()
    refused = run(repository / "scripts", "v0.1.0", tmp_path / "other")

    assert refused.returncode == 1
    assert "goniec/forgotten.py" in refused.stderr
    assert not (tmp_path / "other").exists()


def test_a_release_has_one_version(repository: Path, tmp_path: Path) -> None:
    (repository / "pyproject.toml").write_text('[project]\nversion = "0.0.9"\n')
    commit(repository)

    refused = run(repository / "scripts", "v0.1.0", tmp_path / "dist")

    assert refused.returncode == 1
    assert "0.0.9" in refused.stderr


def test_without_a_tag_the_script_says_how_to_run_it() -> None:
    refused = run(SCRIPTS)

    assert refused.returncode == 1
    assert refused.stderr.startswith("usage: ")


def test_a_tag_of_another_version_is_refused(tmp_path: Path) -> None:
    made = run(SCRIPTS, "v99.0.0", tmp_path)

    assert made.returncode == 1
    assert "the tag v99.0.0 is not v" in made.stderr
    assert not list(tmp_path.iterdir())
