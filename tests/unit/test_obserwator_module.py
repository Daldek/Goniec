"""What the module of Obserwator makes of recorded answers, without QGIS."""

from __future__ import annotations

import json
from pathlib import Path, PureWindowsPath
from typing import Any

import pytest

from goniec.kept import Kept
from goniec.obserwator.answers import (
    Hours,
    Pages,
    Remark,
    Selection,
    SeriesFile,
    Station,
    analysis_file,
    file_name,
    is_since,
    level_metres,
    matching,
    nearest,
    query,
    read_card,
    read_collections,
    read_current,
    read_datasets,
    read_handoff,
    read_hec,
    read_hours,
    read_landing,
    read_selection,
    read_series,
    read_stations,
    read_variables,
    series_file,
    shown,
    tab_separated,
    time_text,
)
from goniec.obserwator.facts import taken_apart
from goniec.server import AnswerError

RECORDED = Path(__file__).parents[1] / "fixtures" / "obserwator"
RABA = "149190310"
ITEMS = "https://latarnik.example.org/ogcapi/collections/stations-imgw/items"


def body(name: str) -> bytes:
    return (RECORDED / name).read_bytes()


def changed(name: str, change: Any) -> bytes:
    document = json.loads(body(name))
    change(document)
    return json.dumps(document).encode()


def stations() -> tuple[Station, ...]:
    imgw = read_stations(body("items-stations-imgw.json"), ITEMS).stations
    return imgw + read_stations(body("items-stations-chmu.json"), ITEMS).stations


def test_only_obserwators_collections_of_the_point_are_taken() -> None:
    listed = json.loads(body("ogc-collections.json"))["collections"]
    found = read_collections(body("ogc-collections.json"))

    assert "hydrograf-streams-10000" in [each["id"] for each in listed]
    assert [(each.id, each.provider, each.kind) for each in found] == [
        ("stations-imgw", "IMGW", None),
        ("latest-imgw-hydro", "IMGW", "hydro"),
        ("latest-imgw-meteo", "IMGW", "meteo"),
        ("stations-chmu", "CHMU", None),
        ("latest-chmu-hydro", "CHMU", "hydro"),
    ]
    assert [each.is_latest for each in found] == [False, True, True, False, True]
    assert found[0].title == "Stacje: IMGW-PIB"


def test_a_station_is_its_catalogs_entry() -> None:
    page = read_stations(body("items-stations-imgw.json"), ITEMS)
    raba = next(each for each in page.stations if each.code == RABA)

    assert (raba.name, raba.river, raba.kind) == ("Raba Górna", "Raba", "hydro")
    assert (raba.provider, raba.point) == ("IMGW", (20.1, 49.7))
    assert raba.datasets == ("pl.imgw.hydro_daily",)
    assert raba.properties["gauge_zero_m"] == 281.617
    assert page.next is None
    assert any("Badawczy" in line for line in page.lines.attribution)
    # a station without a location is listed too
    assert any(each.point is None for each in page.stations)


def test_a_page_names_the_next_one() -> None:
    page = read_stations(body("items-stations-imgw-first-page.json"), ITEMS)

    assert len(page.stations) == 2
    assert page.next == f"{ITEMS}?limit=2&offset=2"


def next_is(address: str) -> bytes:
    return json.dumps(
        {"features": [], "links": [{"rel": "next", "href": address}]}
    ).encode()


def test_the_next_page_is_at_the_same_server() -> None:
    assert read_stations(next_is("?offset=2"), ITEMS).next == f"{ITEMS}?offset=2"
    for address in (
        "https://elsewhere.example.org/items",
        "https://latarnik.example.org:8443/items",
        "http://latarnik.example.org/items",
        "https://a:b@latarnik.example.org/items",
        "file:///etc/passwd",
    ):
        with pytest.raises(AnswerError):
            read_stations(next_is(address), ITEMS)


