# ADR-0002: QGIS at the edge, tested in QGIS

- Date: 2026-12-24
- Status: accepted

## Context

QGIS is no package that uv installs, so the quality gate, which runs on Linux, macOS and
Windows, cannot import it. The plugin has to work in QGIS 3.44 (Qt 5) and 4.x (Qt 6).

## Options

1. Stand-ins for QGIS in the gate: they would pass where QGIS fails.
2. The gate in a QGIS container: Linux only, and the gate would no longer be the
   ecosystem's.
3. Two layers and two runs.

## Decision

Option 3.

- What a server says is read by modules that import neither QGIS nor Qt. They turn bytes
  into plain data or into an error with a reason, and the gate tests them.
- What shows it, asks for it and keeps it is QGIS's: `goniec/shell/` and the parts of a
  module that show something. `scripts/test-in-qgis.sh` tests both layers in a real QGIS
  against answers recorded from real servers; CI does so in 3.44 and 4.4.
- The recorded answers are served by a process of its own (`tests/replay.py`): QGIS asks
  from C++ while it holds Python, so a thread of the same process could not answer.

## Consequences

- The gate's coverage counts the first layer only.
- Code runs on the Python of the oldest supported QGIS, which is older than the one of the
  development tools: Ruff checks the syntax for Python 3.9.
