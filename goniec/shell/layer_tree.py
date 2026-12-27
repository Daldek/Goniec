"""Where a layer goes in the project: into the groups of its tool and its country.

A group and a layer carry their keys as custom properties, so Goniec finds them again
wherever a person moved them and whatever they are called now. What is in the project
stays as the person has it.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Sequence
from dataclasses import dataclass
from hashlib import sha256

from qgis.core import (
    QgsLayerTree,
    QgsLayerTreeGroup,
    QgsMapLayer,
    QgsProject,
    QgsReadWriteContext,
)
from qgis.PyQt.QtXml import QDomDocument

_KEY = "goniec/key"
_RANK = "goniec/rank"
_LOOK = "goniec/look"


@dataclass(frozen=True)
class Group:
    """A group of the project's layer tree.

    Attributes
    ----------
    key : str
        What tells it from every other one.
    rank : str
        Its place among those of its own group, which stand in the order of this text.
    """

    key: str
    name: str
    rank: str = ""


def added(key: str) -> list[QgsMapLayer]:
    """Return the layers of the project that Goniec added under a key, and copies."""
    layers = QgsProject.instance().mapLayers().values()
    return [layer for layer in layers if layer.customProperty(_KEY) == key]


def add(layer: QgsMapLayer, key: str, rank: str, groups: Sequence[Group]) -> None:
    """Add a layer to the project in these groups, the outer one first."""
    project = QgsProject.instance()
    layer.setCustomProperty(_KEY, key)
    layer.setCustomProperty(_LOOK, _look(layer))
    project.addMapLayer(layer, False)
    parent = project.layerTreeRoot()
    for group in groups:
        parent = _group(project.layerTreeRoot(), parent, group)
    node = parent.insertLayer(_place(parent, rank), layer)
    node.setCustomProperty(_RANK, rank)


def has_group(key: str) -> bool:
    """Tell whether the project has the group of a key with a layer in it."""
    groups = QgsProject.instance().layerTreeRoot().findGroups(True)
    return any(
        group.customProperty(_KEY) == key and group.findLayers() for group in groups
    )


def is_own(layer: QgsMapLayer) -> bool:
    """Tell whether a person gave a layer that Goniec added a style of their own."""
    return bool(layer.customProperty(_LOOK) != _look(layer))


def remove(layer: QgsMapLayer) -> None:
    """Take a layer out of the project, and its group once nothing is left in it."""
    project = QgsProject.instance()
    node = project.layerTreeRoot().findLayer(layer.id())
    parent = node.parent() if node is not None else None
    project.removeMapLayer(layer.id())
    while parent is not None and parent.customProperty(_KEY) and not parent.children():
        empty, parent = parent, parent.parent()
        parent.removeChildNode(empty)


def _look(layer: QgsMapLayer) -> str:
    """Return a digest of a layer's symbols and labels."""
    document = QDomDocument()
    parts = QgsMapLayer.StyleCategory
    layer.exportNamedStyle(
        document, QgsReadWriteContext(), parts.Symbology | parts.Labeling
    )
    # Qt writes the attributes in any order
    return sha256(ET.canonicalize(document.toString()).encode()).hexdigest()


def _group(
    root: QgsLayerTree, parent: QgsLayerTreeGroup, group: Group
) -> QgsLayerTreeGroup:
    for found in root.findGroups(True):
        if found.customProperty(_KEY) == group.key:
            return found
    made = parent.insertGroup(_place(parent, group.rank), group.name)
    made.setCustomProperty(_KEY, group.key)
    made.setCustomProperty(_RANK, group.rank)
    return made


def _place(parent: QgsLayerTreeGroup, rank: str) -> int:
    """Return the place before the first one of a higher rank, over other layers."""
    after = 0
    for number, child in enumerate(parent.children()):
        other = child.customProperty(_RANK)
        if other is None:
            continue
        if other > rank:
            return number
        after = number + 1
    return after
