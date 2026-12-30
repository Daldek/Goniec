# Recorded answers

| Directory | Holds | Recorded |
|---|---|---|
| `shell/` | `front.json`: `GET /api/v1/server` of a front's own address, with Obserwator's site behind it; `tool.json`: the same of `obserwator server` alone | 2026-12-24, Latarnik 0.1.0.dev0 and Obserwator 3.12.0 (development versions) on loopback |
| `obserwator/` | what the module of Obserwator asks for, `index.json` naming each request: the answers of the commands through the front, the OGC API as Obserwator answers it under the front's name, and the front's own landing page, `conformance` and `collections` over the tools' (`ogc-*.json`) | as above; the front's own three 2026-12-24 of Latarnik's development version, with Obserwator 3.12.1 and Hydrograf 0.10.0 behind it; the cards, the hours and the precipitation of the same Obserwator, whose hourly series is made up: two days of January and two of July 2026, H [cm] being 100 and the hour. `variables-list.json`: 2026-12-25, Obserwator 3.13.0. `datasets-providers.json`: 2026-12-27, Obserwator 3.15.0, two of its providers. The series, the CSV and HEC's tables were asked by `version`; `index.json` has `dataset` in its place, which Obserwator 3.13.0 and its development versions after it answer the same (compared on 2026-12-25). `analyses-list.json`, two of its analyses, and `series-handoff.json`: 2026-12-30, Obserwator 3.20.0 of a public service, whose data of that gauge are IMGW-PIB's |
| `hydrograf/` | what the module of Hydrograf asks for through that front, `index.json` naming each request: the front's `GET /api/v1/server`, the description of each tile set, and the tiles of level 14 of four collections | as the front's own three |
| `nogat/` | `server-1.schema.json`, a copy of Nogat's `schemas/exchange/server-1.schema.json` at `12e5b3d37a42` (DEV-15.6): never edited here | |

The hosts are examples (`latarnik`, `obserwator` and `hydrograf.example.org`): the servers were
asked under these names, or their loopback addresses are written as these. The stations
and values are those of Obserwator's own test data where the table does not say otherwise,
the streams and the land cover those of Hydrograf's synthetic test catchment, computed by
its own pipeline. JSON is indented here, its content as served; the CSV and the tiles have
their bytes.

A test that needs another answer changes a recorded one in memory.