def test_a_list_that_goes_on_for_ever_ends() -> None:
    pages = Pages(ITEMS)
    assert pages.next(None) is None
    assert pages.next("a") == "a"
    assert pages.next("a") is None
    assert pages.next(ITEMS) is None

    read = 0
    while pages.next(str(read)):
        read += 1
    assert read == Pages.MOST - 2


@pytest.mark.parametrize(
    "part",
    [
        "/tmp/pwn",
        "../../escaped",
        "..\\..\\escaped",
        "C:evil",
        "con",
        "nul.txt",
        "a\nb\0c",
        "a<b>|?*\"'",
        "\u202egnp",
        "x" * 500,
    ],
)
def test_a_name_from_a_server_is_a_bare_one_on_every_system(part: str) -> None:
    handoff = {
        "schema": "nogat-handoff/1",
        "producer": {"tool": part},
        "subject": part,
    }
    result = {"schema": "obserwator-result/1", "result": handoff}
    names = [
        file_name(part, "csv"),
        series_file(SeriesFile(part, "1", "day", {}), part, "csv", True).name,
        analysis_file(part, part, "json").name,
        read_handoff(json.dumps(result).encode())[0],
    ]

    for name in names:
        assert PureWindowsPath(name).name == Path(name).name == name
        assert not set(name) & set('<>:"/\\|?*\n\0\u202e')
        assert name[0] not in ".-" and len(name) < 200
        assert name.partition(".")[0].lower() not in ("con", "nul")


def test_no_command_is_shown_for_a_code_no_station_has() -> None:
    entry = SeriesFile("pl.imgw.hydro_daily", "1", "day", {})

    assert series_file(entry, RABA, "csv", True).has_command_line
    for code in ("1&calc.exe", "1 2", "$(id)", "-x", ""):
        assert not series_file(entry, code, "csv", True).has_command_line
        assert not analysis_file(code, None, "csv").has_command_line


@pytest.mark.parametrize(
    ("text", "names"),
    [
        ("Raba", ["Raba Górna", "Stacja Bez Q", "Stacja Bez Miejsca"]),
        ("GORNA raba", ["Raba Górna"]),
        ("spindleruv", ["Špindlerův Mlýn"]),
        (RABA, ["Raba Górna"]),
        ("raba morze", []),
    ],
)
def test_a_search_ignores_case_and_diacritics(text: str, names: list[str]) -> None:
    assert [each.name for each in matching(stations(), text)] == names


def test_an_empty_search_leaves_every_station() -> None:
    assert matching(stations(), "  ") == list(stations())


def test_a_search_knows_the_polish_l() -> None:
    station = Station("1", "IMGW", None, {"name": "Żółw Łączny"})

    assert matching([station], "zolw laczny") == [station]


def test_the_nearest_station_is_the_one_on_the_ground() -> None:
    def at(code: str, *point: float) -> Station:
        return Station(code, "IMGW", (point[0], point[1]), {})

    # 0.010° of longitude at 60° north is as far as 0.005° of latitude
    east, north = at("east", 20.010, 60.0), at("north", 20.0, 60.007)
    lost = Station("lost", "IMGW", None, {})
    box = (19.9, 59.9, 20.1, 60.1)

    assert nearest([north, lost, east], (20.0, 60.0), box) is east
    assert nearest([north, east], (20.0, 60.0), (19.0, 59.0, 19.5, 59.5)) is None


def test_a_command_has_its_address_and_its_options() -> None:
    base = "https://obserwator.example.org/api/v1"

    assert query(base, "series read", station="0-203", variables=["H", "Q"]) == (
        f"{base}/series/read?station=0-203&variables=H%2CQ"
    )
    assert query(base, "variables list", cursor=None) == f"{base}/variables/list"


