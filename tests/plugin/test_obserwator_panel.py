"""Obserwator's module in QGIS against recorded answers of a front and its one point."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from in_qgis import FIXTURES, Window, settle, tick, until
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsAuthMethodConfig,
    QgsCoordinateReferenceSystem,
    QgsNetworkAccessManager,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgsMapToolPan
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtWidgets import QApplication, QFileDialog, QLabel
from replay import Asked, Replay

from goniec.obserwator import panel
from goniec.obserwator.answers import Station
from goniec.obserwator.panel import ObserwatorModule, described
from goniec.obserwator.series import SeriesTab
from goniec.shell import connections
from goniec.shell import dock as shell
from goniec.shell.connections import Connection
from goniec.shell.dock import GoniecDock

FRONT = "latarnik.example.org"
SITE = "obserwator.example.org"
SERVER = "/api/v1/server"
RECORDED = FIXTURES / "obserwator"
RABA = "149190310"
SPINDLER = "0-203-1-900001"
LATEST = "/ogcapi/collections/latest-chmu-hydro/items"


def front_document(**changes: Any) -> str:
    """The recorded document with the front's one OGC API point, no regulamin."""
    document = json.loads((FIXTURES / "shell" / "front.json").read_bytes())
    service, front = document["services"]
    del service["terms"]
    service.update(changes)
    front["ogcapi"] = f"https://{FRONT}/ogcapi/"
    return json.dumps(document)


@pytest.fixture
def dock(replay: Replay, window: Window) -> Iterator[GoniecDock]:
    replay.load(RECORDED)
    replay.put(FRONT, SERVER, front_document())
    connections.save(Connection("Front", replay.url(FRONT, SERVER)))
    connections.choose("Front")
    shown = GoniecDock(window, [ObserwatorModule])
    yield shown
    shown.disconnect_server()
    shown.deleteLater()
    QgsProject.instance().clear()
    QApplication.clipboard().clear()


def opened(dock: GoniecDock) -> ObserwatorModule:
    """Connect and wait for the stations of both providers and the registry."""
    dock.connect_server()
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: module.count.text() == "13 of 13" and module._datasets)
    until(lambda: module._definitions)
    return module


@pytest.fixture
def module(dock: GoniecDock) -> ObserwatorModule:
    return opened(dock)


def pick(module: ObserwatorModule, code: str) -> None:
    """Choose a station in the list, as a click does."""
    row = [each.code for each in module.model.stations].index(code)
    module.list.setCurrentIndex(module.model.index(row))


def with_series(module: ObserwatorModule) -> ObserwatorModule:
    """Choose Raba Górna and wait for its series."""
    pick(module, RABA)
    until(module.series.show_button.isEnabled)
    module.series.variables["T"].setChecked(False)
    return module


def cells(shown: Any) -> list[list[str]]:
    return [
        [shown.item(row, column).text() for column in range(shown.columnCount())]
        for row in range(shown.rowCount())
    ]


def asked(replay: Replay, path: str) -> list[Asked]:
    return [each for each in replay.asked() if urlsplit(each.path).path == path]


def test_the_stations_come_from_the_fronts_one_point(
    module: ObserwatorModule, replay: Replay
) -> None:
    collections = [
        each.path for each in replay.asked() if each.path.startswith("/ogcapi")
    ]

    assert {each.host for each in replay.asked() if "/ogcapi" in each.path} == {FRONT}
    assert sorted(collections) == [  # those of the providers come in either order
        "/ogcapi/collections",
        "/ogcapi/collections/stations-chmu/items?limit=10000",
        "/ogcapi/collections/stations-imgw/items?limit=10000",
    ]
    assert {each.method for each in replay.asked()} == {"GET"}
    names = [each.name for each in module.model.stations]
    assert names == sorted(names, key=lambda name: names.index(name))
    assert "Špindlerův Mlýn" in names


def reading(**changes: Any) -> str:
    """The service's own document while it reads its data (Obserwator 3.13)."""
    document = json.loads((FIXTURES / "shell" / "tool.json").read_bytes())
    document["services"][0].update(
        {"capabilities": ["current"], "pending": ["capabilities"], **changes}
    )
    return json.dumps(document)


