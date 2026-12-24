"""Obserwator's answers as the panel shows them, without QGIS.

The collections of its OGC API (GeoJSON) and the results of its commands
(``obserwator-result/1``) become plain data. Nothing is computed: a value, a unit, a
stamp and a HEC table are the server's.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cached_property
from math import cos, hypot, radians
from typing import Any, TypeVar
from urllib.parse import unquote, urlencode

from goniec.server import Lines, lines_of

RESULT = "obserwator-result/1"
STATION_PAGE = 10_000
"""The most features of a page of the OGC API: a provider's stations in one."""

_COLLECTION = re.compile(r"(stations)-([a-z]+)|(latest)-([a-z]+)-([a-z]+)")
_T = TypeVar("_T")


class AnswerError(Exception):
    """An answer that is not the document asked for."""


def _reading(read: Callable[[Any], _T], body: bytes) -> _T:
    try:
        return read(json.loads(body))
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        raise AnswerError(repr(error)) from error


def _result(document: Mapping[str, Any]) -> Any:
    if document["schema"] != RESULT:
        raise ValueError(document["schema"])
    return document["result"]


# --- collections and stations -------------------------------------------------


@dataclass(frozen=True)
class Collection:
    """One of Obserwator's collections, among those of every tool at the point.

    Attributes
    ----------
    provider : str
        The provider's identifier as the commands take it, ``IMGW``.
    kind : str or None
        The kind of stations of a collection of latest readings; None for a
        collection of stations.
    """

    id: str
    title: str
    provider: str
    kind: str | None

    @property
    def is_latest(self) -> bool:
        """Whether it holds the latest readings, which change by the minute."""
        return self.kind is not None


def read_collections(body: bytes) -> list[Collection]:
    """Return Obserwator's collections of a list, in its order.

    The other tools' are left out by their ids, each unique in the ecosystem.
    """

    def read(document: Any) -> list[Collection]:
        found = []
        for each in document["collections"]:
            if named := _COLLECTION.fullmatch(each["id"]):
                provider = named[2] or named[4]
                title = each.get("title") or each["id"]
                found.append(Collection(each["id"], title, provider.upper(), named[5]))
        return found

    return _reading(read, body)


@dataclass(frozen=True)
class Station:
    """A station of a provider's catalog.

    Attributes
    ----------
    point : tuple of float or None
        Its longitude and latitude (WGS 84); None without a location.
    properties : Mapping
        Every property of the catalog as served.
    """

    code: str
    provider: str
    point: tuple[float, float] | None
    properties: Mapping[str, Any]

    @property
    def name(self) -> str:
        """Its name, else its code."""
        return self.properties.get("name") or self.code

    @property
    def kind(self) -> str:
        """``hydro``, ``meteo``, ``groundwater`` or ``sea``."""
        return self.properties.get("kind") or ""

    @property
    def river(self) -> str:
        """The river or lake; empty without one."""
        return self.properties.get("river") or ""

    @property
    def datasets(self) -> tuple[str, ...]:
        """The keys of the series that hold it."""
        held = self.properties.get("datasets") or ""
        return tuple(key for key in held.split(";") if key)

    @cached_property
    def words(self) -> str:
        """What a search looks in."""
        return folded(f"{self.name} {self.river} {self.code}")


@dataclass(frozen=True)
class StationPage:
    """A page of a collection of stations, and the address of the next one."""

    stations: tuple[Station, ...]
    next: str | None
    lines: Lines


def read_stations(body: bytes) -> StationPage:
    """Read a page of a collection of stations."""

    def read(document: Any) -> StationPage:
        stations = []
        for feature in document["features"]:
            geometry = feature["geometry"]
            point = tuple(geometry["coordinates"][:2]) if geometry else None
            properties = feature["properties"]
            stations.append(
                Station(str(feature["id"]), properties["provider"], point, properties)
            )
        links = document.get("links", [])
        following = [link["href"] for link in links if link["rel"] == "next"]
        return StationPage(
            tuple(stations), next(iter(following), None), lines_of(document)
        )

    return _reading(read, body)


