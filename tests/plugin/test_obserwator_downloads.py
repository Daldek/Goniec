"""The section „Download” of a station in QGIS: its files, whole or not at all."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import pytest
from in_qgis import FIXTURES, Window, settle, until
from qgis.PyQt.QtWidgets import QApplication, QFileDialog
from replay import Replay

from goniec.obserwator import words
from goniec.obserwator.answers import Station
from goniec.obserwator.downloads import Downloads
from goniec.obserwator.panel import ObserwatorModule
from goniec.obserwator.words import Registry, described
from goniec.shell import connections
from goniec.shell.connections import Connection
from goniec.shell.dock import GoniecDock
from goniec.shell.network import Network

FRONT = "latarnik.example.org"
SITE = "obserwator.example.org"
RECORDED = FIXTURES / "obserwator"
GAUGE = "149190310"
RAIN = "123750000"
HOURLY = "0-203-1-900001"
BYTES = b"PAR1\x00\xff\r\n\x80" * 40_000


def recorded(name: str) -> Any:
    return json.loads((RECORDED / name).read_bytes())


@pytest.fixture
def dock(replay: Replay, window: Window) -> Iterator[GoniecDock]:
    """A panel over Obserwator 3.20 behind a front that names a Hydrolog too."""
    document = json.loads((FIXTURES / "shell" / "front.json").read_bytes())
    service, front = document["services"]
    del service["terms"]
    service["version"] = "3.20.0"
    front["ogcapi"] = f"https://{FRONT}/ogcapi/"
    hydrolog = {"tool": "hydrolog", "gui": "https://hydrolog.example.org/"}
    document["services"].append({**front, **hydrolog, "ogcapi": None})
    replay.load(RECORDED)
    replay.put(FRONT, "/api/v1/server", json.dumps(document))
    address = replay.url(FRONT, "/api/v1/server")
    connections.keep([Connection("Front", address, "")], "Front")
    shown = GoniecDock(window, [ObserwatorModule], lambda: None)
    yield shown
    shown.disconnect_server()
    shown.deleteLater()
    QApplication.clipboard().clear()


@pytest.fixture
def module(dock: GoniecDock) -> ObserwatorModule:
    dock.connect_server()
    until(lambda: dock.modules)
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: len(module._all()) == 13 and module._datasets)
    until(lambda: module._definitions and module._providers)
    return module


def offered(module: ObserwatorModule, code: str, **changes: Any) -> Downloads:
    """Choose a station, unfold the section and wait for its files."""
    station = next(each for each in module._all() if each.code == code)
    properties = {**station.properties, **changes}
    module.choose(Station(code, station.provider, station.point, properties))
    assert module.card.series is not None
    files = module.card.series.files
    card = next(card for card in module.card.cards if card.title == "Download")
    if not card.fold.isChecked():
        card.fold.click()
    until(lambda: "Reading" not in files.status.text())
    told = files.results_status.text
    until(lambda: files.results.isHidden() or "Reading" not in told())
    return files


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Where each file goes, under the name suggested."""
    place = tmp_path / "saved"
    place.mkdir()

    def ask(parent: Any, title: str, path: str, *more: Any) -> tuple[str, str]:
        return str(place / Path(path).name), ""

    monkeypatch.setattr(QFileDialog, "getSaveFileName", ask)
    return place


def saved(folder: Path) -> dict[str, bytes]:
    return {each.name: each.read_bytes() for each in folder.iterdir()}


def asked(replay: Replay, path: str) -> list[dict[str, str]]:
    """Return the options of each request for a command."""
    found = [urlsplit(each.path) for each in replay.asked()]
    return [dict(parse_qsl(url.query)) for url in found if url.path == path]


@pytest.mark.parametrize(
    ("code", "key"),
    [(GAUGE, "pl.imgw.hydro_daily"), (RAIN, "pl.imgw.meteo_precip_daily")],
)
def test_a_whole_series_is_saved_in_each_format_as_the_server_sent_it(
    module: ObserwatorModule, replay: Replay, folder: Path, code: str, key: str
) -> None:
    replay.put(SITE, "/api/v1/series/export", BYTES)
    files = offered(module, code).series_files

    for number in range(3):
        files.format.choose(number)
        files.save.click()
        until(lambda: files.transfer.cancel.isHidden())

    names = {f"obserwator_series_{key}_{code}.{e}" for e in ("csv", "json", "parquet")}
    assert saved(folder) == dict.fromkeys(names, BYTES)
    whole = {"dataset": key, "station": code}  # no variables and no days
    assert asked(replay, "/api/v1/series/export") == [
        {**whole, "year_type": "both", "format": "csv"},
        {**whole, "format": "json"},  # without the year it is another schema
        {**whole, "year_type": "both", "format": "parquet"},
    ]


