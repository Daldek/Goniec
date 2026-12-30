# Usage

## Connections

The first time the panel asks for the address of a server. Goniec knows Obserwator and
Hydrograf for now; more tools will follow. Ask the server's operator for the address, or
[run an Obserwator of your own](https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md#deploying-an-instance-for-an-operator).
Goniec keeps the address once a service answers there; from then on it connects by itself
when you open the panel.

For more connections, or a service that asks for a password, open „Settings → Options →
Goniec”, also by the cogwheel in the panel or „Plugins → Goniec → Settings…”. The
connection you mark there is the one in use, a new one at once. „Add…” takes:

| Field | Value |
|---|---|
| Name | any name no other connection has |
| Address | the server's address, such as `https://example.org`; the path `/api/v1/server` is added when it is missing |
| Authentication | a configuration of QGIS's authentication manager, for a server that asks for one |

Goniec keeps no password: QGIS's authentication manager does. The authentication is sent
to the connection's own address only (its scheme, host and port), not to the addresses the
server names for its services. For a private service at another address, add a connection
to that address. It needs an `https` address, or a server on your own computer: Goniec sends
no login unencrypted.

An `http` address without a login works too. It is for a server on your own network: what
goes there is not encrypted.

A server at an `https` address needs a certificate QGIS trusts. QGIS takes the authorities
the operating system trusts. When the server's certificate comes from an authority of your
own that the system does not know, add that authority's certificate in QGIS: „Settings →
Options → Authentication → Manage Certificates → Authorities”, the button with the plus.
Do not ignore the error instead: an ignored one hides a forged server too, and in QGIS 4 the
panel then works while the map layers get no data. Goniec tries each layer's connection as
QGIS makes it before it adds the layer, and says why when it fails.

## The terms of service

A service open to others names its terms of service. Goniec shows them with the sources of
the data before it asks the service for any data, and again when their version changes.
Without your consent it shows none of its data; another service of the server does not wait
for it. A tool's own server, such as one on your computer, has none.

## What the panel shows

The panel shows the services of the server that Goniec knows, Obserwator and Hydrograf, with
the look of their pages in the browser and in QGIS's light or dark theme: a tab each, or no
tabs for one alone. Instead of a service's content its tab says when the service is
unavailable, or speaks a version of its API that Goniec does not know. A service the operator
adds later appears by itself, and one that was unavailable opens when it is back:
[Servers](SERVERS.md) has every case. When there is no
connection it says why, with a button to the settings. A server that has just started reads
its data first: the panel says so, and Goniec opens it by itself once the stations and the
series are there.

The strip at the bottom names the sources of what you see, those of one licence together.
„Sources and terms” shows them in full with the terms of the providers; „Terms of service”
opens those of the server.

## Stations

The list holds the stations of every provider the server serves, those with measurements
first. Search by name, river or code, without regard to case and diacritics. The filters
leave the kinds you tick, the countries' kinds you press (the number is that of stations
with series) and, unless you untick it, only the stations in operation. „Pick on the map”
chooses the station nearest to your next click on the map; it needs a map: on QGIS's start
page add a layer or open a project first.

A station opens as a card; „Stations” leads back to the list and „Show on the map” centres
the map on it. Its sections fold:

| Section | Shows |
|---|---|
| Information on the station | what the provider's catalog says of the station, in words; the datum of the gauge zero in the provider's name of it or with its EPSG code |
| Current measurements | with „Live” on: the latest values with their units and times in UTC; „operational data, unverified” unless the provider verified them |
| Measurement data | the station's series: choose the data, the variables and the days, then „Show” |
| Download | the files of the station, as on Obserwator's page: its whole series, the stored results of the analyses, the hand-off to Hydrolog; and the forms for HEC-RAS and HEC-HMS |

A section is absent when the server does not serve its data. What only one provider says of
its stations is there too: PIG-PIB's hydrogeology, Copernicus Marine's platforms. Keys that
only the server uses are left out. ČHMÚ's flood degrees are its own for the gauge:
1 vigilance, 2 readiness, 3 danger.

A variable has the name Obserwator's page gives it, such as „H — water level”; point at one
in „Measurement data” to read what it is. With many variables the list scrolls: untick those
you do not need.

Some providers give the water level as an elevation already, such as Syke at many gauges in
Finland. Where Obserwator says so, the card and the table show metres above sea level with
the name of the height system, such as „92.30 m a.s.l. (NN)”, and what the catalog adds for
another system is a correction, not a gauge zero. The files, HEC's tables and the map layers
keep the server's values and units.

„Measurement data” opens on the year of the station's newest value. The line above the table says when
the values are unverified, or the output of a model and not observations. The column
„Remarks” is there when a value shown needs one:

