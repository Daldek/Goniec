"""A QGIS without a window, its settings empty for each test, and recorded servers."""

from __future__ import annotations

import gc
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from qgis.core import (
    QgsApplication,
    QgsMapRendererParallelJob,
    QgsMapSettings,
    QgsNetworkAccessManager,
    QgsRectangle,
    QgsSettings,
)
from qgis.gui import QgsLayerTreeView, QgsMapCanvas, QgsMessageBar
from qgis.PyQt.QtCore import QCoreApplication, QEvent, QSize, Qt
from qgis.PyQt.QtGui import QColor, QImage
from qgis.PyQt.QtWidgets import QMainWindow
from replay import Replay

from goniec.obserwator.layer_list import LayerList

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def qgis_app() -> Iterator[QgsApplication]:
    """The application; HOME and the XDG directories are the runner's temporary ones."""
    app = QgsApplication([], True)
    app.initQgis()
    yield app
    gc.collect()  # what a panel's callbacks still hold of QGIS must go before it does
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.exitQgis()


@pytest.fixture(autouse=True)
def fresh(qgis_app: QgsApplication) -> Iterator[None]:
    """No setting and no cached answer of another test."""
    QgsSettings().remove("goniec")
    QgsNetworkAccessManager.instance().cache().clear()
    yield
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def until(done: Callable[[], object], seconds: float = 20) -> None:
    """Let QGIS work until something holds."""
    deadline = time.monotonic() + seconds
    while not done():
        assert time.monotonic() < deadline, "it did not happen in time"
        QCoreApplication.processEvents()
        time.sleep(0.005)


def settle(seconds: float = 0.3) -> None:
    """Let QGIS work for a while in which nothing is to happen."""
    end = time.monotonic() + seconds
    until(lambda: time.monotonic() > end)


def tick(layers: LayerList, keys: Collection[str]) -> None:
    """Tick the layers with these keys and add them to the map, as clicks do."""
    for item in layers.items():
        if item.data(0, Qt.ItemDataRole.UserRole).key in keys:
            item.setCheckState(0, Qt.CheckState.Checked)
    layers.add_button.click()


def drawn(layers: Sequence[Any], extent: QgsRectangle, metres: float) -> QImage:
    """Draw layers, the top one first, each pixel so many units of Web Mercator."""
    settings = QgsMapSettings()
    settings.setDestinationCrs(layers[0].crs())
    settings.setLayers(layers)
    settings.setExtent(extent)
    settings.setOutputSize(
        QSize(int(extent.width() / metres), int(extent.height() / metres))
    )
    settings.setOutputDpi(96)
    settings.setBackgroundColor(QColor("white"))
    job = QgsMapRendererParallelJob(settings)
    job.start()
    until(lambda: not job.isActive(), 60)
    assert [error.message for error in job.errors()] == []
    return job.renderedImage()


def colours(image: QImage) -> Counter[str]:
    """Return how many pixels of an image have each colour."""
    return Counter(
        image.pixelColor(x, y).name()
        for x in range(image.width())
        for y in range(image.height())
    )


class Window:
    """The part of QgisInterface the plugin uses, with a map of its own."""

    def __init__(self) -> None:
        self.window = QMainWindow()
        self.canvas = QgsMapCanvas(self.window)
        self.layers = QgsLayerTreeView(self.window)
        self.bar = QgsMessageBar(self.window)
        self.icons: list[Any] = []
        self.menu: list[Any] = []
        self.docks: list[Any] = []
        self.options: list[Any] = []
        self.opened: list[str] = []

    def mainWindow(self) -> QMainWindow:  # noqa: N802
        return self.window

    def mapCanvas(self) -> QgsMapCanvas:  # noqa: N802
        return self.canvas

    def messageBar(self) -> QgsMessageBar:  # noqa: N802
        return self.bar

    def layerTreeView(self) -> QgsLayerTreeView:  # noqa: N802
        return self.layers

    def addDockWidget(self, area: Any, dock: Any) -> None:  # noqa: N802
        self.window.addDockWidget(area, dock)
        self.docks.append(dock)

    def removeDockWidget(self, dock: Any) -> None:  # noqa: N802
        self.window.removeDockWidget(dock)
        self.docks.remove(dock)

    def addToolBarIcon(self, action: Any) -> None:  # noqa: N802
        self.icons.append(action)

    def removeToolBarIcon(self, action: Any) -> None:  # noqa: N802
        self.icons.remove(action)

    def addPluginToMenu(self, name: str, action: Any) -> None:  # noqa: N802
        self.menu.append(action)

    def removePluginMenu(self, name: str, action: Any) -> None:  # noqa: N802
        self.menu.remove(action)

    def registerOptionsWidgetFactory(self, factory: Any) -> None:  # noqa: N802
        self.options.append(factory)

    def unregisterOptionsWidgetFactory(self, factory: Any) -> None:  # noqa: N802
        self.options.remove(factory)

    def showOptionsDialog(self, parent: Any, page: str) -> None:  # noqa: N802
        self.opened.append(page)


@pytest.fixture
def window() -> Iterator[Window]:
    shown = Window()
    yield shown
    # left open, a window ends QGIS 3.44 with a crash after the last test
    shown.window.close()


@pytest.fixture
def replay(tmp_path: Path) -> Iterator[Replay]:
    """A front's own address and two tools' sites, each answering what is put."""
    # the recorded landing page names the other tool behind the front too
    hosts = ["latarnik.example.org", "obserwator.example.org", "hydrograf.example.org"]
    servers = Replay(tmp_path, hosts)
    yield servers
    servers.close()