def test_the_latest_values_keep_their_units_times_and_tier() -> None:
    current = read_current(body("current-chmu-hydro.json"))

    assert [
        (each.variable, shown(each.value), each.unit, each.time, each.tier)
        for each in current.readings
    ] == [
        ("H", "101", "cm", "2026-11-23T12:30:00Z", "operational"),
        ("Q", "1.72961", "m3/s", "2026-11-23T12:30:00Z", "operational"),
    ]
    assert any("ČHMÚ" in line for line in current.lines.attribution)


def test_the_registry_gives_titles_units_and_hecs_types() -> None:
    datasets, cursor = read_datasets(body("datasets-list.json"))

    daily = datasets["pl.imgw.hydro_daily"]
    assert daily.title == "Dane hydrologiczne dobowe"
    assert daily.variables == {"H": "cm", "Q": "m3/s", "T": "degC"}
    assert (daily.has_hec, daily.is_hourly, daily.unverified) == (True, False, False)
    assert datasets["pl.imgw.hydro_subdaily"].is_hourly
    assert not datasets["pl.imgw.hydro_monthly"].has_hec
    assert cursor is None


def test_a_selection_names_its_variables_and_its_newest_year() -> None:
    selection = read_selection(body("series-select.json"))

    assert selection.variables == ("H", "Q", "T")
    assert selection.last_year(None) == ("2023-11-01", "2024-10-31")

    calendar = read_selection(
        changed(
            "series-select.json",
            lambda document: document["result"].update(year_type="calendar"),
        )
    )
    assert calendar.last_year(None) == ("2024-01-01", "2024-12-31")


def test_a_series_is_a_row_per_record_with_an_empty_cell_for_a_gap() -> None:
    page = read_series(body("series-read.json"), ["H", "Q"])

    rows = {row[0]: row[1:] for row in page.rows}
    assert rows["2024-09-01"] == ("151", "3.25")
    assert rows["2024-09-09"] == ("", "5.25")  # Q alone
    assert page.total == len(page.rows)
    assert (page.cursor, page.unverified) == (None, False)


def test_a_variable_has_its_label_and_without_one_the_words_of_its_definition() -> None:
    document = json.loads(body("variables-list.json"))
    listed = {each["id"]: each for each in document["result"]["variables"]}
    listed["Tmax"]["label"] = "temperatura maksymalna"  # as Obserwator 3.20 has it

    definitions = read_variables(json.dumps(document).encode())

    assert definitions["Tmax"].label == "temperatura maksymalna"
    assert definitions["T_min"].label == ""
    assert definitions["T_min"].first_words == "Najniższa temperatura wody okresu"


def test_a_time_keeps_its_seconds_only_where_it_has_some() -> None:
    assert time_text("2026-07-14T05:00:00Z") == "2026-07-14 05:00"
    assert time_text("2026-07-14T05:00:30Z") == "2026-07-14 05:00:30"
    assert time_text("2026-07-14") == "2026-07-14"


@pytest.mark.parametrize(
    ("version", "since"),
    [
        ("3.17.0", False),
        ("3.18.0", True),
        ("3.18.0.dev1", True),
        ("4.0.0", True),
        ("3.9.0", False),
        ("", False),
    ],
)
def test_a_version_is_compared_by_its_numbers(version: str, since: bool) -> None:
    assert is_since(version, 3, 18) is since


def test_a_nested_group_becomes_facts_with_names_of_their_own() -> None:
    flat = taken_apart(
        {
            "name": "[Raba]",
            "river_km": None,
            "thresholds": '{"H":{"unit":"cm","spa1":120,"q50":null},"Q":null,'
            '"source":"chmu_hydro_now","type":"H"}',
            "new_group": '{"a":{"b":1}}',
        }
    )

    assert flat["name"] == "[Raba]"
    assert flat["river_km"] is None
    assert flat["threshold_h_spa1_cm"] == 120
    assert flat["threshold_h_q50_cm"] is None
    assert flat["threshold_q_spa1_m3_per_s"] is None
    assert flat["threshold_quantity"] == "H"
    assert not {"thresholds", "new_group"} & flat.keys()


