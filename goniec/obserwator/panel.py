"""Obserwator's part of the panel: stations, what they measure, and map layers."""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from functools import partial
from typing import Any
from urllib.parse import urlsplit

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsCsException,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
)
from qgis.gui import QgsMapTool, QgsMapToolEmitPoint
from qgis.PyQt.QtCore import QAbstractListModel, QModelIndex, Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from goniec.obserwator import answers
from goniec.obserwator.answers import Collection, Dataset, Station
from goniec.obserwator.layers import ogcapi_layer
from goniec.obserwator.series import SeriesTab, unverified_text
from goniec.obserwator.tables import fill, table
from goniec.server import AnswerError, Lines
from goniec.shell.layer_list import LayerList, add_to_map
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, Latest, not_understood, why
from goniec.shell.scroll import scrolled
from goniec.shell.texts import tr

PAUSE_MS = 3_000
"""How long before a list without the stations is asked for again."""


def kind_text(kind: str) -> str:
    """Return a kind of stations in words; a new one as the server names it."""
    return {
        "hydro": tr("hydrological"),
        "meteo": tr("meteorological"),
        "groundwater": tr("hydrogeological"),
        "sea": tr("oceanographic"),
    }.get(kind, kind)


def property_text(name: str) -> str:
    """Return the name of a property of the catalog in words, with its unit."""
    return {
        "station_code": tr("Code"),
        "name": tr("Name"),
        "kind": tr("Kind"),
        "provider": tr("Provider"),
        "river": tr("River or lake"),
        "river_km": tr("River kilometre [km]"),
        "hydrographic_code": tr("Hydrographic code"),
        "catchment_area_km2": tr("Catchment area [km²]"),
        "gauge_zero_m": tr("Gauge zero [m]"),
        "gauge_zero_datum": tr("Datum of the gauge zero"),
        "gauge_zero_vertical_crs": tr("Datum of the gauge zero"),
        "elevation_m": tr("Elevation [m]"),
        "active": tr("Active"),
        "established_year": tr("Established"),
        "province": tr("Province"),
        "district": tr("District"),
        "warning_level_cm": tr("Warning level [cm]"),
        "alarm_level_cm": tr("Alarm level [cm]"),
        "absolute_min_level_cm": tr("Lowest level [cm]"),
        "absolute_min_level_dates": tr("Lowest level, date"),
        "absolute_max_level_cm": tr("Highest level [cm]"),
        "absolute_max_level_dates": tr("Highest level, date"),
        "datasets": tr("Series"),
        "first_year": tr("First year of the series"),
        "last_year": tr("Last year of the series"),
        "meteo_kind": tr("Type of station"),
        "groundwater_kind": tr("Type of point"),
        "location_uncertainty_m": tr("Uncertainty of the location [m]"),
        "location_missing_reason": tr("Why there is no location"),
    }.get(name, name)


def value_text(name: str, value: object) -> str:
    """Return the value of a property in words; a new one as the server gives it."""
    if value is True or value is False:
        return tr("yes") if value else tr("no")
    text = answers.shown(value)
    if name == "kind":
        return kind_text(text)
    if name == "gauge_zero_vertical_crs":
        system = QgsCoordinateReferenceSystem(text)
        return f"{system.description()} ({text})" if system.isValid() else text
    return {
        ("meteo_kind", "climate"): tr("climatological"),
        ("meteo_kind", "precipitation"): tr("precipitation only"),
        ("meteo_kind", "synop"): tr("synoptic"),
        ("groundwater_kind", "bore"): tr("observation borehole"),
        ("groundwater_kind", "spring"): tr("spring"),
        ("location_missing_reason", "none"): tr("the provider gives none"),
        ("location_missing_reason", "zero"): tr("the provider gives zeros"),
        ("location_missing_reason", "outside_country"): tr(
            "outside the provider's country"
        ),
    }.get((name, text), text)


def threshold_text(name: str) -> str:
    """Return a threshold in words; a new one as the server names it."""
    return {
        "spa1": tr("Flood degree 1"),
        "spa2": tr("Flood degree 2"),
        "spa3": tr("Flood degree 3"),
        "q50": tr("50-year flood"),
        "drought": tr("Drought"),
    }.get(name, name)