def test_every_series_of_a_station_is_offered_with_its_version_and_licence(
    module: ObserwatorModule,
) -> None:
    files = offered(module, HOURLY)

    assert files.dataset.count() == 2
    assert files.version.text() == "Series version: 2026-05-21_4517668a"
    files.dataset.setCurrentIndex(1)
    assert "2026-07/2026-11-23_eb221b9a" in files.version.text()
    assert files.series_files.name.text().startswith(
        "obserwator_series_cz.chmu.hydro_subdaily_0-203-1-900001"
    )
    assert "Licence CC BY 4.0</a>" in files.licence.text()
    assert not files.handoff.isHidden()

    files = offered(module, GAUGE)
    assert '<a href="https://danepubliczne.imgw.pl' in files.licence.text()
    assert files.terms.text() == module._providers["IMGW"].notice


def test_the_command_line_makes_the_file_beside_it(module: ObserwatorModule) -> None:
    files = offered(module, GAUGE).series_files
    assert files._command.isHidden()
    files.fold.click()
    assert not files._command.isHidden()
    start = f"obserwator series export --dataset pl.imgw.hydro_daily --station {GAUGE}"
    name = f"obserwator_series_pl.imgw.hydro_daily_{GAUGE}"

    files.copy.click()
    csv = f"{start} --year-type both --output {name}.csv"
    assert QApplication.clipboard().text() == csv
    files.format.choose(1)
    line = f"{start} --format json --output {name}.json"
    assert files.line.toPlainText() == line


def test_the_stored_analyses_are_files_all_together_or_each_alone(
    module: ObserwatorModule, replay: Replay, folder: Path
) -> None:
    replay.put(SITE, "/api/v1/analyses/export", b"all")
    replay.put(SITE, "/api/v1/analyses/read", b"one")
    files = offered(module, GAUGE)
    until(lambda: files.analysis.count() == 3)
    assert files.analysis.itemText(0) == "all the analyses"
    assert files.analysis.itemText(1) == "Characteristic values: water level"
    assert files.results_version.text() == (
        "Analyses version 2026-12-12_71fdf959, computed by Hydrolog 0.12.0 on "
        "2026-12-11 23:11 UTC."
    )
    assert not files.analysis_files.fold.isHidden()

    files.analysis_files.save.click()
    until(lambda: len(saved(folder)) == 1)
    files.analysis.setCurrentIndex(2)
    assert files.analysis_files.fold.isHidden()  # a command of the whole file alone
    files.analysis_files.save.click()
    until(lambda: len(saved(folder)) == 2)
    files.analysis_files.format.choose(1)
    files.analysis_files.save.click()
    until(lambda: len(saved(folder)) == 3)

    stem = f"obserwator_analyses_{GAUGE}"
    assert saved(folder) == {
        f"{stem}.json": b"all",
        f"{stem}_flood_frequency.Q.json": b"one",
        f"{stem}_flood_frequency.Q.csv": b"all",
    }
    assert asked(replay, "/api/v1/analyses/read") == [
        {"station": GAUGE, "analysis": "flood_frequency.Q"}
    ]
    assert asked(replay, "/api/v1/analyses/export") == [
        {"station": GAUGE, "format": "json"},
        {"station": GAUGE, "analyses": "flood_frequency.Q", "format": "csv"},
    ]


def test_the_analyses_are_listed_once_the_section_is_unfolded(
    module: ObserwatorModule, replay: Replay
) -> None:
    offered(module, GAUGE)
    path = "/api/v1/analyses/list"
    assert len(asked(replay, path)) == 1
    card = next(card for card in module.card.cards if card.title == "Download")
    card.fold.click()
    station = next(each for each in module._all() if each.code == HOURLY)

    module.choose(station)
    settle()

    assert len(asked(replay, path)) == 1


def test_a_station_without_stored_analyses_says_so(module: ObserwatorModule) -> None:
    files = offered(module, RAIN)  # 404

    until(lambda: "no stored analyses" in files.results_status.text())
    assert files.analysis_files.isHidden()


def test_a_groundwater_station_has_its_series_alone(module: ObserwatorModule) -> None:
    files = offered(module, GAUGE, kind="groundwater")

    assert not files.series.isHidden()
    assert files.results.isHidden()
    assert files.handoff.isHidden()