def ready() -> str:
    document = json.loads(reading(capabilities=["stations", "current", "series"]))
    del document["services"][0]["pending"]
    return json.dumps(document)


@pytest.mark.parametrize("host", [FRONT, SITE])
def test_a_server_that_reads_its_data_opens_by_itself_when_it_has_them(
    dock: GoniecDock, replay: Replay, monkeypatch: pytest.MonkeyPatch, host: str
) -> None:
    monkeypatch.setattr(shell, "PAUSE_MS", 50)
    # a front's own address names what there is, not that more is to come
    replay.put(FRONT, SERVER, front_document(capabilities=["current"]))
    replay.put(SITE, SERVER, reading())
    if host == SITE:
        connections.save(Connection("Front", replay.url(SITE, SERVER)))
        dock._list_connections("Front")
        for each in json.loads((RECORDED / "index.json").read_bytes()):
            if each["path"].startswith("/ogcapi"):
                body = (RECORDED / each["file"]).read_bytes()
                replay.put(SITE, each["path"], body)
    dock.connect_server()

    def told() -> str:
        page = dock.tabs.widget(0)
        return page.text() if isinstance(page, QLabel) else ""

    until(lambda: "is reading its data" in told())
    until(lambda: len(asked(replay, SERVER)) >= 4)
    assert not dock.modules
    assert not [each for each in replay.asked() if "/ogcapi" in each.path]

    replay.put(SITE, SERVER, ready())
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: module.count.text() == "13 of 13" and module._datasets)
    assert [module.details.tabText(n) for n in range(module.details.count())] == [
        "Station",
        "Now",
        "Series",
    ]
    before = len(asked(replay, SERVER))
    settle()
    assert len(asked(replay, SERVER)) == before  # nothing is asked again any more


def test_a_connection_left_while_the_server_reads_asks_no_more(
    dock: GoniecDock, replay: Replay, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shell, "PAUSE_MS", 50)
    replay.put(FRONT, SERVER, reading())
    dock.connect_server()
    until(lambda: dock.tabs.count())

    dock.disconnect_server()
    before = len(replay.asked())
    settle()

    assert len(replay.asked()) == before


def test_a_server_with_current_data_alone_opens_without_the_series(
    dock: GoniecDock, replay: Replay
) -> None:
    replay.put(FRONT, SERVER, front_document(capabilities=["current"]))
    dock.connect_server()  # the service itself does not say more: 404
    until(lambda: dock.modules)

    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    assert module.details.count() == 2


def test_a_front_that_lists_the_stations_a_moment_later_is_asked_again(
    dock: GoniecDock, replay: Replay, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(panel, "PAUSE_MS", 50)
    whole = (RECORDED / "ogc-collections.json").read_bytes()
    replay.put(FRONT, "/ogcapi/collections", '{"links": [], "collections": []}')
    dock.connect_server()
    until(lambda: asked(replay, "/ogcapi/collections"))

    replay.put(FRONT, "/ogcapi/collections", whole)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: module.count.text() == "13 of 13")


def test_every_page_of_a_collection_is_read(dock: GoniecDock, replay: Replay) -> None:
    items = "/ogcapi/collections/stations-imgw/items"
    pages = [
        json.loads((RECORDED / "items-stations-imgw.json").read_bytes())
        for _ in range(2)
    ]
    pages[0]["features"], pages[1]["features"] = (
        pages[0]["features"][:4],
        pages[1]["features"][4:],
    )
    address = f"https://{FRONT}{items}?limit=10000&offset=4"
    pages[0]["links"].append({"rel": "next", "href": address})
    replay.put(FRONT, f"{items}?limit=10000", json.dumps(pages[0]))
    replay.put(FRONT, f"{items}?limit=10000&offset=4", json.dumps(pages[1]))

    module = opened(dock)

    codes = [each.code for each in module.model.stations]
    assert len(codes) == len(set(codes)) == 13


def test_a_search_narrows_the_list(module: ObserwatorModule) -> None:
    module.search.setText("spindl")

    assert [each.code for each in module.model.stations] == [SPINDLER]
    assert module.count.text() == "1 of 13"


