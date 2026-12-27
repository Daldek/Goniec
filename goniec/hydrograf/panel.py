"""Hydrograf's part of the panel: its map layers."""

from __future__ import annotations

from functools import partial

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtWidgets import QLabel, QVBoxLayout

from goniec.hydrograf import answers
from goniec.hydrograf.answers import Collection
from goniec.hydrograf.layers import land_cover_classes, tile_layer
from goniec.server import AnswerError, Lines
from goniec.shell.layer_list import LayerList, add_to_map
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, not_understood, why
from goniec.shell.scroll import scrolled
from goniec.shell.strip import linked
from goniec.shell.texts import tr


class HydrografModule(Module):
    """The map layers of one Hydrograf."""

    TOOL = "hydrograf"
    MAJORS = ("1",)

    def __init__(self, context: Context) -> None:
        super().__init__(context)
        self.layers = LayerList(self._add_layers)
        self.layers.chosen.connect(self._describe)
        self.about = QLabel()
        self.about.setWordWrap(True)
        self.about.setTextFormat(Qt.TextFormat.RichText)
        self.about.setOpenExternalLinks(True)
        self.about.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.status)
        layout.addWidget(self.layers, 2)
        layout.addWidget(scrolled(self.about), 1)
        if context.ogcapi is None:
            self.say(tr("This server has no map layers."))
        else:
            self.ask_kept(f"{context.ogcapi}collections", self._listed)

    def _listed(self, body: bytes) -> None:
        collections = answers.read_collections(body)
        if not collections:
            self.say(tr("This server has no map layers."))
            return
        shown = Lines()
        for each in collections:
            self.layers.offer(each.title, each)
            shown |= each.lines
        self.context.show_lines(shown)

    def _describe(self, collection: Collection) -> None:
        """Say what a layer shows; QGIS has no legend for vector tiles, so this has."""
        text = f"<p>{linked(collection.description)}</p>"
        if collection.is_land_cover:
            text += "<br>".join(
                f'<span style="color: {colour}">■</span> {title}'
                for _, title, colour in land_cover_classes()
            )
        self.about.setText(text)

    # --- the map --------------------------------------------------------------

    def _add_layers(self, collections: list[Collection]) -> None:
        self.say("")
        self._add_next(collections)

    def _add_next(self, left: list[Collection]) -> None:
        """Add the last of the layers left, then the others over it.

        One after another, so that the map has them in the list's order: the streams
        over the land cover.
        """
        if not left:
            return
        assert self.context.ogcapi is not None
        tiles = left[-1].tiles(self.context.ogcapi)
        then = partial(self._add_layer, left, tiles)
        self.context.network.get_as_layer(tiles, then)

    def _add_layer(self, left: list[Collection], tiles: str, answer: Answer) -> None:
        *left, collection = left
        if answer.error:
            self.say(f"{collection.title}: {why(answer)}")
        else:
            self._show(collection, tiles, answer.body)
        self._add_next(left)

    def _show(self, collection: Collection, tiles: str, body: bytes) -> None:
        try:
            tile_set = answers.read_tile_set(body)
        except AnswerError:
            self.say(not_understood())
            return
        if tile_set.levels is None:
            self.say(tr("The server has no data of {name}.", name=collection.title))
            return
        authcfg = self.context.network.authcfg_for(tiles)
        layer = tile_layer(collection, tiles, tile_set, authcfg)
        if layer.isValid():
            add_to_map(layer)
        else:
            self.say(
                tr(
                    "QGIS could not read the layer {name}. The reason is in its log: "
                    "View → Panels → Log Messages.",
                    name=layer.name(),
                )
            )
