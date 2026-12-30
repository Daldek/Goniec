"""Obserwator's module in QGIS against recorded answers of a front and its one point."""

from __future__ import annotations

import json
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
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
    QgsCoordinateTransformContext,
    QgsDataSourceUri,
    QgsExpression,
    QgsExpressionContext,
    QgsExpressionContextUtils,
    QgsFeature,
    QgsField,
    QgsLayerTree,
    QgsNetworkAccessManager,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.gui import QgsMapToolPan
from qgis.PyQt.QtCore import QCoreApplication, QDateTime, QMetaType, Qt
from qgis.PyQt.QtWidgets import QApplication, QFileDialog, QLabel, QScrollArea
from replay import Asked, Replay

from goniec.obserwator import panel
from goniec.obserwator.answers import Collection, Definition, Station
from goniec.obserwator.attributes import set_fields
from goniec.obserwator.catalog import Offer
from goniec.obserwator.current import CurrentValues
from goniec.obserwator.fields import FieldsDialog
from goniec.obserwator.layers import _rain_class, _tip, layer_uri
from goniec.obserwator.panel import ObserwatorModule
from goniec.obserwator.series import SeriesSection
from goniec.obserwator.symbols import KINDS
from goniec.obserwator.words import Registry, described, variable_text, variable_words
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
DIRECT = Qt.FindChildOption.FindDirectChildrenOnly
LATEST = "/ogcapi/collections/latest-chmu-hydro/items"


def front_document(**changes: Any) -> str:
    """The recorded document with the front's one OGC API point, no regulamin."""
    document = json.loads((FIXTURES / "shell" / "front.json").read_bytes())
    service, front = document["services"]
    del service["terms"]
    service.update(changes)
    front["ogcapi"] = f"https://{FRONT}/ogcapi/"
    return json.dumps(document)


def use(address: str, authcfg: str = "") -> None:
    """Take a server into use, as the settings do."""
    connections.keep([Connection("Front", address, authcfg)], "Front")


