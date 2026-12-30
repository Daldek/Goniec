"""Hydrograf's module in QGIS against recorded answers of a front's one point."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

import pytest
from in_qgis import FIXTURES, Window, colours, drawn, until
from qgis.core import (
    QgsApplication,
    QgsAuthMethodConfig,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextScope,
    QgsNetworkAccessManager,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
    QgsVectorTileLayer,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor
from replay import Asked, Replay

from goniec.hydrograf.layers import STREAM_WIDTH
from goniec.hydrograf.panel import HydrografModule
from goniec.shell import connections
from goniec.shell.connections import Connection
from goniec.shell.dock import GoniecDock

FRONT = "latarnik.example.org"
SERVER = "/api/v1/server"
STREAMS = "hydrograf-streams-10000"
COVER = "hydrograf-land-cover"
LEVEL_14 = 4.0
"""The size of a pixel at which QGIS takes the recorded tiles, those of level 14."""


@pytest.fixture
def dock(replay: Replay, window: Window) -> Iterator[GoniecDock]:
    replay.load(FIXTURES / "obserwator")  # the front's list, of both tools
    replay.load(FIXTURES / "hydrograf")
    document = json.loads((FIXTURES / "hydrograf" / "front.json").read_bytes())
    for service in document["services"]:
        service.pop("terms", None)
    replay.put(FRONT, SERVER, json.dumps(document))
    connections.keep([Connection("Front", replay.url(FRONT, SERVER))], "Front")
    panel = GoniecDock(window, [HydrografModule], lambda: None)
    yield panel
    panel.disconnect_server()
    panel.deleteLater()
    QgsProject.instance().clear()


def opened(dock: GoniecDock) -> HydrografModule:
    """Connect and wait for the list of the layers, or for why there is none."""
    dock.connect_server()
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, HydrografModule)
    until(lambda: module.items() or module.status.text())
    return module


@pytest.fixture
def module(dock: GoniecDock) -> HydrografModule:
    return opened(dock)


def tick(module: HydrografModule, collections: Iterable[str]) -> None:
    """Tick these collections and add them to the map, as clicks do."""
    for item in module.items():
        if item.data(0, Qt.ItemDataRole.UserRole).id in collections:
            item.setCheckState(0, Qt.CheckState.Checked)
    module.add_button.click()


def add(module: HydrografModule, *collections: str) -> list[Any]:
    """Tick these collections, add them and return their layers, the top one first."""
    tick(module, collections)
    project = QgsProject.instance()
    until(
        lambda: (
            len(project.mapLayers()) == len(collections) or module.status.text() != ""
        )
    )
    assert module.status.text() == ""
    return list(project.layerTreeRoot().layerOrder())


def tiles(replay: Replay) -> list[Asked]:
    return [each for each in replay.asked() if "/WebMercatorQuad/" in each.path]


def test_the_layers_are_those_of_the_fronts_one_point(
    module: HydrografModule, dock: GoniecDock, replay: Replay
) -> None:
    items = module.items()
    titles = [item.text(0) for item in items]

    assert titles == [
        "Storm sewers",
        "Flow lines from 1 ha",
        "Flow lines from 10 ha",
        "Flow lines from 1 km²",
        "Flow lines from 10 km²",
        "Land cover",
        "Terrain model",
    ]
    assert not any(item.icon(0).isNull() for item in items)
    assert [(each.host, each.path) for each in replay.asked()] == [
        (FRONT, SERVER),
        (FRONT, "/ogcapi/collections"),
    ]
    assert "GUGiK" in dock.strip.text.text()
    assert "SoilGrids" not in dock.strip.text.text()  # no layer here is made of it
    assert "www.gov.pl" in dock.strip.sources_html()
    module.tree.setCurrentItem(items[1])
    assert "Computed, not surveyed" in module.about.text()
    assert "Forest" not in module.about.text()
    module.tree.setCurrentItem(items[5])
    assert "Forest" in module.about.text()  # QGIS shows no legend of such a layer


def test_a_layer_is_qgiss_own_with_the_line_of_its_data(
    module: HydrografModule, replay: Replay
) -> None:
    (layer,) = add(module, STREAMS)

    assert isinstance(layer, QgsVectorTileLayer)
    assert layer.name() == "Flow lines from 1 ha"
    assert (layer.sourceMinZoom(), layer.sourceMaxZoom()) == (7, 18)
    assert layer.serverProperties().attribution().startswith("Źródło: Główny Urząd")
    rights = layer.metadata().rights()
    assert "GUGiK" in rights[0]
    assert "https://www.gov.pl/" in rights[1]
    assert "Computed, not surveyed" in layer.metadata().abstract()
    assert 2_000 < layer.extent().width() < 4_000  # the data's, not the world's


def test_a_project_keeps_the_layer_its_line_and_its_colours(
    module: HydrografModule, tmp_path: Path
) -> None:
    (layer,) = add(module, STREAMS)
    path = str(tmp_path / "project.qgs")
    assert QgsProject.instance().write(path)

    again = QgsProject()
    assert again.read(path)
    (kept,) = again.mapLayers().values()

    assert kept.isValid()
    assert kept.source() == layer.source()
    assert kept.metadata().rights() == layer.metadata().rights()
    (style,) = kept.renderer().styles()
    assert style.layerName() == "streams"


def test_a_layer_of_a_project_opened_again_does_not_ask_for_the_whole_world(
    module: HydrografModule, replay: Replay, tmp_path: Path
) -> None:
    add(module, STREAMS, "hydrograf-terrain")
    path = str(tmp_path / "project.qgs")
    assert QgsProject.instance().write(path)
    again = QgsProject()
    assert again.read(path)
    layers = list(again.mapLayers().values())
    before = len(tiles(replay))

    drawn(layers, layers[0].extent(), 40_000)  # as „Zoom to layer” does

    assert len(tiles(replay)) == before


def test_the_streams_are_drawn_over_the_land_cover(
    module: HydrografModule, replay: Replay
) -> None:
    layers = add(module, STREAMS, COVER)
    assert [layer.name() for layer in layers] == ["Flow lines from 1 ha", "Land cover"]

    seen = colours(drawn(layers, layers[0].extent(), LEVEL_14))

    def share(colour: str) -> float:
        """The part of the map in a colour, give or take the rounding of a blend."""
        wanted = QColor(colour).getRgb()
        found: int = sum(
            count
            for each, count in seen.items()
            if all(abs(a - b) <= 2 for a, b in zip(QColor(each).getRgb(), wanted))
        )
        return found / seen.total()

    assert 0.01 < share("#1d4ed8") < 0.1  # the lines, whole over the land cover
    assert share("#a0b9b3") > 0.4  # the forest in the west
    assert share("#e8ae6b") > 0.4  # the arable land in the east
    assert {each.host for each in tiles(replay)} == {FRONT}
    assert {each.method for each in tiles(replay)} == {"GET"}


def test_a_layer_goes_under_the_points_of_the_map(module: HydrografModule) -> None:
    points = QgsVectorLayer("Point?crs=EPSG:4326", "points", "memory")
    project = QgsProject.instance()
    project.addMapLayer(points)

    tick(module, ["hydrograf-terrain", STREAMS])
    until(lambda: len(project.mapLayers()) == 3)

    order = project.layerTreeRoot().layerOrder()
    assert [each.name() for each in order] == [
        "points",
        "Flow lines from 1 ha",
        "Terrain model",
    ]


def test_the_sewers_are_drawn_over_the_terrain(module: HydrografModule) -> None:
    sewers, terrain = add(module, "hydrograf-sewer", "hydrograf-terrain")
    assert isinstance(terrain, QgsRasterLayer)
    assert "GUGiK" in terrain.metadata().rights()[0]
    assert sewers.metadata().rights() == []  # the terms are the operator's to tell
    assert 2_000 < terrain.extent().width() < 4_000

    seen = colours(drawn([sewers], sewers.extent().buffered(200), LEVEL_14))
    # the pipes, the inlets, the outlet and the junction
    for colour in ("#4e4e4e", "#1d4ed8", "#dc2626", "#6b6565"):
        assert seen[colour] > 5, colour
    # images have no level between: a pixel of the map is one of the tile
    image = colours(drawn([terrain], terrain.extent(), 9.5546))
    assert len(image) > 100
    assert image["#ffffff"] < image.total() / 4


def test_a_layer_without_data_is_not_added(
    module: HydrografModule, replay: Replay
) -> None:
    address = f"/ogcapi/collections/{COVER}/tiles/WebMercatorQuad"
    document = json.loads((FIXTURES / "hydrograf" / f"tiles-{COVER}.json").read_bytes())
    del document["tileMatrixSetLimits"], document["boundingBox"]
    replay.put(FRONT, address, json.dumps(document))

    tick(module, [COVER])
    until(module.status.text)

    assert module.status.text() == "The server has no data of Land cover."
    assert not QgsProject.instance().mapLayers()


def test_a_stream_is_as_wide_as_what_it_drains() -> None:
    def width(area_km2: float | None) -> float:
        scope = QgsExpressionContextScope()
        scope.setVariable("area", area_km2)
        text = STREAM_WIDTH.replace('"upstream_area_km2"', "@area")
        found = QgsExpression(text).evaluate(QgsExpressionContext([scope]))
        return round(float(found), 2)

    assert [width(area) for area in (None, 0.0001, 0.04, 20, 5000)] == [
        *(0.2, 0.2, 0.64, 1.1, 1.1)
    ]


def test_a_private_fronts_tiles_get_its_authentication(
    dock: GoniecDock, replay: Replay
) -> None:
    manager = QgsApplication.authManager()
    manager.setMasterPassword("only-for-this-test", True)
    config = QgsAuthMethodConfig("APIHeader")
    config.setName("tiles")
    config.setConfig("X-Example-Key", "example")
    manager.storeAuthenticationConfig(config)
    private = Connection("Front", replay.url(FRONT, SERVER), config.id())
    connections.keep([private], "Front")

    (layer,) = add(opened(dock), STREAMS)
    drawn([layer], layer.extent(), LEVEL_14)

    assert tiles(replay)
    assert {each.headers.get("x-example-key") for each in tiles(replay)} == {"example"}


def test_a_refused_layer_does_not_take_the_others_along(
    module: HydrografModule, replay: Replay
) -> None:
    problem = json.dumps({"detail": "The database does not answer"})
    refused = f"/ogcapi/collections/{COVER}/tiles/WebMercatorQuad"
    replay.put(FRONT, refused, problem, 503)

    tick(module, [STREAMS, COVER])
    until(lambda: QgsProject.instance().mapLayers() and module.status.text())

    assert module.status.text() == "Land cover: The database does not answer"
    (layer,) = QgsProject.instance().mapLayers().values()
    assert layer.name() == "Flow lines from 1 ha"


def test_a_front_without_hydrografs_collections_says_so(
    dock: GoniecDock, replay: Replay
) -> None:
    replay.put(FRONT, "/ogcapi/collections", '{"links": [], "collections": []}')

    module = opened(dock)

    assert module.status.text() == "This server has no map layers."


def test_the_last_known_layers_stand_in_for_a_server_that_is_down(
    dock: GoniecDock, module: HydrografModule, replay: Replay
) -> None:
    dock.disconnect_server()
    replay.close()
    QgsNetworkAccessManager.instance().cache().clear()

    again = opened(dock)

    assert len(again.items()) == 7
    assert "does not answer" in again.status.text()
