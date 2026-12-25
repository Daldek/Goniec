# Goniec: instructions for agents developing the project

Goniec is a QGIS plugin over the servers of the Nogat tools: a shell (connections,
network, terms of service, the panel) and a module per kind of server. Profile `plugin`
(DEV-1.1): no package on PyPI, CLI, MCP, REST or command catalog, so no requirement about
them applies to it (DEV §1). User documentation: [README.md](README.md). Nogat standard
1.12 (in preparation):
[DEVELOPMENT_STANDARDS](https://github.com/Daldek/Nogat/blob/main/standards/DEVELOPMENT_STANDARDS.md),
[AGENT_INTERFACE](https://github.com/Daldek/Nogat/blob/main/standards/AGENT_INTERFACE.md)
§6 for what the servers answer.

## Critical rules

- Work on a topic branch `<type>/<topic>` from `develop`; Conventional Commits in English
  (DEV-4.1); no AI attribution (DEV-4.3); git identity set per repository (DEV-4.2).
- Without the author's approval in the session never merge, tag, publish or rewrite
  shared history (DEV-3.3).
- Run `scripts/gate.sh` before every commit and do not commit while it fails (DEV-7.6);
  after a change in `goniec/shell/` or in what a module shows also
  `scripts/test-in-qgis.sh` in both versions.
- GPL-2.0-or-later ([ADR-0001](docs/decisions/0001-licence.md)); no library beside QGIS's
  own and no compiled code in `goniec/`.
- Goniec computes nothing and only sends `GET`: a number a person sees or saves is the
  server's. A missing number is a change of the tool, never a formula here.
- Every request of the panel goes through `goniec/shell/network.py`: never `urllib`,
  `requests` or a request that waits.
- No data are asked for before the server's terms of service are accepted.
- A connection's authentication goes to its own origin only; a secret is in QGIS's
  authentication manager, never in the settings, a log or an error.
- The layers and the stations come from the one OGC API point of the server the person
  chose, never from a tool's own when there is one: a collection's id says whose it is.
- A text of a server is shown as text, never as HTML; only `http(s)` addresses are opened.
- Qt only through `qgis.PyQt`, its enums in full (`Qt.ItemDataRole.UserRole`): Qt 5 and 6
  run the same code. Syntax and library of Python 3.9.
- A text for a person is a literal in `tr("…")`, its Polish in `goniec/i18n/goniec_pl.ts`;
  run `scripts/translations.py` after a change. Code, docs and commits are English
  (DEV-2.1).

## Environment and commands

```bash
uv sync --locked                     # the development tools (DEV-6.2, DEV-6.3)
scripts/gate.sh                      # ruff format, ruff check, mypy, pytest + coverage, commits
scripts/test-in-qgis.sh 3.44         # every test in a QGIS of conda-forge; also 4.4
uv run scripts/translations.py       # goniec_pl.ts from the code, goniec_pl.qm by lrelease
uv run scripts/build_zip.py          # the ZIP of goniec/ at HEAD, into dist/
```

`test-in-qgis.sh` needs `micromamba` and about 3 GB for each version; its environments have
Qt's `lrelease` too. Tests are offline, but those marked `live`, which run on request only:
`GONIEC_SERVER=<address> scripts/test-in-qgis.sh 3.44 -m live tests/e2e` (without the
variable, against the default connection). Coverage floor 80%.

## Code map

```
goniec/metadata.txt         # what QGIS and plugins.qgis.org read; the version
goniec/server.py            # nogat-server/1, addresses, error documents; no QGIS
goniec/kept.py              # the last answers, for a server that does not answer
goniec/obserwator/answers.py  # Obserwator's answers as plain data; no QGIS
goniec/obserwator/panel.py  # its part of the panel: stations, latest values, layers
goniec/obserwator/series.py # the series of a station, its files and HEC's tables
goniec/obserwator/layers.py # a collection as QGIS's own OAPIF layer
goniec/hydrograf/answers.py # Hydrograf's collections and tile sets; no QGIS
goniec/hydrograf/panel.py   # its part of the panel: the list of its layers
goniec/hydrograf/layers.py  # a collection as QGIS's own tile layer, its colours
goniec/shell/plugin.py      # what QGIS loads: button, menu, translation, panel
goniec/shell/dock.py        # the panel: connection, terms of service, a tab per service
goniec/shell/modules.py     # the framework of the modules; plugin.py lists them
goniec/shell/layer_list.py  # the list of a module's map layers
goniec/shell/network.py     # GET through QGIS's network manager
goniec/shell/connections.py # connections and accepted terms in QGIS's settings
goniec/shell/strip.py       # the lines of what is shown
goniec/i18n/                # Polish texts
tests/unit, tests/contract  # without QGIS, in the gate
tests/plugin                # in QGIS only, with tests/in_qgis.py
tests/e2e                   # marker live: in QGIS, against a running server
tests/replay.py             # recorded answers served on loopback
```

## Documentation map

| For | Read |
|---|---|
| What it is, how to use it | [README.md](README.md), [docs/USAGE.md](docs/USAGE.md) |
| Why it is the way it is | [docs/DECISIONS.md](docs/DECISIONS.md) |
| The recorded answers | [tests/fixtures/README.md](tests/fixtures/README.md) |
| Changes | [CHANGELOG.md](CHANGELOG.md) |

## Session workflow

Start (DEV-17.1): read this file and the progress note, run `git status` and
`git log --oneline -10`, confirm the branch. The progress note and the plans are kept
outside the repository (ECO-116); the host's local agent configuration says where.
End: update the progress note (DEV-17.3) and the CHANGELOG (DOC-7.2) before the last
commit. Change only this repository (DEV-17.5).

## Cross-project context

Goniec's entry in Nogat's
[ecosystem.yaml](https://github.com/Daldek/Nogat/blob/main/ecosystem.yaml): the servers it
reads and the documents it exchanges with them. It has no dependency on their packages.

## Deviations

- DEV-7.5: the gate's coverage leaves out what imports QGIS, which its environment lacks;
  `scripts/test-in-qgis.sh` and CI's `qgis` jobs test it
  ([ADR-0002](docs/decisions/0002-qgis-at-the-edge.md)).
- DEV-16.2: `docs/CLA.md` is not published yet, as in the other repositories.
