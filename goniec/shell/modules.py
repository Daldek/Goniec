"""The framework of the panel's modules, one per kind of server.

The shell opens a module for each service of a connection that it knows; the module gets
a `Context` and shows its own widgets. It asks the server through the context's network
only, and tells the shell the lines of what it shows.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, ClassVar

from qgis.PyQt.QtWidgets import QWidget

from goniec.server import Service
from goniec.shell.network import Network


@dataclass(frozen=True)
class Lines:
    """The attribution of what a person sees and the terms of its providers."""

    attribution: tuple[str, ...] = ()
    terms_notice: tuple[str, ...] = ()

    def __or__(self, other: Lines) -> Lines:
        """Return the lines of both, each once, these first."""
        return Lines(
            tuple(dict.fromkeys(self.attribution + other.attribution)),
            tuple(dict.fromkeys(self.terms_notice + other.terms_notice)),
        )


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
    """

    TOOL: ClassVar[str]
    MAJORS: ClassVar[tuple[str, ...]]

    def __init__(self, context: Context) -> None:
        super().__init__()
        self.context = context

    def leave(self) -> None:
        """Give back what the module took of QGIS; called once, before it goes."""


KINDS: tuple[type[Module], ...] = ()
"""The modules Goniec has."""