def test_a_station_shows_its_description_and_its_latest_values(
    module: ObserwatorModule, dock: GoniecDock, replay: Replay
) -> None:
    pick(module, SPINDLER)
    until(lambda: module.now_table.rowCount())

    about = dict(cells(module.about))
    assert about["Name"] == "Špindlerův Mlýn"
    assert about["Kind"] == "hydrological"
    assert "Catchment area [km²]" not in about  # no value, no row
    assert cells(module.now_table) == [
        ["H – Stan wody", "101 cm", "2026-11-23 12:30"],
        ["Q – Przepływ", "1.72961 m³/s", "2026-11-23 12:30"],
    ]
    assert module.now_text.text() == "operational data, unverified"
    (current,) = asked(replay, "/api/v1/current/read")
    assert current.host == SITE
    assert "ČHMÚ" in dock.strip.text.text()


@pytest.mark.parametrize(
    ("served", "told"),
    [
        ({"gauge_zero_datum": "EVRF2007"}, "EVRF2007"),
        (
            {
                "gauge_zero_datum": "EVRF2007",
                "gauge_zero_vertical_crs": "EPSG:9651",
            },
            "EVRF2007",
        ),
        (
            {"gauge_zero_vertical_crs": "EPSG:9651"},
            "PL-EVRF2007 height (EPSG:9651)",
        ),
        ({"gauge_zero_vertical_crs": "Kronsztad60"}, "Kronsztad60"),
    ],
)
def test_the_datum_of_a_gauge_is_one_row_under_its_old_and_new_name(
    served: dict[str, str], told: str
) -> None:
    station = Station("1", "IMGW", None, {"gauge_zero_m": 184.806, **served})

    assert described(station, {}) == [
        ("Gauge zero [m]", "184.806"),
        ("Datum of the gauge zero", told),
    ]


def test_a_station_is_described_in_words_and_not_in_keys(
    module: ObserwatorModule,
) -> None:
    properties = {
        "kind": "hydro",
        "location_source": "cz.chmu.hydro_now",
        "location_missing_reason": "outside_country",
        "thresholds": '{"H":{"unit":"cm","spa1":120},"source":"cz.chmu.hydro_now"}',
        "platform": '{"types":["MO"]}',
        "datasets": "pl.imgw.hydro_daily;new.key",
    }

    assert described(Station("1", "CHMU", None, properties), module._datasets) == [
        ("Kind", "hydrological"),
        ("Why there is no location", "outside the provider's country"),
        ("Flood degree 1: H [cm]", "120"),
        ("Series", "Dane hydrologiczne dobowe, new.key"),
    ]


def test_a_station_with_many_variables_shows_some_and_scrolls_the_rest(
    module: ObserwatorModule,
) -> None:
    series = with_series(module).series
    line = series.variables["H"].sizeHint().height()
    assert series._variables_area.height() >= 3 * line
    series._offer([f"V{n}" for n in range(60)], None)

    assert 6 * line <= series._variables_area.height() < 10 * line
    assert len(series.variables) == 63


def test_a_long_choice_does_not_widen_the_panel(module: ObserwatorModule) -> None:
    series = with_series(module).series
    assert not series.hec.isHidden()
    width = series.minimumSizeHint().width()
    for box in (series.dataset, series.program, series.stage, series.zone):
        box.setItemText(0, "a long text of a choice " * 10)

    assert series.minimumSizeHint().width() == width


def test_a_line_chosen_without_a_tick_is_added(module: ObserwatorModule) -> None:
    module.layers.list.setCurrentRow(0)
    module.layers.add_button.click()

    until(lambda: QgsProject.instance().mapLayers())
    (layer,) = QgsProject.instance().mapLayers().values()
    assert layer.name() == "Stacje: IMGW-PIB"


def test_a_provider_without_current_data_is_told_from_a_refusal(
    module: ObserwatorModule, replay: Replay
) -> None:
    station = next(
        each
        for each in module.model.stations
        if (each.kind, each.provider) == ("meteo", "CHMU")
    )
    refused = json.loads((RECORDED / "current-refused.json").read_bytes())
    path = "/api/v1/current/read"
    for query in ("", f"?provider=CHMU&kind=hydro&station={SPINDLER}"):
        replay.put(SITE, path + query, json.dumps(refused), 403)

    pick(module, station.code)
    until(lambda: "no current data of this provider" in module.now_text.text())
    pick(module, SPINDLER)  # the list of layers has the latest readings of its kind
    until(lambda: module.now_text.text() == refused["detail"])

    assert not module.now_table.rowCount()


