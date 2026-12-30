# Goniec: a QGIS plugin over the servers of the Nogat tools

## What it is

Goniec is a QGIS plugin for people who work with water and weather data. It connects to
a server of the [Nogat](https://github.com/Daldek/Nogat) ecosystem's tools, an operator's
or your own, and shows what the server serves: stations with their readings and
archive series, and current measurements when you ask for them; where the server runs
Hydrograf, its map layers too. For now it knows these two tools, Obserwator and Hydrograf;
more will follow. It only reads: it computes nothing and keeps no data of its own.

## Installation

Prerequisites: QGIS 3.44 or newer, 4.x included. In QGIS open „Plugins → Manage and
install plugins”, then either:

- **From QGIS's plugin repository:** under „Settings” tick „Show also Experimental
  Plugins”, then find „Goniec” under „All” and click „Install Experimental Plugin”.
- **From a file:** download `goniec-<version>.zip` of the
  [latest release](https://github.com/Daldek/Goniec/releases/latest), then „Install from ZIP”. A
  release is there some days before QGIS's volunteers approve it for their repository.

## First use

1. Open the panel with Goniec's button, or with „Plugins → Goniec”. Give the address
   of a server and click „Connect”. Ask its operator for it, or
   [run an Obserwator of your own](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md#deploying-an-instance-for-an-operator).
2. Read the server's terms of service and accept them; the stations then come.
3. Search a station, or pick one on the map, to see its description and its series.
4. Add the stations of a country to the map in „Layers”: they come with their symbols.
5. Tick „Live” to see the current measurements too.

## More

- [Usage guide](https://github.com/Daldek/Goniec/blob/main/docs/USAGE.md)
- [Servers: what an operator does so that a service appears](https://github.com/Daldek/Goniec/blob/main/docs/SERVERS.md)
- [Changelog](https://github.com/Daldek/Goniec/blob/main/CHANGELOG.md)
- [Licence](https://github.com/Daldek/Goniec/blob/main/LICENSE)

GPL-2.0-or-later licence · Author: Piotr de Bever ([Daldek](https://github.com/Daldek))
