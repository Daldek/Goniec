"""Obserwator's part of the panel: stations, what they measure, and map layers."""

from __future__ import annotations

import contextlib
from dataclasses import replace
from functools import partial
from pathlib import Path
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
    QgsVectorLayer,
)
from qgis.gui import QgsMapTool, QgsMapToolEmitPoint
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtWidgets import QCheckBox, QHBoxLayout, QStackedWidget, QVBoxLayout

from goniec.obserwator import answers, catalog
from goniec.obserwator.answers import Collection, Dataset, Provider, Station
from goniec.obserwator.catalog import Offer
from goniec.obserwator.layer_list import LayerList, layer_name
from goniec.obserwator.layers import furnish, keep_fresh, layer_uri, leave_as_is
from goniec.obserwator.station_card import StationCard
from goniec.obserwator.station_list import StationList
from goniec.obserwator.words import Registry, country_text
from goniec.server import AnswerError, Lines
from goniec.shell import layer_tree
from goniec.shell.layer_tree import Group
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, not_understood, why
from goniec.shell.texts import tr
from goniec.shell.widgets import Segments

PAUSE_MS = 3_000
"""How long before a list without the stations is asked for again."""
_ASKS = 60
"""How often a layer is asked for while the server still reads its data: some 5 min."""
_LIVE = ("goniec", "live")
"""Where a project keeps whether it shows the current measurements."""


