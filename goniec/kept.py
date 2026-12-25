"""Answers kept as served, for when a server cannot be reached."""

from __future__ import annotations

import os
from datetime import datetime
from hashlib import sha256
from pathlib import Path


class Kept:
    """A directory with the last answer of each address, byte for byte."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def _path(self, url: str) -> Path:
        return self._directory / f"{sha256(url.encode()).hexdigest()}.json"

    def keep(self, url: str, body: bytes) -> None:
        """Keep an answer in place of the former one of its address."""
        self._directory.mkdir(parents=True, exist_ok=True)
        path = self._path(url)
        # a second QGIS reads the former answer or this one, never a part
        fresh = path.with_suffix(f".{os.getpid()}")
        fresh.write_bytes(body)
        fresh.replace(path)

    def last(self, url: str) -> tuple[bytes, datetime] | None:
        """Return the kept answer of an address and when it came; None without one."""
        path = self._path(url)
        try:
            return path.read_bytes(), datetime.fromtimestamp(path.stat().st_mtime)
        except FileNotFoundError:
            return None
