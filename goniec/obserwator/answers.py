"""Obserwator's answers as the panel shows them, without QGIS.

The collections of its OGC API (GeoJSON) and the results of its commands
(``obserwator-result/1``) become plain data. Nothing is computed: a value, a unit, a
stamp and a HEC table are the server's; an elevation of the water is written in metres.
"""

from __future__ import annotations

import json
import re
import shlex
import unicodedata
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from functools import cached_property
from math import cos, hypot, radians
from typing import Any
from urllib.parse import urlencode

from goniec.server import Lines, lines_of, origin, reading, reference

RESULT = "obserwator-result/1"
STATION_PAGE = 10_000
"""The most features of a page of the OGC API: a provider's stations in one."""

_COLLECTION = re.compile(r"(stations)-([a-z]+)|(latest)-([a-z]+)-([a-z]+)")


def _result(document: Mapping[str, Any]) -> Any:
    if document["schema"] != RESULT:
        raise ValueError(document["schema"])
    return document["result"]


# --- collections and stations -------------------------------------------------

_FOLLOWED = ("service-desc", "service_desc", "service", "data", "conformance")
"""The links of a landing page that QGIS follows before it opens a layer."""


def read_landing(body: bytes, address: str) -> list[str]:
    """Return the addresses QGIS goes to from an OGC API's landing page."""

    def read(document: Any) -> list[str]:
        links = document["links"]
        return [
            reference(address, link["href"])
            for link in links
            if link["rel"] in _FOLLOWED
        ]

    return reading(read, body)


class Pages:
    """The pages of one list that were asked for: no server has it go on for ever.

    Parameters
    ----------
    first : str
        The address of the first page, where the others are given by theirs.
    """

    MOST = 100
    """The most pages of a list; a page has a thousand entries or more."""

    def __init__(self, first: str = "") -> None:
        self._asked = {first}

    def next(self, page: str | None) -> str | None:
        """Return the address or the cursor of a page to ask for now.

        None after the last page, for one asked for before and for one too many.
        """
        if page is None or page in self._asked or len(self._asked) >= self.MOST:
            return None
        self._asked.add(page)
        return page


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

    return reading(read, body)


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
    def level_datum(self) -> str | None:
        """The height system in which H is an elevation already; None for a gauge's."""
        return self.properties.get("level_datum") or None

    @cached_property
    def datasets(self) -> tuple[str, ...]:
        """The keys of the series that hold it."""
        held = self.properties.get("datasets") or ""
        return tuple(key for key in held.split(";") if key)

    @property
    def is_active(self) -> bool:
        """Whether it is in operation, as its provider says; True where it does not."""
        return self.properties.get("active") is not False

    @property
    def years(self) -> str:
        """The years of its data, ``1950–2025``; empty without any."""
        first = self.properties.get("first_year")
        last = self.properties.get("last_year")
        if first is None:
            return ""
        return f"{first}–{last}" if last not in (None, first) else str(first)

    @property
    def has_data(self) -> bool:
        """Whether the server holds data of it, or only its entry in the catalog."""
        names = ("first_year", "datasets", "profiles")
        return any(self.properties.get(name) for name in names)

    @cached_property
    def words(self) -> str:
        """What a search looks in."""
        return folded(f"{self.name} {self.river} {self.code}")


@dataclass(frozen=True)
class StationPage:
    """A page of a collection of stations, and the address of the next one.

    That is at the same server: QGIS takes a layer's authentication along to it.
    """

    stations: tuple[Station, ...]
    next: str | None
    lines: Lines


def read_stations(body: bytes, address: str) -> StationPage:
    """Read a page of a collection of stations, answered at an address."""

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
        following = next(
            (link["href"] for link in links if link["rel"] == "next"), None
        )
        if following is not None:
            following = reference(address, following)
            if origin(following) != origin(address):
                raise ValueError("the next page is at another server")
        return StationPage(tuple(stations), following, lines_of(document))

    return reading(read, body)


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

UNITS = {"m3/s": "m³/s", "degC": "°C", "J/cm2": "J/cm²", "deg": "°"}
"""Units of the server that a person writes in another way."""


def unit_text(unit: str) -> str:
    """Return a unit of the server as a person writes it: ``m³/s`` for ``m3/s``."""
    return UNITS.get(unit, unit)


def time_text(time: str) -> str:
    """Return a time of the server as a person writes it: ``2026-07-14 05:00``."""
    return re.sub(r"(?<=\d)T(\d\d:\d\d)(?::00)?(:\d\d)?Z$", r" \1\2", time)


