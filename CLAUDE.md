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
- Goniec computes nothing and only sends `GET`, but for the report a person sends
  (`goniec/shell/feedback.py`, DEV-15.12): a number a person sees or saves is the
  server's. A missing number is a change of the tool, never a formula here.
- Every request of the panel goes through `goniec/shell/network.py`: never `urllib`,
  `requests` or a request that waits.
- No data are asked for before the server's terms of service are accepted, and no current
  measurement before „Live” is on in the project.
- A layer gets its style once, as it is added; what is in a person's project is never
  changed or removed after that, except a live layer still as Goniec made it.
- A connection's authentication goes to its own origin only, by https or to this computer;
  a secret is in QGIS's authentication manager, never in the settings, a log or an error.
- The layers and the stations come from the one OGC API point of the server the person
  chose, never from a tool's own when there is one: a collection's id says whose it is.
- A text of a server is shown as text, never as HTML, in a tooltip through
  `goniec.shell.widgets.tip`; in an expression QGIS's own functions quote it. An address of
  a server goes through `goniec.server.reference`, a name of a file through
  `goniec.obserwator.answers.file_name`.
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
uv run scripts/release.py v0.1.0     # the ZIP and the notes of a release; CI runs it for a tag
```

`test-in-qgis.sh` needs `micromamba` and about 3 GB for each version; its environments have
Qt's `lrelease` too. Tests are offline, but those marked `live`, which run on request only:
`GONIEC_SERVER=<address> scripts/test-in-qgis.sh 3.44 -m live tests/e2e` (skipped
without the variable). Coverage floor 80%.

## Code map

```
goniec/metadata.txt         # what QGIS and plugins.qgis.org read; the version
goniec/server.py            # nogat-server/1, addresses, error documents; no QGIS
goniec/kept.py              # the last answers, for a server that does not answer
goniec/obserwator/answers.py  # Obserwator's answers as plain data; no QGIS
goniec/obserwator/catalog.py  # countries, kinds, filters, the layers on offer; no QGIS
goniec/obserwator/symbols.py  # the symbols, colours and classes of its page; no QGIS
goniec/obserwator/panel.py  # its part of the panel: what is asked for, „Live”, the map
goniec/obserwator/station_list.py  # the list of stations with its filters
goniec/obserwator/station_card.py  # a station: its heading and its sections
goniec/obserwator/current.py  # the section of the current measurements
goniec/obserwator/series.py # the section of the series, and HEC's forms
goniec/obserwator/downloads.py  # the section „Download”: the server's files of a station
goniec/obserwator/layer_list.py  # the map layers by country, to tick
goniec/obserwator/layers.py # a kind of stations as QGIS's own OAPIF layer, its style
goniec/obserwator/words.py  # the server's keys in words
goniec/hydrograf/answers.py # Hydrograf's collections of tiles as plain data; no QGIS
goniec/hydrograf/layers.py  # a collection as QGIS's own tile layer, its style
goniec/hydrograf/panel.py   # its part of the panel: the list of its layers
goniec/hydrograf/words.py   # its layers in words
goniec/shell/plugin.py      # what QGIS loads: button, menu, options, translation, panel
goniec/shell/dock.py        # the panel: connecting, terms of service, a tab per service
goniec/shell/terms_page.py  # the terms of a service, to accept
goniec/shell/marks.py       # the signs beside layers whose service is away
goniec/shell/options.py     # the page „Goniec” of QGIS's options: the connections
goniec/shell/modules.py     # the framework of the modules; plugin.py lists them
goniec/shell/look.py        # the tokens of Nogat's pages as a style sheet, light and dark
goniec/shell/widgets.py     # the parts of the pages made of Qt's widgets
goniec/shell/layer_tree.py  # the groups of the project a layer goes into
goniec/shell/feedback.py    # „Send feedback”: the form and what goes with it
goniec/shell/network.py     # requests through QGIS's network manager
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
| What it takes from a server | [docs/SERVERS.md](docs/SERVERS.md) |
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
