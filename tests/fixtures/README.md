# Recorded answers

| Directory | Holds | Recorded |
|---|---|---|
| `shell/` | `front.json`: `GET /api/v1/server` of a front's own address, with Obserwator's site behind it; `tool.json`: the same of `obserwator server` alone | 2026-12-24, Latarnik 0.1.0.dev0 and Obserwator 3.12.0 (development versions) on loopback |
| `obserwator/` | what the module of Obserwator asks for, `index.json` naming each request: the answers of the commands through the front, and the OGC API as Obserwator answers it under the front's name | as above |
| `nogat/` | `server-1.schema.json`, a copy of Nogat's `schemas/exchange/server-1.schema.json` at `12e5b3d37a42` (DEV-15.6): never edited here | |

The hosts are examples (`latarnik.example.org`, `obserwator.example.org`): the servers were
asked under these names. The stations and values are those of Obserwator's own test data.
The front had no OGC API point of its own yet: its landing page, `conformance` and
`collections` are Obserwator's, composed as Nogat's AGI-6.9 says, with one collection of
another tool. JSON is indented here, its content as served; the CSV has its bytes.

A test that needs another answer changes a recorded one in memory.
