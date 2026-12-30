"""What the panel lists of a server, in the order and with the symbols of the page."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from goniec.obserwator import answers, catalog, symbols
from goniec.obserwator.answers import Collection, Provider, Reading, Station
from goniec.obserwator.catalog import Filters

RECORDED = Path(__file__).parents[1] / "fixtures" / "obserwator"
PROVIDERS = {
    "IMGW": Provider("IMGW-PIB", "PL"),
    "PIG": Provider("PIG-PIB", "PL"),
    "CMEMS": Provider("Copernicus Marine", ""),
}


def station(provider: str, kind: str, code: str = "1", **more: object) -> Station:
    return Station(code, provider, (19.0, 50.0), {"kind": kind, **more})


def test_the_registry_names_the_country_and_the_short_name_of_a_provider() -> None:
    body = (RECORDED / "datasets-providers.json").read_bytes()
    found = answers.read_providers(body)
    assert {key: (each.name, each.country) for key, each in found.items()} == {
        "IMGW": ("IMGW-PIB", "PL"),
        "CHMU": ("ČHMÚ", "CZ"),
    }
    assert found["IMGW"].source_class == "state"

    changed = json.loads(body)
    changed["result"][0]["country"] = "XX"
    assert answers.read_providers(json.dumps(changed).encode())["IMGW"].country == ""


def test_the_layers_are_one_per_kind_and_live_ones_only_when_live() -> None:
    collections = [
        Collection("stations-imgw", "Stacje: IMGW-PIB", "IMGW", None),
        Collection("stations-pig", "Stacje: PIG-PIB", "PIG", None),
        Collection("latest-imgw-hydro", "…", "IMGW", "hydro"),
        Collection("stations-new", "…", "NEW", None),
    ]
    stations = {
        "stations-imgw": [
            station("IMGW", kind) for kind in ("meteo", "hydro", "meteo")
        ],
        "stations-pig": [station("PIG", "groundwater"), station("PIG", "hydro")],
        "stations-new": [],  # its stations have not come yet
    }

    found = catalog.offers(collections, stations, PROVIDERS, is_live=False)
    assert [(each.key, each.country, each.has_others) for each in found] == [
        ("stations-imgw/hydro", "PL", True),
        ("stations-imgw/meteo", "PL", False),
        ("stations-pig/hydro", "PL", True),
        ("stations-pig/groundwater", "PL", False),
    ]
    live = catalog.offers(collections, stations, PROVIDERS, is_live=True)
    assert min(live, key=lambda each: each.rank).key == "latest-imgw-hydro/hydro"


def test_the_countries_stand_by_name_and_no_single_one_last() -> None:
    names = {"PL": "Polska", "CZ": "Czechy", "LV": "Łotwa", "": "Albo", None: "Inne"}

    assert sorted(names, key=lambda each: catalog.place(each, names[each])) == [
        "CZ",
        "LV",
        "PL",
        None,
        "",
    ]


def test_the_filters_leave_what_the_pages_filters_leave() -> None:
    stations = [
        station("IMGW", "hydro", "a", active=True, first_year=1951),
        station("IMGW", "hydro", "b", active=False, datasets="pl.imgw.hydro_daily"),
        station("IMGW", "hydro", "c", active=True),
        station("PIG", "groundwater", "d", active=True, first_year=2020),
        station("CMEMS", "sea", "e", first_year=2021),
    ]
    countries = {each: catalog.country_of(each, PROVIDERS) for each in PROVIDERS}

    def left(filters: Filters) -> str:
        return "".join(each.code for each in filters.leave(stations, countries))

    assert left(Filters()) == "abcde"
    assert left(Filters(is_active=True)) == "acde"  # a provider that does not say stays
    assert left(Filters(without=frozenset({"hydro"}))) == "de"
    assert left(Filters(groups=frozenset({("PL", "hydro"), ("", "sea")}))) == "abe"
    assert catalog.held(stations, countries) == {
        ("PL", "hydro"): 2,
        ("PL", "groundwater"): 1,
        ("", "sea"): 1,
    }


def test_a_station_with_data_and_a_name_stands_first() -> None:
    stations = [
        station("IMGW", "hydro", "1", name="Aa"),
        station("IMGW", "hydro", "2", first_year=1951),
        station("IMGW", "hydro", "3", first_year=1951, name="Żabno"),
        station("IMGW", "hydro", "4", first_year=1951, name="Łąka"),
    ]

    assert [each.code for each in catalog.in_order(stations)] == ["4", "3", "2", "1"]


@pytest.mark.parametrize("for_layer", [False, True])
@pytest.mark.parametrize("kind", [*symbols.KINDS, "new"])
def test_a_symbol_is_an_svg_with_the_colour_of_its_kind(
    kind: str, for_layer: bool
) -> None:
    full, hollow = (
        ET.fromstring(symbols.symbol(kind, is_hollow=each, for_layer=for_layer))
        for each in (False, True)
    )
    paths = [each[0].attrib for each in (full, hollow)]
    colour = symbols.KIND_COLOURS[symbols.shape_of(kind)]

    assert paths[0]["fill"].endswith(colour)
    assert paths[0]["fill"].startswith("param(fill)") == for_layer
    assert paths[1]["d"].startswith(paths[0]["d"])
    assert len(paths[1]["d"]) > len(paths[0]["d"])


@pytest.mark.parametrize(
    ("served", "shown"),
    [
        ("alarm", ("alarm", False)),
        ("lowOutdated", ("low", True)),
        ("no-char-states", ("unknown", False)),
        ("something new", ("unknown", False)),
        (None, ("no-water-state-data", False)),
    ],
)
def test_a_water_state_is_one_of_the_pages(
    served: str | None, shown: tuple[str, bool]
) -> None:
    assert symbols.water_state(served) == shown


def test_the_classes_of_rain_are_the_pages() -> None:
    found = [symbols.rain(each) for each in (None, 0.0, 0.1, 3.1, 3.2)]

    assert found == ["no-data", "none", "some", "some", "heavy"]


def test_only_an_operational_value_stops_being_current() -> None:
    now = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)

    def days(tier: str, **ago: float) -> int | None:
        time = (now - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return Reading("H", 1.0, "cm", time, tier).days_old(now)

    assert days("operational", hours=25.9) is None
    assert days("operational", hours=26.1) == 1
    assert days("operational", days=3, hours=6) == 3
    assert days("verified", days=30) is None
