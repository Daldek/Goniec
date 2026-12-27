# Usage

## Connections

The panel lists „Latarnik”, the public server of the Nogat tools, and the connections you
add. Choose one and click „Connect”. „Add…” takes:

| Field | Value |
|---|---|
| Name | any name no other connection has |
| Address | the server's address, such as `http://127.0.0.1:8001` for a server on your computer; the path `/api/v1/server` is added when it is missing |
| Authentication | a configuration of QGIS's authentication manager, for a server that asks for one |

Goniec keeps no password: QGIS's authentication manager does. The authentication is sent
to the connection's own address only (its scheme, host and port), not to the addresses the
server names for its services. For a private service at another address, add a connection
to that address.

A server at an `https` address needs a certificate QGIS trusts. QGIS takes the authorities
the operating system trusts. When the server's certificate comes from an authority of your
own that the system does not know, add that authority's certificate in QGIS: „Settings →
Options → Authentication → Manage Certificates → Authorities”, the button with the plus.
Do not ignore the error instead: an ignored one hides a forged server too, and in QGIS 4 the
panel then works while the map layers get no data. Goniec tries each layer's connection as
QGIS makes it before it adds the layer, and says why when it fails.

## The terms of service

A server open to others names its terms of service. Goniec shows them with the sources of
the data before it asks for any data, and again when their version changes. A tool's own
server, such as one on your computer, has none.

## What the panel shows

The panel has a tab for each service of the server that Goniec knows. Instead of the tab's
content it says when a service is unavailable, or speaks a version of its API that Goniec
does not know. A server that has just started reads its data first: the tab says so, and
Goniec opens it by itself once the stations and the series are there.

The strip at the bottom names the sources of what you see. „Sources and terms” shows them
with the terms of the providers; „Terms of service” opens those of the server.

## Obserwator

### Stations

The list holds the stations of every provider the server serves. Search by name, river or
code, without regard to case and diacritics, or click „Pick on the map” and then the map.
„Show on the map” centres the map on the chosen station. Both need a map: on QGIS's start
page add a layer or open a project first. The line above the tabs names the station they
show, also when a new search leaves it out of the list.

| Tab | Shows |
|---|---|
| Station | what the provider's catalog says of the station, in words; the datum of the gauge zero in the provider's name of it or with its EPSG code |
| Now | the latest values with their units and times in UTC; „operational data, unverified” unless the provider verified them |
| Series | the station's series: choose the data, the variables and the days, then „Show” |

A tab is absent when the server does not serve its data. Properties that are keys of the
server or a provider's own groups of data are not in „Station”: the station's map layer has
all of them, in its attribute table. ČHMÚ's flood degrees are its own for the gauge:
1 vigilance, 2 readiness, 3 danger.

A variable stands with its first words of explanation, such as „H – Water level”; point at
one in „Series” to read the whole. With many variables the list scrolls: untick those you
do not need.

„Series” opens on the year of the station's newest value. The line above the table says when
the values are unverified, or the output of a model and not observations. The column
„Remarks” is there when a value shown needs one:

| Remark | Means |
|---|---|
| sum of several days | precipitation collected over several days and given on the last of them: no value of one day |
| the provider's error | the provider published a value known to be wrong, so there is none |
| quality 2 | the provider's own code of the value's quality, when it is not 0 |

„Copy” takes the column along. The CSV has every flag and code of the server.

„Hourly values” stands among the data of a hydrological station whose hours the server
serves, and opens on the last week of those it has stored; the hours after them are in „Now”.
Their times and the days you choose are in UTC: an hour behind the clock in Poland and
Czechia in winter, two in summer.

When the server does not answer, the panel shows what it served last and says when.

### Taking values with you

- „Copy” puts the rows shown on the clipboard, separated by tabs, with a decimal point.
- „Save CSV…” saves the server's own file of the chosen days, sources and terms included.
- „Copy the table” gives water level (H) and discharge (Q) in the form HEC-RAS or HEC-HMS
  takes in its editor. The start, the interval and the type to set there stand below the
  button, with what the server says of the stage. HEC-HMS takes one variable at a time.
  „Time zone” is that of the start and the end of an hourly table: UTC, or UTC+01:00 all year,
  which is Polish winter time and an hour behind the clock in summer. The values are those of
  the same hours in either.
- „Save HEC-DSS…” saves the same as a DSS file, where the server writes them.

The clipboard holds the values only: name their sources, which the strip shows, where you
use them.

### Map layers

„Layers” lists the stations and the latest readings of each provider. Tick what you want and
click „Add to the map”. A layer added from it is QGIS's own layer of an „OGC API – Features”:
a project with it opens without Goniec too. Its sources and terms are in the layer's
properties, under „Metadata”. A layer of latest readings reads its data again every
10 minutes.

QGIS sends a layer's authentication to every address the server's OGC API names. When one of
them is not the connection's own, as on a private front whose tools have sites of their own,
Goniec adds no such layer and names the address: add a connection to it.

## Hydrograf

The tab lists the map layers the server serves. Click one to read what it shows and its
sources; tick those you want and click „Add to the map”.

| Layer | Shows |
|---|---|
| Storm sewers | the pipes and nodes of a network the server's operator loaded, where he offers it: ask him for the terms of its owner |
| Streams from 1 ha, 10 ha, 1 km², 10 km² | the flow lines computed from the terrain model, from the place where they drain at least that area; the more a line drains, the wider it is |
| Land cover | the classes of BDOT10k, half transparent; the tab lists their colours, since QGIS has no legend of such a layer |
| Terrain | the heights of the terrain model in colours with hill shading, half transparent: an image, without the heights as numbers |

The streams are computed, not surveyed: a line may be dry, or a ditch. For a wide view take
those from 1 km² or 10 km²: the finer ones run together there.

Layers added together come in the list's order, the first on top. A layer is QGIS's own, of
vector tiles or, for the terrain, of images, in the colours of Hydrograf's map: change its
style as you like, and a project with it opens without Goniec too. „Identify features”
shows the properties of a line or an area. The sources and terms are in the layer's
properties, under „Metadata”; name them where you show or publish the map.

A layer covers the area the server has data of, and „Zoom to layer” leads there. QGIS does
not keep that area in a project: opened again, „Zoom to layer” shows the whole world, where
the layer is not drawn. Its tiles begin at a scale of some 1:2 000 000: zoom in to see them.

## Requests

Goniec sends `GET` requests only, through QGIS's network settings (its proxy, its timeout
and its disk cache). An answer still fresh comes from the cache; another is asked for again
with its `ETag`. Answers come in Polish when QGIS is in Polish, else in English.

## Tested with

QGIS 3.44 and 4.4 on Linux. Windows and macOS are untested. Obserwator 3.13.0 to 3.15.0,
whose new names of fields Goniec reads beside the old ones, and Hydrograf 0.15.0.