def test_a_fact_the_server_gives_flat_is_the_servers() -> None:
    flat = taken_apart({"threshold_h_spa1_cm": 121, "thresholds": '{"H":{"spa1":120}}'})

    assert flat["threshold_h_spa1_cm"] == 121


def test_a_part_of_a_series_names_the_rest() -> None:
    page = read_series(body("series-read-first-page.json"), ["H"])

    assert len(page.rows) == 5
    assert page.total > 5
    assert page.cursor


def test_an_hour_has_its_time_and_a_tier_that_is_not_verified_is_told() -> None:
    def hourly(document: Any) -> None:
        first = document["result"][0]
        first["time"] = "2024-09-01T05:00:00Z"
        first["measurements"]["Q"]["tier"] = "operational"

    page = read_series(changed("series-read.json", hourly), ["H", "Q"])
    without = read_series(changed("series-read.json", hourly), ["H"])

    assert page.rows[0][0] == "2024-09-01 05:00"
    assert page.unverified
    assert not without.unverified  # only the variables shown count


def test_a_half_year_names_its_period() -> None:
    def half(document: Any) -> None:
        document["result"][0].update(date="2023-11-01", period="winter")

    page = read_series(changed("series-read.json", half), ["H"])

    assert page.rows[0][0] == "2023-11-01 winter"


def test_the_clipboard_gets_a_table_with_a_decimal_point() -> None:
    page = read_series(body("series-read.json"), ["H", "Q"])
    table = tab_separated(("Date", "H [cm]", "Q [m3/s]"), page.rows[:2])

    assert table.split("\r\n") == [
        "Date\tH [cm]\tQ [m3/s]",
        "\t".join(page.rows[0]),
        "\t".join(page.rows[1]),
    ]


def test_hecs_table_is_the_servers_with_what_the_editor_asks_for() -> None:
    hec = read_hec(body("hec-ras.json"))

    assert hec.table == json.loads(body("hec-ras.json"))["result"]["table"]
    assert hec.columns == ("STAGE [m]", "FLOW [m3/s]")
    assert (hec.start, hec.end) == ("01Sep2024 2400", "08Sep2024 2400")
    assert (hec.hec_type, hec.interval, hec.time_zone) == ("PER-AVER", "1DAY", "UTC")
    assert (hec.count, hec.unverified) == (8, False)
    assert (hec.stage, hec.zero, hec.datum) == ("elevation", 281.617, "EVRF2007")
    assert hec.notices == ()  # what they say is in the fields
    assert hec.lines.attribution


@pytest.mark.parametrize(
    "read",
    [
        read_collections,
        lambda given: read_landing(given, "https://example.org/ogcapi/"),
        lambda given: read_stations(given, ITEMS),
        read_current,
        read_datasets,
        read_variables,
        read_selection,
        read_hec,
        lambda given: read_series(given, ["H"]),
    ],
)
@pytest.mark.parametrize("given", [b"<html>", b"[]", b"{}", b'{"schema": "other/1"}'])
def test_another_document_is_refused(read: Any, given: bytes) -> None:
    with pytest.raises(AnswerError):
        read(given)


def test_a_series_is_handed_off_for_the_years_that_hold_the_variable() -> None:
    (daily,) = read_card(body("card-imgw-hydro.json")).series
    half_years = SeriesFile(
        "pl.imgw.hydro_semiannual",
        "1",
        "half_year",
        {
            "Q_max": ("1950-11-01", "2020-10-31"),
            "Q_min": ("1951-05-01", "2021-04-30"),
            "H_max": ("1900-11-01", "2024-10-31"),
        },
    )

    assert daily.hydro_years("H") == (2024, 2024)
    assert daily.hydro_years("P") is None
    assert half_years.hydro_years("Q") == (1951, 2021)
    # Hydrolog reads the half-years by the column `year`
    assert "year_type" not in series_file(half_years, RABA, "csv", True).options