| Remark | Means |
|---|---|
| sum of several days | precipitation collected over several days and given on the last of them: no value of one day |
| the provider's error | the provider published a value known to be wrong, so there is none |
| quality 2 | the provider's own code of the value's quality, when it is not 0 |

„Copy” takes the column along. The CSV has every flag and code of the server. From Obserwator 3.18
its years are `hydro_year` and `calendar_year`; an older server adds `year`, which repeats
one of them.

„Hourly values” stands among the data of a hydrological station whose hours the server
serves, and opens on the last week of those it has stored; the hours after them are in
„Current measurements”.
Their times and the days you choose are in UTC: an hour behind the clock in Poland and
Czechia in winter, two in summer.

When the server does not answer, the panel shows what it served last and says when.

## Taking values with you

- „Copy” puts the rows shown on the clipboard, separated by tabs, with a decimal point.
- „Save CSV…” under „Measurement data” saves the server's own file of the chosen days,
  sources and terms included.
- „The station's measurements” in „Download” saves a series of the station from its first day
  to its last, whatever is chosen in „Measurement data”: CSV, JSON or Parquet, under the
  name Obserwator gives the file. Its version, licence and terms stand below.
- „The same from the command line” is the command that makes the same file with an Obserwator
  of your own.
- „What the fields are” beside a file lists its columns with their meaning and unit, in the
  server's words (Obserwator after 3.18). An older server has no such list and no link.
- „Copy the table” gives water level (H) and discharge (Q) in the form HEC-RAS or HEC-HMS
  takes in its editor. The start, the interval and the type to set there stand below the
  button, with the number of rows. The „i” beside the program says how it takes gaps and
  days and where to paste. HEC-HMS takes one variable at a time.
  „Stage” is an elevation in the height system of the gauge zero where the station has one;
  without a zero, as at ČHMÚ's gauges, only metres above it can be had. The DSS file does
  not say which of the two it holds.
  Where the level is an elevation already, „Stage” has its own height system first and, with
  the correction the server adds, the other one.
  „Time zone” is that of the start and the end of an hourly table: UTC, or UTC+01:00 all year,
  which is Polish winter time and an hour behind the clock in summer. The values are those of
  the same hours in either.
- „Save HEC-DSS…” saves the same as a DSS file, where the server writes them.
- „Results of the analyses” saves what the server has computed and stored, all in one file or
  each analysis alone, as JSON or CSV. Goniec computes none.
- „Hand-off to Hydrolog” copies or saves a series for Hydrolog, the daily values or the
  annual highest discharges, for the years you choose. It is there for a gauge of a state
  service on a server that has a Hydrolog too. The „i” beside the title says where Hydrolog
  takes it.
- QGIS works on while a file comes, and „Cancel” stops it. The file is in its place only when
  it is whole: a download that fails, or that you stop, leaves the former file as it was. So
  does an empty answer, a web page, such as the login of a hotel's network, and a redirect to
  another address. Going back to the list or to another station stops it too.

The clipboard holds the values only: name their sources, which the strip shows, where you
use them.

## Map layers

„Layers” lists the stations by country and kind. Tick what you want and click „Add to the
map”. The layers go into the group „Obserwator” of your project, in a group of their country.
Move, rename and order them as you like: Goniec finds its groups again and adds no layer
twice.

A layer has the symbols of Obserwator's map: a triangle is a hydrological station, a circle a
meteorological, a diamond a hydrogeological and a square an oceanographic one; a hollow
symbol is a station the server has no measurements of, a pale one is closed. From afar the
stations are dots, from about 1:1 500 000 symbols, and from 1:200 000 they have their names.
„Show Map Tips” of QGIS tells the station's name, river, provider and years at the pointer.

The layer is QGIS's own layer of an „OGC API – Features”, with its style in the project: a
project with it opens without Goniec too, looks the same, and asks the server for the
stations. Change the style as you like; Goniec never sets it again. Its sources and terms are
in the layer's properties, under „Metadata”: name them where you show or publish the map.

The attribute table, a form and „Identify Features” show the same words as the card: each
fact has a column of its own with its unit, such as „Threshold of flood degree 1 (vigilance):
H [cm]” of a Czech gauge, and a key of the server its words. A column no station of the
layer has a value for is hidden, and so are the server's own keys; „Organize Columns…” in
the attribute table brings one back.

The columns „thresholds”, „hydrogeology”, „platform”, „fmi”, „smhi” and „syke” are hidden
too: they hold all those facts as one text for programs. „Save Features As…” of QGIS ticks
hidden columns as well: untick these when you export. The names of the fields in the file are
the short ones, `threshold_h_spa1_cm`, unless you choose the aliases there.