def test_a_long_name_of_a_variable_leaves_its_value_in_sight(
    module: ObserwatorModule, window: Window, dock: GoniecDock
) -> None:
    module._definitions["H"] = "Stan wody rzeki, jeziora, zbiornika albo morza " * 2
    window.window.setCentralWidget(window.canvas)
    window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
    window.window.resize(1000, 900)
    window.window.show()
    dock.show()
    pick(module, SPINDLER)
    module.details.setCurrentWidget(module.now)
    until(lambda: module.now_table.rowCount())
    settle()

    shown = module.now_table
    last = shown.columnCount() - 1
    assert shown.columnViewportPosition(last) + shown.columnWidth(last) <= (
        shown.viewport().width()
    )
    assert shown.rowHeight(0) > shown.rowHeight(1)
    assert module.details.height() > module.list.height()


def test_the_answer_for_a_station_left_behind_is_not_shown(
    module: ObserwatorModule,
) -> None:
    pick(module, SPINDLER)
    pick(module, RABA)
    until(lambda: module.series.show_button.isEnabled())
    settle()

    assert not module.now_table.rowCount()


def test_a_series_is_read_by_its_dataset_and_shown_as_served(
    module: ObserwatorModule, dock: GoniecDock, replay: Replay
) -> None:
    series = with_series(module).series
    series.show_button.click()
    until(series.table.rowCount)

    recorded = json.loads((RECORDED / "series-read.json").read_bytes())
    (read,) = asked(replay, "/api/v1/series/read")
    options = parse_qs(urlsplit(read.path).query)
    # no name of a version: `version` to Obserwator 3.13, `version_path` from 3.14
    assert not [name for name in options if name.startswith("version")]
    assert options["dataset"] == ["pl.imgw.hydro_daily"]
    assert (options["start"], options["end"]) == (["2023-11-01"], ["2024-10-31"])
    header = [series.table.horizontalHeaderItem(n).text() for n in range(3)]
    assert header == ["Date", "H [cm]", "Q [m³/s]"]
    assert series.table.rowCount() == recorded["page"]["total"]
    assert ["2024-09-09", "", "5.25"] in cells(series.table)
    assert series.dataset.currentText() == "Dane hydrologiczne dobowe"
    assert "unverified" not in series.status.text()

    series.copy_button.click()
    lines = QApplication.clipboard().text().splitlines()
    assert lines[0] == "Date\tH [cm]\tQ [m³/s]"
    assert "2024-09-09\t\t5.25" in lines
    assert "Badawczy" not in QApplication.clipboard().text()
    assert "Badawczy" in dock.strip.text.text()


def test_the_output_of_a_model_is_told_from_observations(
    dock: GoniecDock, replay: Replay
) -> None:
    registry = json.loads((RECORDED / "datasets-list.json").read_bytes())
    registry["result"][0]["model_output"] = True
    replay.put(SITE, "/api/v1/datasets/list?limit=1000", json.dumps(registry))
    series = with_series(opened(dock)).series

    series.show_button.click()
    until(series.table.rowCount)

    assert "output of a model, not observations" in series.status.text()


def test_more_of_a_long_series_follows_the_cursor(
    module: ObserwatorModule, replay: Replay
) -> None:
    whole = json.loads((RECORDED / "series-read.json").read_bytes())
    first = json.loads((RECORDED / "series-read-first-page.json").read_bytes())
    series = with_series(module).series
    path = "/api/v1/series/read"
    given = {
        "dataset": "pl.imgw.hydro_daily",
        "station": RABA,
        "variables": "H%2CQ",
        "start": "2023-11-01",
        "end": "2024-10-31",
        "limit": "1000",
    }
    query = "&".join(f"{name}={value}" for name, value in given.items())
    cursor = first["page"]["next_cursor"]
    replay.put(SITE, f"{path}?{query}", json.dumps(first))
    rest = {**whole, "result": whole["result"][5:]}
    replay.put(SITE, f"{path}?{query}&cursor={cursor}", json.dumps(rest))

    series.show_button.click()
    until(lambda: series.table.rowCount() == 5)
    assert not series.more_button.isHidden()
    series.more_button.click()
    until(lambda: series.table.rowCount() > 5)

    dates = [row[0] for row in cells(series.table)]
    assert dates == [record["date"] for record in whole["result"]]
    assert series.more_button.isHidden()