@pytest.fixture(autouse=True)
def no_dialog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Save each file at once: a dialog would wait for a person."""
    place = str(tmp_path / "saved")
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *_: (place, ""))


@pytest.fixture
def dock(replay: Replay, window: Window) -> Iterator[GoniecDock]:
    replay.load(RECORDED)
    replay.put(FRONT, SERVER, front_document())
    use(replay.url(FRONT, SERVER))
    shown = GoniecDock(window, [ObserwatorModule], lambda: None)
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
    whole(module)
    until(lambda: module._definitions and module._providers)
    module.stations.clear()
    return module


def whole(module: ObserwatorModule) -> None:
    """Wait for the stations of both providers and the registry."""
    until(lambda: len(module._all()) == 13 and module._datasets)


@pytest.fixture
def module(dock: GoniecDock) -> ObserwatorModule:
    return opened(dock)


def pick(module: ObserwatorModule, code: str) -> None:
    """Choose a station in the list, as a click does."""
    rows = module.stations.model
    row = [each.code for each in rows.stations].index(code)
    module.stations.list.clicked.emit(rows.index(row))


def series_of(module: ObserwatorModule) -> SeriesSection:
    assert module.card.series is not None
    return module.card.series


def current_of(module: ObserwatorModule) -> CurrentValues:
    assert module.card.current is not None
    return module.card.current


def sections(module: ObserwatorModule) -> list[str]:
    return [card.title for card in module.card.cards if not card.isHidden()]


def with_series(module: ObserwatorModule) -> SeriesSection:
    """Choose Raba Górna and wait for its series."""
    pick(module, RABA)
    series = series_of(module)
    until(series.show_button.isEnabled)
    series.variables["T"].setChecked(False)
    return series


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
    assert "Špindlerův Mlýn" in [each.name for each in module.stations.model.stations]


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
        use(replay.url(SITE, SERVER))
        for each in json.loads((RECORDED / "index.json").read_bytes()):
            if each["path"].startswith("/ogcapi"):
                body = (RECORDED / each["file"]).read_bytes()
                replay.put(SITE, each["path"], body)
    dock.connect_server()

    def told() -> str:
        page = dock.tabs.widget(0)
        return page.text() if isinstance(page, QLabel) else ""

    until(lambda: "is starting" in told())
    until(lambda: len(asked(replay, SERVER)) >= 4)
    assert not dock.modules
    assert not [each for each in replay.asked() if "/ogcapi" in each.path]

    replay.put(SITE, SERVER, ready())
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    whole(module)
    assert len(module.card.cards) == 4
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
    assert len(module.card.cards) == 2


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
    until(lambda: len(module._all()) == 13)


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

    codes = [each.code for each in module._all()]
    assert len(codes) == len(set(codes)) == 13


@pytest.mark.parametrize(
    ("host", "told"), [(FRONT, "has no end"), (SITE, "could not be read")]
)
def test_a_list_of_stations_ends_where_its_next_page_is_none(
    dock: GoniecDock, replay: Replay, host: str, told: str
) -> None:
    path = "/ogcapi/collections/stations-imgw/items?limit=10000"
    page = json.loads((RECORDED / "items-stations-imgw.json").read_bytes())
    page["links"].append({"rel": "next", "href": f"https://{host}{path}"})
    replay.put(FRONT, path, json.dumps(page))
    dock.connect_server()
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: told in module.status.text())
    settle()

    asked_for = [each.host for each in replay.asked() if each.path == path]
    assert asked_for == [FRONT]
    codes = [each.code for each in module._all()]
    assert len(codes) == len(set(codes))


def test_a_search_narrows_the_list(module: ObserwatorModule) -> None:
    module.stations.search.setText("spindl")

    assert [each.code for each in module.stations.model.stations] == [SPINDLER]
    assert module.stations.count.text() == "1 station"


def test_the_filters_leave_a_kind_a_country_and_the_stations_in_operation(
    module: ObserwatorModule,
) -> None:
    shown = module.stations

    def left() -> set[tuple[str, str]]:
        return {(each.provider, each.kind) for each in shown.model.stations}

    assert left() == {(p, k) for p in ("IMGW", "CHMU") for k in ("hydro", "meteo")}
    shown.active.setChecked(True)
    assert len(shown.model.stations) == 12
    shown.kinds["meteo"].setChecked(False)
    assert left() == {("IMGW", "hydro"), ("CHMU", "hydro")}
    assert {kind for _, kind in shown.chips} == {"hydro"}
    shown.chips["PL", "hydro"].click()
    assert left() == {("IMGW", "hydro")}
    shown.none_button.click()
    assert left() == set()
    assert "No kind" in shown.none.text()
    shown.clear_button.click()
    assert len(shown.model.stations) == 13


def test_a_station_is_shown_with_its_archive_and_no_current_value(
    module: ObserwatorModule, dock: GoniecDock, replay: Replay
) -> None:
    until(lambda: module.layers.items())
    pick(module, SPINDLER)
    until(lambda: series_of(module).dataset.count() == 2)
    settle()

    assert module.pages.currentWidget() is module.card
    assert module.card.title.text() == "Špindlerův Mlýn"
    about = dict(module.card.about)
    assert "Code" not in about  # it is in the heading
    assert "Catchment area [km²]" not in about  # no value, no row
    assert sections(module) == [
        "Information on the station",
        "Measurement data",
        "Download",
    ]
    offered = [item.text(0) for item in module.layers.items()]
    assert not [name for name in offered if "live" in name]
    asked_for = [each.path for each in replay.asked()]
    assert not [path for path in asked_for if "current" in path or "latest" in path]


def test_live_shows_the_latest_values_with_their_times(
    module: ObserwatorModule, dock: GoniecDock, replay: Replay
) -> None:
    pick(module, SPINDLER)
    module.live.setChecked(True)
    current = current_of(module)
    until(lambda: current.values)

    assert "Current measurements" in sections(module)
    assert current.values == [
        ("Water level", "101 cm", "2026-11-23 12:30 UTC"),
        ("Discharge", "1.72961 m³/s", "2026-11-23 12:30 UTC"),
    ]
    old = [each.text() for each in current.findChildren(QLabel)]
    assert len([text for text in old if "not current" in text]) == 2
    assert current.text.text() == "operational data, unverified"
    (read,) = asked(replay, "/api/v1/current/read")
    assert read.host == SITE
    strip = dock.strip.text.text()
    assert strip.count("creativecommons.org") == 1  # the licence once, linked
    assert ">ČHMÚ</a>" in strip
    assert "Český hydrometeorologický ústav" in dock.strip.sources_html()

    module.live.setChecked(False)
    before = len(replay.asked())
    pick_again = module.card.station
    module.card.left.emit()
    assert pick_again is not None
    module.choose(pick_again)
    settle()
    assert "Current measurements" not in sections(module)
    assert not [p for p in replay.asked()[before:] if "/current/" in p.path]


def test_the_water_state_of_a_polish_gauge_is_shown_as_on_the_page(
    module: ObserwatorModule, replay: Replay
) -> None:
    path = "/api/v1/current/hydro-states?limit=1000"  # the most it gives at once
    for query, code, cursor in (("", "1", "next"), ("&cursor=next", RABA, None)):
        document = {
            "schema": "obserwator-result/1",
            "result": [{"station_code": code, "water_state": "lowOutdated"}],
            "page": {"next_cursor": cursor},
        }
        replay.put(SITE, path + query, json.dumps(document))
    recorded = json.loads((RECORDED / "current-chmu-hydro.json").read_bytes())
    replay.put(SITE, "/api/v1/current/read", json.dumps(recorded))
    module.live.setChecked(True)
    pick(module, RABA)

    until(current_of(module).state.text)

    assert "Zone of low levels" in current_of(module).state.text()
    assert "26 hours" in current_of(module).state.text()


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

    assert described(station, Registry()) == [
        ("Gauge zero [m a.s.l.]", "184.806"),
        ("Datum of the gauge zero", told),
    ]


def test_a_station_is_described_in_words_and_not_in_keys(
    module: ObserwatorModule,
) -> None:
    properties = {
        "kind": "hydro",
        "location_source": "cz.chmu.hydro_now",
        "location_missing_reason": "outside_country",
        "thresholds": '{"H":{"unit":"cm","spa1":120},"type":"H"}',
        "platform": '{"types":"AD MO","levels":{"T":"0 5"}}',
        "datasets": "pl.imgw.hydro_daily;new.key",
    }
    registry = Registry(datasets=module._datasets)

    assert described(Station("1", "CHMU", None, properties), registry) == [
        ("Why there is no location", "outside the provider's country"),
        ("Threshold of flood degree 1 (vigilance): H [cm]", "120"),
        ("Flood degrees are set by", "water level"),
        ("Type of platform", "ADCP current profiler, buoy or moored station"),
        ("Depths of the measurements [m]", "Water temperature: 0, 5"),
        ("Series", "Dane hydrologiczne dobowe, new.key"),
    ]


def test_a_station_with_many_variables_shows_some_and_scrolls_the_rest(
    module: ObserwatorModule,
) -> None:
    series = with_series(module)
    line = series.variables["H"].sizeHint().height()
    assert series._variables_area.height() >= 3 * line
    series._offer([f"V{n}" for n in range(60)], None)

    assert 6 * line <= series._variables_area.height() < 10 * line
    assert len(series.variables) == 63


def test_a_long_choice_does_not_widen_the_panel(module: ObserwatorModule) -> None:
    series = with_series(module)
    assert not series.hec.isHidden()
    width = series.minimumSizeHint().width()
    for box in (series.dataset, series.program, series.stage, series.zone):
        box.setItemText(0, "a long text of a choice " * 10)

    assert series.minimumSizeHint().width() == width


def test_a_line_chosen_without_a_tick_is_added(module: ObserwatorModule) -> None:
    item = next(item for item in module.layers.items() if "Hydro" in item.text(0))
    module.layers.tree.setCurrentItem(item)
    module.layers.add_button.click()

    until(lambda: QgsProject.instance().mapLayers())
    (layer,) = QgsProject.instance().mapLayers().values()
    assert layer.name() == "Hydrological"


def test_a_provider_without_current_data_is_told_from_a_refusal(
    module: ObserwatorModule, replay: Replay
) -> None:
    station = next(
        each
        for each in module._all()
        if (each.kind, each.provider) == ("meteo", "CHMU")
    )
    refused = json.loads((RECORDED / "current-refused.json").read_bytes())
    path = "/api/v1/current/read"
    for query in ("", f"?provider=CHMU&kind=hydro&station={SPINDLER}"):
        replay.put(SITE, path + query, json.dumps(refused), 403)

    module.live.setChecked(True)
    shown = current_of(module)
    pick(module, station.code)
    until(lambda: "No current measurements of this provider" in shown.text.text())
    pick(module, SPINDLER)  # the collections have the latest readings of its kind
    until(lambda: shown.text.text() == refused["detail"])

    assert not shown.values


@pytest.mark.parametrize("width", [340, 393])
def test_a_narrow_panel_hides_nothing_beyond_its_edge(
    module: ObserwatorModule, window: Window, dock: GoniecDock, width: int
) -> None:
    module.card.set_definitions(
        {"V": Definition("", "stan wody rzeki, jeziora, zbiornika albo morza " * 2)}
    )
    module.live.setChecked(True)
    pick(module, SPINDLER)
    until(lambda: current_of(module).values)
    until(lambda: series_of(module).dataset.count() == 2)

    series_of(module)._offer(["V"], None)

    for page in (module.stations, module.card, module.layers):
        assert page.minimumSizeHint().width() <= width - 26
        assert page.minimumSizeHint().height() <= 400
    for page in (module.stations, module.card):
        (area,) = page.findChildren(QScrollArea, options=DIRECT)
        bar = area.verticalScrollBar().sizeHint().width()
        assert area.widget().minimumSizeHint().width() <= width - 26 - bar


def test_the_answer_for_a_station_left_behind_is_not_shown(
    module: ObserwatorModule, replay: Replay
) -> None:
    path = f"/api/v1/current/read?provider=IMGW&kind=hydro&station={RABA}"
    replay.put(SITE, path, "{}", 404)
    module.live.setChecked(True)
    pick(module, SPINDLER)
    pick(module, RABA)
    until(series_of(module).show_button.isEnabled)
    settle()

    assert not current_of(module).values


def test_a_series_is_read_by_its_dataset_and_shown_as_served(
    module: ObserwatorModule, dock: GoniecDock, replay: Replay
) -> None:
    series = with_series(module)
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
    series = with_series(opened(dock))

    series.show_button.click()
    until(series.table.rowCount)

    assert "output of a model, not observations" in series.status.text()


def test_more_of_a_long_series_follows_the_cursor(
    module: ObserwatorModule, replay: Replay
) -> None:
    whole = json.loads((RECORDED / "series-read.json").read_bytes())
    first = json.loads((RECORDED / "series-read-first-page.json").read_bytes())
    series = with_series(module)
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
    series = with_series(module)
    for edit, day in ((series.start, 1), (series.end, 10)):
        edit.setDate(edit.date().fromString(f"2024-09-{day:02d}", "yyyy-MM-dd"))
    series.csv_button.click()
    until((tmp_path / "mine.csv").exists)

    saved = (tmp_path / "mine.csv").read_bytes()
    assert saved == (RECORDED / "series-export.csv").read_bytes()
    assert offered == [f"obserwator_series_pl.imgw.hydro_daily_{RABA}.csv"]


@pytest.mark.parametrize(
    ("version", "key", "asked_for"),
    [
        ("3.17.0", "pl.imgw.hydro_daily", None),
        ("3.18.0", "pl.imgw.hydro_daily", ["both"]),
        ("3.18.0", "pl.imgw.hydro_semiannual", None),
    ],
)
def test_a_csv_is_asked_for_without_the_repeated_year_where_the_server_can(
    dock: GoniecDock,
    replay: Replay,
    monkeypatch: pytest.MonkeyPatch,
    version: str,
    key: str,
    asked_for: list[str] | None,
) -> None:
    replay.put(FRONT, SERVER, front_document(version=version))
    series = with_series(opened(dock))
    monkeypatch.setattr(series, "_key", key)
    series.csv_button.click()
    until(lambda: asked(replay, "/api/v1/series/export"))

    (export,) = asked(replay, "/api/v1/series/export")
    assert parse_qs(urlsplit(export.path).query).get("year_type") == asked_for


def result(**held: Any) -> str:
    return json.dumps({"schema": "obserwator-result/1", "result": held})


def test_the_fields_of_a_file_are_told_in_the_servers_words(
    dock: GoniecDock, replay: Replay, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands = [{"name": "series export"}, {"name": "series columns"}]
    replay.put(SITE, "/api/v1/commands/list", result(commands=commands))
    flag = {"value": "missing", "meaning": "brak wartości"}
    column = {"name": "H [cm]", "meaning": "Stan wody", "unit": "cm", "values": None}
    code = {"name": "H_flag", "meaning": "Flaga", "unit": None, "values": [flag]}
    part = {"name": "A", "meaning": "Rzeka"}
    replay.put(
        SITE,
        "/api/v1/series/columns",
        result(columns=[column, code], parts=[part]),
    )
    shown: list[FieldsDialog] = []
    monkeypatch.setattr(FieldsDialog, "exec", lambda each: shown.append(each))
    monkeypatch.setattr(FieldsDialog, "deleteLater", lambda _: None)
    series = with_series(opened(dock))
    until(lambda: not series.csv_fields.isHidden())

    series.csv_fields.click()
    until(lambda: shown)

    assert shown[0].rows == [
        ("H [cm]", "Stan wody", "cm"),
        ("H_flag", "Flaga\nmissing: brak wartości", ""),
        ("Pathname, part A", "Rzeka", ""),
    ]
    shown[0].show()
    settle()
    widths = [shown[0].table.columnWidth(number) for number in range(3)]
    assert widths[1] > 3 * widths[2]  # the meaning has the room, not the unit
    shown[0].hide()
    shown[0].copy_button.click()
    lines = QApplication.clipboard().text().splitlines()
    assert lines[2] == "H_flag\tFlaga; missing: brak wartości\t"
    # of exactly the file the same choice saves
    series.csv_button.click()
    until(lambda: asked(replay, "/api/v1/series/export"))
    (described,) = asked(replay, "/api/v1/series/columns")
    (saved,) = asked(replay, "/api/v1/series/export")
    assert urlsplit(described.path).query == urlsplit(saved.path).query

    series.dss_fields.click()
    until(lambda: len(shown) == 2)
    told = parse_qs(urlsplit(asked(replay, "/api/v1/series/columns")[1].path).query)
    assert (told["form"], told["program"]) == (["dss"], ["ras"])
    assert told["stage"] == ["elevation"]


def test_a_server_without_descriptions_offers_none(module: ObserwatorModule) -> None:
    series = with_series(module)

    assert series.csv_fields.isHidden()
    assert series.dss_fields.isHidden()


def test_a_table_for_hec_is_copied_as_the_server_wrote_it(
    module: ObserwatorModule, replay: Replay
) -> None:
    series = with_series(module)
    assert not series.hec.isHidden()
    assert not series.zone.isEnabled()  # a day is the source's in every zone
    for edit, day in ((series.start, 1), (series.end, 8)):
        edit.setDate(edit.date().fromString(f"2024-09-{day:02d}", "yyyy-MM-dd"))
    series.hec_button.click()
    until(lambda: "Copied" in series.hec_text.text())

    recorded = json.loads((RECORDED / "hec-ras.json").read_bytes())["result"]
    copied = QApplication.clipboard().text().splitlines()
    assert copied == recorded["table"].splitlines()
    text = series.hec_text.text()
    columns = "STAGE [m a.s.l., EVRF2007], FLOW [m3/s]"
    for told in ("HEC-RAS", columns, "Rows: 8", "01Sep2024 2400", "PER-AVER"):
        assert told in text
    (hec,) = asked(replay, "/api/v1/series/hec")
    assert "tz=" not in hec.path
    assert "stage=elevation" in hec.path  # what the panel shows, not what is left out
    assert "281.617 m a.s.l." in text


def test_a_program_says_what_its_form_is(module: ObserwatorModule) -> None:
    series = with_series(module)
    assert "side by side" in series.program_text.text()
    assert series.info_text.isHidden()
    series.info_button.click()
    assert not series.info_text.isHidden()
    assert "2400 of the same day" in series.info_text.text()

    series.program.setCurrentIndex(series.program.findData("hms"))

    assert "one column" in series.program_text.text()
    assert "00:00 of the next day" in series.info_text.text()


@pytest.mark.parametrize(
    ("zero", "chosen", "offered", "told"),
    [
        (
            {"gauge_zero_m": 297.158, "gauge_zero_datum": "EVRF2007"},
            "elevation",
            "elevation [m a.s.l., EVRF2007]",
            "Gauge zero: 297.158 m a.s.l., EVRF2007",
        ),
        (
            {"gauge_zero_m": 0},
            "elevation",
            "elevation [m a.s.l., unknown height system]",
            "Gauge zero: 0 m a.s.l., unknown height system",
        ),
        (
            {"gauge_zero_m": None},
            "gauge",
            "above the gauge zero [m]",
            "No elevation: the source gives no gauge zero.",
        ),
    ],
)
def test_the_stage_for_hec_follows_the_gauge_zero(
    module: ObserwatorModule,
    zero: dict[str, Any],
    chosen: str,
    offered: str,
    told: str,
) -> None:
    series = series_of(module)
    series.stage.addItem("of another station", "other")
    station = Station(RABA, "IMGW", None, {"kind": "hydro", "datasets": "", **zero})

    series.set_station(station)

    assert series.stage.currentData() == chosen
    assert series.stage.currentText() == offered
    assert series.zero_text.text() == told
    assert series.stage.count() == 2
    elevation = series.stage.model().item(series.stage.findData("elevation"))
    assert elevation.isEnabled() is (zero["gauge_zero_m"] is not None)


def shown_rows(series: SeriesSection, start: str, end: str) -> list[list[str]]:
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
    series = series_of(module)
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


def with_hours(module: ObserwatorModule) -> SeriesSection:
    """Choose Špindlerův Mlýn and its hourly values."""
    pick(module, SPINDLER)
    series = series_of(module)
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
    until(lambda: len(module._all()) == 13)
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
    series = series_of(module)
    until(lambda: series.dataset.count() == 2)

    series.dataset.setCurrentIndex(1)
    until(lambda: "No hourly values" in series.status.text())

    assert not series.show_button.isEnabled()


def test_a_closed_station_opens_on_the_year_of_its_last_value(
    module: ObserwatorModule, replay: Replay
) -> None:
    card = json.loads((RECORDED / "card-imgw-hydro.json").read_bytes())
    for held in card["result"]["datasets"][0]["variables"].values():
        held["last"] = "1995-06-30"
    replay.put(SITE, f"/api/v1/stations/read?station={RABA}", json.dumps(card))

    series = with_series(module)

    days = [edit.date().toString("yyyy-MM-dd") for edit in (series.start, series.end)]
    assert days == ["1994-11-01", "1995-10-31"]


def test_hec_hms_is_asked_for_one_variable_only(
    module: ObserwatorModule, replay: Replay
) -> None:
    series = with_series(module)
    series.program.setCurrentText("HEC-HMS")
    series.hec_button.click()

    assert "one table at a time" in series.hec_text.text()
    settle()
    assert not asked(replay, "/api/v1/series/hec")


def test_a_refused_table_leaves_the_clipboard_alone(
    module: ObserwatorModule,
) -> None:
    QApplication.clipboard().setText("before")
    series = with_series(module)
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
    whole(module)

    module.stations.clear()
    assert module.live.isHidden()
    series = with_series(module)
    settle()
    assert len(module.card.cards) == 3
    assert series.hec.isHidden()
    assert not asked(replay, "/api/v1/current/read")


def add(module: ObserwatorModule, key: str) -> QgsVectorLayer:
    """Check a layer in the list and add it to the map."""
    until(lambda: module.layers.items())
    tick(module.layers, [key])
    until(lambda: QgsProject.instance().mapLayers() or module.status.text())
    assert module.status.text() == ""
    (layer,) = QgsProject.instance().mapLayers().values()
    assert isinstance(layer, QgsVectorLayer)
    return layer


def test_a_layer_is_qgiss_own_with_the_lines_of_its_data(
    module: ObserwatorModule, replay: Replay
) -> None:
    layer = add(module, "stations-imgw/hydro")

    assert layer.providerType() == "OAPIF"
    found = {each["station_code"]: each["kind"] for each in layer.getFeatures()}
    assert RABA in found
    assert set(found.values()) == {"hydro"}
    assert "Badawczy" in layer.serverProperties().attribution()
    assert any("Badawczy" in line for line in layer.metadata().rights())
    assert layer.metadata().licenses()  # from the collection's own link
    assert layer.autoRefreshMode() == Qgis.AutoRefreshMode.Disabled
    data = [each for each in replay.asked() if "/ogcapi/collections" in each.path]
    assert {each.host for each in data} == {FRONT}


def test_a_server_that_takes_a_kind_is_asked_for_that_kind_alone(
    module: ObserwatorModule, replay: Replay
) -> None:
    definition = json.loads((RECORDED / "ogc-api.json").read_bytes())
    items = "/collections/stations-imgw/items"
    by_kind = {
        "name": "kind",
        "in": "query",
        "style": "form",
        "explode": False,
        "schema": {"type": "string", "enum": list(KINDS)},
    }
    definition["paths"][items] = {"get": {"parameters": [by_kind]}}
    replay.put(SITE, "/ogcapi/api", json.dumps(definition))
    page = json.loads((RECORDED / "items-stations-imgw.json").read_bytes())
    gauges = [
        each for each in page["features"] if each["properties"]["kind"] == "hydro"
    ]
    page.update(features=gauges, numberReturned=len(gauges), numberMatched=len(gauges))
    path = f"/ogcapi{items}"
    replay.put(FRONT, f"{path}?limit=10000&kind=hydro", json.dumps(page))

    layer = add(module, "stations-imgw/hydro")
    before = len(replay.asked())
    found = {each["station_code"] for each in layer.getFeatures()}

    assert found == {each["properties"]["station_code"] for each in gauges}
    pages = [each.path for each in replay.asked()[before:] if path in each.path]
    assert pages == [f"{path}?limit=10000&kind=hydro"]


def with_key(dock: GoniecDock, address: str) -> ObserwatorModule:
    """Connect to an address with an authentication of QGIS's own."""
    manager = QgsApplication.authManager()
    manager.setMasterPassword("only-for-this-test", True)
    config = QgsAuthMethodConfig("APIHeader")
    config.setName("stations")
    config.setConfig("X-Example-Key", "example")
    manager.storeAuthenticationConfig(config)
    use(address, config.id())
    return opened(dock)


