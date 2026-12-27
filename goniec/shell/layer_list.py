"""The list of a server's map layers, to tick and add to the map."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from qgis.core import QgsLayerTreeUtils, QgsMapLayer, QgsProject
from qgis.PyQt.QtCore import Qt, pyqtSignal
from qgis.PyQt.QtWidgets import (
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from goniec.shell.texts import tr


def add_to_map(layer: QgsMapLayer) -> None:
    """Add a layer where its kind belongs: points over lines, areas and images."""
    project = QgsProject.instance()
    project.addMapLayer(layer, False)
    QgsLayerTreeUtils.insertLayerAtOptimalPlacement(project.layerTreeRoot(), layer)


class LayerList(QWidget):  # type: ignore[misc]
    """The layers a module offers.

    Attributes
    ----------
    chosen : pyqtSignal
        The collection of the line a person is on.

    Parameters
    ----------
    add : callable
        Gets the ticked collections, in the list's order, at „Add to the map”; without
        a tick the one of the line a person is on.
    """

    chosen = pyqtSignal(object)

    def __init__(self, add: Callable[[list[Any]], None]) -> None:
        super().__init__()
        self._add = add
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._choose)
        self.add_button = QPushButton(tr("Add to the map"))
        self.add_button.clicked.connect(self._take)
        layout = QVBoxLayout(self)
        layout.addWidget(self.list, 1)
        layout.addWidget(self.add_button)

    def offer(self, title: str, collection: object) -> None:
        """Add a layer to the list."""
        item = QListWidgetItem(title)
        item.setData(Qt.ItemDataRole.UserRole, collection)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Unchecked)
        self.list.addItem(item)

    def _choose(self, item: QListWidgetItem | None) -> None:
        if item is not None:
            self.chosen.emit(item.data(Qt.ItemDataRole.UserRole))

    def _take(self) -> None:
        """Hand the ticked layers over and take their ticks away."""
        taken = []
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                item.setCheckState(Qt.CheckState.Unchecked)
                taken.append(item.data(Qt.ItemDataRole.UserRole))
        if not taken:
            chosen = self.list.selectedItems()
            taken = [item.data(Qt.ItemDataRole.UserRole) for item in chosen]
        self._add(taken)
