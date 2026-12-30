"""The plugin as QGIS loads it: its button, its menu entry and its panel."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from qgis.PyQt.QtCore import QCoreApplication, Qt, QTranslator
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from goniec.hydrograf.panel import HydrografModule
from goniec.obserwator.panel import ObserwatorModule
from goniec.shell.dock import GoniecDock
from goniec.shell.options import PAGE, OptionsFactory
from goniec.shell.texts import language, tr

KINDS = (ObserwatorModule, HydrografModule)
"""The modules Goniec has, in the order of their tabs."""

_FOLDER = Path(__file__).resolve().parents[1]


class GoniecPlugin:
    """What QGIS turns on and off."""

    def __init__(self, iface: Any) -> None:
        self._iface = iface
        self._translator: QTranslator | None = None
        self.action: QAction | None = None
        self.settings_action: QAction | None = None
        self.feedback_action: QAction | None = None
        self._options: OptionsFactory | None = None
        self.dock: GoniecDock | None = None

    def initGui(self) -> None:  # noqa: N802 - the name QGIS calls
        """Add the button, the menu entries and the page of the options.

        The panel asks no server before a person opens it.
        """
        translator = QTranslator()
        if translator.load(f"goniec_{language()}", str(_FOLDER / "i18n")):
            QCoreApplication.installTranslator(translator)
            self._translator = translator
        icon = QIcon(str(_FOLDER / "icon.svg"))
        self.dock = GoniecDock(self._iface, KINDS, self._open_settings)
        self.dock.hide()
        self._iface.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.dock)
        self.action = QAction(icon, "Goniec", self._iface.mainWindow())
        self.action.setCheckable(True)
        self.dock.setToggleVisibilityAction(self.action)
        self._iface.addToolBarIcon(self.action)
        self.settings_action = QAction(tr("Settings…"), self._iface.mainWindow())
        self.settings_action.triggered.connect(lambda: self._open_settings())
        self.feedback_action = QAction(tr("Send feedback…"), self._iface.mainWindow())
        self.feedback_action.triggered.connect(lambda: self._give_feedback())
        for action in self._actions():
            self._iface.addPluginToMenu("Goniec", action)
        self._options = OptionsFactory(icon, self.dock.settings_changed)
        self._iface.registerOptionsWidgetFactory(self._options)

    def _actions(self) -> list[QAction]:
        """Return the entries of the menu in their order."""
        found = (self.action, self.settings_action, self.feedback_action)
        return [action for action in found if action is not None]

    def _open_settings(self) -> None:
        self._iface.showOptionsDialog(self._iface.mainWindow(), PAGE)

    def _give_feedback(self) -> None:
        if self.dock is not None:
            self.dock.give_feedback()

    def unload(self) -> None:
        """Take back all that `initGui` added."""
        if self.dock is None or self.action is None:
            return
        self.dock.close_down()
        self._iface.unregisterOptionsWidgetFactory(self._options)
        self._iface.removeToolBarIcon(self.action)
        self._iface.removeDockWidget(self.dock)
        self.dock.deleteLater()
        for action in self._actions():
            self._iface.removePluginMenu("Goniec", action)
            action.deleteLater()
        self.dock = self.action = self._options = None
        self.settings_action = self.feedback_action = None
        if self._translator is not None:
            QCoreApplication.removeTranslator(self._translator)
            self._translator = None
