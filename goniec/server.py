"""What a server says it serves: ``nogat-server/1`` (Nogat AGI-6.7).

One address and one request tell a client every service behind it, whether the address
is a tool's own server or a front such as Latarnik. This module imports no QGIS: it
turns an address and the bytes of an answer into plain data, or into a `ServerError`
whose reason the panel puts into words.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from ipaddress import ip_address
from typing import Any, TypeVar
from urllib.parse import urljoin, urlsplit

SCHEMA = "nogat-server/1"
DOCUMENT = "/api/v1/server"
FRONT = "latarnik"
"""The `tool` of a front's own entry, which names its one OGC API point."""

_PORTS = {"http": 80, "https": 443}
_T = TypeVar("_T")


class ServerError(Exception):
    """An address or an answer that cannot be used.

    Attributes
    ----------
    reason : str
        ``address_scheme``, ``address_host``, ``address_credentials`` or
        ``address_query`` for an address; ``not_a_server`` for an answer.
    """

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason


class AnswerError(Exception):
    """An answer of a service that is not the document asked for."""


def reading(read: Callable[[Any], _T], body: bytes) -> _T:
    """Return what `read` makes of an answer's JSON.

    Raises
    ------
    AnswerError
        When it is no JSON or not the document `read` knows.
    """
    try:
        return read(json.loads(body))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        raise AnswerError(repr(error)) from error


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
class Terms:
    """The regulamin of a service: where it is and its version."""

    url: str
    version: str


@dataclass(frozen=True)
class Service:
    """One service of a server, every reference absolute.

    Attributes
    ----------
    api : Mapping
        The base of each served major, without a slash at its end.
    ogcapi : str or None
        The landing page of its OGC API, with a slash at its end.
    gui : str or None
        Its page in the browser, with a slash at its end.
    lines : Lines
        Those of every provider it serves.
    state : str
        ``ok``, ``other_version`` or ``unreachable``; a tool's own server is ``ok``.
    is_reading : bool
        Whether the tool still reads its data after a start, so that `capabilities` is
        not whole yet (Obserwator's ``pending``). A front's own address does not say it.
    """

    tool: str
    version: str
    api: Mapping[str, str]
    capabilities: frozenset[str] = frozenset()
    ogcapi: str | None = None
    gui: str | None = None
    title: str | None = None
    terms: Terms | None = None
    lines: Lines = Lines()
    state: str = "ok"
    is_reading: bool = False

    @property
    def name(self) -> str:
        """Its title as its operator gives it, else the tool's name."""
        return self.title or self.tool.capitalize()

    def base(self, majors: Iterable[str]) -> str | None:
        """Return the base of the newest major of `majors` it serves; None without."""
        spoken = sorted(self.api.keys() & set(majors), key=int)
        return self.api[spoken[-1]] if spoken else None


@dataclass(frozen=True)
class Server:
    """What an address serves.

    Attributes
    ----------
    services : tuple of Service
        The tools' services in the document's order, a front's own entry left out.
    ogcapi : str or None
        The front's one OGC API point over the collections of every tool (AGI-6.9);
        None where the document names none.
    """

    services: tuple[Service, ...]
    ogcapi: str | None = None

    def ogcapi_of(self, service: Service) -> str | None:
        """Return the OGC API that serves the collections of a service.

        The front's one point when it has one, so that every tool's layers are one
        connection; else the service's own.
        """
        return (self.ogcapi or service.ogcapi) if service.ogcapi else None


def document_address(text: str) -> str:
    """Return the address of the document from what a person typed.

    ``https://example.org`` and the document's full address give the same.

    Raises
    ------
    ServerError
        When it is no http(s) address, or holds a password, a query or a fragment.
    """
    text = text.strip()
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError as error:
        raise ServerError("address_host", str(error)) from None
    if parts.scheme not in _PORTS:
        raise ServerError("address_scheme", parts.scheme)
    if not parts.hostname or port == 0:
        raise ServerError("address_host")
    if "@" in parts.netloc:
        raise ServerError("address_credentials")
    if parts.query or parts.fragment:
        raise ServerError("address_query")
    path = parts.path.rstrip("/")
    if not path.endswith(DOCUMENT):
        path += DOCUMENT
    return f"{parts.scheme}://{parts.netloc}{path}"


