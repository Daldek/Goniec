"""Each service of a running server in QGIS, from its terms to the map.

    GONIEC_SERVER=<address> scripts/test-in-qgis.sh 3.44 -m live tests/e2e

The tests accept the terms of service, as a person does, in settings of their own.
Without GONIEC_SERVER they are skipped, as is the test of a service it does not have.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from in_qgis import Window, colours, drawn, tick, until
from qgis.core import QgsProject, QgsVectorLayer
from qgis.PyQt.QtCore import Qt

from goniec.hydrograf.layers import STREAM
from goniec.hydrograf.panel import HydrografModule
from goniec.obserwator.panel import ObserwatorModule
from goniec.obserwator.symbols import KIND_COLOURS
from goniec.server import document_address
from goniec.shell import connections
from goniec.shell.connections import Connection
from goniec.shell.dock import GoniecDock
from goniec.shell.modules import Module
from goniec.shell.plugin import KINDS
from goniec.shell.terms_page import TermsPage

SERVER = os.environ.get("GONIEC_SERVER", "")
pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(not SERVER, reason="GONIEC_SERVER names no server"),
]


@pytest.fixture
def dock(window: Window) -> Iterator[GoniecDock]:
    connections.keep([Connection("Live", document_address(SERVER))], "Live")
    shown = GoniecDock(window, KINDS, lambda: None)
    shown.connect_server()
    until(lambda: shown.pages.currentWidget() is not shown.message_page, 60)
    for number in range(shown.tabs.count()):
        if isinstance(page := shown.tabs.widget(number), TermsPage):
            page.accept_button.click()
    yield shown
    shown.close_down()
    shown.deleteLater()
    QgsProject.instance().clear()


def module_of(dock: GoniecDock, tool: str) -> Module:
    """Return the module of a tool; a server without it skips the test."""
    names = [tab.service.tool for tab in dock._tabs]
    if tool not in names:
        pytest.skip(f"the server has no {tool}")
    until(lambda: any(tool == each.TOOL for each in dock.modules), 60)
    return next(each for each in dock.modules if tool == each.TOOL)


def test_the_gauges_of_a_country_are_drawn_with_the_symbols_of_the_page(
    dock: GoniecDock,
) -> None:
    module = module_of(dock, "obserwator")
    assert isinstance(module, ObserwatorModule)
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


def test_the_flow_lines_are_drawn_in_the_colour_of_the_page(dock: GoniecDock) -> None:
    module = module_of(dock, "hydrograf")
    assert isinstance(module, HydrografModule)
    until(module.items, 60)
    item = next(
        each
        for each in module.items()
        if each.data(0, Qt.ItemDataRole.UserRole).id == "hydrograf-streams-10000000"
    )
    item.setCheckState(0, Qt.CheckState.Checked)
    module.add_button.click()
    until(lambda: QgsProject.instance().mapLayers() or module.status.text(), 60)
    assert module.status.text() == ""
    (layer,) = QgsProject.instance().mapLayers().values()

    image = drawn([layer], layer.extent(), layer.extent().width() / 800)
    assert colours(image)[STREAM] > 1000