def test_a_saved_csv_is_the_servers_bytes_under_its_name(
    module: ObserwatorModule, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    offered: list[str] = []

    def ask(parent: Any, title: str, path: str, *more: Any) -> tuple[str, str]:
        offered.append(Path(path).name)
        return str(tmp_path / "mine.csv"), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", ask)
    # the recorded range
    series = with_series(module).series
    for edit, day in ((series.start, 1), (series.end, 10)):
        edit.setDate(edit.date().fromString(f"2024-09-{day:02d}", "yyyy-MM-dd"))
    series.csv_button.click()
    until(lambda: offered)

    saved = (tmp_path / "mine.csv").read_bytes()
    assert saved == (RECORDED / "series-export.csv").read_bytes()
    assert offered == [f"obserwator_series_pl.imgw.hydro_daily_{RABA}.csv"]


def test_a_table_for_hec_is_copied_as_the_server_wrote_it(
    module: ObserwatorModule, replay: Replay
) -> None:
    series = with_series(module).series
    assert not series.hec.isHidden()
    assert not series.zone.isEnabled()  # a day is the source's in every zone
    for edit, day in ((series.start, 1), (series.end, 8)):
        edit.setDate(edit.date().fromString(f"2024-09-{day:02d}", "yyyy-MM-dd"))
    series.hec_button.click()
    until(lambda: "Copied" in series.hec_text.text())

    recorded = json.loads((RECORDED / "hec-ras.json").read_bytes())["result"]
    copied = QApplication.clipboard().text().splitlines()
    assert copied == recorded["table"].splitlines()
    for told in ("HEC-RAS", "STAGE [m], FLOW [m3/s]", "01Sep2024 2400", "PER-AVER"):
        assert told in series.hec_text.text()
    (hec,) = asked(replay, "/api/v1/series/hec")
    assert "tz=" not in hec.path


def shown_rows(series: SeriesTab, start: str, end: str) -> list[list[str]]:
    """Show some days of the chosen series."""
    for edit, day in ((series.start, start), (series.end, end)):
        edit.setDate(edit.date().fromString(day, "yyyy-MM-dd"))
    series.show_button.click()
    until(series.table.rowCount)
    return cells(series.table)


def test_a_total_of_several_days_is_marked_in_the_table_and_the_clipboard(
    module: ObserwatorModule,
) -> None:
    pick(module, "123750000")
    series = module.series
    until(series.show_button.isEnabled)
    for name, box in series.variables.items():
        box.setChecked(name == "P")

    rows = shown_rows(series, "2001-01-01", "2001-12-31")

    assert series.table.horizontalHeaderItem(2).text() == "Remarks"
    assert rows[1] == ["2001-01-02", "9.2", "P: sum of several days"]
    assert rows[2] == ["2001-01-03", "0", ""]
    series.copy_button.click()
    lines = QApplication.clipboard().text().splitlines()
    assert lines[0] == "Date\tP [mm]\tRemarks"
    assert lines[2] == "2001-01-02\t9.2\tP: sum of several days"


def with_hours(module: ObserwatorModule) -> SeriesTab:
    """Choose Špindlerův Mlýn and its hourly values."""
    pick(module, SPINDLER)
    series = module.series
    until(lambda: series.dataset.count() == 2)
    assert series.dataset.itemText(1) == "Hourly values"
    series.dataset.setCurrentIndex(1)
    until(series.show_button.isEnabled)
    return series


def test_the_hours_of_a_station_are_offered_and_read(
    module: ObserwatorModule, replay: Replay
) -> None:
    series = with_hours(module)
    days = [edit.date().toString("yyyy-MM-dd") for edit in (series.start, series.end)]
    assert days == ["2026-07-09", "2026-07-15"]  # the last week of the stored hours
    series.variables["T"].setChecked(False)

    rows = shown_rows(series, "2026-07-14", "2026-07-14")

    assert series.table.horizontalHeaderItem(0).text() == "Time (UTC)"
    assert len(rows) == 24
    assert rows[5] == ["2026-07-14 05:00", "105", "14.05"]
    assert "unverified" in series.status.text()
    chosen = [each.path for each in asked(replay, "/api/v1/series/select")]
    assert not [path for path in chosen if "subdaily" in path]


def test_hours_are_told_to_be_utc_without_the_registry(
    dock: GoniecDock, replay: Replay
) -> None:
    replay.put(SITE, "/api/v1/datasets/list?limit=1000", "{}", 503)
    dock.connect_server()
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: module.count.text() == "13 of 13")
    series = with_hours(module)
    series.variables["T"].setChecked(False)

    shown_rows(series, "2026-07-14", "2026-07-14")

    assert series.table.horizontalHeaderItem(0).text() == "Time (UTC)"