def test_a_private_fronts_key_goes_to_no_other_address_with_a_layer(
    dock: GoniecDock, replay: Replay
) -> None:
    module = with_key(dock, replay.url(FRONT, SERVER))

    tick(module.layers, ["stations-imgw/hydro"])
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

    layer = add(with_key(dock, replay.url(FRONT, SERVER)), "stations-imgw/hydro")

    assert list(layer.getFeatures())
    asked_for = [each for each in replay.asked() if "/ogcapi" in each.path]
    assert {each.headers.get("x-example-key") for each in asked_for} == {"example"}


def names(group: Any) -> list[Any]:
    """Return what a group of the layer tree holds, a group with what is in it."""
    return [
        each.name() if QgsLayerTree.isLayer(each) else (each.name(), names(each))
        for each in group.children()
    ]


def in_project() -> list[Any]:
    return names(QgsProject.instance().layerTreeRoot())


def test_the_layers_go_into_groups_by_country_each_once(
    module: ObserwatorModule,
) -> None:
    keys = [f"stations-{of}/{kind}" for of in ("imgw", "chmu") for kind in KINDS[:2]]
    until(lambda: len(module.layers.items()) == 4)
    for key in (keys[1], keys[3], keys[0], keys[2]):
        tick(module.layers, [key])
        until(lambda: not module._coming)
    both = ["Hydrological", "Meteorological"]
    groups = [("Obserwator", [("Czechia", both), ("Poland", both)])]
    assert in_project() == groups

    tick(module.layers, keys)
    until(module.status.text)
    settle()
    assert "already" in module.status.text()
    assert in_project() == groups

    # the person's own order and names stay, also as another layer comes
    root = QgsProject.instance().layerTreeRoot()
    poland = root.children()[0].children()[1]
    poland.setName("Mine")
    root.insertChildNode(0, poland.clone())
    poland.parent().removeChildNode(poland)
    module.live.setChecked(True)
    until(lambda: "Hydrological, live" in str(in_project()))
    assert in_project() == [
        ("Mine", both),
        ("Obserwator", [("Czechia", ["Hydrological, live", *both])]),
    ]