def test_a_station_without_a_series_has_nothing_to_download(
    module: ObserwatorModule, replay: Replay
) -> None:
    card = recorded("card-imgw-hydro.json")
    card["result"]["datasets"] = []
    replay.put(SITE, f"/api/v1/stations/read?station={GAUGE}", json.dumps(card))

    files = offered(module, GAUGE)

    assert "nothing to download" in files.status.text()
    for part in (files.series, files.results, files.handoff):
        assert part.isHidden()


def test_only_a_state_services_gauge_has_a_hand_off(
    replay: Replay, dock: GoniecDock, request: pytest.FixtureRequest
) -> None:
    providers = recorded("datasets-providers.json")
    providers["result"][0]["source_class"] = "other"
    path = "/api/v1/datasets/providers?limit=1000"
    replay.put(SITE, path, json.dumps(providers))
    module = request.getfixturevalue("module")

    assert offered(module, GAUGE).handoff.isHidden()


def test_the_hand_off_for_hydrolog_is_the_document_out_of_its_envelope(
    module: ObserwatorModule, replay: Replay, folder: Path
) -> None:
    files = offered(module, GAUGE)
    handoff = files.handoff
    until(lambda: handoff.choice.count() == 3)
    names = [handoff.choice.itemText(number) for number in range(3)]
    assert names == [
        "discharge, daily values",
        "water level, daily values",
        "annual highest discharges",
    ]
    assert "https://hydrolog.example.org/#statistics" in handoff.link.text()

    handoff.save.click()
    until(lambda: saved(folder))
    ((name, content),) = saved(folder).items()
    assert name == "obserwator_handoff_stroza-raba-q-daily-values.json"
    assert json.loads(content) == recorded("series-handoff.json")["result"]
    handoff.choice.setCurrentIndex(2)
    handoff.copy.click()
    until(lambda: "clipboard" in handoff.transfer.status.text())
    assert QApplication.clipboard().text() == content.decode()

    assert asked(replay, "/api/v1/series/handoff") == [
        {
            "station": GAUGE,
            "variable": "Q",
            "resolution": "daily",
            "years": "2024-2024",
        },
        {
            "station": GAUGE,
            "variable": "Q",
            "resolution": "annual",
            "analysis": "flood_frequency.Q",
        },
    ]


def test_the_years_of_a_hand_off_stay_in_order(module: ObserwatorModule) -> None:
    handoff = offered(module, GAUGE).handoff
    handoff.offer(GAUGE, [("Q", "Q", (1991, 2020)), ("H", "H", (2000, 2020))])
    handoff.last.setValue(1995)
    handoff.first.setValue(2001)

    assert handoff.last.value() == 2001
    # what comes later (the names of the variables) keeps the choice made
    handoff.offer(GAUGE, [("discharge", "Q", (1991, 2020))])
    assert (handoff.first.value(), handoff.last.value()) == (2001, 2001)


def test_a_year_of_a_hand_off_is_typed(
    module: ObserwatorModule, replay: Replay
) -> None:
    handoff = offered(module, GAUGE).handoff
    handoff.offer(GAUGE, [("Q", "Q", (1991, 2020))])
    handoff.first.lineEdit().setText("2005")
    handoff.copy.click()
    until(lambda: asked(replay, "/api/v1/series/handoff"))
    (sent,) = asked(replay, "/api/v1/series/handoff")
    assert sent["years"] == "2005-2020"
    # no year beyond the record
    handoff.last.setValue(2050)
    assert handoff.last.value() == 2020


def test_a_refused_file_says_why_and_leaves_the_former_one(
    module: ObserwatorModule, replay: Replay, folder: Path
) -> None:
    refusal = {"detail": "The server gives no such file"}
    replay.put(SITE, "/api/v1/series/export", json.dumps(refusal), 403)
    files = offered(module, GAUGE).series_files
    (folder / files.name.text()).write_bytes(b"of yesterday")

    files.save.click()
    assert not files.transfer.cancel.isHidden()
    until(lambda: files.transfer.status.text() == refusal["detail"])

    assert files.transfer.cancel.isHidden()
    assert list(saved(folder).values()) == [b"of yesterday"]