@dataclass(frozen=True)
class Definition:
    """What the server says of a variable.

    Attributes
    ----------
    text : str
        What the variable is, in a sentence.
    label : str
        Its short name, as Obserwator's page has it; empty before Obserwator 3.20.
    """

    text: str
    label: str = ""

    @property
    def first_words(self) -> str:
        """The start of the definition, for a server without labels."""
        return re.split(r"[:(]", self.text, maxsplit=1)[0].strip()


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


def is_since(version: str, major: int, minor: int) -> bool:
    """Tell whether a server is of this version or newer; False where it is unclear."""
    found = re.match(r"(\d+)\.(\d+)", version)
    return found is not None and (int(found[1]), int(found[2])) >= (major, minor)


CURRENT = timedelta(hours=26)
"""The age up to which a reading is a current one, as Obserwator's page has it."""


@dataclass(frozen=True)
class Reading:
    """The latest value of a variable at a station."""

    variable: str
    value: float | None
    unit: str
    time: str
    tier: str
    period: str | None = None

    def days_old(self, now: datetime) -> int | None:
        """Return for how many days it is no current value any more; None while it is.

        Obserwator's page strikes an operational value of more than 26 hours through.
        """
        if self.tier != "operational" or "T" not in self.time:
            return None
        age = now - datetime.fromisoformat(self.time.replace("Z", "+00:00"))
        return max(1, age.days) if age > CURRENT else None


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
                row.get("period"),
            )
            for row in _result(document)["rows"]
        )
        return Current(rows, lines_of(document))

    return reading(read, body)


def read_water_states(body: bytes) -> tuple[dict[str, str], str | None]:
    """Read a page of ``current hydro-states``: the state by station, the next cursor.

    The command gives the states of IMGW-PIB's stations.
    """

    def read(document: Any) -> tuple[dict[str, str], str | None]:
        states = {
            each["station_code"]: each["water_state"]
            for each in _result(document)
            if each["water_state"]
        }
        return states, (document.get("page") or {}).get("next_cursor")

    return reading(read, body)


@dataclass(frozen=True)
class Provider:
    """A provider of the registry.

    Attributes
    ----------
    name : str
        Its short name, as it writes it.
    country : str
        Its country (ISO 3166-1 alpha-2); empty for one of no single country.
    source_class : str
        ``state`` for a state service, ``other`` for another source.
    notice : str
        Its terms, in a line.
    """

    name: str
    country: str
    source_class: str = ""
    notice: str = ""


_NO_COUNTRY = ("EU", "XX")
"""What stands for a country at a provider of no single one."""


