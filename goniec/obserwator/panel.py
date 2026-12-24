"""Obserwator's part of the panel: stations, what they measure, and map layers."""

from __future__ import annotations

from collections.abc import Callable
from functools import partial
from typing import Any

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
from qgis.PyQt.QtCore import QAbstractListModel, QModelIndex, Qt
from qgis.PyQt.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from goniec.obserwator import answers
from goniec.obserwator.answers import AnswerError, Collection, Dataset, Station
from goniec.obserwator.layers import ogcapi_layer
from goniec.obserwator.series import SeriesTab, unverified_text
from goniec.obserwator.tables import fill, table
from goniec.server import Lines
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, Latest, not_answering, not_understood, why
from goniec.shell.scroll import scrolled
from goniec.shell.texts import tr


def kind_text(kind: str) -> str:
    """Return a kind of stations in words; a new one as the server names it."""
    return {
        "hydro": tr("hydrological"),
        "meteo": tr("meteorological"),
        "groundwater": tr("groundwater"),
        "sea": tr("sea"),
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
    }.get(name, name)


def described(station: Station) -> list[tuple[str, str]]:
    """Return the properties of a station that has a value, in words."""
    rows = []
    for name, value in station.properties.items():
        if value is None or value == "":
            continue
        if value is True or value is False:
            text = tr("yes") if value else tr("no")
        elif name == "kind":
            text = kind_text(value)
        else:
            text = answers.shown(value)
        rows.append((property_text(name), text))
    return rows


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
        """Return a station's line, its code and kind as the tool tip."""
        station = self.stations[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return " · ".join(
                part for part in (station.name, station.river, station.provider) if part
            )
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"{station.code} · {kind_text(station.kind)}"
        return None


class ObserwatorModule(Module):
    """Stations, current data, series and layers of one Obserwator."""

    TOOL = "obserwator"
    MAJORS = ("1",)

    def __init__(self, context: Context) -> None:
        super().__init__(context)
        self._lines = {"stations": Lines(), "current": Lines(), "series": Lines()}
        self._stations: dict[str, list[Station]] = {}
        self._datasets: dict[str, Dataset] = {}
        self._current = Latest(context.network)
        self._station: Station | None = None
        self._former_tool: QgsMapTool | None = None
        capabilities = context.service.capabilities

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.hide()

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

        self.about: QTableWidget = table()
        self.now = QWidget()
        self.now_table: QTableWidget = table()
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

        split = QSplitter(Qt.Orientation.Vertical)
        split.addWidget(upper)
        split.addWidget(self.details)
        split.setStretchFactor(1, 2)
        self.layers = QListWidget()
        self.add_button = QPushButton(tr("Add to the map"))
        self.add_button.clicked.connect(self._add_layers)
        layered = QWidget()
        listed = QVBoxLayout(layered)
        listed.addWidget(self.layers, 1)
        listed.addWidget(self.add_button)
        pages = QTabWidget()
        pages.addTab(split, tr("Stations"))
        pages.addTab(layered, tr("Layers"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.status)
        layout.addWidget(pages, 1)

        self._tool = QgsMapToolEmitPoint(context.iface.mapCanvas())
        self._tool.canvasClicked.connect(self._picked)
        self._tool.deactivated.connect(self._pick_ended)
        self._set_lines("stations", context.service.lines)
        if context.ogcapi is None:
            self._say(tr("This server has no stations and no map layers."))
        else:
            url = f"{context.ogcapi}collections"
            self._ask_kept(url, self._listed)
        if "series" in capabilities:
            self._ask_datasets(None)

    def leave(self) -> None:
        """Give the map's tool back."""
        self.pick_button.setChecked(False)

    def _say(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def _set_lines(self, place: str, lines: Lines) -> None:
        self._lines[place] = lines
        shown = Lines()
        for each in self._lines.values():
            shown |= each
        self.context.show_lines(shown)

    # --- what the server serves -----------------------------------------------

    def _ask_kept(self, url: str, then: Callable[[bytes], None]) -> None:
        """Ask for an address whose last answer serves while the server cannot."""

        def answered(answer: Answer) -> None:
            if answer.error:
                self._say(why(answer))
                return
            if answer.kept_since is not None:
                self._say(not_answering(answer.kept_since))
            try:
                then(answer.body)
            except AnswerError:
                self._say(not_understood())

        self.context.network.get_kept(url, answered)

    def _listed(self, body: bytes) -> None:
        """List the layers and ask for the stations of each provider."""
        collections = answers.read_collections(body)
        self._set_lines("stations", Lines())
        for each in collections:
            item = QListWidgetItem(each.title)
            item.setData(Qt.ItemDataRole.UserRole, each)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            self.layers.addItem(item)
            if not each.is_latest:
                self._stations[each.id] = []
                self._ask_kept(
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
            self._ask_kept(page.next, partial(self._add_stations, collection))

    def _ask_datasets(self, cursor: str | None) -> None:
        url = answers.query(
            self.context.base, "datasets list", limit=1000, cursor=cursor
        )
        self.context.network.get(url, self._registered)

    def _registered(self, answer: Answer) -> None:
        """Take the titles and the units; without them the keys are shown."""
        if answer.error:
            self._say(why(answer))
            return
        try:
            datasets, cursor = answers.read_datasets(answer.body)
        except AnswerError:
            self._say(not_understood())
            return
        self._datasets |= datasets
        if cursor is None:
            self.series.set_datasets(self._datasets)
        else:
            self._ask_datasets(cursor)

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
        self.details.setEnabled(True)
        self.center_button.setEnabled(station.point is not None)
        rows = described(station)
        fill(self.about, (tr("Property"), tr("Value")), rows)
        if "current" in self.context.service.capabilities:
            self._ask_current()
        if "series" in self.context.service.capabilities:
            self.series.set_station(station)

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
            self.now_text.setText(why(answer))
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
            (tr("Variable"), tr("Value"), tr("Unit"), tr("Time (UTC)")),
            [
                (each.variable, answers.shown(each.value), each.unit, each.time)
                for each in current.readings
            ],
        )
        is_verified = all(each.tier == "verified" for each in current.readings)
        self.now_text.setText("" if is_verified else unverified_text())
        self._set_lines("current", current.lines)

    # --- the map --------------------------------------------------------------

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
        if on:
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
        if station in self.model.stations:
            row = self.model.stations.index(station)
            self.list.setCurrentIndex(self.model.index(row))

    # --- layers ---------------------------------------------------------------

    def _add_layers(self) -> None:
        self._say("")
        for row in range(self.layers.count()):
            item = self.layers.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                item.setCheckState(Qt.CheckState.Unchecked)
                collection = item.data(Qt.ItemDataRole.UserRole)
                # one feature brings the lines of the collection's data
                self.context.network.get(
                    f"{self._items(collection)}?limit=1",
                    partial(self._add_layer, collection),
                )

    def _add_layer(self, collection: Collection, answer: Answer) -> None:
        if answer.error:
            self._say(why(answer))
            return
        ogcapi = self.context.ogcapi
        assert ogcapi is not None
        try:
            lines = answers.read_stations(answer.body).lines
        except AnswerError:
            self._say(not_understood())
            return
        layer = ogcapi_layer(
            collection, ogcapi, lines, self.context.network.authcfg_for(ogcapi)
        )
        if layer.isValid():
            QgsProject.instance().addMapLayer(layer)
        else:
            self._say(tr("QGIS could not read the layer {name}.", name=layer.name()))
