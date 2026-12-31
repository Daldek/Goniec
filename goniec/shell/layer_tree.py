"""Where a layer goes in the project: into the groups of its tool and its country.

A group and a layer carry their keys as custom properties, so Goniec finds them again
wherever a person moved them and whatever they are called now. What is in the project
stays as the person has it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence, Set
from dataclasses import dataclass
from hashlib import sha256

from qgis.core import (
    QgsLayerTree,
    QgsLayerTreeGroup,
    QgsMapLayer,
    QgsProject,
    QgsReadWriteContext,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QXmlStreamReader
from qgis.PyQt.QtXml import QDomDocument

_KEY = "goniec/key"
_RANK = "goniec/rank"
_LOOK = "goniec/look"
_SERVER = "goniec/server"
_TOOL = "goniec/tool"


@dataclass(frozen=True)
class Group:
    """A group of the project's layer tree.

    Attributes
    ----------
    key : str
        What tells it from every other one.
    rank : str
        Its place among those of its own group, which stand in the order of this text.
    is_ground : bool
        Whether it goes under the points, lines and areas the project already has.
    """

    key: str
    name: str
    rank: str = ""
    is_ground: bool = False


def added(key: str, server: str) -> list[QgsMapLayer]:
    """Return the layers of the project that Goniec added under a key, and copies.

    `server` is the address of the connection, here and in the functions below.
    """
    keys = _former(key, server)
    layers = QgsProject.instance().mapLayers().values()
    return [layer for layer in layers if layer.customProperty(_KEY) in keys]


def _former(key: str, server: str) -> set[str]:
    """Return a key with those it had while the server called itself something else.

    A key begins with the address of the OGC API, which the server names itself: it
    changes with the server's public name, while the connection may stay as it is.
    """
    _, _, name = key.partition(" ")
    points = {
        str(layer.customProperty(_KEY)).partition(" ")[0]
        for layer, _ in of_server(server)
    }
    return {key, *(f"{point} {name}" for point in points)}


def of_server(address: str) -> list[tuple[QgsMapLayer, str]]:
    """Return the layers that came from an address, each with its tool."""
    return [
        (layer, str(layer.customProperty(_TOOL)))
        for layer in QgsProject.instance().mapLayers().values()
        if layer.customProperty(_SERVER) == address
    ]


def free_name(key: str, names: Iterable[str], server: str) -> str:
    """Return the first name that no other group of Goniec has, else the last one."""
    groups = QgsProject.instance().layerTreeRoot().findGroups(True)
    own = {None, *_former(key, server)}
    taken = {group.name() for group in groups if group.customProperty(_KEY) not in own}
    name = ""
    for name in names:
        if name not in taken:
            break
    return name


def add(
    layer: QgsMapLayer,
    key: str,
    rank: str,
    groups: Sequence[Group],
    server: str,
    tool: str,
) -> None:
    """Add a layer to the project in these groups, the outer one first.

    `server` is the address of the connection it came from and `tool` its service there.
    """
    project = QgsProject.instance()
    former = [_former(group.key, server) for group in groups]
    layer.setCustomProperty(_KEY, key)
    layer.setCustomProperty(_SERVER, server)
    layer.setCustomProperty(_TOOL, tool)
    layer.setCustomProperty(_LOOK, _look(layer))
    project.addMapLayer(layer, False)
    parent = project.layerTreeRoot()
    for group, keys in zip(groups, former):
        parent = _group(project.layerTreeRoot(), parent, group, keys)
    node = parent.insertLayer(_place(parent, rank), layer)
    node.setCustomProperty(_RANK, rank)


def has_group(key: str, server: str) -> bool:
    """Tell whether the project has the group of a key with a layer in it."""
    groups = QgsProject.instance().layerTreeRoot().findGroups(True)
    keys = _former(key, server)
    return any(
        group.customProperty(_KEY) in keys and group.findLayers() for group in groups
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


_IN_TEXT = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", "\r": "&#xD;"})
_IN_VALUE = str.maketrans(
    {
        "&": "&amp;",
        "<": "&lt;",
        '"': "&quot;",
        "\r": "&#xD;",
        "\n": "&#xA;",
        "\t": "&#x9;",
    }
)


def _canonical(xml: str) -> str:
    """Return the canonical form (C14N 2.0) of a document without namespaces."""
    reader = QXmlStreamReader(xml)
    kinds = QXmlStreamReader.TokenType
    parts = []
    while not reader.atEnd():
        kind = reader.readNext()
        if kind == kinds.StartElement:
            pairs = sorted((each.name(), each.value()) for each in reader.attributes())
            values = [
                f' {name}="{value.translate(_IN_VALUE)}"' for name, value in pairs
            ]
            parts.append(f"<{reader.name()}{''.join(values)}>")
        elif kind == kinds.EndElement:
            parts.append(f"</{reader.name()}>")
        elif kind == kinds.Characters:
            parts.append(reader.text().translate(_IN_TEXT))
    return "".join(parts)


def _look(layer: QgsMapLayer) -> str:
    """Return a digest of a layer's symbols and labels."""
    document = QDomDocument()
    parts = QgsMapLayer.StyleCategory
    layer.exportNamedStyle(
        document, QgsReadWriteContext(), parts.Symbology | parts.Labeling
    )
    # Qt writes the attributes in any order
    return sha256(_canonical(document.toString()).encode()).hexdigest()


def _group(
    root: QgsLayerTree, parent: QgsLayerTreeGroup, group: Group, keys: Set[str]
) -> QgsLayerTreeGroup:
    for found in root.findGroups(True):
        if found.customProperty(_KEY) in keys:
            return found
    place = _place(parent, group.rank)
    if group.is_ground:
        place = max(place, _under_features(parent))
    made = parent.insertGroup(place, group.name)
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


def _under_features(parent: QgsLayerTreeGroup) -> int:
    """Return the place after the last layer of features, over images and tiles."""
    after = 0
    for number, child in enumerate(parent.children()):
        nodes = child.findLayers() if QgsLayerTree.isGroup(child) else [child]
        if any(isinstance(node.layer(), QgsVectorLayer) for node in nodes):
            after = number + 1
    return after