@pytest.mark.parametrize(
    ("day", "zone", "start"),
    [
        ("2026-01-14", "UTC", "13Jan2026 2400 (UTC)"),
        ("2026-01-14", "UTC+01:00", "14Jan2026 0100 (UTC+01:00)"),
        ("2026-07-14", "UTC", "13Jul2026 2400 (UTC)"),
        ("2026-07-14", "UTC+01:00", "14Jul2026 0100 (UTC+01:00)"),
    ],
)
def test_an_hourly_table_for_hec_has_the_zone_chosen_in_winter_and_in_summer(
    module: ObserwatorModule, replay: Replay, day: str, zone: str, start: str
) -> None:
    series = with_hours(module)
    assert not series.hec.isHidden()
    assert series.zone.isEnabled()
    for name, box in series.variables.items():
        box.setChecked(name == "H")
    for edit in (series.start, series.end):
        edit.setDate(edit.date().fromString(day, "yyyy-MM-dd"))
    series.zone.setCurrentIndex(series.zone.findData(zone))

    series.hec_button.click()
    until(lambda: "Copied" in series.hec_text.text())

    assert f"Start: {start}" in series.hec_text.text()
    assert "INST-VAL" in series.hec_text.text()
    # the first value is that of 00:00 UTC in either zone: 1.00 m at that hour
    copied = QApplication.clipboard().text().splitlines()
    assert (copied[0], copied[23], len(copied)) == ("1", "1.23", 24)
    (hec,) = asked(replay, "/api/v1/series/hec")
    assert parse_qs(urlsplit(hec.path).query)["tz"] == [zone]


def test_a_server_that_has_no_hours_of_a_station_says_so(
    module: ObserwatorModule, replay: Replay
) -> None:
    none = json.loads((RECORDED / "subdaily.json").read_bytes())
    none["result"]["stored"]["last"] = None
    replay.put(SITE, "/api/v1/series/subdaily", json.dumps(none))
    pick(module, SPINDLER)
    until(lambda: module.series.dataset.count() == 2)

    module.series.dataset.setCurrentIndex(1)
    until(lambda: "no stored hours" in module.series.status.text())

    assert not module.series.show_button.isEnabled()


def test_a_closed_station_opens_on_the_year_of_its_last_value(
    module: ObserwatorModule, replay: Replay
) -> None:
    card = json.loads((RECORDED / "card-imgw-hydro.json").read_bytes())
    for held in card["result"]["datasets"][0]["variables"].values():
        held["last"] = "1995-06-30"
    replay.put(SITE, f"/api/v1/stations/read?station={RABA}", json.dumps(card))

    series = with_series(module).series

    days = [edit.date().toString("yyyy-MM-dd") for edit in (series.start, series.end)]
    assert days == ["1994-11-01", "1995-10-31"]


def test_hec_hms_is_asked_for_one_variable_only(
    module: ObserwatorModule, replay: Replay
) -> None:
    series = with_series(module).series
    series.program.setCurrentText("HEC-HMS")
    series.hec_button.click()

    assert "one table at a time" in series.hec_text.text()
    settle()
    assert not asked(replay, "/api/v1/series/hec")


