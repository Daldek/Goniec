# ADR-0001: GPL-2.0-or-later

- Date: 2026-12-24
- Status: accepted

## Context

The projects of the Nogat ecosystem are under the MIT licence unless a decision states
otherwise (DEV-16.1). A QGIS plugin runs on QGIS and PyQt, both under the GPL, and
plugins.qgis.org takes only plugins whose licence is compatible with GPL 2 or later.

## Decision

Goniec is under GPL-2.0-or-later, as Nogat's
[ECO-094](https://github.com/Daldek/Nogat/blob/main/standards/DECISIONS.md) records. The
text is in `LICENSE` and goes with the plugin in `goniec/LICENSE`.

## Consequences

- QGIS and PyQt, which come with QGIS, are its only dependencies at run time (DEV-13.5).
  It carries no other library and no compiled code.
- No code of Goniec goes into an MIT project of the ecosystem. The reverse is allowed,
  with the MIT notice.
- The servers keep their own licences: Goniec talks to them over HTTP only.
