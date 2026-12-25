"""Hydrograf's layers in QGIS from a running server, and every request on the way.

    GONIEC_SERVER=<address> scripts/test-in-qgis.sh 3.44 -m live tests/e2e

The server is Goniec's default connection unless GONIEC_SERVER names another. The test
accepts its terms of service, as a person does, in settings of its own.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest
from in_qgis import Window, colours, drawn, tick, until
from qgis.core import (
    QgsNetworkAccessManager,
    QgsNetworkReplyContent,
    QgsNetworkRequestParameters,
    QgsProject,
    QgsRectangle,
)
from qgis.PyQt.QtNetwork import QNetworkAccessManager, QNetworkRequest

from goniec.hydrograf.panel import HydrografModule
from goniec.server import document_address, origin
from goniec.shell import connections
from goniec.shell.connections import DEFAULT, Connection
from goniec.shell.dock import GoniecDock
from goniec.shell.plugin import KINDS

pytestmark = pytest.mark.live

ADDRESS = document_address(os.environ.get("GONIEC_SERVER") or DEFAULT.address)
LAYERS = ["hydrograf-streams-10000", "hydrograf-land-cover"]
PIXEL = 4.0
"""The size of a pixel at which QGIS takes level 14 [units of Web Mercator]."""


class Session:
    """Every request of QGIS and its status, those of the drawing threads too."""

    def __init__(self) -> None:
        self.asked: list[tuple[object, str]] = []
        self.answered: list[tuple[int | None, str]] = []
        manager = QgsNetworkAccessManager.instance()
        manager.requestAboutToBeCreated[QgsNetworkRequestParameters].connect(self._ask)
        manager.finished[QgsNetworkReplyContent].connect(self._answer)

    def _ask(self, request: QgsNetworkRequestParameters) -> None:
        self.asked.append((request.operation(), request.request().url().toString()))

    def _answer(self, reply: QgsNetworkReplyContent) -> None:
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        self.answered.append((status, reply.request().url().toString()))


@pytest.fixture
def dock(window: Window) -> Iterator[GoniecDock]:
    connections.save(Connection("Live", ADDRESS))
    connections.choose("Live")
    panel = GoniecDock(window, KINDS)
    yield panel
    panel.disconnect_server()
    panel.deleteLater()
    QgsProject.instance().clear()


def test_the_streams_and_the_land_cover_come_by_the_servers_public_names(
    dock: GoniecDock,
) -> None:
    session = Session()
    dock.connect_server()
    until(lambda: dock.pages.currentWidget() is not dock.message, 60)
    if dock.pages.currentWidget() is dock.terms_page:
        dock.confirm_button.click()
    (module,) = (each for each in dock.modules if isinstance(each, HydrografModule))
    until(lambda: module.layers.list.count() or module.status.text(), 60)

    tick(module.layers, LAYERS)
    project = QgsProject.instance()
    until(lambda: len(project.mapLayers()) == 2 or module.status.text(), 60)
    assert module.status.text() == ""
    streams, cover = project.layerTreeRoot().layerOrder()
    for layer in (streams, cover):
        assert "GUGiK" in layer.metadata().rights()[0]
        middle = layer.extent().center()
        part = QgsRectangle.fromCenterAndSize(middle, 2_400, 2_400)
        assert len(colours(drawn([layer], part, PIXEL))) > 1, layer.name()

    names = {origin(ADDRESS)}
    for service, _ in dock._services:
        names |= {origin(base) for base in service.api.values()}
    assert {origin(url) for _, url in session.asked} <= names
    get = QNetworkAccessManager.Operation.GetOperation
    assert {operation for operation, _ in session.asked} == {get}
    tiles = [each for each in session.answered if "/WebMercatorQuad/" in each[1]]
    assert {status for status, _ in tiles} <= {200, 204}
    assert tiles