def test_a_refused_table_leaves_the_clipboard_alone(
    module: ObserwatorModule,
) -> None:
    QApplication.clipboard().setText("before")
    series = with_series(module).series
    series.variables["H"].setChecked(False)
    for edit, day in ((series.start, 1), (series.end, 13)):
        edit.setDate(edit.date().fromString(f"2024-09-{day:02d}", "yyyy-MM-dd"))
    series.hec_button.click()
    refused = json.loads((RECORDED / "hec-ras-refused.json").read_bytes())
    until(lambda: series.hec_text.text() == refused["detail"])

    assert QApplication.clipboard().text() == "before"


def test_what_the_server_does_not_serve_has_no_place(
    dock: GoniecDock, replay: Replay
) -> None:
    replay.put(FRONT, SERVER, front_document(capabilities=["stations", "series"]))
    dock.connect_server()
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: module.count.text() == "13 of 13" and module._datasets)

    titles = [module.details.tabText(n) for n in range(module.details.count())]
    assert titles == ["Station", "Series"]
    with_series(module)
    settle()
    assert module.series.hec.isHidden()
    assert not asked(replay, "/api/v1/current/read")


def add(module: ObserwatorModule, collection: str) -> QgsVectorLayer:
    """Check a layer in the list and add it to the map."""
    tick(module.layers, [collection])
    until(lambda: QgsProject.instance().mapLayers() or module.status.text())
    assert module.status.text() == ""
    (layer,) = QgsProject.instance().mapLayers().values()
    assert isinstance(layer, QgsVectorLayer)
    return layer


def test_a_layer_is_qgiss_own_with_the_lines_of_its_data(
    module: ObserwatorModule, replay: Replay
) -> None:
    layer = add(module, "stations-imgw")

    assert layer.providerType() == "OAPIF"
    assert layer.name() == "Stacje: IMGW-PIB"
    codes = {feature["station_code"] for feature in layer.getFeatures()}
    assert RABA in codes
    assert len(codes) == 6
    assert "Badawczy" in layer.serverProperties().attribution()
    assert any("Badawczy" in line for line in layer.metadata().rights())
    assert layer.metadata().licenses()  # from the collection's own link
    assert layer.autoRefreshMode() == Qgis.AutoRefreshMode.Disabled
    data = [each for each in replay.asked() if "/ogcapi/collections" in each.path]
    assert {each.host for each in data} == {FRONT}


def with_key(dock: GoniecDock, address: str) -> ObserwatorModule:
    """Connect to an address with an authentication of QGIS's own."""
    manager = QgsApplication.authManager()
    manager.setMasterPassword("only-for-this-test", True)
    config = QgsAuthMethodConfig("APIHeader")
    config.setName("stations")
    config.setConfig("X-Example-Key", "example")
    manager.storeAuthenticationConfig(config)
    connections.save(Connection("Front", address, config.id()))
    dock._list_connections("Front")
    return opened(dock)


def test_a_private_fronts_key_goes_to_no_other_address_with_a_layer(
    dock: GoniecDock, replay: Replay
) -> None:
    module = with_key(dock, replay.url(FRONT, SERVER))

    tick(module.layers, ["stations-imgw"])
    until(module.status.text)
    settle()

    assert urlsplit(replay.url(SITE)).netloc in module.status.text()
    assert not QgsProject.instance().mapLayers()
    keys = {each.host for each in replay.asked() if "x-example-key" in each.headers}
    assert keys == {FRONT}


def test_a_private_servers_layer_is_read_with_its_key(
    dock: GoniecDock, replay: Replay
) -> None:
    landing = (RECORDED / "ogc-landing.json").read_text("utf-8")
    for each in (SITE, "hydrograf.example.org"):
        landing = landing.replace(each, FRONT)
    replay.put(FRONT, "/ogcapi/", landing)
    replay.put(FRONT, "/ogcapi/api", (RECORDED / "ogc-api.json").read_bytes())

    layer = add(with_key(dock, replay.url(FRONT, SERVER)), "stations-imgw")

    assert len(list(layer.getFeatures())) == 6
    asked_for = [each for each in replay.asked() if "/ogcapi" in each.path]
    assert {each.headers.get("x-example-key") for each in asked_for} == {"example"}