def is_address(text: str) -> bool:
    """Tell whether Goniec asks or opens an address: http(s), without a login in it."""
    try:
        parts = urlsplit(text)
        port = parts.port
    except ValueError:
        return False
    return (
        parts.scheme in _PORTS
        and bool(parts.hostname)
        and port != 0
        and "@" not in parts.netloc
    )


def is_private(address: str) -> bool:
    """Tell whether nobody on the way reads what goes to an http(s) address.

    It is encrypted, or does not leave this computer.
    """
    parts = urlsplit(address)
    if parts.scheme == "https" or parts.hostname == "localhost":
        return True
    try:
        return ip_address(parts.hostname or "").is_loopback
    except ValueError:  # a name
        return False


def origin(address: str) -> tuple[str, str, int]:
    """Return the scheme, the host and the port of an http(s) address."""
    parts = urlsplit(address)
    port = parts.port or _PORTS[parts.scheme]
    return parts.scheme, (parts.hostname or "").lower(), port


def read_server(body: bytes, address: str) -> Server:
    """Read a document served at an address.

    Parameters
    ----------
    body : bytes
        The answer.
    address : str
        Where it was answered, after any redirect: its references are relative to it.

    Raises
    ------
    ServerError
        ``not_a_server`` when it is not ``nogat-server/1``. An entry that cannot be
        read is left out.
    """
    try:
        document = json.loads(body)
    except ValueError as error:  # no JSON, or no UTF-8
        raise ServerError("not_a_server", str(error)) from None
    if not isinstance(document, dict) or document.get("schema") != SCHEMA:
        raise ServerError("not_a_server", "another schema")
    try:
        listed = list(document["services"])
    except (KeyError, TypeError) as error:
        raise ServerError("not_a_server", repr(error)) from None
    entries = []
    for entry in listed:
        # one a later version of the document describes in another way is no service
        # Goniec knows, and takes none of the others along
        with contextlib.suppress(AttributeError, KeyError, TypeError, ValueError):
            entries.append(_service(entry, address))
    point = next((entry.ogcapi for entry in entries if entry.tool == FRONT), None)
    services = tuple(entry for entry in entries if entry.tool != FRONT)
    return Server(services, point)


def _service(entry: Mapping[str, Any], address: str) -> Service:
    terms = entry.get("terms")
    ogcapi = entry.get("ogcapi")
    gui = entry.get("gui")
    title = entry.get("instance", {}).get("title")
    return Service(
        tool=_text(entry["tool"]),
        version=_text(entry["version"]),
        api={
            str(int(major)): reference(address, base).rstrip("/")
            for major, base in entry["api"].items()
        },
        capabilities=frozenset(_texts(entry["capabilities"])),
        ogcapi=reference(address, ogcapi).rstrip("/") + "/" if ogcapi else None,
        gui=reference(address, gui).rstrip("/") + "/" if gui else None,
        title=_text(title) if title else None,
        terms=Terms(reference(address, terms["url"]), _text(terms["version"]))
        if terms
        else None,
        lines=lines_of(entry),
        state=_text(entry.get("state", "ok")),
        is_reading="capabilities" in _texts(entry.get("pending", [])),
    )


def lines_of(document: Mapping[str, Any]) -> Lines:
    """Return the lines a document of a server carries (Nogat DEV-20.5)."""
    return Lines(
        _texts(document.get("attribution", [])),
        _texts(document.get("terms_notice", [])),
    )


def problem_detail(body: bytes) -> str | None:
    """Return what an error document (RFC 9457) says; None for another answer."""
    try:
        document = json.loads(body)
    except ValueError:
        return None
    detail = document.get("detail") if isinstance(document, dict) else None
    return detail if isinstance(detail, str) else None


def _text(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{value!r} is no text")
    return value


def _texts(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise TypeError(f"{value!r} is no list")
    return tuple(_text(each) for each in value)


def reference(address: str, value: Any) -> str:
    """Return what a document at an address refers to, as an absolute address.

    Raises
    ------
    ValueError
        When it is no address for Goniec (`is_address`), or one of http in a document
        that came by https.
    """
    found = urljoin(address, _text(value))
    if not is_address(found):
        raise ValueError("a reference to no http(s) address")
    if (urlsplit(address).scheme, urlsplit(found).scheme) == ("https", "http"):
        raise ValueError("a reference from https to http")
    return found
