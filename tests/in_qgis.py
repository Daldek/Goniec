"""A QGIS without a window, its settings empty for each test, and recorded servers."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from qgis.core import QgsApplication, QgsNetworkAccessManager, QgsSettings
from qgis.gui import QgsMapCanvas
from qgis.PyQt.QtCore import QCoreApplication, QEvent
from qgis.PyQt.QtWidgets import QMainWindow
from replay import Replay

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session")
def qgis_app() -> Iterator[QgsApplication]:
    """The application; HOME and the XDG directories are the runner's temporary ones."""
    app = QgsApplication([], True)
    app.initQgis()
    yield app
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


class Window:
    """The part of QgisInterface the plugin uses, with a map of its own."""

    def __init__(self) -> None:
        self.window = QMainWindow()
        self.canvas = QgsMapCanvas(self.window)
        self.icons: list[Any] = []
        self.menu: list[Any] = []
        self.docks: list[Any] = []

    def mainWindow(self) -> QMainWindow:  # noqa: N802
        return self.window

    def mapCanvas(self) -> QgsMapCanvas:  # noqa: N802
        return self.canvas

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

    def addPluginToWebMenu(self, name: str, action: Any) -> None:  # noqa: N802
        self.menu.append(action)

    def removePluginWebMenu(self, name: str, action: Any) -> None:  # noqa: N802
        self.menu.remove(action)


@pytest.fixture
def window() -> Window:
    return Window()


@pytest.fixture
def replay(tmp_path: Path) -> Iterator[Replay]:
    """A front's own address and Obserwator's site, each answering what is put."""
    servers = Replay(tmp_path, ["latarnik.example.org", "obserwator.example.org"])
    yield servers
    servers.close()