def with_live_layer(module: ObserwatorModule) -> QgsVectorLayer:
    module.live.setChecked(True)
    until(lambda: QgsProject.instance().mapLayers())
    (layer,) = QgsProject.instance().mapLayers().values()
    assert isinstance(layer, QgsVectorLayer)
    return layer


def test_a_live_layer_waits_for_a_server_that_still_reads_its_data(
    module: ObserwatorModule, replay: Replay
) -> None:
    served = (RECORDED / "items-latest-chmu-hydro.json").read_bytes()
    replay.put(FRONT, LATEST, "{}", 503, {"Retry-After": "1"})
    module.live.setChecked(True)
    until(lambda: "not ready yet" in module.status.text())
    assert not QgsProject.instance().mapLayers()

    replay.put(FRONT, LATEST, served)
    until(lambda: QgsProject.instance().mapLayers())
    assert "not ready yet" not in module.status.text()
    assert len(asked(replay, LATEST)) > 1


def test_a_live_layer_reads_its_data_again_only_where_it_is_drawn(
    module: ObserwatorModule, window: Window, replay: Replay
) -> None:
    layer = with_live_layer(module)

    def level() -> float:
        found = [f["H"] for f in layer.getFeatures() if f["station_code"] == SPINDLER]
        return float(found[0])

    assert level() == 101
    assert layer.autoRefreshMode() == Qgis.AutoRefreshMode.ReloadData
    assert 600_000 <= layer.autoRefreshInterval() < 660_000
    assert "operacyjne" in layer.metadata().abstract()

    changed = json.loads((RECORDED / "items-latest-chmu-hydro.json").read_bytes())
    changed["features"][0]["properties"]["H"] = 140.0
    replay.put(FRONT, LATEST, json.dumps(changed), headers={"ETag": '"new"'})
    layer.setAutoRefreshInterval(100)
    before = len(asked(replay, LATEST))
    settle(1)
    assert len(asked(replay, LATEST)) == before  # nothing shows the layer

    until(lambda: level() == 140)