def read_providers(body: bytes) -> dict[str, Provider]:
    """Read ``datasets providers``: the providers by their identifiers."""

    def read(document: Any) -> dict[str, Provider]:
        return {
            each["id"]: Provider(
                each["short_name"],
                "" if each["country"] in _NO_COUNTRY else each["country"],
                each.get("source_class") or "",
                each.get("notice") or "",
            )
            for each in _result(document)
        }

    return reading(read, body)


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
    is_half_yearly : bool
        Whether its records are half-years.
    is_model : bool
        Whether its values are a model's output, not observations.
    licence : Licence or None
        None of a server that gives none.
    """

    key: str
    title: str
    variables: Mapping[str, str]
    has_hec: bool
    unverified: bool
    is_hourly: bool
    is_half_yearly: bool
    is_model: bool
    licence: Licence | None = None


@dataclass(frozen=True)
class Licence:
    """The licence of a dataset, and the page where its provider says more."""

    id: str
    url: str
    terms_url: str | None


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
                is_half_yearly=each["time_unit"] == "half_year",
                is_model=each.get("model_output") is True,
                licence=_licence(each.get("license")),
            )
            for each in _result(document)
        }
        return found, (document.get("page") or {}).get("next_cursor")

    return reading(read, body)


def _licence(data: Mapping[str, Any] | None) -> Licence | None:
    return Licence(data["id"], data["url"], data.get("terms_url")) if data else None


def read_variables(body: bytes) -> dict[str, Definition]:
    """Read ``variables list``: what each variable is, in the words of the server."""

    def read(document: Any) -> dict[str, Definition]:
        listed = _result(document)["variables"]
        return {
            each["id"]: Definition(each["definition"], each.get("label") or "")
            for each in listed
        }

    return reading(read, body)


@dataclass(frozen=True)
class SeriesFile:
    """A series that holds a station.

    Attributes
    ----------
    version : str
        Its current version.
    time_unit : str
        What a record is: ``day``, ``hour``, ``half_year`` …
    spans : Mapping
        The first and the last day or hour of each variable with a value.
    """

    key: str
    version: str
    time_unit: str
    spans: Mapping[str, tuple[str, str]]

    def hydro_years(self, variable: str) -> tuple[int, int] | None:
        """Return the first and the last hydrological year of a variable.

        Those of its statistics (``Q_max``) count; None without either.
        """
        spans = [
            (hydro_year(first), hydro_year(last))
            for name, (first, last) in self.spans.items()
            if name == variable or name.startswith(f"{variable}_")
        ]
        return (
            (min(first for first, _ in spans), max(last for _, last in spans))
            if spans
            else None
        )


def hydro_year(day: str) -> int:
    """Return the hydrological year of a day, which begins in November."""
    return int(day[:4]) + (day[5:7] >= "11")


@dataclass(frozen=True)
class Card:
    """What a station's card says of its series.

    Attributes
    ----------
    has_hours : bool
        Whether ``series subdaily`` reads it.
    last_days : Mapping
        The day of the newest value of each dataset that holds it.
    series : tuple of SeriesFile
        The series that hold it, in the server's order.
    has_profiles : bool
        Whether the server holds depth profiles of it.
    level_datum : str or None
        As `Station.level_datum`.
    """

    has_hours: bool = False
    last_days: Mapping[str, str] = field(default_factory=dict)
    series: tuple[SeriesFile, ...] = ()
    has_profiles: bool = False
    level_datum: str | None = None


def read_card(body: bytes) -> Card:
    """Read ``stations read``."""

    def read(document: Any) -> Card:
        result = _result(document)
        last_days, series = {}, []
        for each in result["datasets"]:
            variables = each["variables"]
            key = each["dataset"]
            days = [held["last"] for held in variables.values() if held["last"]]
            if days:
                last_days[key] = max(days)[:10]
            spans = {
                name: (held["first"], held["last"])
                for name, held in variables.items()
                if held.get("first") and held["last"]
            }
            series.append(SeriesFile(key, each["version"], each["time_unit"], spans))
        return Card(
            result["subdaily"] is True,
            last_days,
            tuple(series),
            bool(result.get("profiles")),
            (result.get("properties") or {}).get("level_datum") or None,
        )

    return reading(read, body)


@dataclass(frozen=True)
class Hours:
    """The hourly series of a station.

    Attributes
    ----------
    last_day : str or None
        The UTC day of its newest stored hour; None without a stored hour.
    """

    dataset: str
    variables: tuple[str, ...]
    last_day: str | None


def read_hours(body: bytes) -> Hours:
    """Read which series ``series subdaily`` takes the hours of a station from."""

    def read(document: Any) -> Hours:
        result = _result(document)
        last = result["stored"]["last"]
        return Hours(
            result["dataset"], tuple(result["units"]), last[:10] if last else None
        )

    return reading(read, body)


@dataclass(frozen=True)
class Selection:
    """What the current version of a series holds of a station."""

    variables: tuple[str, ...]
    years: tuple[int, ...]
    year_type: str

    def last_year(self, last_day: str | None) -> tuple[str, str] | None:
        """Return the first and the last day of the year to show first.

        The year of the station's newest value; the newest of the series, which other
        stations may have alone, where that is not known; None without either.
        """
        is_hydrological = self.year_type == "hydrological"
        if last_day is not None:
            year = hydro_year(last_day) if is_hydrological else int(last_day[:4])
        elif self.years:
            year = max(self.years)
        else:
            return None
        if is_hydrological:
            return f"{year - 1}-11-01", f"{year}-10-31"
        return f"{year}-01-01", f"{year}-12-31"


def read_selection(body: bytes) -> Selection:
    """Read ``series select`` of one station."""

    def read(document: Any) -> Selection:
        result = _result(document)
        return Selection(
            tuple(result["variables"]),
            tuple(result["years"]),
            result["year_type"],
        )

    return reading(read, body)


@dataclass(frozen=True)
class Remark:
    """What a value does not say by itself.

    Attributes
    ----------
    flag : str or None
        Obserwator's flag, such as ``accumulated``: a total of several days. None for
        one that says no more than the cell: a value, none, or no phenomenon.
    quality : int or None
        The provider's code of a value's quality; None without one, or for 0.
    """

    variable: str
    flag: str | None
    quality: int | None


_PLAIN = ("value", "missing", "no_phenomenon")


@dataclass(frozen=True)
class SeriesPage:
    """A page of a series as a table's rows.

    Attributes
    ----------
    rows : tuple of tuple of str
        The stamp of each record, then the value of each variable asked for, empty for
        none.
    remarks : tuple of tuple of Remark
        Those of each row.
    is_hourly : bool
        Whether the records have the time of an hour (UTC), not a day.
    unverified : bool
        Whether a value is of another tier than ``verified``.
    total : int
        The records of the whole range.
    """

    rows: tuple[tuple[str, ...], ...]
    remarks: tuple[tuple[Remark, ...], ...]
    is_hourly: bool
    unverified: bool
    total: int
    cursor: str | None
    lines: Lines


def read_series(
    body: bytes, variables: Sequence[str], level_datum: str | None = None
) -> SeriesPage:
    """Read a page of ``series read`` with these variables as its columns.

    H of a station with a `Station.level_datum` is an elevation: in metres.
    """

    def read(document: Any) -> SeriesPage:
        rows, remarks, tiers = [], [], set()
        for record in _result(document):
            measured = [record["measurements"].get(name) or {} for name in variables]
            tiers |= {each["tier"] for each in measured if each.get("tier")}
            values = (
                level_metres(each.get("value"))
                if level_datum and name == "H" and each.get("unit", "cm") == "cm"
                else shown(each.get("value"))
                for name, each in zip(variables, measured)
            )
            rows.append((_stamp(record), *values))
            remarks.append(tuple(_remarks(variables, measured)))
        page = document.get("page") or {}
        return SeriesPage(
            tuple(rows),
            tuple(remarks),
            any(record.get("time") for record in _result(document)),
            bool(tiers - {"verified"}),
            page.get("total", len(rows)),
            page.get("next_cursor"),
            lines_of(document),
        )

    return reading(read, body)


def _remarks(
    variables: Sequence[str], measured: Iterable[Mapping[str, Any]]
) -> Iterator[Remark]:
    for name, each in zip(variables, measured):
        flag = each.get("flag")
        flag = None if flag in _PLAIN else flag
        # a missing value has a code of its own, which the empty cell says already
        quality = None if each.get("value") is None else each.get("quality") or None
        if flag or quality:
            yield Remark(name, flag, quality)


def _stamp(record: Mapping[str, Any]) -> str:
    """Return when a record is: its hour or its day, and its half-year if it has one."""
    parts = (time_text(record.get("time") or record["date"]), record.get("period"))
    return " ".join(part for part in parts if part)


def shown(value: object) -> str:
    """Return a value as the panel shows and copies it: a decimal point, no rounding."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def level_metres(value: int | float | None) -> str:
    """Return an elevation the server gives in centimetres in metres: ``92.30``."""
    if value is None:
        return ""
    return format(Decimal(shown(value)).scaleb(-2), "f")


