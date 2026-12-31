# Changelog

All notable changes to Goniec. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.1] - 2026-12-31

### Changed

- The years of a hand-off to Hydrolog are typed, not picked from a list of all of them.
- The code has none of what the security scan of plugins.qgis.org blocks a version for: no
  `assert`, and no XML library but Qt's.

## [0.1.0] - 2026-12-30

### Added

- „Download” offers what Obserwator's page does: each series of the station as CSV, JSON or
  Parquet with its version, licence and terms, the stored results of the analyses, the
  hand-off to Hydrolog, and the command that makes the same file. HEC's forms stand there
  too. A download can be cancelled, and one that does not end leaves no half file; an empty
  answer, a web page and another server's answer never replace a file. The table and the CSV
  of the days chosen stay in „Measurement data”.
- Where a provider's water level is an elevation already (Obserwator's `level_datum`), the
  station shows it as one, in metres with its height system, and calls the correction to
  another system no gauge zero. Files, HEC's tables and layers keep the server's values.
- The plugin's shell for QGIS 3.44 to 4.x: a panel that asks once for the address of a
  server and then connects by itself, and a page „Goniec” in QGIS's options for
  connections to more servers, with QGIS's authentication for a private one. It reads
  `nogat-server/1` at the address, shows the terms of service to accept once per server and
  version before any data are asked for, and says why it cannot show a service; one that
  still reads its data after a start opens by itself when they are there. In English and
  Polish, in QGIS's light and dark theme.
- Obserwator's module, read-only, with the look of Obserwator's page: stations by kind and
  country with a search and a choice on the map, their description in words, and daily and
  hourly series, each variable under the name Obserwator's page gives it, a total of several
  days and a doubtful value marked; the values shown to the clipboard, the server's CSV and
  HEC-DSS files, and its tables for HEC-RAS and HEC-HMS. The last answers of a server that
  does not answer stand in for it, with their date. It works with Obserwator 3.13 and with
  the names of fields and options that replace the old ones after it.
- The stations as QGIS's own OGC API layers from the server's one point, a layer per kind in
  a group of its country, with the symbols of Obserwator's map: dots from afar, then shapes,
  then names, a map tip and readable columns: a fact each with its unit, among them ČHMÚ's
  flood and drought thresholds and PIG-PIB's hydrogeology, keys in words, and no empty ones.
  The style is in the project, and what a person changes in it stays.
- „Live”, off until it is turned on in a project: the latest values of a station with their
  times and layers of the current measurements, coloured by the water state, the class
  of the precipitation or the age of the value and read again every 10 minutes.
- Hydrograf's module, where the server names Hydrograf: the flow lines, the land
  cover, the terrain model and, where it serves them, the waters of BDOT10k, the depressions
  and the storm sewers as QGIS's own tile layers, in the colours of
  Hydrograf's map, in a group of their own under the stations.
- „Send feedback”, in the panel and in the menu: a report to the operator of the service, as
  from its page, with the versions, the system, the state of the map and the address it goes
  to, all shown before it is sent.
- Any set of services behind an address, a tab each with its own terms of service. One the
  operator adds appears in an open panel by itself, one in a break opens when it is back, and
  one taken away leaves its layers in the project, with a sign beside them. A server that
  changes its public name keeps its layers, while the connection's address still answers.
- What a server sends is not trusted: its texts are shown as text, also in map tips, its names
  of files stay in the folder chosen, and a server at `https` cannot lead to `http`. A login
  is sent by `https` or to a server on the same computer only; `http` without a login works.
