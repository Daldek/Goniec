"""Obserwator's stations in QGIS from a running server, from the terms to the map.

    GONIEC_SERVER=<address> scripts/test-in-qgis.sh 3.44 -m live tests/e2e

The test accepts the server's terms of service, as a person does, in settings of its
own. Without GONIEC_SERVER it is skipped.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from in_qgis import Window, colours, drawn, tick, until
from qgis.core import QgsProject, QgsVectorLayer

from goniec.obserwator.panel import ObserwatorModule
from goniec.obserwator.symbols import KIND_COLOURS
from goniec.server import document_address
from goniec.shell import connections
from goniec.shell.connections import Connection
from goniec.shell.dock import GoniecDock
from goniec.shell.plugin import KINDS

SERVER = os.environ.get("GONIEC_SERVER", "")
pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not SERVER, reason="GONIEC_SERVER names no server"),
]


@pytest.fixture
def module(window: Window) -> Iterator[ObserwatorModule]:
    connections.keep([Connection("Live", document_address(SERVER))], "Live")
    dock = GoniecDock(window, KINDS, lambda: None)
    dock.connect_server()
    until(lambda: dock.pages.currentWidget() is not dock.message_page, 60)
    if dock.pages.currentWidget() is dock.terms_page:
        dock.confirm_button.click()
    until(lambda: dock.modules, 60)
    shown = dock.modules[0]
    assert isinstance(shown, ObserwatorModule)
    yield shown
    dock.disconnect_server()
    dock.deleteLater()
    QgsProject.instance().clear()


def test_the_gauges_of_a_country_are_drawn_with_the_symbols_of_the_page(
    module: ObserwatorModule,
) -> None:
    key = "stations-imgw/hydro"
    until(lambda: key in [each.key for each in module._offers(False)], 60)
    tick(module.layers, [key])
    until(lambda: QgsProject.instance().mapLayers() or module.status.text(), 60)
    assert module.status.text() == ""
    (layer,) = QgsProject.instance().mapLayers().values()
    assert isinstance(layer, QgsVectorLayer)

    assert {each["kind"] for each in layer.getFeatures()} == {"hydro"}
    assert layer.featureCount() > 500
    image = drawn([layer], layer.extent(), 0.02)  # degrees of the layer's own system
    assert colours(image)[KIND_COLOURS["hydro"]] > 1000