def test_live_off_takes_its_layers_away_but_not_a_persons_own(
    module: ObserwatorModule, replay: Replay
) -> None:
    with_live_layer(module)
    module.live.setChecked(False)
    assert in_project() == []
    assert not QgsProject.instance().mapLayers()

    layer = with_live_layer(module)
    layer.renderer().updateCategoryLabel(0, "mine")
    module.live.setChecked(False)
    assert list(QgsProject.instance().mapLayers().values()) == [layer]
    assert layer.autoRefreshMode() == Qgis.AutoRefreshMode.Disabled
    assert layer.name() in module.status.text()

    module.live.setChecked(True)
    settle()
    assert list(QgsProject.instance().mapLayers().values()) == [layer]
    assert layer.autoRefreshMode() == Qgis.AutoRefreshMode.ReloadData


def test_live_is_kept_with_the_project_and_a_new_one_starts_without(
    module: ObserwatorModule, tmp_path: Path, replay: Replay
) -> None:
    project = QgsProject.instance()
    with_live_layer(module)
    assert project.write(str(tmp_path / "live.qgs"))

    project.clear()
    assert not module.live.isChecked()

    assert project.read(str(tmp_path / "live.qgs"))
    assert module.live.isChecked()
    settle()
    (layer,) = project.mapLayers().values()
    module.live.setChecked(False)  # a reopened layer with Goniec's style is still its
    assert not project.mapLayers()


def context_of(layer: QgsVectorLayer, feature: Any) -> QgsExpressionContext:
    scopes = QgsExpressionContextUtils.globalProjectLayerScopes(layer)
    context = QgsExpressionContext(scopes)
    context.setFeature(feature)
    context.setFields(layer.fields())
    return context


def class_of(layer: QgsVectorLayer, feature: Any) -> str:
    """Return the text of the legend a feature is drawn under."""
    renderer = layer.renderer()
    expression = QgsExpression(renderer.classAttribute())
    value = expression.evaluate(context_of(layer, feature))
    assert not expression.hasEvalError(), expression.evalErrorString()
    return str(renderer.categories()[renderer.categoryIndexForValue(value)].label())


def evaluated(layer: QgsVectorLayer, template: str, feature: Any) -> str:
    context = context_of(layer, feature)
    return str(QgsExpression.replaceExpressionText(template, context))


def test_a_station_has_the_symbol_the_names_and_the_tip_of_the_page(
    module: ObserwatorModule,
) -> None:
    layer = add(module, "stations-imgw/hydro")
    found = {feature["station_code"]: feature for feature in layer.getFeatures()}
    raba = found[RABA]

    assert class_of(layer, raba) == "with measurements"
    raba.setAttribute("active", False)
    raba.setAttribute("datasets", "")
    assert class_of(layer, raba) == "closed, in the catalog only"
    tip = evaluated(layer, layer.mapTipTemplate(), raba)
    assert "Raba" in tip
    assert "hydrological" in tip
    assert "[%" not in tip
    aliases = [layer.attributeAlias(n) for n in range(len(layer.fields()))]
    assert "River or lake" in aliases
    assert not [alias for alias in aliases if alias in layer.fields().names()]