_LEFT_OUT = ("location_source", "details_source", "river_order", "profiles")
"""Properties that are keys of the server, not words for a person."""


def described(
    station: Station, datasets: Mapping[str, Dataset]
) -> list[tuple[str, str]]:
    """Return the properties of a station that say something to a person, in words.

    The rest, a provider's own groups among them, is in the station's map layer.
    """
    rows = []
    for name, value in station.properties.items():
        if value is None or value == "" or name in _LEFT_OUT:
            continue
        if name == "gauge_zero_vertical_crs" and station.properties.get(
            "gauge_zero_datum"
        ):
            continue  # the older name gives the same datum in the provider's word
        if name == "datasets":
            titles = (
                datasets[key].title if key in datasets else key
                for key in station.datasets
            )
            rows.append((property_text(name), ", ".join(titles)))
        elif name == "thresholds":
            rows += [
                (
                    f"{threshold_text(each.name)}: "
                    f"{each.variable} [{answers.unit_text(each.unit)}]",
                    answers.shown(each.value),
                )
                for each in answers.read_thresholds(value)
            ]
        elif not (isinstance(value, str) and value.startswith("{")):
            rows.append((property_text(name), value_text(name, value)))
    return rows


def station_line(station: Station) -> str:
    """Return a station's name, river and provider."""
    parts = (station.name, station.river, station.provider)
    return " · ".join(part for part in parts if part)