@dataclass(frozen=True)
class AnalysisFile:
    """A stored analysis of a station, not its result.

    Attributes
    ----------
    program : str
        The program that computed it, with its version.
    input_dataset : str or None
        The series it read first.
    """

    id: str
    version: str
    computed_at: str
    program: str
    input_dataset: str | None


def read_analyses(body: bytes) -> tuple[list[AnalysisFile], str | None]:
    """Read a page of ``analyses list``: its analyses, and the next cursor."""

    def read(document: Any) -> tuple[list[AnalysisFile], str | None]:
        return [
            AnalysisFile(
                each["analysis"],
                each["analyses_version"],
                f"{each['computed_at'][:16].replace('T', ' ')} UTC",
                f"{each['program']['name'].capitalize()} {each['program']['version']}",
                each["inputs"][0]["dataset"] if each.get("inputs") else None,
            )
            for each in _result(document)
        ], (document.get("page") or {}).get("next_cursor")

    return reading(read, body)


_NOT_IN_NAMES = re.compile(r"(?:[^A-Za-z0-9._-]|\.\.)+")
_RESERVED = re.compile(r"(?:con|prn|aux|nul|com\d|lpt\d)(?:\.|$)", re.IGNORECASE)
"""What Windows takes for a device, whatever stands after a point."""
_LONGEST = 150
"""The most characters of a name, so that its path fits every system."""


def file_name(name: str, form: str) -> str:
    """Return a name of a file that is a bare name on Linux, Windows and macOS.

    Parameters
    ----------
    name : str
        The name without its extension; a server may have written parts of it.
    form : str
        The extension.
    """
    name = _NOT_IN_NAMES.sub("_", name).strip("._-")[:_LONGEST]
    if _RESERVED.match(name):
        name = f"_{name}"
    return f"{name}.{form}"


def read_handoff(body: bytes) -> tuple[str, str]:
    """Read ``series handoff``: the name of the file and the document Hydrolog opens."""

    def read(document: Any) -> tuple[str, str]:
        result = _result(document)
        if result["schema"] != "nogat-handoff/1":
            raise ValueError(result["schema"])
        subject = re.sub(r"[^a-z0-9]+", "-", folded(result["subject"])).strip("-")
        name = "_".join(filter(None, (result["producer"]["tool"], "handoff", subject)))
        text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
        return file_name(name, "json"), text

    return reading(read, body)