def test_an_older_server_gets_no_option_it_does_not_know() -> None:
    (daily,) = read_card(body("card-imgw-hydro.json")).series

    assert "year_type" not in series_file(daily, RABA, "parquet", False).options


@pytest.mark.parametrize(
    ("centimetres", "metres"),
    [
        (9230, "92.30"),
        (9230.0, "92.30"),
        (9230.5, "92.305"),
        (-5, "-0.05"),
    ],
)
def test_an_elevation_in_centimetres_is_written_in_metres(
    centimetres: float, metres: str
) -> None:
    assert level_metres(centimetres) == metres


def test_a_directory_that_cannot_be_written_keeps_nothing(tmp_path: Path) -> None:
    (tmp_path / "goniec").write_text("a file where the directory would be")
    kept = Kept(tmp_path / "goniec")

    kept.keep("https://example.org/a", b"1")

    assert kept.last("https://example.org/a") is None


def test_a_kept_answer_is_the_last_one_byte_for_byte(tmp_path: Path) -> None:
    kept = Kept(tmp_path / "goniec")
    assert kept.last("https://example.org/a") is None

    kept.keep("https://example.org/a", b"\x00 1")
    kept.keep("https://example.org/a", b"\x00 2")
    kept.keep("https://example.org/b", b"other")

    found = kept.last("https://example.org/a")
    assert found is not None
    assert found[0] == b"\x00 2"
    assert len(list((tmp_path / "goniec").iterdir())) == 2


def test_a_total_of_several_days_is_told_beside_its_value() -> None:
    page = read_series(body("series-read-precip.json"), ["P"])

    assert page.rows[:3] == (
        ("2001-01-01", ""),
        ("2001-01-02", "9.2"),
        ("2001-01-03", "0"),
    )
    assert page.remarks[:3] == ((), (Remark("P", "accumulated", None),), ())
    assert len(page.remarks) == len(page.rows)


def test_a_providers_doubt_of_a_value_is_told_and_not_of_a_missing_one() -> None:
    def doubted(document: Any) -> None:
        first, second, third = document["result"][1:4]
        first["measurements"]["P"].update(flag="value", quality=2)
        second["measurements"]["P"].update(value=None, flag="missing", quality=4)
        third["measurements"]["P"].update(quality=0)

    page = read_series(changed("series-read-precip.json", doubted), ["P"])

    assert page.remarks[1:4] == ((Remark("P", None, 2),), (), ())


def test_a_card_says_whether_there_are_hours_and_when_a_series_ends() -> None:
    card = read_card(body("card-imgw-hydro.json"))
    assert (card.has_hours, card.last_days) == (
        False,
        {"pl.imgw.hydro_daily": "2024-02-29"},
    )
    assert read_card(body("card-chmu-hydro.json")).has_hours


def test_the_hours_name_their_series_and_its_newest_day() -> None:
    def none_stored(document: Any) -> None:
        document["result"]["stored"]["last"] = None

    hours = read_hours(body("subdaily.json"))

    assert hours == Hours("cz.chmu.hydro_subdaily", ("H", "Q", "T"), "2026-07-15")
    assert read_hours(changed("subdaily.json", none_stored)).last_day is None


@pytest.mark.parametrize(
    ("day", "year_type", "year"),
    [
        ("1995-06-30", "hydrological", ("1994-11-01", "1995-10-31")),
        ("1995-11-01", "hydrological", ("1995-11-01", "1996-10-31")),
        ("1995-11-01", "calendar", ("1995-01-01", "1995-12-31")),
    ],
)
def test_a_closed_station_opens_on_its_own_last_year(
    day: str, year_type: str, year: tuple[str, str]
) -> None:
    selection = Selection(("H",), (1951, 2024), year_type)

    assert selection.last_year(day) == year