def test_a_latest_layer_reads_its_data_again(
    module: ObserwatorModule, replay: Replay
) -> None:
    layer = add(module, "latest-chmu-hydro")

    def level() -> float:
        found = [f["H"] for f in layer.getFeatures() if f["station_code"] == SPINDLER]
        return float(found[0])

    assert level() == 101
    assert layer.autoRefreshMode() == Qgis.AutoRefreshMode.ReloadData
    assert layer.autoRefreshInterval() == 600_000
    assert "operacyjne" in layer.metadata().abstract()

    changed = json.loads((RECORDED / "items-latest-chmu-hydro.json").read_bytes())
    changed["features"][0]["properties"]["H"] = 140.0
    replay.put(FRONT, LATEST, json.dumps(changed), headers={"ETag": '"new"'})
    layer.setAutoRefreshInterval(200)

    until(lambda: level() == 140)


def test_a_click_on_the_map_chooses_the_nearest_station(
    module: ObserwatorModule, window: Window
) -> None:
    canvas = window.canvas
    window.window.setCentralWidget(canvas)
    window.window.resize(600, 600)
    window.window.show()
    settle()
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:2180"))
    pick(module, RABA)
    module.center_button.click()
    center = canvas.center()
    half = 20_000
    canvas.setExtent(
        QgsRectangle(
            center.x() - half, center.y() - half, center.x() + half, center.y() + half
        )
    )
    pick(module, SPINDLER)

    module.search.setText("spindl")  # a search without the station clicked
    former = QgsMapToolPan(canvas)
    canvas.setMapTool(former)
    module.pick_button.setChecked(True)
    assert canvas.mapTool() is module._tool
    module._tool.canvasClicked.emit(
        QgsPointXY(center.x() + 100, center.y() - 100), Qt.MouseButton.LeftButton
    )
    assert module._station is not None
    assert module._station.code == RABA
    assert module.model.stations[module.list.currentIndex().row()].code == RABA
    assert module.title.text().endswith("Raba · IMGW · hydrological")

    module._tool.canvasClicked.emit(QgsPointXY(1e12, 1e12), Qt.MouseButton.LeftButton)
    assert module._station.code == RABA  # no place on Earth, and no failure

    module.pick_button.setChecked(False)
    assert canvas.mapTool() is former
    module.pick_button.setChecked(True)
    canvas.setMapTool(former)  # another tool of QGIS
    assert not module.pick_button.isChecked()
    assert canvas.mapTool() is former
    module.pick_button.setChecked(True)
    module.leave()
    assert canvas.mapTool() is former


def test_the_map_is_not_asked_for_on_qgiss_start_page(
    module: ObserwatorModule, window: Window
) -> None:
    window.window.setCentralWidget(window.canvas)
    window.window.show()
    window.canvas.hide()  # as QGIS 3 has it, a page in place of the map
    pick(module, RABA)
    module.pick_button.setChecked(True)
    assert "start page" in module.status.text()
    assert not module.pick_button.isChecked()

    window.canvas.show()
    module.center_button.click()
    assert module.status.text() == ""
    page = QLabel("start page", window.window)  # as QGIS 4 has it, over the map
    page.setGeometry(window.window.rect())
    page.show()
    module.center_button.click()
    assert "start page" in module.status.text()

    page.hide()
    module.center_button.click()
    assert module.status.text() == ""


def test_the_last_known_stations_stand_in_for_a_server_that_is_down(
    dock: GoniecDock, module: ObserwatorModule, replay: Replay
) -> None:
    dock.disconnect_server()
    replay.close()
    # past the age that QGIS's own cache still answers for
    QgsNetworkAccessManager.instance().cache().clear()
    dock.connect_server()
    until(lambda: dock.modules)
    again = dock.modules[0]
    assert isinstance(again, ObserwatorModule)
    until(lambda: again.count.text() == "13 of 13")

    assert "does not answer" in dock.notice.text()
    assert "does not answer" in again.status.text()
    dock.disconnect_server()
    assert dock.notice.isHidden()


def test_the_point_down_does_not_take_the_series_along(
    dock: GoniecDock, replay: Replay
) -> None:
    problem = json.dumps({"detail": "Usługa chwilowo nie działa"})
    replay.put(FRONT, "/ogcapi/collections", problem, 502)
    dock.connect_server()
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)

    until(lambda: module.status.text() == "Usługa chwilowo nie działa")
    until(lambda: module._datasets)
    QCoreApplication.processEvents()
    assert module.layers.list.count() == 0
