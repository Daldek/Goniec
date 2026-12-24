"""The plugin as QGIS loads it: its button, its menu entry and its panel."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QCoreApplication, Qt, QTranslator
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from goniec.hydrograf.panel import HydrografModule
from goniec.obserwator.panel import ObserwatorModule
from goniec.shell.dock import GoniecDock

KINDS = (ObserwatorModule, HydrografModule)
"""The modules Goniec has."""

_FOLDER = Path(__file__).resolve().parents[1]


class GoniecPlugin:
    """What QGIS turns on and off."""

    def __init__(self, iface: Any) -> None:
        self._iface = iface
        self._translator: QTranslator | None = None
        self.action: QAction | None = None
        self.dock: GoniecDock | None = None

    def initGui(self) -> None:  # noqa: N802 - the name QGIS calls
        """Add the button and the menu entry; the panel asks no server by itself."""
        translator = QTranslator()
        if translator.load(
            f"goniec_{QgsApplication.locale()[:2]}", str(_FOLDER / "i18n")
        ):
            QCoreApplication.installTranslator(translator)
            self._translator = translator
        self.dock = GoniecDock(self._iface, KINDS)
        self.dock.hide()
        self._iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.action = QAction(
            QIcon(str(_FOLDER / "icon.svg")), "Goniec", self._iface.mainWindow()
        )
        self.action.setCheckable(True)
        self.dock.setToggleVisibilityAction(self.action)
        self._iface.addToolBarIcon(self.action)
        self._iface.addPluginToWebMenu("Goniec", self.action)

    def unload(self) -> None:
        """Take back all that `initGui` added."""
        if self.dock is None or self.action is None:
            return
        self.dock.disconnect_server()
        self._iface.removePluginWebMenu("Goniec", self.action)
        self._iface.removeToolBarIcon(self.action)
        self._iface.removeDockWidget(self.dock)
        self.dock.deleteLater()
        self.action.deleteLater()
        self.dock = self.action = None
        if self._translator is not None:
            QCoreApplication.removeTranslator(self._translator)
            self._translator = None
