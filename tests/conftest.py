"""Leaves out what needs QGIS where there is none; `scripts/test-in-qgis.sh` runs it."""

from __future__ import annotations

from importlib.util import find_spec

if find_spec("qgis"):
    pytest_plugins = ["in_qgis"]
else:
    collect_ignore = ["plugin", "e2e"]
