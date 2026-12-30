"""The attribution lines of a server, those of one licence taken together.

Each provider under the same Creative Commons licence has a line of its own that repeats
it. On screen the licence stands once with everyone who shares it; the full lines are a
click away, and in every file and layer (Nogat DEV-20.5). A line of another form stays
whole.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_LICENSED = re.compile(
    r"Źródło(?: danych)?: (.+?), licencja (CC BY(?:-NC)? 4\.0) "
    r"\((https://creativecommons\.org/[^\s)]+)\)(?:; .+)?"
)
_SHORT = re.compile(r"[^(,]+\(([^)]+)\)")
_ADDRESS = re.compile(r"https?://[^\s,;()]+")
_PROCESSED = re.compile(r"Dane (.+) zostały przetworzone")


@dataclass(frozen=True)
class Shared:
    """The sources under one licence.

    Attributes
    ----------
    licence : str
        Its name, ``CC BY 4.0``.
    address : str
        Its text's address.
    sources : tuple of tuple
        The short name of each source and its address, None where the line has none.
    """

    licence: str
    address: str
    sources: tuple[tuple[str, str | None], ...]


def _source(described: str) -> tuple[str, str | None]:
    """Return the short name of a source, else its first words, and its address."""
    short = _SHORT.match(described)
    address = _ADDRESS.search(described)
    name = short[1] if short else described.partition(",")[0]
    return name, address[0] if address else None


def grouped(lines: Iterable[str]) -> list[str | Shared]:
    """Return the lines for the screen, a licence once, where its first line stood.

    That a source's data were processed is said with its full line only.
    """
    found: list[str | Shared] = []
    places: dict[str, int] = {}
    names = set()
    for line in lines:
        licensed = _LICENSED.fullmatch(line)
        if licensed is None:
            found.append(line)
            continue
        described, licence, address = licensed.groups()
        source = _source(described)
        names.add(source[0])
        if licence not in places:
            places[licence] = len(found)
            found.append(Shared(licence, address, (source,)))
            continue
        held = found[places[licence]]
        assert isinstance(held, Shared)
        if source[0] not in (name for name, _ in held.sources):
            sources = (*held.sources, source)
            found[places[licence]] = Shared(licence, held.address, sources)
    return [
        each
        for each in found
        if isinstance(each, Shared)
        or not (processed := _PROCESSED.fullmatch(each))
        or processed[1] not in names
    ]