@dataclass(frozen=True)
class File:
    """A file the server makes.

    Attributes
    ----------
    command : str
        The command that makes it.
    name : str
        Its name, as the server gives it.
    has_command_line : bool
        Whether a person may want the command itself.
    """

    command: str
    options: Mapping[str, object]
    name: str
    has_command_line: bool = True

    def url(self, base: str) -> str:
        """Return the address of the file."""
        return query(base, self.command, **self.options)

    def command_line(self) -> str:
        """Return the command that makes the same file on a person's computer."""
        words = ["obserwator", self.command]
        for name, value in self.options.items():
            if self.command == "series export" and (name, value) == ("format", "csv"):
                continue  # its default; `analyses export` is shown with its own
            words.append(f"--{name.replace('_', '-')} {shlex.quote(str(value))}")
        return " ".join((*words, f"--output {shlex.quote(self.name)}"))


_KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
"""A station's code or a dataset's key as Obserwator has them. The command of another
one is not shown: no shell of a person is to read it."""


def series_file(entry: SeriesFile, code: str, form: str, has_year_type: bool) -> File:
    """Return the file of a whole series of a station.

    Without the column ``year``, where the server can: it repeats one of the two beside
    it. Hydrolog reads that of half-years, and JSON without it is another schema.
    """
    options = {"dataset": entry.key, "station": code}
    if has_year_type and entry.time_unit != "half_year" and form != "json":
        options["year_type"] = "both"
    options["format"] = form
    return File(
        "series export",
        options,
        file_name(f"obserwator_series_{entry.key}_{code}", form),
        has_command_line=bool(_KEY.fullmatch(entry.key) and _KEY.fullmatch(code)),
    )


def analysis_file(code: str, analysis: str | None, form: str) -> File:
    """Return the file of a stored analysis of a station, or of all of them."""
    name = "_".join(filter(None, ("obserwator_analyses", code, analysis)))
    options = {"station": code}
    if analysis is not None and form == "json":
        command, options["analysis"] = "analyses read", analysis
    else:
        command = "analyses export"
        if analysis is not None:
            options["analyses"] = analysis
        options["format"] = form
    has_command_line = analysis is None and _KEY.fullmatch(code) is not None
    return File(command, options, file_name(name, form), has_command_line)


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
    zero : float or None
        The gauge zero in an elevation [m].
    datum : str or None
        The height system of the zero; None where the source gives none.
    notices : tuple of str
        What else the server says of the table, its lines left out.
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
    zero: float | None
    datum: str | None
    unverified: bool
    notices: tuple[str, ...]
    lines: Lines


_SAID = ("license_terms", "stage_elevation", "stage_gauge")
"""The notices whose facts the answer has in fields of their own."""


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
            zero=result.get("gauge_zero_m"),
            datum=result.get("gauge_zero_datum")
            or result.get("gauge_zero_vertical_crs"),
            unverified=bool(set(result["tiers"]) - {"verified"}),
            notices=tuple(
                each["message"]
                for each in document.get("notices", [])
                if each["code"] not in _SAID
            ),
            lines=lines_of(document),
        )

    return reading(read, body)


@dataclass(frozen=True)
class Column:
    """What a column or a record of a file is.

    Attributes
    ----------
    values : tuple of tuple
        The codes it holds and the meaning of each; empty where it holds none.
    """

    name: str
    meaning: str
    unit: str
    values: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Description:
    """The columns of a file in their order, and the parts of a HEC-DSS pathname."""

    columns: tuple[Column, ...]
    parts: tuple[tuple[str, str], ...]


def read_columns(body: bytes) -> Description:
    """Read ``series columns``: what a file about to be saved holds."""

    def read(document: Any) -> Description:
        result = _result(document)
        return Description(
            tuple(
                Column(
                    each["name"],
                    each["meaning"],
                    unit_text(each["unit"] or ""),
                    tuple((v["value"], v["meaning"]) for v in each["values"] or ()),
                )
                for each in result["columns"]
            ),
            tuple((each["name"], each["meaning"]) for each in result["parts"] or ()),
        )

    return reading(read, body)


def read_commands(body: bytes) -> frozenset[str]:
    """Read ``commands list``: the names of the commands the server has."""

    def read(document: Any) -> frozenset[str]:
        return frozenset(each["name"] for each in _result(document)["commands"])

    return reading(read, body)
