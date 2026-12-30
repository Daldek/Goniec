"""Build what a release has: the ZIP of the plugin and the text of its changes.

Usage: ``uv run scripts/release.py <tag> [directory]`` (``dist`` by default). It writes
``goniec-<version>.zip`` and ``notes.md``, the version's section of ``CHANGELOG.md``.
It refuses a tag that is not ``v`` and the version of ``metadata.txt`` and
``pyproject.toml``, a version the changelog has no dated section of, or one without an
entry, and changes that are not committed: the ZIP is of HEAD.
``.github/workflows/release.yml`` runs it.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import tomllib
from build_zip import ROOT, build, version

_SECTION = r"^## \[{version}\] - \d{{4}}-\d{{2}}-\d{{2}}\n(.*?)(?=^## |\Z)"


def notes(changelog: str, wanted: str) -> str:
    """Return the text of a version's section of the changelog.

    Raises
    ------
    ValueError
        When the changelog has no section of it with a date, or one without an entry.
    """
    pattern = _SECTION.format(version=re.escape(wanted))
    found = re.search(pattern, changelog, re.MULTILINE | re.DOTALL)
    if found is None:
        raise ValueError(f"CHANGELOG.md has no dated section of {wanted}")
    text = found[1].strip()
    if all(not line or line.startswith("#") for line in text.splitlines()):
        raise ValueError(f"the section of {wanted} in CHANGELOG.md has no entry")
    return text + "\n"


def uncommitted() -> str:
    """Return the changes of the working copy that HEAD does not have, a line each."""
    command = ["git", "status", "--porcelain"]
    done = subprocess.run(command, cwd=ROOT, check=True, capture_output=True, text=True)
    return done.stdout.rstrip()


def main(tag: str, directory: Path) -> None:
    """Write the files of the release `tag`."""
    own = version()
    if tag != f"v{own}":
        raise ValueError(f"the tag {tag} is not v{own}, the version of metadata.txt")
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    other = project["project"]["version"]
    if other != own:
        raise ValueError(f"pyproject.toml has the version {other}, metadata.txt {own}")
    if changes := uncommitted():
        raise ValueError(f"these changes are not committed:\n{changes}")
    text = notes((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), own)
    print(build(directory))
    (directory / "notes.md").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: uv run scripts/release.py <tag> [directory]")
    try:
        main(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "dist")
    except ValueError as error:
        sys.exit(f"release.py: {error}")