def test_a_servers_text_is_no_html_and_no_expression_in_a_layer(qgis_app: Any) -> None:
    evil = "<img src=x>"
    values = {
        "name": evil,
        "station_code": evil,
        "provider": evil,
        "kind": "meteo",
        "first_year": "1950",
        "last_year": evil,
        "H": "12",
        "H_unit": evil,
        "H_time": "2026-12-30T10:00:00Z",
        f"y{evil}": "13",  # without a unit its expression fails
        f"y{evil}_time": "2026-12-30T10:00:00Z",
        f"z %]{evil}": "14",
        f"z %]{evil}_time": "2026-12-30T10:00:00Z",
    }
    layer = QgsVectorLayer("Point", "", "memory")
    text = QMetaType.Type.QString
    layer.dataProvider().addAttributes([QgsField(name, text) for name in values])
    layer.updateFields()
    feature = QgsFeature(layer.fields())
    feature.setAttributes(list(values.values()))
    collection = Collection("stations-imgw", "", "IMGW", None)
    offer = Offer(collection, "hydro' OR '1'='1", "PL", False)
    said = {"H": Definition("", "x\\' %][% \"name\" %][% 'y")}

    tip = evaluated(layer, _tip(offer, list(values), said), feature)

    assert "<img" not in tip
    assert "[% coalesce" not in tip
    assert "<b>12 &lt;img" in tip
    only = QgsExpression(QgsDataSourceUri(layer_uri(offer, "")).param("filter"))
    assert only.evaluate(context_of(layer, feature)) == 0
    assert not only.hasEvalError()


def columns(layer: QgsVectorLayer) -> list[str]:
    """Return the names the attribute table shows, in its order."""
    fields = layer.fields()
    return [
        layer.attributeDisplayName(fields.lookupField(each.name))
        for each in layer.attributeTableConfig().columns()
        if each.name and not each.hidden
    ]


def displayed(layer: QgsVectorLayer, feature: Any, name: str) -> str:
    """Return a value as QGIS shows it in the attribute table and a form."""
    index = layer.fields().lookupField(name)
    setup = layer.editorWidgetSetup(index)
    formatter = QgsApplication.fieldFormatterRegistry().fieldFormatter(setup.type())
    value = feature.attribute(name)
    text = formatter.representValue(layer, index, setup.config(), None, value)
    return str(text)


def test_the_thresholds_of_a_gauge_are_columns_with_a_unit(
    module: ObserwatorModule, tmp_path: Path
) -> None:
    layer = add(module, "stations-chmu/hydro")

    def check(layer: QgsVectorLayer) -> None:
        shown = columns(layer)
        at = shown.index("Threshold of flood degree 1 (vigilance): H [cm]")
        assert shown[at + 1] == "Threshold of flood degree 2 (readiness): H [cm]"
        assert "50-year flood: Q [m³/s]" in shown
        # neither the text it came as, nor what no station of the layer has
        assert not {"Thresholds", "Elevation [m a.s.l.]", "Profiles"} & set(shown)
        found = {each["station_code"]: each for each in layer.getFeatures()}
        gauge = found[SPINDLER]
        assert gauge["threshold_h_spa1_cm"] == 120
        assert gauge["threshold_q_drought_m3_per_s"] == 0.215
        assert displayed(layer, gauge, "threshold_quantity") == "water level"
        assert displayed(layer, gauge, "active") == "yes"
        assert displayed(layer, gauge, "kind") == "hydrological"
        assert displayed(layer, gauge, "provider") == "ČHMÚ"
        empty = found["0-203-1-900002"]["threshold_h_spa1_cm"]
        assert empty is None or empty.isNull()
        raw = layer.fields().lookupField("thresholds")
        assert layer.editorWidgetSetup(raw).type() == "Hidden"

    check(layer)
    # the project keeps them, with nothing of Goniec at work
    path = str(tmp_path / "saved.qgz")
    assert QgsProject.instance().write(path)
    reopened = QgsProject()
    assert reopened.read(path)
    (again,) = reopened.mapLayers().values()
    check(again)
    options = QgsVectorFileWriter.SaveVectorOptions()
    options.driverName = "CSV"
    file = str(tmp_path / "stations.csv")
    QgsVectorFileWriter.writeAsVectorFormatV3(
        again, file, QgsCoordinateTransformContext(), options
    )
    header, *_ = Path(file).read_text("utf-8").splitlines()
    assert "threshold_h_spa1_cm" in header


@pytest.mark.parametrize(
    ("group", "held", "name", "column", "text"),
    [
        (
            "hydrogeology",
            {"screen_top_m": 4.5},
            "screen_top_m",
            "Top of the aquifer [m below ground]",
            "4.5",
        ),
        (
            "hydrogeology",
            {"automatic": False},
            "automatic",
            "Automatic measurement",
            "no",
        ),
        (
            "hydrogeology",
            {"jcwpd": 1099},
            "jcwpd",
            "Groundwater body (JCWPd)",
            "1099",
        ),
        (
            "platform",
            {"types": "AD MO"},
            "platform_types",
            "Type of platform",
            "ADCP current profiler, buoy or moored station",
        ),
        (
            "platform",
            {"last_observation": "2026-12-07T11:35:07Z"},
            "last_observation",
            "Last observation [UTC]",
            "2026-12-07 11:35",
        ),
        (
            "platform",
            {"levels": {"T": "0 5", "new'one": "1"}},
            "depths_m",
            "Depths of the measurements [m]",
            "Water temperature: 0, 5; new'one: 1",
        ),
        (
            "fmi",
            {"networks": {"121": "Automaattinen sääasema", "124": "Sadeasema"}},
            "networks",
            "Networks, as the provider names them",
            "Automaattinen sääasema; Sadeasema",
        ),
        (
            "syke",
            {"height_systems": {"N2000": 13146}},
            "gauge_zero_n2000_cm",
            "Gauge zero in N2000 [cm]",
            "13146",
        ),
        (
            "syke",
            {"quantities": "W Q"},
            "quantities",
            "Quantities measured",
            "water level, discharge",
        ),
        (
            "smhi",
            {"first": "1945-01-01"},
            "provider_first_day",
            "First day, as the provider has it",
            "1945-01-01",
        ),
    ],
)
def test_a_fact_of_a_providers_own_group_is_a_column_in_words(
    qgis_app: QgsApplication,
    group: str,
    held: dict[str, Any],
    name: str,
    column: str,
    text: str,
) -> None:
    layer = QgsVectorLayer(
        f"Point?field=station_code:string&field={group}:string", "", "memory"
    )
    stations = [
        Station("1", "X", None, {"station_code": "1", group: json.dumps(held)}),
        Station("2", "X", None, {"station_code": "2", group: None}),
    ]
    for each in stations:
        feature = QgsFeature(layer.fields())
        for key, value in each.properties.items():
            feature.setAttribute(key, value)
        layer.dataProvider().addFeature(feature)

    set_fields(layer, stations, Registry(), is_latest=False)

    assert columns(layer) == ["Code", column]
    first, second = layer.getFeatures()
    shown = displayed(layer, first, name)
    assert shown.replace("\u00a0", "").replace(",", "") == text.replace(",", "")
    assert displayed(layer, second, name) in ("", "NULL")


