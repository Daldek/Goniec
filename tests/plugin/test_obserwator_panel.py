"""Obserwator's module in QGIS against recorded answers of a front and its one point."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from in_qgis import FIXTURES, Window, settle, until
from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsNetworkAccessManager,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)
from qgis.gui import QgsMapToolPan
from qgis.PyQt.QtCore import QCoreApplication, Qt
from qgis.PyQt.QtWidgets import QApplication, QFileDialog
from replay import Asked, Replay

from goniec.obserwator.panel import ObserwatorModule
from goniec.shell import connections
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
    panel = GoniecDock(window, [ObserwatorModule])
    yield panel
    panel.disconnect_server()
    panel.deleteLater()
    QgsProject.instance().clear()
    QApplication.clipboard().clear()


def opened(dock: GoniecDock) -> ObserwatorModule:
    """Connect and wait for the stations of both providers and the registry."""
    dock.connect_server()
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: module.count.text() == "13 of 13" and module._datasets)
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
    assert collections == [
        "/ogcapi/collections",
        "/ogcapi/collections/stations-imgw/items?limit=10000",
        "/ogcapi/collections/stations-chmu/items?limit=10000",
    ]
    assert {each.method for each in replay.asked()} == {"GET"}
    names = [each.name for each in module.model.stations]
    assert names == sorted(names, key=lambda name: names.index(name))
    assert "Špindlerův Mlýn" in names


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
        ["H", "101", "cm", "2026-11-23T12:30:00Z"],
        ["Q", "1.72961", "m3/s", "2026-11-23T12:30:00Z"],
    ]
    assert module.now_text.text() == "operational data, unverified"
    (current,) = asked(replay, "/api/v1/current/read")
    assert current.host == SITE
    assert "ČHMÚ" in dock.strip.text.text()


def test_a_refusal_is_told_in_the_servers_words(
    module: ObserwatorModule, replay: Replay
) -> None:
    station = next(
        each
        for each in module.model.stations
        if (each.kind, each.provider) == ("meteo", "CHMU")
    )
    refused = json.loads((RECORDED / "current-refused.json").read_bytes())
    replay.put(SITE, "/api/v1/current/read", json.dumps(refused), 403)

    pick(module, station.code)
    until(lambda: module.now_text.text() == refused["detail"])

    assert not module.now_table.rowCount()


def test_the_answer_for_a_station_left_behind_is_not_shown(
    module: ObserwatorModule,
) -> None:
    pick(module, SPINDLER)
    pick(module, RABA)
    until(lambda: module.series.show_button.isEnabled())
    settle()

    assert not module.now_table.rowCount()


def test_a_series_is_read_by_its_version_and_shown_as_served(
    module: ObserwatorModule, dock: GoniecDock, replay: Replay
) -> None:
    series = with_series(module).series
    series.show_button.click()
    until(series.table.rowCount)

    recorded = json.loads((RECORDED / "series-read.json").read_bytes())
    (read,) = asked(replay, "/api/v1/series/read")
    options = parse_qs(urlsplit(read.path).query)
    assert options["version"][0].startswith("series/versions/imgw_hydro_daily/")
    assert (options["start"], options["end"]) == (["2023-11-01"], ["2024-10-31"])
    header = [series.table.horizontalHeaderItem(n).text() for n in range(3)]
    assert header == ["Date", "H [cm]", "Q [m3/s]"]
    assert series.table.rowCount() == recorded["page"]["total"]
    assert ["2024-09-09", "", "5.25"] in cells(series.table)
    assert series.dataset.currentText() == "Dane hydrologiczne dobowe"
    assert "unverified" not in series.status.text()

    series.copy_button.click()
    lines = QApplication.clipboard().text().splitlines()
    assert lines[0] == "Date\tH [cm]\tQ [m3/s]"
    assert "2024-09-09\t\t5.25" in lines
    assert "Badawczy" not in QApplication.clipboard().text()
    assert "Badawczy" in dock.strip.text.text()


def test_more_of_a_long_series_follows_the_cursor(
    module: ObserwatorModule, replay: Replay
) -> None:
    whole = json.loads((RECORDED / "series-read.json").read_bytes())
    first = json.loads((RECORDED / "series-read-first-page.json").read_bytes())
    series = with_series(module).series
    path = "/api/v1/series/read"
    given = {
        "version": series._selection.version,  # type: ignore[union-attr]
        "station": RABA,
        "variables": "H%2CQ",
        "start": "2023-11-01",
        "end": "2024-10-31",
        "limit": "1000",
    }
    given["version"] = given["version"].replace("/", "%2F")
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
    for row in range(module.layers.count()):
        item = module.layers.item(row)
        if item.data(Qt.ItemDataRole.UserRole).id == collection:
            item.setCheckState(Qt.CheckState.Checked)
    module.add_button.click()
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
    assert {each.host for each in replay.asked() if "ogcapi" in each.path} == {FRONT}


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
    assert module.layers.count() == 0