@pytest.mark.parametrize(
    ("body", "status", "headers", "told"),
    [
        (b"", 200, {}, "empty"),
        (b"<html>", 200, {"Content-Type": "Text/HTML; charset=utf-8"}, "web page"),
        (b"", 302, {"Location": f"https://{FRONT}/elsewhere"}, "another address"),
    ],
)
def test_what_is_no_file_leaves_the_former_one(
    module: ObserwatorModule,
    replay: Replay,
    folder: Path,
    body: bytes,
    status: int,
    headers: dict[str, str],
    told: str,
) -> None:
    given = {
        name: value.replace(f"https://{FRONT}", replay.url(FRONT))
        for name, value in headers.items()
    }
    replay.put(FRONT, "/elsewhere", b"of another server")
    replay.put(SITE, "/api/v1/series/export", body, status, given)
    files = offered(module, GAUGE).series_files
    (folder / files.name.text()).write_bytes(b"of yesterday")

    files.save.click()
    until(files.transfer.cancel.isHidden)

    assert told in files.transfer.status.text()
    assert list(saved(folder).values()) == [b"of yesterday"]
    assert not [each for each in replay.asked() if each.path == "/elsewhere"]


def test_a_place_that_cannot_be_written_is_told_before_anything_is_asked(
    module: ObserwatorModule, replay: Replay, folder: Path
) -> None:
    files = offered(module, GAUGE).series_files
    folder.rmdir()

    files.save.click()

    assert "not saved" in files.transfer.status.text()
    assert files.transfer.cancel.isHidden()
    settle()
    assert asked(replay, "/api/v1/series/export") == []


@pytest.fixture
def halting() -> Iterator[tuple[str, threading.Event]]:
    """A server that sends the first part of a file, waits and breaks off."""
    go_on = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            pass

        def do_GET(self) -> None:  # noqa: N802
            self.send_response(500 if self.path == "/error" else 200)
            self.send_header("Content-Length", "1000000")
            self.end_headers()
            self.wfile.write(b"x" * 200_000)
            self.wfile.flush()
            go_on.wait(30)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/file", go_on
    go_on.set()
    server.shutdown()
    server.server_close()
    thread.join()


def test_a_long_error_is_not_read_to_its_end(
    halting: tuple[str, threading.Event], tmp_path: Path, qgis_app: Any
) -> None:
    address = halting[0].replace("/file", "/error")
    told: list[tuple[str, str]] = []
    path = str(tmp_path / "series.csv")

    network = Network(address)
    network.download(address, path, lambda *end: told.append(end))
    until(lambda: told)  # while the server still sends

    assert told == [("", "The download failed.")]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("how", ["cancelled", "broken off", "disconnected"])
def test_a_transfer_that_does_not_end_leaves_no_half_file(
    halting: tuple[str, threading.Event], tmp_path: Path, qgis_app: Any, how: str
) -> None:
    address, go_on = halting
    network = Network(address)
    told: list[tuple[str, str]] = []
    path = tmp_path / "series.csv"
    path.write_bytes(b"of yesterday")
    cancel = network.download(address, str(path), lambda *end: told.append(end))
    assert cancel is not None

    (transfer,) = network._downloads
    file = transfer._file
    assert file is not None
    until(lambda: file.pos() > 100_000)  # written as it comes
    if how == "cancelled":
        cancel()
    elif how == "disconnected":
        network.close()
    else:
        go_on.set()
        until(lambda: told)

    settle()
    assert [each.name for each in tmp_path.iterdir()] == ["series.csv"]
    assert path.read_bytes() == b"of yesterday"
    assert len(told) == (how == "broken off")
    assert all(not saved and error for saved, error in told)


def test_a_cancelled_download_says_so_and_another_can_begin(
    module: ObserwatorModule,
    replay: Replay,
    folder: Path,
) -> None:
    replay.put(SITE, "/api/v1/series/export", BYTES)
    files = offered(module, GAUGE).series_files
    files.save.click()
    assert files.transfer.file.text() == f"Downloading {files.name.text()}…"

    files.transfer.cancel.click()
    settle()

    assert files.transfer.status.text() == "Download cancelled."
    assert saved(folder) == {}
    files.save.click()
    until(lambda: saved(folder))


def test_a_station_left_drops_its_download(
    module: ObserwatorModule, replay: Replay, folder: Path
) -> None:
    replay.put(SITE, "/api/v1/series/export", BYTES)
    files = offered(module, GAUGE).series_files
    files.save.click()

    module.card.left.emit()
    settle()

    assert saved(folder) == {}
    assert files.transfer.isHidden()


