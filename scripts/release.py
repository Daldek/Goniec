"""Build what a release has: the ZIP of the plugin and the text of its changes.

Usage: ``uv run scripts/release.py <tag> [directory]`` (``dist`` by default). It writes
``goniec-<version>.zip`` and ``notes.md``, the version's section of ``CHANGELOG.md``.
It refuses a tag that is not ``v`` and the version of ``metadata.txt``, and a version
the changelog has no dated section of. ``.github/workflows/release.yml`` runs it.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from build_zip import ROOT, build, version

_SECTION = r"^## \[{version}\] - \d{{4}}-\d{{2}}-\d{{2}}\n(.*?)(?=^## |\Z)"


def notes(changelog: str, wanted: str) -> str:
    """Return the text of a version's section of the changelog.

    Raises
    ------
    ValueError
        When the changelog has no section of it with a date, or an empty one.
    """
    pattern = _SECTION.format(version=re.escape(wanted))
    found = re.search(pattern, changelog, re.MULTILINE | re.DOTALL)
    text = found[1].strip() if found else ""
    if not text:
        raise ValueError(f"CHANGELOG.md has no dated section of {wanted}")
    return text + "\n"


def main(tag: str, directory: Path) -> None:
    """Write the files of the release `tag`."""
    own = version()
    if tag != f"v{own}":
        raise ValueError(f"the tag {tag} is not v{own}, the version of metadata.txt")
    text = notes((ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), own)
    print(build(directory))
    (directory / "notes.md").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    try:
        main(sys.argv[1], Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "dist")
    except ValueError as error:
        sys.exit(f"release.py: {error}")