Two things are QGIS's own. It gives a missing whole number as 0, so the hidden `first_year`
has zeros and the column you see is `first_year_given`, which stays empty. And it reads a
column that begins with dates as dates: where the provider writes a longer text, such as two
days of the highest level, the column is empty and the station's card has the text.

QGIS sends a layer's authentication to every address the server's OGC API names. When one of
them is not the connection's own, as on a private front whose tools have sites of their own,
Goniec adds no such layer and names the address: add a connection to it.

## Live

„Live” is off in a new project: Goniec then asks for no current measurement. Tick it and the
card of a station has its latest values, and the project gets layers of the current
measurements: in the countries that have layers of Goniec, or in all where there are none.
The project remembers the choice.

- A symbol is full for a value of the last 2 hours, hollow for one of the last 26 hours and
  pale violet without a current one. Meteorological stations have the colours of the
  precipitation of the last 10 minutes, and Polish gauges those of the water state where
  the server gives it (Obserwator from 3.17).
- The time of a value stands beside it, on the map and in the map tip, and an old one is
  marked as not current.
- A server that is still reading its current data is asked again for some minutes, and the
  layer comes when they are there.
- QGIS reads a layer again every 10 minutes while it is drawn; a hidden one costs nothing.
  „Refresh” in the card reads the station's values again.
- Turn „Live” off and these layers leave the project. One whose style you changed stays, and
  is not read again.

A project saved with live layers keeps no values: opened without the network, those layers
are empty.

## Hydrograf's layers

Where the server runs Hydrograf, its tab lists the map layers. Click one to read what it
shows; tick those you want and click „Add to the map”.

A server has those of them that its operator prepared:

| Layer | Shows |
|---|---|
| Storm sewers | the pipes and nodes of a network the server's operator loaded, where he offers it: ask him for the terms of its owner |
| Terrain depressions | the places of the terrain model without an outflow, the darker the deeper: an image |
| Watercourses | the rivers, canals and ditches of BDOT10k |
| Water bodies | the lakes, ponds and broad rivers of BDOT10k |
| Flow lines from 1 ha, 10 ha, 1 km², 10 km² | lines along which water runs down, computed from the terrain model, from the place where they drain at least that area; the more a line drains, the wider it is |
| Land cover | the classes of BDOT10k, half transparent; the tab lists their colours, since QGIS has no legend of such a layer |
| Terrain model | the heights in colours with hill shading, half transparent: an image, without the heights as numbers |

The flow lines are computed, not surveyed: a line may be dry, or a ditch. For a wide view
take those from a larger area.

The layers go into the group „Hydrograf” of your project, under the points, lines and areas
it already has, the flow lines over the land cover and the terrain. A layer is QGIS's own, of
vector tiles or, for the terrain, of images: change its style as you like, and a project with
it opens without Goniec too. „Identify Features” shows the properties of a line or an area by
the server's names: QGIS has no other names for tiles. The sources and terms are in the
layer's properties, under „Metadata”; name them where you show or publish the map.

„Zoom to layer” leads to the area the server has data of. QGIS does not keep that area in a
project: opened again, it shows the whole world, where the layer is not drawn. The tiles
begin at a scale of some 1:2 000 000: zoom in to see them. QGIS does not ask again for a
tile the server refused while it was busy: where a part of the map stays empty, use „Refresh”.

## When a service is away

A layer whose service gives no data now stays in the project, with a crossed circle beside it
in QGIS's list of layers while the panel is open; point at it to read why. It works again
when the service is back. The layers of stations are read as the project is opened: when the
service was away then, open the project again.

## Reporting a bug or an idea

The speech bubble at the top of the panel, or „Plugins → Goniec → Send feedback…”, opens a
form as on Obserwator's page. The report goes to the operator of the service shown, to the
server the form names; closing the form stops one that is on its way. With your text go the
versions of Goniec and QGIS, the operating system, the coordinate system, the scale and
Goniec's layers of the map, and the open station; the form shows them all.
Where no service takes reports, the button opens the
[issues on GitHub](https://github.com/Daldek/Goniec/issues).

## Requests

Goniec sends `GET` requests, and one `POST` when you send a report, through QGIS's network
settings (its proxy, its timeout and its disk cache). An answer still fresh comes from the
cache; another is asked for again with its `ETag`. Answers come in Polish when QGIS is in
Polish, else in English.

## Tested with

QGIS 3.44 and 4.4 on Linux. Windows and macOS are untested. Obserwator 3.13 to 3.20, whose
new names of fields Goniec reads beside the old ones, and Hydrograf 0.15 and 0.16.
