"""The framework of the panel's modules, one per kind of server.

The shell opens a module for each service of a connection that it knows; the module gets
a `Context` and shows its own widgets. It asks the server through the context's network
only, and tells the shell the lines of what it shows.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlsplit

from qgis.core import QgsCoordinateTransform, QgsCsException, QgsMapLayer, QgsProject
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtWidgets import QWidget

from goniec.server import AnswerError, Lines, Service
from goniec.shell import layer_tree
from goniec.shell.layer_tree import Group
from goniec.shell.network import Answer, Network, not_answering, not_understood, why
from goniec.shell.widgets import label


@dataclass(frozen=True)
class Context:
    """What a module gets of the shell.

    Attributes
    ----------
    server : str
        The address of the connection.
    service : Service
        The service it shows.
    base : str
        The address of the service's API, of a major the module speaks.
    ogcapi : str or None
        The OGC API with the service's collections.
    network : Network
        The module's requests to the connection; the shell closes it.
    iface : QgisInterface
        QGIS's window and its map.
    show_lines : callable
        Shows the lines of what the module shows now.
    hydrolog : str or None
        The page of the server's Hydrolog, which takes a series; None without one.
    """

    server: str
    service: Service
    base: str
    ogcapi: str | None
    network: Network
    iface: Any
    show_lines: Callable[[Lines], None]
    hydrolog: str | None = None


class Module(QWidget):  # type: ignore[misc]
    """The part of the panel for one service.

    Attributes
    ----------
    TOOL : str
        The `tool` of the services it shows.
    MAJORS : tuple of str
        The majors of the tool's API it speaks.
    AFTER_READING : frozenset of str
        The capabilities the tool has only once it has read its data after a start.
        While a service has none of them the shell asks whether it still reads.
    IS_GROUND : bool
        Whether its layers go under the points, lines and areas of the project.
    MARK : Path
        The tool's mark, an SVG.
    COLOURS : tuple of str
        The colour of the tool's name in the light and in the dark theme.
    status : QLabel
        What it says to a person, hidden while there is nothing; the module lays it out.
    """

    TOOL: ClassVar[str]
    MAJORS: ClassVar[tuple[str, ...]]
    AFTER_READING: ClassVar[frozenset[str]] = frozenset()
    IS_GROUND: ClassVar[bool] = False
    MARK: ClassVar[Path]
    COLOURS: ClassVar[tuple[str, str]]

    def __init__(self, context: Context) -> None:
        super().__init__()
        self.context = context
        self.status = label("", "notice")
        self.status.hide()

    def shown_station(self) -> str | None:
        """Return the code of the station a person is on, if the module has any."""
        return None

    def say(self, text: str) -> None:
        """Say something to a person; nothing when it is empty."""
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def ask_kept(self, url: str, then: Callable[[bytes], None]) -> None:
        """Ask for an address whose last answer serves while the server cannot."""

        def answered(answer: Answer) -> None:
            if answer.error:
                self.say(why(answer))
                return
            if answer.kept_since is not None:
                self.say(not_answering(answer.kept_since))
            try:
                then(answer.body)
            except AnswerError:
                self.say(not_understood())

        self.context.network.get_kept(url, answered)

    def key(self, name: str) -> str:
        """Return the key of a layer in the project: no other server has the same."""
        return f"{self.context.ogcapi} {name}"

    def added(self, key: str) -> list[QgsMapLayer]:
        """Return the layers of the project with a key, those of this connection."""
        return layer_tree.added(key, self.context.server)

    def add_layer(
        self, layer: QgsMapLayer, key: str, rank: str, inner: Sequence[Group] = ()
    ) -> None:
        """Add a layer to the project, in the groups `inner` of the tool's own."""
        project = QgsProject.instance()
        if not project.mapLayers():
            QTimer.singleShot(0, partial(self._show_whole, layer.extent(), layer.crs()))
        group = self.key(self.TOOL)
        name = self.context.service.name
        where = urlsplit(self.context.ogcapi or self.context.base).netloc
        # another operator's service may have the same name, and so may the other tool's
        names = (name, f"{name} ({where})", f"{self.TOOL.capitalize()} ({where})")
        outer = Group(
            group,
            layer_tree.free_name(group, names, self.context.server),
            "1" if self.IS_GROUND else "",
            self.IS_GROUND,
        )
        layer_tree.add(
            layer, key, rank, (outer, *inner), self.context.server, self.TOOL
        )

    def _show_whole(self, box: Any, crs: Any) -> None:
        """Show the first layer of a project, as QGIS does for one it adds itself."""
        canvas = self.context.iface.mapCanvas()
        to_map = QgsCoordinateTransform(
            crs, canvas.mapSettings().destinationCrs(), QgsProject.instance()
        )
        with contextlib.suppress(QgsCsException):
            canvas.setExtent(to_map.transformBoundingBox(box))
            canvas.refresh()

    def restyle(self) -> None:
        """Draw what the style sheet does not reach in the theme QGIS shows now."""

    def leave(self) -> None:
        """Give back what the module took of QGIS; called once, before it goes."""
