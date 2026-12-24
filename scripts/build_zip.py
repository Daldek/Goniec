"""Build the ZIP that QGIS installs and plugins.qgis.org takes: the folder `goniec`.

Usage: ``uv run scripts/build_zip.py [directory]`` (``dist`` by default). It holds the
files git tracks in `goniec`, at the content of HEAD, so that nothing of the working
copy gets in.
"""

from __future__ import annotations

import configparser
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def version() -> str:
    """Return the plugin's version, the one of its ``metadata.txt``."""
    metadata = configparser.ConfigParser(interpolation=None)
    metadata.read(ROOT / "goniec" / "metadata.txt", encoding="utf-8")
    return metadata["general"]["version"]


def build(directory: Path) -> Path:
    """Write the ZIP into a directory and return its path."""
    directory.mkdir(parents=True, exist_ok=True)
    path = directory.resolve() / f"goniec-{version()}.zip"
    archive = ["git", "archive", "--format=zip", f"--output={path}", "HEAD", "goniec"]
    subprocess.run(archive, cwd=ROOT, check=True)
    return path


if __name__ == "__main__":
    print(build(Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "dist")))
