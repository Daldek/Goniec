"""The framework of the panel's modules, one per kind of server.

The shell opens a module for each service of a connection that it knows; the module gets
a `Context` and shows its own widgets. It asks the server through the context's network
only, and tells the shell the lines of what it shows.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, ClassVar

from qgis.PyQt.QtWidgets import QWidget

from goniec.server import AnswerError, Lines, Service
from goniec.shell.network import Answer, Network, not_answering, not_understood, why
from goniec.shell.widgets import label


@dataclass(frozen=True)
class Context:
    """What a module gets of the shell.

    Attributes
    ----------
    service : Service
        The service it shows.
    base : str
        The address of the service's API, of a major the module speaks.
    ogcapi : str or None
        The OGC API with the service's collections.
    network : Network
        The connection's requests; the shell closes it.
    iface : QgisInterface
        QGIS's window and its map.
    show_lines : callable
        Shows the lines of what the module shows now.
    """

    service: Service
    base: str
    ogcapi: str | None
    network: Network
    iface: Any
    show_lines: Callable[[Lines], None]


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
    MARK: ClassVar[Path]
    COLOURS: ClassVar[tuple[str, str]]

    def __init__(self, context: Context) -> None:
        super().__init__()
        self.context = context
        self.status = label("", "notice")
        self.status.hide()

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

    def restyle(self) -> None:
        """Draw what the style sheet does not reach in the theme QGIS shows now."""

    def leave(self) -> None:
        """Give back what the module took of QGIS; called once, before it goes."""