def folded(text: str) -> str:
    """Return a text without case and diacritics: „Łódź” is „lodz”."""
    plain = unicodedata.normalize("NFKD", text.casefold().replace("ł", "l"))
    return "".join(each for each in plain if not unicodedata.combining(each))


def matching(stations: Iterable[Station], query: str) -> list[Station]:
    """Return the stations whose name, river or code holds each word of a query."""
    words = folded(query).split()
    return [each for each in stations if all(word in each.words for word in words)]


def nearest(
    stations: Iterable[Station],
    point: tuple[float, float],
    box: tuple[float, float, float, float],
) -> Station | None:
    """Return the station closest to a point among those in a box around it.

    Parameters
    ----------
    stations : iterable of Station
        Where to look.
    point : tuple of float
        Longitude and latitude.
    box : tuple of float
        West, south, east and north.
    """
    west, south, east, north = box
    narrowing = cos(radians(point[1]))
    found = [
        (hypot((each.point[0] - point[0]) * narrowing, each.point[1] - point[1]), each)
        for each in stations
        if each.point
        and west <= each.point[0] <= east
        and south <= each.point[1] <= north
    ]
    return min(found, key=lambda pair: pair[0])[1] if found else None


# --- the commands -------------------------------------------------------------


def query(base: str, command: str, **options: object) -> str:
    """Return the address of a command with its options; one that is None is left out.

    A list is joined with commas, as the commands take it.
    """
    given = {
        name: ",".join(value) if isinstance(value, (list, tuple)) else str(value)
        for name, value in options.items()
        if value is not None
    }
    address = f"{base}/{command.replace(' ', '/')}"
    return f"{address}?{urlencode(given)}" if given else address


@dataclass(frozen=True)
class Reading:
    """The latest value of a variable at a station."""

    variable: str
    value: float | None
    unit: str
    time: str
    tier: str


@dataclass(frozen=True)
class Current:
    """The latest values of one station."""

    readings: tuple[Reading, ...]
    lines: Lines


def read_current(body: bytes) -> Current:
    """Read ``current read`` of one station."""

    def read(document: Any) -> Current:
        rows = tuple(
            Reading(
                row["variable"],
                row["value"],
                row["unit"] or "",
                row["time"],
                row["tier"],
            )
            for row in _result(document)["rows"]
        )
        return Current(rows, lines_of(document))

    return _reading(read, body)


@dataclass(frozen=True)
class Dataset:
    """A dataset of the registry.

    Attributes
    ----------
    variables : Mapping
        The unit of each variable.
    has_hec : bool
        Whether ``series hec`` takes it.
    unverified : bool
        Whether the whole dataset is of another tier than ``verified``.
    is_hourly : bool
        Whether its records are hours, in a version per calendar month; every other
        dataset has one version, and its records keep the source's day.
    """

    key: str
    title: str
    variables: Mapping[str, str]
    has_hec: bool
    unverified: bool
    is_hourly: bool


def read_datasets(body: bytes) -> tuple[dict[str, Dataset], str | None]:
    """Read a page of ``datasets list``: its datasets by key, and the next cursor."""

    def read(document: Any) -> tuple[dict[str, Dataset], str | None]:
        found = {
            each["key"]: Dataset(
                key=each["key"],
                title=each["title"],
                variables=dict(each["variables"]),
                has_hec=each.get("hec_type") is not None,
                unverified=each.get("tier") not in (None, "verified"),
                is_hourly=each["time_unit"] == "hour",
            )
            for each in _result(document)
        }
        return found, (document.get("page") or {}).get("next_cursor")

    return _reading(read, body)


@dataclass(frozen=True)
class Selection:
    """The version of a series that holds a station, and what it holds of it."""

    version: str
    variables: tuple[str, ...]
    years: tuple[int, ...]
    year_type: str

    def last_year(self) -> tuple[str, str] | None:
        """Return the first and the last day of its newest year; None without one."""
        if not self.years:
            return None
        year = max(self.years)
        if self.year_type == "hydrological":
            return f"{year - 1}-11-01", f"{year}-10-31"
        return f"{year}-01-01", f"{year}-12-31"