def test_the_facts_a_server_gives_flat_are_not_there_twice(
    qgis_app: QgsApplication,
) -> None:
    properties = {
        "station_code": "1",
        "platform": json.dumps({"types": "MO", "levels": {"T": "0 5"}}),
        "platform_types": "MO",
        "depths_m": "T: 0 5; salinity: 0",
        "sea_level_datum": "NAP",
        "sea_level_vertical_crs": "EPSG:5709",
        "absolute_max_level_dates": "2024-09-15, 2024-09-16",
        "absolute_max_level_first_day": "2024-09-15",
    }
    fields = "&".join(f"field={name}:string" for name in properties)
    layer = QgsVectorLayer(f"Point?{fields}", "", "memory")
    feature = QgsFeature(layer.fields())
    feature.setAttributes(list(properties.values()))
    layer.dataProvider().addFeature(feature)
    station = Station("1", "X", None, properties)

    set_fields(layer, [station], Registry(), is_latest=False)

    assert columns(layer) == [
        "Code",
        "Type of platform",
        "Depths of the measurements [m]",
        "Datum of the sea level",
        "Highest level, first day",
    ]
    (found,) = layer.getFeatures()
    words = "Water temperature: 0 5; salinity: 0"
    assert displayed(layer, found, "depths_in_words") == words
    assert described(station, Registry()) == [
        ("Type of platform", "buoy or moored station"),
        ("Depths of the measurements [m]", "Water temperature: 0, 5; salinity: 0"),
        ("Datum of the sea level", "NAP"),
        ("Highest level, date", "2024-09-15, 2024-09-16"),
    ]


def test_a_variable_is_named_as_on_the_page(qgis_app: QgsApplication) -> None:
    definitions = {
        "wind_speed": Definition("Wind speed", "wind speed"),
        "H": Definition("Water level: its height above the gauge zero"),
        "wind_gust": Definition("Wind gust: the highest speed"),
    }

    # the server's label also where the plugin has words of its own
    assert variable_words("wind_speed", definitions) == "Wind speed"
    assert variable_text("wind_speed", definitions) == "wind_speed — wind speed"
    # a server without labels
    assert variable_text("H", definitions) == "H — water level"
    assert variable_text("wind_gust", definitions) == "wind_gust — wind gust"
    assert variable_text("new", definitions) == "new"


def test_numbers_that_qgis_took_for_text_are_numbers(qgis_app: QgsApplication) -> None:
    # as QGIS makes the field where its first features have no value
    fields = "field=threshold_h_spa1_cm:string&field=H:string&field=H_unit:string"
    layer = QgsVectorLayer(f"Point?{fields}", "", "memory")
    stations = []
    for level in (None, 100.0, 90.0):
        feature = QgsFeature(layer.fields())
        feature.setAttributes([None if level is None else str(level), "7.5", "cm"])
        layer.dataProvider().addFeature(feature)
        served = {"threshold_h_spa1_cm": level, "H": 7.5, "H_unit": "cm"}
        stations.append(Station("1", "X", None, served))
    definitions = {"H": Definition("Water level: its height", "water level")}

    set_fields(layer, stations, Registry(definitions), is_latest=False)

    assert columns(layer) == [
        "Threshold of flood degree 1 (vigilance): H [cm]",
        "H — water level [cm]",
    ]
    empty, *levels = (each["threshold_h_spa1_cm_given"] for each in layer.getFeatures())
    assert levels == [100.0, 90.0]
    assert empty is None or empty.isNull()


def test_a_zero_of_a_flat_fact_stays_and_a_missing_one_does_not(
    qgis_app: QgsApplication,
) -> None:
    # as QGIS's cache of features has them: 0 and false also where there is none
    kinds = {
        "syke": "string",
        "gauge_zero_n60_cm": "integer",
        "hydrogeology": "string",
        "automatic": "boolean",
        "last_observation": "datetime",
    }
    fields = "&".join(f"field={name}:{kind}" for name, kind in kinds.items())
    layer = QgsVectorLayer(f"Point?{fields}", "", "memory")
    served = [
        {
            "syke": json.dumps({"height_systems": {"N60": zero}}),
            "gauge_zero_n60_cm": zero,
            "hydrogeology": json.dumps({"automatic": is_automatic}),
            "automatic": is_automatic,
            "last_observation": "2026-12-07T11:35:07Z",
        }
        for zero, is_automatic in ((0, False), (None, None), (12, True))
    ]
    for each in served:
        feature = QgsFeature(layer.fields())
        feature.setAttributes(
            [
                each["syke"],
                each["gauge_zero_n60_cm"] or 0,
                each["hydrogeology"],
                bool(each["automatic"]),
                QDateTime.currentDateTime(),
            ]
        )
        layer.dataProvider().addFeature(feature)

    stations = [Station("1", "X", None, each) for each in served]
    set_fields(layer, stations, Registry(), is_latest=False)

    assert columns(layer) == [
        "Gauge zero in N60 [cm]",
        "Automatic measurement",
        "Last observation, local time",
    ]
    zeros = [
        displayed(layer, each, "gauge_zero_n60_cm_given")
        for each in layer.getFeatures()
    ]
    flags = [displayed(layer, each, "automatic_given") for each in layer.getFeatures()]
    assert (zeros[0], zeros[1] in ("", "NULL"), zeros[2]) == ("0", True, "12")
    assert flags == ["no", "", "yes"]


def test_the_unit_of_a_reading_is_in_the_name_of_its_column(
    module: ObserwatorModule,
) -> None:
    layer = with_live_layer(module)
    shown = columns(layer)

    assert "H — water level [cm]" in shown
    assert "H — water level: local time" in shown
    assert "H — water level: unit" not in shown
    feature = next(layer.getFeatures())
    assert displayed(layer, feature, "tier") == "operational, unverified"


@pytest.mark.parametrize(
    ("properties", "key"),
    [
        ({"P": 3.2, "P_time": {"minutes": 5}}, "heavy"),
        ({"P": 0.1, "P_time": {"minutes": 5}}, "some"),
        ({"P": 0.0, "P_time": {"minutes": 5}}, "none"),
        ({"P": 0.1, "P_time": {"hours": 27}}, "no-data"),
        ({"P": None, "P_time": {"minutes": 5}}, "no-data"),
        # the server's own class, where it gives one
        ({"P": 0.1, "precipitation_class": "high-precip"}, "heavy"),
        ({"P": 0.1, "precipitation_class": "no-precip-data"}, "no-data"),
        ({"P": 0.1, "precipitation_class": None}, "no-data"),
    ],
)
def test_the_class_of_rain_is_the_servers_where_it_gives_one(
    qgis_app: QgsApplication, properties: dict[str, Any], key: str
) -> None:
    fields = "field=P:double&field=P_time:datetime&field=precipitation_class:string"
    layer = QgsVectorLayer(f"Point?{fields}", "", "memory")
    feature = QgsFeature(layer.fields())
    for name, value in properties.items():
        if name == "P_time":
            ago = int(timedelta(**value).total_seconds())
            value = QDateTime.currentDateTime().addSecs(-ago)
        feature.setAttribute(name, value)

    expression = QgsExpression(_rain_class(list(properties)))

    assert expression.evaluate(context_of(layer, feature)) == key
    assert not expression.hasEvalError()


