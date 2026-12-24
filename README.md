# Goniec: a QGIS plugin over the servers of the Nogat tools

## What it is

Goniec is a QGIS plugin for people who work with water and weather data. It connects to
a server of the [Nogat](https://github.com/Daldek/Nogat) ecosystem's tools, the public
one or your own, and shows what the server serves: stations with their readings and
series, streams and land cover. It only reads: it computes nothing and keeps no data of
its own.

## Installation

Prerequisites: QGIS 3.44 or newer, 4.x included, and Git.

```sh
git clone https://github.com/Daldek/Goniec.git
cp -r Goniec/goniec "<QGIS profile>/python/plugins/"
```

„Settings → User profiles → Open active profile folder” in QGIS shows the profile's
folder. Turn the plugin on in „Plugins → Manage and install plugins”, under „Installed”.

## First use

1. Open the panel with Goniec's button, or with „Web → Goniec”.
2. Choose a server and click „Connect”.
3. Read the server's terms of service and accept them; the panel then opens.
4. Search a station, or pick one on the map, to see its latest values and its series.
5. Add the stations or the latest readings to the map in the tab „Layers”, and the
   streams, the land cover or the terrain in Hydrograf's tab, where the server has one.

## More

- [Usage guide](https://github.com/Daldek/Goniec/blob/main/docs/USAGE.md)
- [Changelog](https://github.com/Daldek/Goniec/blob/main/CHANGELOG.md)
- [Licence](https://github.com/Daldek/Goniec/blob/main/LICENSE)

GPL-2.0-or-later licence · Author: Piotr de Bever ([Daldek](https://github.com/Daldek))