class ObserwatorModule(Module):
    """Stations, current data, series and layers of one Obserwator."""

    TOOL = "obserwator"
    MAJORS = ("1",)
    AFTER_READING = frozenset({"stations", "series"})
    MARK = Path(__file__).with_name("mark.svg")
    COLOURS = ("#3b5bab", "#8fa9f5")

    def __init__(self, context: Context) -> None:
        super().__init__(context)
        self._lines = {"stations": Lines(), "current": Lines(), "series": Lines()}
        self._collections: list[Collection] = []
        self._stations: dict[str, list[Station]] = {}
        self._providers: dict[str, Provider] = {}
        self._datasets: dict[str, Dataset] = {}
        self._definitions: dict[str, str] = {}
        self._coming: set[str] = set()
        self._tries = 3
        self._again = QTimer(self)
        self._again.setSingleShot(True)
        self._again.timeout.connect(self._ask_collections)
        self._former_tool: QgsMapTool | None = None
        capabilities = context.service.capabilities

        self.stations = StationList()
        self.stations.chosen.connect(self.choose)
        self.stations.pick_button.toggled.connect(self._pick)
        self.card = StationCard(context, self._set_lines)
        self.card.left.connect(self._to_list)
        self.card.center_button.clicked.connect(self._center)
        self.layers = LayerList(self._add_layers)
        self.pages = QStackedWidget()
        for page in (self.stations, self.card, self.layers):
            self.pages.addWidget(page)
        self.parts = Segments((tr("Stations"), tr("Layers")), self._part)
        self.live = QCheckBox(tr("Live"))
        self.live.setToolTip(
            tr(
                "Shows the current measurements and their layers in this project, read "
                "again every 10 minutes."
            )
        )
        self.live.setVisible("current" in capabilities)
        self.live.setChecked(self._is_live_project())
        self.live.toggled.connect(self._switch)
        QgsProject.instance().readProject.connect(self._project_changed)
        QgsProject.instance().cleared.connect(self._project_changed)
        above = QHBoxLayout()
        above.addWidget(self.parts, 1)
        above.addWidget(self.live)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(above)
        layout.addWidget(self.status)
        layout.addWidget(self.pages, 1)

        self._tool = QgsMapToolEmitPoint(context.iface.mapCanvas())
        self._tool.canvasClicked.connect(self._picked)
        self._tool.deactivated.connect(self._pick_ended)
        self.card.set_live(self.live.isChecked())
        self._set_lines("stations", context.service.lines)
        if context.ogcapi is None:
            self.say(tr("This server has no stations and no map layers."))
        else:
            self.ask_kept(
                answers.query(context.base, "datasets providers", limit=1000),
                self._provided,
            )
            self._ask_collections()
        if "series" in capabilities:
            self._ask_datasets(None)
        url = answers.query(context.base, "variables list")
        context.network.get(url, self._defined)

    def leave(self) -> None:
        """Give the map's tool back and ask no more."""
        self._again.stop()
        QgsProject.instance().readProject.disconnect(self._project_changed)
        QgsProject.instance().cleared.disconnect(self._project_changed)
        self.stations.pick_button.setChecked(False)

    def restyle(self) -> None:
        """Draw the icons in the colours of the theme."""
        self.stations.restyle()
        self.card.restyle()
        self.layers.restyle()

    def _set_lines(self, place: str, lines: Lines) -> None:
        self._lines[place] = lines
        shown = Lines()
        for each in self._lines.values():
            shown |= each
        self.context.show_lines(shown)

    # --- the pages ------------------------------------------------------------

    def _part(self, number: int) -> None:
        """Show the stations, at the one a person was on, or the layers."""
        if number:
            self.pages.setCurrentWidget(self.layers)
        else:
            is_chosen = self.card.station is not None
            self.pages.setCurrentWidget(self.card if is_chosen else self.stations)

    def _to_list(self) -> None:
        self.card.station = None
        for place in ("current", "series"):
            self._set_lines(place, Lines())
        self.pages.setCurrentWidget(self.stations)

    # --- what the server serves -----------------------------------------------

    def _ask_collections(self) -> None:
        self.ask_kept(f"{self.context.ogcapi}collections", self._listed)

    def _provided(self, body: bytes) -> None:
        """Take the providers' countries; without them the stations have none."""
        self._providers = answers.read_providers(body)
        self._show_stations()

    def _listed(self, body: bytes) -> None:
        """Ask for the stations of each provider."""
        collections = answers.read_collections(body)
        has_stations = "stations" in self.context.service.capabilities
        if not collections and has_stations and self._tries:
            # a front lists them a moment after it learns that they are there
            self._tries -= 1
            self._again.start(PAUSE_MS)
            return
        self._collections = collections
        self._set_lines("stations", Lines())
        self._show_stations()
        for each in collections:
            if each.kind is None:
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
        if page.next:
            self.ask_kept(page.next, partial(self._add_stations, collection))
        self._show_stations()

    def _show_stations(self) -> None:
        """Show what has come so far."""
        self.stations.set_stations(self._all(), self._providers)
        self.layers.offer(self._offers(self.live.isChecked()), self._providers)

    def _offers(self, is_live: bool) -> list[Offer]:
        return catalog.offers(
            self._collections, self._stations, self._providers, is_live
        )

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
            self.card.set_datasets(self._datasets)
        else:
            self._ask_datasets(cursor)

    def _defined(self, answer: Answer) -> None:
        """Take what each variable is; without it the names stand alone."""
        if not answer.error:
            with contextlib.suppress(AnswerError):
                self._definitions = answers.read_variables(answer.body)
                self.card.set_definitions(self._definitions)

    # --- live -----------------------------------------------------------------

    def _is_live_project(self) -> bool:
        """Tell whether the project was left live; a new one is not."""
        found: bool = QgsProject.instance().readBoolEntry(*_LIVE, False)[0]
        return found

    def _project_changed(self, *_: object) -> None:
        """Follow another project; its layers are as they were saved."""
        self._coming = set()
        self._show_coming()
        self.live.blockSignals(True)
        self.live.setChecked(self._is_live_project())
        self.live.blockSignals(False)
        self._show_live()

    def _show_live(self) -> None:
        self.card.set_live(self.live.isChecked())
        self._show_stations()

    def _switch(self, is_live: bool) -> None:
        """Bring the current measurements into the panel and the project, or away."""
        QgsProject.instance().writeEntryBool(*_LIVE, is_live)
        self.say("")
        self._show_live()
        latest = [each for each in self._offers(True) if each.collection.is_latest]
        if is_live:
            here = [
                each for each in latest if layer_tree.has_group(self._country_key(each))
            ]
            self._add_new(here or latest)
        else:
            self._take_away(latest)

    def _take_away(self, offers: list[Offer]) -> None:
        """Take the live layers out; one whose style a person changed stays, still."""
        own = []
        for offer in offers:
            self._coming.discard(offer.key)
            for layer in layer_tree.added(self._key(offer)):
                if layer_tree.is_own(layer):
                    leave_as_is(layer)
                    own.append(layer.name())
                else:
                    layer_tree.remove(layer)
        if own:
            self.say(
                tr(
                    "Layers with your own style stay in the project and are not read "
                    "again: {names}.",
                    names=", ".join(own),
                )
            )
        self._show_coming()

    # --- a station ------------------------------------------------------------

    def _all(self) -> list[Station]:
        return [each for stations in self._stations.values() for each in stations]

    def choose(self, station: Station) -> None:
        """Show a station: its description, its latest values and its series."""
        self.parts.choose(0)
        self.pages.setCurrentWidget(self.card)
        if station is self.card.station:
            return
        latest = {(each.provider, each.kind) for each in self._collections}
        self.card.set_station(
            station,
            self._providers.get(station.provider),
            (station.provider, station.kind) in latest,
        )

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
        assert self.card.station is not None
        assert self.card.station.point is not None
        if not self._has_map():
            return
        canvas = self.context.iface.mapCanvas()
        to_map = self._to_map()
        place = QgsPointXY(*self.card.station.point)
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
            self.stations.pick_button.setChecked(False)
        elif on:
            self._former_tool = canvas.mapTool()
            canvas.setMapTool(self._tool)
        elif canvas.mapTool() is self._tool:
            canvas.unsetMapTool(self._tool)
            if self._former_tool is not None:
                canvas.setMapTool(self._former_tool)

    def _pick_ended(self) -> None:
        """Show that a person took another tool of the map."""
        self.stations.pick_button.blockSignals(True)
        self.stations.pick_button.setChecked(False)
        self.stations.pick_button.blockSignals(False)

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
        self.stations.go_to(station)
        self.choose(station)

    def _show_whole(self, box: QgsRectangle) -> None:
        """Show the first layer of a project, as QGIS does for one it adds itself."""
        canvas = self.context.iface.mapCanvas()
        with contextlib.suppress(QgsCsException):
            canvas.setExtent(self._to_map().transformBoundingBox(box))
            canvas.refresh()

    # --- layers ---------------------------------------------------------------

    def _key(self, offer: Offer) -> str:
        return f"{self.context.ogcapi} {offer.key}"

    def _country_key(self, offer: Offer) -> str:
        return f"{self.context.ogcapi} {self.TOOL} {offer.country}"

    def _add_layers(self, offers: list[Offer]) -> None:
        """Add the layers a person ticked."""
        self.say("")
        if offers and not self._add_new(offers):
            self.say(tr("The project already has these layers: they stay as they are."))

    def _add_new(self, offers: list[Offer]) -> bool:
        """Add the layers the project does not have yet; tell whether there are any."""
        new = []
        for each in offers:
            layers = layer_tree.added(self._key(each))
            if not layers and each.key not in self._coming:
                new.append(each)
            elif each.collection.is_latest:
                for layer in layers:
                    keep_fresh(layer, each)
        ogcapi = self.context.ogcapi
        if ogcapi and new and self.context.network.authcfg_for(ogcapi):
            self.context.network.get(ogcapi, partial(self._add_private, new))
        else:
            self._add_each(new)
        return bool(new)

    def _add_private(self, offers: list[Offer], answer: Answer) -> None:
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
        self._add_each(offers)

    def _add_each(self, offers: list[Offer]) -> None:
        for each in offers:
            self._coming.add(each.key)
            self._ask_layer(self._coming, each, _ASKS)
        self._show_coming()

    def _ask_layer(self, coming: set[str], offer: Offer, asks: int) -> None:
        """Ask for the data of a layer to come, `asks` times at the most."""
        if coming is not self._coming or offer.key not in coming:
            return
        # the stations are here already, so that one feature brings the lines of their
        # data; the latest readings are asked for as QGIS will ask for them
        limit = answers.STATION_PAGE if offer.collection.is_latest else 1
        self.context.network.get_as_layer(
            f"{self._items(offer.collection)}?limit={limit}",
            partial(self._make_layer, coming, offer, asks - 1),
        )

    def _show_coming(self) -> None:
        """Say that layers are on their way: QGIS needs some seconds for each."""
        self.layers.add_button.setText(
            tr("Reading the layers…") if self._coming else tr("Add to the map")
        )

    def _still_reading(self, offer: Offer) -> str:
        return tr(
            "{layer}: the current measurements are not ready yet. The layer appears by "
            "itself when they are, within some minutes.",
            layer=self._named(offer),
        )

    def _make_layer(
        self, coming: set[str], offer: Offer, asks: int, answer: Answer
    ) -> None:
        """Have the layer made, unless it is not wanted any more."""
        if coming is not self._coming or offer.key not in coming:
            return  # another project, or no longer live
        wait = answer.headers.get("retry-after", "")
        if answer.is_down and wait.isdigit() and asks:
            self.say(self._still_reading(offer))
            again = QTimer(self)  # goes with the panel
            again.setSingleShot(True)
            again.timeout.connect(partial(self._ask_layer, coming, offer, asks))
            again.timeout.connect(again.deleteLater)
            again.start(1000 * min(int(wait), 60))
            return
        if answer.error:
            self._drop(offer, why(answer))
            return
        ogcapi = self.context.ogcapi
        assert ogcapi is not None
        try:
            page = answers.read_stations(answer.body)
        except AnswerError:
            self._drop(offer, not_understood())
            return
        if not offer.collection.is_latest:
            held = self._stations.get(offer.collection.id, ())
            stations = tuple(each for each in held if each.kind == offer.kind)
            page = replace(page, stations=stations)
        network = self.context.network
        network.make_layer(
            layer_uri(offer, ogcapi, network.authcfg_for(ogcapi)),
            "OAPIF",
            partial(self._add_layer, coming, offer, page),
        )

    def _named(self, offer: Offer) -> str:
        return f"{country_text(offer.country)}, {layer_name(offer, self._providers)}"

    def _drop(self, offer: Offer, reason: str) -> None:
        """Say why a layer does not come."""
        self.say(f"{self._named(offer)}: {reason}")
        self._coming.discard(offer.key)
        self._show_coming()

    def _add_layer(
        self,
        coming: set[str],
        offer: Offer,
        page: answers.StationPage,
        layer: QgsVectorLayer,
    ) -> None:
        if coming is not self._coming or offer.key not in coming:
            return
        if not layer.isValid():
            self._drop(
                offer,
                tr(
                    "QGIS could not read this layer. The reason is in its log: "
                    "View → Panels → Log Messages."
                ),
            )
            return
        coming.discard(offer.key)
        self._show_coming()
        if self.status.text() == self._still_reading(offer):
            self.say("")
        country = country_text(offer.country)
        layer.setName(layer_name(offer, self._providers))
        named = [
            each
            for each in self._offers(False)
            if (each.collection.provider, each.kind)
            == (offer.collection.provider, offer.kind)
            and layer_tree.added(self._key(each))
        ]
        has_names = not offer.collection.is_latest or not named
        registry = Registry(self._definitions, self._datasets, self._providers)
        furnish(layer, offer, page, registry, has_names)
        if not QgsProject.instance().mapLayers():
            QTimer.singleShot(0, partial(self._show_whole, layer.extent()))
        layer_tree.add(
            layer,
            self._key(offer),
            offer.rank,
            (
                Group(f"{self.context.ogcapi} {self.TOOL}", self.context.service.name),
                Group(
                    self._country_key(offer),
                    country,
                    catalog.place(offer.country, country),
                ),
            ),
        )
