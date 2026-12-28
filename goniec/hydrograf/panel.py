"""Hydrograf's part of the panel: its map layers."""

from __future__ import annotations

from functools import partial
from pathlib import Path

from qgis.core import QgsProject
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QTreeWidget, QTreeWidgetItem, QVBoxLayout

from goniec.hydrograf import answers
from goniec.hydrograf.answers import Collection
from goniec.hydrograf.layers import STREAM, land_cover_classes, tile_layer
from goniec.hydrograf.words import description, title
from goniec.server import AnswerError, Lines
from goniec.shell import layer_tree, look
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, not_understood, why
from goniec.shell.scroll import scrolled
from goniec.shell.strip import linked
from goniec.shell.texts import tr
from goniec.shell.widgets import LinkedText, button, label

_COLLECTION = Qt.ItemDataRole.UserRole
_SIGN = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 14 14">{}</svg>'
_SIGNS = {
    "streams": f'<path d="M1 3c5 0 6 8 12 8" fill="none" stroke="{STREAM}" '
    'stroke-width="2" stroke-linecap="round"/>',
    "watercourses": f'<path d="M1 11C6 11 7 3 13 3" fill="none" stroke="{STREAM}" '
    'stroke-width="2.6" stroke-linecap="round"/>',
    "water-bodies": '<path d="M2 8c0-4 4-5 6-4s5 1 4 5-4 3-6 3-4-1-4-4z" '
    f'fill="{STREAM}" fill-opacity="0.4" stroke="{STREAM}"/>',
    "depressions": '<path d="M1 4c3 0 3 7 6 7s3-7 6-7z" fill="#2196f3"/>',
    "land-cover": '<rect x="1" y="1" width="6" height="12" fill="#5f8a80"/>'
    '<rect x="7" y="1" width="6" height="12" fill="#d97706"/>',
    "sewer": '<path d="M2 12L12 2" stroke="#8b8585" stroke-width="2"/>'
    '<circle cx="4" cy="10" r="2.4" fill="#1d4ed8"/>',
    "terrain": '<path d="M1 12L5.5 4l3 4.5L10 6l3 6z" fill="#a3834f"/>',
}


class HydrografModule(Module):
    """The map layers of one Hydrograf."""

    TOOL = "hydrograf"
    MAJORS = ("1",)
    IS_GROUND = True
    MARK = Path(__file__).with_name("mark.svg")
    COLOURS = ("#12708a", "#4cc3e0")

    def __init__(self, context: Context) -> None:
        super().__init__(context)
        self._coming: set[str] = set()
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.currentItemChanged.connect(self._describe)
        self.add_button = button(tr("Add to the map"), "primary", self._take)
        self.about = LinkedText()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.status)
        layout.addWidget(
            label(
                tr(
                    "The layers go into the group „Hydrograf” of your project, under "
                    "your points, lines and areas."
                ),
                "muted",
            )
        )
        layout.addWidget(self.tree, 2)
        layout.addWidget(self.add_button)
        layout.addWidget(scrolled(self.about), 1)
        QgsProject.instance().readProject.connect(self._project_changed)
        QgsProject.instance().cleared.connect(self._project_changed)
        self.restyle()
        if context.ogcapi is None:
            self.say(tr("This server has no map layers."))
        else:
            self.ask_kept(f"{context.ogcapi}collections", self._listed)

    def leave(self) -> None:
        """Look at the project no more."""
        QgsProject.instance().readProject.disconnect(self._project_changed)
        QgsProject.instance().cleared.disconnect(self._project_changed)

    def restyle(self) -> None:
        """Draw the signs for the theme."""
        self.about.restyle()
        for item in self.items():
            if sign := _SIGNS.get(item.data(0, _COLLECTION).kind):
                item.setIcon(0, QIcon(look.pixmap(_SIGN.format(sign), 14)))

    def items(self) -> list[QTreeWidgetItem]:
        """Return the lines of the layers."""
        count = self.tree.topLevelItemCount()
        return [self.tree.topLevelItem(row) for row in range(count)]

    def _listed(self, body: bytes) -> None:
        collections = answers.read_collections(body)
        if not collections:
            self.say(tr("This server has no map layers."))
            return
        shown = Lines()
        for each in collections:
            item = QTreeWidgetItem([title(each)])
            item.setData(0, _COLLECTION, each)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(0, Qt.CheckState.Unchecked)
            self.tree.addTopLevelItem(item)
            shown |= each.lines
        self.restyle()
        self.context.show_lines(shown)

    def _describe(self, item: QTreeWidgetItem | None, *_: object) -> None:
        """Say what a layer shows; QGIS has no legend for vector tiles, so this has."""
        if item is None:
            return
        collection = item.data(0, _COLLECTION)
        text = f"<p>{linked(description(collection))}</p>"
        if collection.kind == "land-cover":
            text += "<br>".join(
                f'<span style="color: {colour}">■</span> {name}'
                for _, name, colour in land_cover_classes()
            )
        self.about.setText(text)

    # --- the map --------------------------------------------------------------

    def _project_changed(self, *_: object) -> None:
        """Bring nothing into another project that was asked for in the former one."""
        self._coming = set()
        self._show_coming()

    def _show_coming(self) -> None:
        self.add_button.setText(
            tr("Reading the layers…") if self._coming else tr("Add to the map")
        )

    def _take(self) -> None:
        """Add the ticked layers and take their ticks away; else the one chosen."""
        ticked = [
            item for item in self.items() if item.checkState(0) == Qt.CheckState.Checked
        ]
        for item in ticked:
            item.setCheckState(0, Qt.CheckState.Unchecked)
        chosen = ticked or self.tree.selectedItems()
        self._add_layers([item.data(0, _COLLECTION) for item in chosen])

    def _add_layers(self, collections: list[Collection]) -> None:
        self.say("")
        ogcapi = self.context.ogcapi
        if ogcapi is None or not collections:
            return
        new = [
            each
            for each in collections
            if each.id not in self._coming and not layer_tree.added(self.key(each.id))
        ]
        if not new:
            self.say(tr("The project already has these layers: they stay as they are."))
        for each in new:
            self._coming.add(each.id)
            tiles = each.tiles(ogcapi)
            then = partial(self._add_layer, self._coming, each, tiles)
            self.context.network.get_as_layer(tiles, then)
        self._show_coming()

    def _add_layer(
        self, coming: set[str], collection: Collection, tiles: str, answer: Answer
    ) -> None:
        if coming is not self._coming:
            return  # another project
        coming.discard(collection.id)
        self._show_coming()
        if answer.error:
            self.say(f"{title(collection)}: {why(answer)}")
            return
        try:
            tile_set = answers.read_tile_set(answer.body)
        except AnswerError:
            self.say(not_understood())
            return
        if tile_set.levels is None:
            self.say(tr("The server has no data of {name}.", name=title(collection)))
            return
        authcfg = self.context.network.authcfg_for(tiles)
        layer = tile_layer(collection, tiles, tile_set, authcfg)
        if layer.isValid():
            self.add_layer(layer, self.key(collection.id), collection.rank)
        else:
            self.say(
                tr(
                    "QGIS could not read the layer {name}. The reason is in its log: "
                    "View → Panels → Log Messages.",
                    name=layer.name(),
                )
            )
