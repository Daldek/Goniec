# Changelog

All notable changes to Goniec. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- The plugin's shell for QGIS 3.44 to 4.x: a panel with connections to servers of the
  Nogat tools, the public front's own address by default, and with QGIS's authentication
  for a private one. It reads `nogat-server/1` at the address, shows the terms of service
  to accept once per server and version before any data are asked for, and opens a tab for
  each service it knows, or says why it cannot; a service that still reads its data after a
  start opens by itself when they are there. In English and Polish.
- Obserwator's module, read-only: stations with a search and a choice on the map, their
  description in words, latest values and daily and hourly series, each variable with what
  it is, a total of several days and a doubtful value marked; the values shown to the
  clipboard, the server's CSV and HEC-DSS files, and its tables for HEC-RAS and HEC-HMS. The
  stations and the latest readings as QGIS's own OGC API layers from the server's one point,
  the latest readings read again every 10 minutes. The last answers of a server that does not
  answer stand in for it, with their date. It works with Obserwator 3.13 and with the names
  of fields and options that replace the old ones after it.
- Hydrograf's module, read-only: its streams, by the least area they drain, its land cover,
  its terrain and, where its operator offers them, its storm sewers as QGIS's own tile
  layers from the server's one OGC API point, in the colours of Hydrograf's map, each with
  the line of its sources.
