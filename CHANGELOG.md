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
  each service it knows, or says why it cannot. In English and Polish.