def test_a_station_without_years_has_none_from_qgiss_cache_either(
    dock: GoniecDock, replay: Replay
) -> None:
    served = json.loads((RECORDED / "items-stations-chmu.json").read_bytes())
    for each in served["features"]:
        has = each["id"] == SPINDLER
        each["properties"].update(first_year=1950 if has else None, datasets="")
        each["properties"].update(last_year=2025 if has else None)
    replay.put(FRONT, "/ogcapi/collections/stations-chmu/items", json.dumps(served))
    layer = add(opened(dock), "stations-chmu/hydro")

    for _ in range(2):  # from the server, then from the cache
        found = {each["station_code"]: each for each in layer.getFeatures()}
    bare = found["0-203-1-900002"]
    assert found[SPINDLER]["first_year_given"] == 1950
    assert displayed(layer, bare, "first_year_given") in ("", "NULL")
    assert class_of(layer, bare) == "closed, in the catalog only"
    assert "series" not in evaluated(layer, layer.mapTipTemplate(), bare)


def moments_ago(**ago: float) -> str:
    moment = datetime.now(timezone.utc) - timedelta(**ago)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_a_live_layer_tells_how_old_a_value_is(
    module: ObserwatorModule, replay: Replay
) -> None:
    served = json.loads((RECORDED / "items-latest-chmu-hydro.json").read_bytes())
    fresh, older = (each["properties"] for each in served["features"])
    fresh.update(H=101.0, H_unit="cm", H_time=moments_ago(minutes=20.2), Q=None)
    older.update(H=52.5, H_unit="cm", H_time=moments_ago(hours=5.5), Q=None)
    replay.put(FRONT, LATEST, json.dumps(served))
    layer = with_live_layer(module)
    first, second = sorted(layer.getFeatures(), key=lambda each: -each["H"])

    assert class_of(layer, first) == "measured in the last 2 hours"
    assert class_of(layer, second) == "measured in the last 26 hours"
    assert "20 min ago" in evaluated(layer, layer.mapTipTemplate(), first)
    assert "5 h ago" in evaluated(layer, layer.mapTipTemplate(), second)
    first.setAttribute("H_time", QDateTime.currentDateTime().addDays(-3))
    assert class_of(layer, first) == "no current measurement"
    assert "not current: 3 d ago" in evaluated(layer, layer.mapTipTemplate(), first)
    first.setAttribute("H_time", QDateTime.currentDateTime().addSecs(-30 * 3600))
    assert "not current: 1 d ago" in evaluated(layer, layer.mapTipTemplate(), first)

    def label() -> str:
        expression = layer.labeling().settings().fieldName
        return evaluated(layer, f"[%{expression}%]", second)

    assert "\n52.5 cm · " in label()
    module.live.setChecked(False)
    add(module, "stations-chmu/hydro")
    module.live.setChecked(True)
    until(lambda: len(QgsProject.instance().mapLayers()) == 2)
    (layer,) = (
        each
        for each in QgsProject.instance().mapLayers().values()
        if "live" in each.name()
    )
    assert label().startswith("52.5 cm · ")  # the other layer has the names


def test_a_live_layer_has_the_water_states_where_the_server_gives_them(
    module: ObserwatorModule, replay: Replay
) -> None:
    served = json.loads((RECORDED / "items-latest-chmu-hydro.json").read_bytes())
    for each in served["features"]:
        each["properties"]["water_state"] = "lowOutdated"
    replay.put(FRONT, LATEST, json.dumps(served))
    layer = with_live_layer(module)
    feature = next(layer.getFeatures())

    zone = "Zone of low levels (of the last 26 hours)"
    assert class_of(layer, feature) == zone
    assert displayed(layer, feature, "water_state") == zone
    feature.setAttribute("water_state", "something new")
    assert class_of(layer, feature) == "No characteristic levels"
    feature.setAttribute("water_state", None)
    assert class_of(layer, feature) == "No data of the water state"


def test_a_click_on_the_map_chooses_the_nearest_station(
    dock: GoniecDock, module: ObserwatorModule, window: Window
) -> None:
    canvas = window.canvas
    window.window.setCentralWidget(canvas)
    window.window.resize(600, 600)
    window.window.show()
    settle()
    canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:2180"))
    pick(module, RABA)
    module.card.center_button.click()
    center = canvas.center()
    half = 20_000
    canvas.setExtent(
        QgsRectangle(
            center.x() - half, center.y() - half, center.x() + half, center.y() + half
        )
    )
    pick(module, SPINDLER)

    module.stations.search.setText("spindl")  # a search without the station clicked
    former = QgsMapToolPan(canvas)
    canvas.setMapTool(former)
    module.stations.pick_button.setChecked(True)
    assert canvas.mapTool() is module._tool
    module._tool.canvasClicked.emit(
        QgsPointXY(center.x() + 100, center.y() - 100), Qt.MouseButton.LeftButton
    )
    assert module.card.station is not None
    assert module.card.station.code == RABA
    row = module.stations.list.currentIndex().row()
    assert module.stations.model.stations[row].code == RABA
    assert module.card.river.text() == "Raba"

    module._tool.canvasClicked.emit(QgsPointXY(1e12, 1e12), Qt.MouseButton.LeftButton)
    assert module.card.station.code == RABA  # no place on Earth, and no failure

    module.stations.pick_button.setChecked(False)
    assert canvas.mapTool() is former
    module.stations.pick_button.setChecked(True)
    canvas.setMapTool(former)  # another tool of QGIS
    assert not module.stations.pick_button.isChecked()
    assert canvas.mapTool() is former
    module.stations.pick_button.setChecked(True)
    dock.disconnect_server()
    assert canvas.mapTool() is former


def test_the_map_is_not_asked_for_on_qgiss_start_page(
    module: ObserwatorModule, window: Window
) -> None:
    window.window.setCentralWidget(window.canvas)
    window.window.show()
    window.canvas.hide()  # as QGIS 3 has it, a page in place of the map
    pick(module, RABA)
    module.stations.pick_button.setChecked(True)
    assert "start page" in module.status.text()
    assert not module.stations.pick_button.isChecked()

    window.canvas.show()
    module.card.center_button.click()
    assert module.status.text() == ""
    page = QLabel("start page", window.window)  # as QGIS 4 has it, over the map
    page.setGeometry(window.window.rect())
    page.show()
    module.card.center_button.click()
    assert "start page" in module.status.text()

    page.hide()
    module.card.center_button.click()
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
    until(lambda: len(again._all()) == 13)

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
    assert not module.layers.items()