@pytest.mark.parametrize("width", [340, 393])
def test_the_files_fit_a_narrow_panel(
    dock: GoniecDock, module: ObserwatorModule, width: int
) -> None:
    files = offered(module, GAUGE)
    until(lambda: files.analysis.count() == 3)
    for part in (files.series, files.results, files.handoff):
        assert not part.isHidden()
        part.info_button.click()
    files.series_files.fold.click()
    files.series_files.transfer._done("/a/very/long/path/" + "x" * 200, "")

    bar = files.style().pixelMetric(files.style().PixelMetric.PM_ScrollBarExtent)
    # the edges of the panel, the card's and the scroll bar
    assert files.minimumSizeHint().width() <= width - 26 - 26 - bar
    # a text that takes more lines there has the height for them
    dock.setFloating(True)
    dock.show()
    for narrower in (600, width):
        dock.resize(narrower, 700)
        settle()
    assert files.height() >= files.heightForWidth(files.width())


# --- a level that is an elevation already -------------------------------------


def test_a_level_that_is_an_elevation_is_shown_as_one(
    module: ObserwatorModule, replay: Replay
) -> None:
    card = recorded("card-imgw-hydro.json")
    card["result"]["properties"]["level_datum"] = "NN"  # the catalog has it not yet
    replay.put(SITE, f"/api/v1/stations/read?station={GAUGE}", json.dumps(card))
    current = recorded("current-chmu-hydro.json")
    current["result"]["rows"][0].update(variable="H", value=9230, unit="cm")
    replay.put(SITE, "/api/v1/current/read", json.dumps(current))
    offered(module, GAUGE, gauge_zero_m=0.56, gauge_zero_datum="N2000")
    series = module.card.series
    assert series is not None and module.card.current is not None

    about = dict(module.card.about)
    assert about["Correction from NN to N2000 [m]"] == "0.56"
    assert not [name for name in about if "auge zero" in name]
    stages = [
        (series.stage.itemText(n), series.stage.itemData(n))
        for n in range(series.stage.count())
    ]
    assert stages == [
        ("elevation [m a.s.l., NN]", "gauge"),
        ("elevation [m a.s.l., N2000]", "elevation"),
    ]
    assert "zero" not in series.zero_text.text()

    module.live.setChecked(True)
    shown = module.card.current
    until(lambda: shown.values)
    assert shown.values[0][:2] == ("Water surface elevation", "92.30 m a.s.l. (NN)")

    until(series.show_button.isEnabled)
    assert series.variables["H"].text() == "H — water surface elevation"
    series.variables["T"].setChecked(False)
    series.show_button.click()
    until(series.table.rowCount)
    assert series.table.horizontalHeaderItem(1).text() == "H [m a.s.l. (NN)]"
    levels = [
        record["measurements"]["H"]["value"]
        for record in recorded("series-read.json")["result"]
    ]
    first = next(row for row, level in enumerate(levels) if level is not None)
    text = series.table.item(first, 1).text()
    assert text == f"{levels[first] / 100:.2f}"
    assert "elevation in NN" in series.status.text()


def test_the_catalog_of_an_elevation_names_no_gauge_zero() -> None:
    properties = {
        "gauge_zero_m": 0.56,
        "gauge_zero_datum": "N2000",
        "level_datum": "NN",
        "absolute_max_level_cm": 9310.0,
        "syke": '{"height_systems":{"N2000":56,"N60":8,"NN":0}}',
    }

    assert described(Station("1", "SYKE", None, properties), Registry()) == [
        ("Correction from NN to N2000 [m]", "0.56"),
        ("Height system of the water level", "NN"),
        ("Highest water surface elevation", "93.10 m a.s.l. (NN)"),
        ("Correction from NN to N60 [cm]", "8"),
    ]


@pytest.mark.parametrize(
    ("identifier", "name"),
    [
        ("flood_frequency.Q", "Maximum discharges of a given probability: discharge"),
        ("mann_kendall.Q.winter.min", "Mann–Kendall trend: lowest discharge, winter"),
        ("precipitation.sums", "Precipitation totals and the normal"),
        ("mann_kendall.spells.dry", "Mann–Kendall trend: Longest dry spell"),
        ("threshold_events.H.swx", "Days beyond a level: water level, mean annual max"),
        ("threshold_events.T.ge15", "Days beyond a level: water temperature, ≥ 15 °C"),
        ("precipitation_quantiles.2d", "Maximum precipitation of a given prob"),
        ("rating_curve.periods", "Rating curve: successive periods"),
        ("something.new", "something.new"),
    ],
)
def test_an_analysis_has_the_name_of_the_page(
    qgis_app: Any, identifier: str, name: str
) -> None:
    assert words.analysis_text(identifier, {}).startswith(name)
