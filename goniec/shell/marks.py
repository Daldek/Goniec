"""A sign beside the layers of the project whose service does not answer now."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from qgis.core import QgsLayerTree, QgsMapLayer, QgsProject
from qgis.gui import QgsLayerTreeViewIndicator

from goniec.shell import look


class Marks:
    """The signs Goniec has in QGIS's list of layers.

    Parameters
    ----------
    iface : QgisInterface
        QGIS's window.
    """

    def __init__(self, iface: Any) -> None:
        self._view = iface.layerTreeView()
        self._marks: dict[Any, QgsLayerTreeViewIndicator] = {}
        # QGIS keeps a sign by its line, which it does not take back with the line
        self._root = QgsProject.instance().layerTreeRoot()
        self._root.willRemoveChildren.connect(self._lines_go)

    def show(self, reasons: Mapping[QgsMapLayer, str]) -> None:
        """Mark these layers, each with its reason as a tooltip, and no others."""
        self.clear()
        for layer, reason in reasons.items():
            node = self._root.findLayer(layer.id())
            if node is None:
                continue
            mark = QgsLayerTreeViewIndicator(self._view)
            mark.setIcon(look.line_icon("offline"))
            mark.setToolTip(reason)
            self._view.addIndicator(node, mark)
            self._marks[node] = mark

    def clear(self) -> None:
        """Take every sign away."""
        for node, mark in self._marks.items():
            self._view.removeIndicator(node, mark)
            mark.deleteLater()
        self._marks = {}

    def close(self) -> None:
        """Take every sign away and look at the project no more."""
        self.clear()
        self._root.willRemoveChildren.disconnect(self._lines_go)

    def _lines_go(self, parent: Any, first: int, last: int) -> None:
        for child in parent.children()[first : last + 1]:
            for node in child.findLayers() if QgsLayerTree.isGroup(child) else [child]:
                if mark := self._marks.pop(node, None):
                    self._view.removeIndicator(node, mark)
                    mark.deleteLater()