def read_selection(body: bytes) -> Selection:
    """Read ``series select`` of one station."""

    def read(document: Any) -> Selection:
        result = _result(document)
        return Selection(
            result["version"],
            tuple(result["variables"]),
            tuple(result["years"]),
            result["year_type"],
        )

    return _reading(read, body)


@dataclass(frozen=True)
class SeriesPage:
    """A page of a series as a table's rows.

    Attributes
    ----------
    rows : tuple of tuple of str
        The stamp of each record, then the value of each variable asked for, empty for
        none.
    unverified : bool
        Whether a value is of another tier than ``verified``.
    total : int
        The records of the whole range.
    """

    rows: tuple[tuple[str, ...], ...]
    unverified: bool
    total: int
    cursor: str | None
    lines: Lines


def read_series(body: bytes, variables: Sequence[str]) -> SeriesPage:
    """Read a page of ``series read`` with these variables as its columns."""

    def read(document: Any) -> SeriesPage:
        rows, tiers = [], set()
        for record in _result(document):
            measured = [record["measurements"].get(name) or {} for name in variables]
            tiers |= {each["tier"] for each in measured if each.get("tier")}
            values = [each.get("value") for each in measured]
            rows.append((_stamp(record), *(shown(value) for value in values)))
        page = document.get("page") or {}
        return SeriesPage(
            tuple(rows),
            bool(tiers - {"verified"}),
            page.get("total", len(rows)),
            page.get("next_cursor"),
            lines_of(document),
        )

    return _reading(read, body)


def _stamp(record: Mapping[str, Any]) -> str:
    """Return when a record is: its hour or its day, and its half-year if it has one."""
    parts = (record.get("time") or record["date"], record.get("period"))
    return " ".join(part for part in parts if part)


def shown(value: object) -> str:
    """Return a value as the panel shows and copies it: a decimal point, no rounding."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def tab_separated(header: Sequence[str], rows: Iterable[Sequence[str]]) -> str:
    """Return a table for the clipboard."""
    return "\r\n".join("\t".join(row) for row in (header, *rows))


@dataclass(frozen=True)
class Hec:
    """A table for HEC-RAS or HEC-HMS and what its editor asks for.

    Attributes
    ----------
    table : str
        The values as the program takes them from the clipboard.
    columns : tuple of str
        Each column's parameter and unit, ``FLOW [m3/s]``.
    stage : str or None
        ``elevation`` or ``gauge``; None without a stage.
    notices : tuple of str
        What the server says of the table, its lines left out.
    """

    table: str
    columns: tuple[str, ...]
    hec_type: str
    interval: str
    time_zone: str
    start: str
    end: str
    count: int
    stage: str | None
    unverified: bool
    notices: tuple[str, ...]
    lines: Lines


def read_hec(body: bytes) -> Hec:
    """Read ``series hec`` in the form of a table."""

    def read(document: Any) -> Hec:
        result = _result(document)
        return Hec(
            table=result["table"],
            columns=tuple(
                f"{each['parameter']} [{each['unit']}]" for each in result["columns"]
            ),
            hec_type=result["hec_type"],
            interval=result["interval"],
            time_zone=result["time_zone"],
            start=f"{result['start_date']} {result['start_time']}",
            end=f"{result['end_date']} {result['end_time']}",
            count=result["count"],
            stage=result.get("stage"),
            unverified=bool(set(result["tiers"]) - {"verified"}),
            notices=tuple(
                each["message"]
                for each in document.get("notices", [])
                if each["code"] != "license_terms"
            ),
            lines=lines_of(document),
        )

    return _reading(read, body)


def file_name(disposition: str) -> str:
    """Return the name of a file from ``Content-Disposition``, without a directory."""
    if found := re.search(r"filename\*=UTF-8''([^;]+)", disposition, re.IGNORECASE):
        name = unquote(found[1])
    elif found := re.search(r'filename="([^"]*)"|filename=([^;\s]+)', disposition):
        name = found[1] or found[2]
    else:
        name = ""
    return re.split(r"[/\\]", name)[-1].lstrip(".") or "obserwator"