class StationList(QAbstractListModel):  # type: ignore[misc]
    """The stations a search leaves, by name."""

    def __init__(self) -> None:
        super().__init__()
        self.stations: list[Station] = []

    def show(self, stations: list[Station]) -> None:
        """Show these stations."""
        self.beginResetModel()
        self.stations = stations
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | None = None) -> int:  # noqa: N802
        """Return how many there are."""
        return len(self.stations)

    def data(self, index: QModelIndex, role: int = 0) -> str | None:
        """Return a station's line, its kind as the tool tip."""
        station = self.stations[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{station_line(station)} · {station.code}"
        if role == Qt.ItemDataRole.ToolTipRole:
            return kind_text(station.kind)
        return None


class ObserwatorModule(Module):
    """Stations, current data, series and layers of one Obserwator."""

    TOOL = "obserwator"
    MAJORS = ("1",)
    AFTER_READING = frozenset({"stations", "series"})

    def __init__(self, context: Context) -> None:
        super().__init__(context)
        self._lines = {"stations": Lines(), "current": Lines(), "series": Lines()}
        self._stations: dict[str, list[Station]] = {}
        self._datasets: dict[str, Dataset] = {}
        self._definitions: dict[str, str] = {}
        self._latest: set[tuple[str, str]] = set()
        self._tries = 3
        self._again = QTimer(self)
        self._again.setSingleShot(True)
        self._again.timeout.connect(self._ask_collections)
        self._current = Latest(context.network)
        self._station: Station | None = None
        self._former_tool: QgsMapTool | None = None
        capabilities = context.service.capabilities

        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Name, river or code"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._list_stations)
        self.pick_button = QPushButton(tr("Pick on the map"))
        self.pick_button.setCheckable(True)
        self.pick_button.toggled.connect(self._pick)
        self.center_button = QPushButton(tr("Show on the map"))
        self.center_button.clicked.connect(self._center)
        self.center_button.setEnabled(False)
        self.model = StationList()
        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setUniformItemSizes(True)
        self.list.selectionModel().currentChanged.connect(self._clicked)
        self.count = QLabel()
        maps = QHBoxLayout()
        maps.addWidget(self.pick_button)
        maps.addWidget(self.center_button)
        upper = QWidget()
        above = QVBoxLayout(upper)
        above.setContentsMargins(0, 0, 0, 0)
        above.addWidget(self.search)
        above.addLayout(maps)
        above.addWidget(self.list, 1)
        above.addWidget(self.count)

        self.about: QTableWidget = table(wraps=True)
        self.now = QWidget()
        self.now_table: QTableWidget = table(wraps=True)
        self.now_text = QLabel()
        self.now_text.setWordWrap(True)
        self.now_text.setTextFormat(Qt.TextFormat.PlainText)
        self.refresh_button = QPushButton(tr("Refresh"))
        self.refresh_button.clicked.connect(self._ask_current)
        below = QVBoxLayout(self.now)
        below.addWidget(self.now_text)
        below.addWidget(self.now_table, 1)
        below.addWidget(self.refresh_button)
        self.series = SeriesTab(context, partial(self._set_lines, "series"))
        self.details = QTabWidget()
        self.details.addTab(self.about, tr("Station"))
        if "current" in capabilities:
            self.details.addTab(self.now, tr("Now"))
        if "series" in capabilities:
            self.details.addTab(scrolled(self.series), tr("Series"))
        self.details.setEnabled(False)
        self.title = QLabel()
        self.title.setWordWrap(True)
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setStyleSheet("font-weight: bold")
        self.title.hide()
        lower = QWidget()
        chosen = QVBoxLayout(lower)
        chosen.setContentsMargins(0, 0, 0, 0)
        chosen.addWidget(self.title)
        chosen.addWidget(self.details, 1)

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(upper)
        split.addWidget(lower)
        split.setSizes([100, 200])
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 2)
        self.layers = LayerList(self._add_layers)
        pages = QTabWidget()
        pages.addTab(split, tr("Stations"))
        pages.addTab(self.layers, tr("Layers"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.status)
        layout.addWidget(pages, 1)

        self._tool = QgsMapToolEmitPoint(context.iface.mapCanvas())
        self._tool.canvasClicked.connect(self._picked)
        self._tool.deactivated.connect(self._pick_ended)
        self._set_lines("stations", context.service.lines)
        if context.ogcapi is None:
            self.say(tr("This server has no stations and no map layers."))
        else:
            self._ask_collections()
        if "series" in capabilities:
            self._ask_datasets(None)
        if capabilities & {"current", "series"}:
            url = answers.query(context.base, "variables list")
            context.network.get(url, self._defined)

    def leave(self) -> None:
        """Give the map's tool back and ask no more."""
        self._again.stop()
        self.pick_button.setChecked(False)

    def _set_lines(self, place: str, lines: Lines) -> None:
        self._lines[place] = lines
        shown = Lines()
        for each in self._lines.values():
            shown |= each
        self.context.show_lines(shown)

    # --- what the server serves -----------------------------------------------

    def _ask_collections(self) -> None:
        self.ask_kept(f"{self.context.ogcapi}collections", self._listed)

    def _listed(self, body: bytes) -> None:
        """List the layers and ask for the stations of each provider."""
        collections = answers.read_collections(body)
        has_stations = "stations" in self.context.service.capabilities
        if not collections and has_stations and self._tries:
            # a front lists them a moment after it learns that they are there
            self._tries -= 1
            self._again.start(PAUSE_MS)
            return
        self._set_lines("stations", Lines())
        for each in collections:
            self.layers.offer(each.title, each)
            if each.kind is not None:
                self._latest.add((each.provider, each.kind))
            else:
                self._stations[each.id] = []
                self.ask_kept(
                    f"{self._items(each)}?limit={answers.STATION_PAGE}",
                    partial(self._add_stations, each.id),
                )

    def _items(self, collection: Collection) -> str:
        return f"{self.context.ogcapi}collections/{collection.id}/items"

    def _add_stations(self, collection: str, body: bytes) -> None:
        page = answers.read_stations(body)
        self._stations[collection] += page.stations
        self._set_lines("stations", self._lines["stations"] | page.lines)
        self._list_stations()
        if page.next:
            self.ask_kept(page.next, partial(self._add_stations, collection))

    def _ask_datasets(self, cursor: str | None) -> None:
        url = answers.query(
            self.context.base, "datasets list", limit=1000, cursor=cursor
        )
        self.context.network.get(url, self._registered)

    def _registered(self, answer: Answer) -> None:
        """Take the titles and the units; without them the keys are shown."""
        if answer.error:
            self.say(why(answer))
            return
        try:
            datasets, cursor = answers.read_datasets(answer.body)
        except AnswerError:
            self.say(not_understood())
            return
        self._datasets |= datasets
        if cursor is None:
            self.series.set_datasets(self._datasets)
            self._describe()
        else:
            self._ask_datasets(cursor)

    def _defined(self, answer: Answer) -> None:
        """Take what each variable is; without it the names stand alone."""
        if not answer.error:
            with contextlib.suppress(AnswerError):
                self._definitions = answers.read_variables(answer.body)
                self.series.set_definitions(self._definitions)

    # --- a station ------------------------------------------------------------

    def _all(self) -> list[Station]:
        return [each for stations in self._stations.values() for each in stations]

    def _list_stations(self) -> None:
        """List what the search leaves; the chosen station stays chosen."""
        stations = self._all()
        found = answers.matching(stations, self.search.text())
        found.sort(key=lambda each: each.words)
        self.model.show(found)
        self.count.setText(
            tr("{shown} of {total}", shown=len(found), total=len(stations))
        )

    def _clicked(self, index: QModelIndex) -> None:
        if index.isValid():
            self.choose(self.model.stations[index.row()])

    def choose(self, station: Station) -> None:
        """Show a station: its description, its latest values and its series."""
        if station is self._station:
            return
        self._station = station
        self.title.setText(f"{station_line(station)} · {kind_text(station.kind)}")
        self.title.show()
        self.details.setEnabled(True)
        self.center_button.setEnabled(station.point is not None)
        self._describe()
        if "current" in self.context.service.capabilities:
            self._ask_current()
        if "series" in self.context.service.capabilities:
            self.series.set_station(station)

    def _describe(self) -> None:
        if self._station is not None:
            rows = described(self._station, self._datasets)
            fill(self.about, (tr("Property"), tr("Value")), rows)

    def _ask_current(self) -> None:
        if self._station is None:
            return
        fill(self.now_table, (), ())
        self._set_lines("current", Lines())
        self.now_text.setText(tr("Reading…"))
        url = answers.query(
            self.context.base,
            "current read",
            provider=self._station.provider,
            kind=self._station.kind,
            station=self._station.code,
        )
        self._current.get(url, self._show_current)

    def _show_current(self, answer: Answer) -> None:
        if answer.error:
            self.now_text.setText(self._no_current(answer))
            return
        try:
            current = answers.read_current(answer.body)
        except AnswerError:
            self.now_text.setText(not_understood())
            return
        if not current.readings:
            self.now_text.setText(tr("The server has no current data of this station."))
            return
        fill(
            self.now_table,
            (tr("Variable"), tr("Value"), tr("Time (UTC)")),
            [
                (
                    answers.variable_text(each.variable, self._definitions),
                    f"{answers.shown(each.value)} {answers.unit_text(each.unit)}",
                    answers.time_text(each.time),
                )
                for each in current.readings
            ],
        )
        is_verified = all(each.tier == "verified" for each in current.readings)
        self.now_text.setText("" if is_verified else unverified_text())
        self._set_lines("current", current.lines)

    def _no_current(self, answer: Answer) -> str:
        """Return why there are no latest values.

        A server refuses those it does not offer in the words of its options; the list
        of its collections says for whose stations it has them.
        """
        assert self._station is not None
        served = (self._station.provider, self._station.kind) in self._latest
        if answer.status in (400, 403) and not served:
            return tr("The server has no current data of this provider's stations.")
        return why(answer)

    # --- the map --------------------------------------------------------------

    def _has_map(self) -> bool:
        """Tell whether QGIS shows its map, and say why there is nothing to see."""
        canvas = self.context.iface.mapCanvas()
        # QGIS 3 shows its start page instead of the map, QGIS 4 in front of it
        middle = canvas.mapTo(canvas.window(), canvas.rect().center())
        shown: bool = canvas.isAncestorOf(canvas.window().childAt(middle))
        text = tr(
            "QGIS still shows its start page. Open a project, or add a layer in the "
            "tab „Layers”, to see the map."
        )
        if not shown:
            self.say(text)
        elif self.status.text() == text:
            self.say("")
        return shown

    def _to_map(self, inverse: bool = False) -> QgsCoordinateTransform:
        """Return the way from longitude and latitude to the map, or back."""
        crs = self.context.iface.mapCanvas().mapSettings().destinationCrs()
        ends = (QgsCoordinateReferenceSystem("EPSG:4326"), crs)
        return QgsCoordinateTransform(
            *(reversed(ends) if inverse else ends), QgsProject.instance()
        )

    def _center(self) -> None:
        assert self._station is not None
        assert self._station.point is not None
        if not self._has_map():
            return
        canvas = self.context.iface.mapCanvas()
        to_map = self._to_map()
        place = QgsPointXY(*self._station.point)
        point = to_map.transform(place)
        if canvas.extent().isNull():  # a map without a layer yet has no scale to keep
            around = QgsRectangle.fromCenterAndSize(place, 0.2, 0.2)
            canvas.setExtent(to_map.transformBoundingBox(around))
        canvas.setCenter(point)
        canvas.refresh()
        canvas.flashGeometries([QgsGeometry.fromPointXY(point)])

    def _pick(self, on: bool) -> None:
        canvas = self.context.iface.mapCanvas()
        if on and not self._has_map():
            self.pick_button.setChecked(False)
        elif on:
            self._former_tool = canvas.mapTool()
            canvas.setMapTool(self._tool)
        elif canvas.mapTool() is self._tool:
            canvas.unsetMapTool(self._tool)
            if self._former_tool is not None:
                canvas.setMapTool(self._former_tool)

    def _pick_ended(self) -> None:
        """Show that a person took another tool of the map."""
        self.pick_button.blockSignals(True)
        self.pick_button.setChecked(False)
        self.pick_button.blockSignals(False)

    def _picked(self, point: QgsPointXY, button: Any = None) -> None:
        """Choose the station nearest to a click, within the reach of a finger."""
        reach = 4 * QgsMapTool.searchRadiusMU(self.context.iface.mapCanvas())
        around = QgsRectangle(
            point.x() - reach, point.y() - reach, point.x() + reach, point.y() + reach
        )
        back = self._to_map(inverse=True)
        try:
            box = back.transformBoundingBox(around)
            place = back.transform(point)
        except QgsCsException:  # a click outside the reach of the map's projection
            return
        station = answers.nearest(
            self._all(),
            (place.x(), place.y()),
            (box.xMinimum(), box.yMinimum(), box.xMaximum(), box.yMaximum()),
        )
        if station is None:
            return
        self.choose(station)
        if station not in self.model.stations:
            self.search.clear()  # the list shows the station chosen
        row = self.model.stations.index(station)
        self.list.setCurrentIndex(self.model.index(row))

    # --- layers ---------------------------------------------------------------

    def _add_layers(self, collections: list[Collection]) -> None:
        self.say("")
        ogcapi = self.context.ogcapi
        if ogcapi and collections and self.context.network.authcfg_for(ogcapi):
            then = partial(self._add_private, collections)
            self.context.network.get(ogcapi, then)
        else:
            self._add_each(collections)

    def _add_private(self, collections: list[Collection], answer: Answer) -> None:
        """Add layers with an authentication, unless QGIS would send it elsewhere too.

        QGIS reads the addresses its landing page names with the layer's authentication,
        whoever's they are: a front names each tool's definition at the tool's site.
        """
        if answer.error:
            self.say(why(answer))
            return
        try:
            followed = answers.read_landing(answer.body, answer.url)
        except AnswerError:
            self.say(not_understood())
            return
        for address in followed:
            if not self.context.network.authcfg_for(address):
                self.say(
                    tr(
                        "QGIS would send this connection's authentication to {host} "
                        "too. For these layers add a connection to that address.",
                        host=urlsplit(address).netloc,
                    )
                )
                return
        self._add_each(collections)

    def _add_each(self, collections: list[Collection]) -> None:
        for each in collections:
            # one feature brings the lines of the collection's data
            self.context.network.get_as_layer(
                f"{self._items(each)}?limit=1", partial(self._add_layer, each)
            )

    def _add_layer(self, collection: Collection, answer: Answer) -> None:
        if answer.error:
            self.say(f"{collection.title}: {why(answer)}")
            return
        ogcapi = self.context.ogcapi
        assert ogcapi is not None
        try:
            lines = answers.read_stations(answer.body).lines
        except AnswerError:
            self.say(not_understood())
            return
        layer = ogcapi_layer(
            collection, ogcapi, lines, self.context.network.authcfg_for(ogcapi)
        )
        if layer.isValid():
            add_to_map(layer)
        else:
            self.say(
                tr(
                    "QGIS could not read the layer {name}. The reason is in its log: "
                    "View → Panels → Log Messages.",
                    name=layer.name(),
                )
            )
