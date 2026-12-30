"""What the panel lists of a server: countries, kinds of stations and map layers.

A country comes from the server's registry of providers, a kind from its stations; the
order is that of Obserwator's page. This module imports no QGIS.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from goniec.obserwator.answers import Collection, Provider, Station, folded
from goniec.obserwator.symbols import KINDS

INTERNATIONAL = ""
"""The country of a provider of no single one."""


def country_of(provider: str, providers: Mapping[str, Provider]) -> str | None:
    """Return a provider's country by its code; None while the registry names none."""
    return providers[provider].country if provider in providers else None


def _rank(kind: str) -> int:
    return KINDS.index(kind) if kind in KINDS else len(KINDS)


def by_kind(kinds: Iterable[str]) -> list[str]:
    """Return kinds, each once, in the page's order; a new one at the end."""
    return sorted(set(kinds), key=lambda kind: (_rank(kind), kind))


def place(country: str | None, name: str) -> str:
    """Return the text by whose order countries stand: by name, no single one last."""
    return f"{0 if country else 1 if country is None else 2} {folded(name)}"


@dataclass(frozen=True)
class Offer:
    """A map layer to add: one kind of stations of a collection.

    Attributes
    ----------
    is_only : bool
        Whether the collection holds no other kind.
    has_others : bool
        Whether the country has the same kind from another provider too, so that the
        layer's name says whose it is.
    """

    collection: Collection
    kind: str
    country: str | None
    is_only: bool
    has_others: bool = False

    @property
    def key(self) -> str:
        """What tells it from the other layers of a server."""
        return f"{self.collection.id}/{self.kind}"

    @property
    def rank(self) -> str:
        """Its place in its country: current readings over stations, by kind."""
        return f"{0 if self.collection.is_latest else 1} {_rank(self.kind)}"


def offers(
    collections: Iterable[Collection],
    stations: Mapping[str, Sequence[Station]],
    providers: Mapping[str, Provider],
    is_live: bool,
) -> list[Offer]:
    """Return the layers of the collections, a layer per kind of station.

    A collection whose stations have not come yet has none; one of current measurements
    has its layer only while the panel is live.
    """
    found = []
    for each in collections:
        if each.is_latest and not is_live:
            continue
        country = country_of(each.provider, providers)
        if each.kind is not None:
            found.append(Offer(each, each.kind, country, True))
            continue
        kinds = by_kind(station.kind for station in stations.get(each.id, ()))
        found += [Offer(each, kind, country, len(kinds) == 1) for kind in kinds]
    names = [(each.country, each.rank) for each in found]
    return [
        Offer(
            each.collection,
            each.kind,
            each.country,
            each.is_only,
            names.count((each.country, each.rank)) > 1,
        )
        for each in found
    ]


@dataclass(frozen=True)
class Filters:
    """What a person leaves of the stations.

    Attributes
    ----------
    without : frozenset of str
        The kinds unchecked.
    groups : frozenset of tuple
        The countries' kinds chosen; none leaves every one.
    is_active : bool
        Whether only the stations in operation stay.
    """

    without: frozenset[str] = frozenset()
    groups: frozenset[tuple[str | None, str]] = frozenset()
    is_active: bool = False

    def leave(
        self, stations: Iterable[Station], countries: Mapping[str, str | None]
    ) -> list[Station]:
        """Return the stations they leave, `countries` being those of the providers."""
        return [
            each
            for each in stations
            if each.kind not in self.without
            and (each.is_active or not self.is_active)
            and (
                not self.groups
                or (
                    each.has_data
                    and (countries[each.provider], each.kind) in self.groups
                )
            )
        ]


def held(
    stations: Iterable[Station], countries: Mapping[str, str | None]
) -> dict[tuple[str | None, str], int]:
    """Return how many stations with data each kind of each country has."""
    counts: dict[tuple[str | None, str], int] = {}
    for each in stations:
        if each.has_data:
            key = (countries[each.provider], each.kind)
            counts[key] = counts.get(key, 0) + 1
    return counts


def in_order(stations: Iterable[Station]) -> list[Station]:
    """Return stations as the page lists them.

    Those with data come first, then those with a name of their own, those of more
    series, and by name.
    """
    return sorted(
        stations,
        key=lambda each: (
            not each.has_data,
            each.name == each.code,
            -len(each.datasets),
            each.words,
        ),
    )
