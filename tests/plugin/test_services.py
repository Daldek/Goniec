"""Any set of services at an address, by recorded answers: what a person then gets."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from in_qgis import FIXTURES, Window, settle, until
from qgis.core import QgsMapLayer, QgsProject
from qgis.PyQt.QtCore import Qt
from replay import Replay

from goniec.hydrograf.panel import HydrografModule
from goniec.obserwator.panel import ObserwatorModule
from goniec.shell import connections, layer_tree
from goniec.shell import dock as shell
from goniec.shell.connections import Connection
from goniec.shell.dock import GoniecDock
from goniec.shell.plugin import KINDS
from goniec.shell.terms_page import TermsPage

FRONT = "latarnik.example.org"
OBSERWATOR = "obserwator.example.org"
HYDROGRAF = "hydrograf.example.org"
RENAMED = OBSERWATOR
"""Another name of the front: the recording has nothing else on this host's point."""
SERVER = "/api/v1/server"
STREAMS = "hydrograf-streams-10000"
GAUGES = "stations-imgw/hydro"


def entries(*tools: str) -> list[dict[str, Any]]:
    """Return the recorded entries of these tools and the front's own."""
    document = json.loads((FIXTURES / "hydrograf" / "front.json").read_bytes())
    return [
        each for each in document["services"] if each["tool"] in (*tools, "latarnik")
    ]


def serve(replay: Replay, services: list[dict[str, Any]], host: str = FRONT) -> None:
    replay.put(
        host, SERVER, json.dumps({"schema": "nogat-server/1", "services": services})
    )


def serve_alone(replay: Replay, host: str, tool: str) -> None:
    """Serve a tool's own document, as it answers without a front."""
    (service, _) = entries(tool)
    service["api"], service["ogcapi"] = {"1": "/api/v1"}, "/ogcapi/"
    serve(replay, [service], host)


@pytest.fixture
def dock(
    replay: Replay, window: Window, monkeypatch: pytest.MonkeyPatch
) -> Iterator[GoniecDock]:
    replay.load(FIXTURES / "obserwator")
    replay.load(FIXTURES / "hydrograf")
    connections.keep([Connection("Front", replay.url(FRONT, SERVER))], "Front")
    # a server is asked again at once, when a test shows the panel
    monkeypatch.setattr(shell, "SOON_MS", 100)
    monkeypatch.setattr(shell, "LATER_MS", 100)
    panel = GoniecDock(window, KINDS, lambda: None)
    window.window.show()
    yield panel
    panel.close_down()
    panel.deleteLater()
    QgsProject.instance().clear()


def shown(dock: GoniecDock) -> list[str]:
    return [dock.tabs.tabText(number) for number in range(dock.tabs.count())]


def opened(dock: GoniecDock, tabs: list[str]) -> None:
    dock.connect_server()
    until(lambda: shown(dock) == tabs)


def said(dock: GoniecDock) -> str:
    """Return all that the panel says beside its data."""
    texts = [dock.notice.text(), dock.fault.text()]
    texts += [module.status.text() for module in dock.modules]
    if dock.pages.currentWidget() is dock.message_page:
        texts.append(dock.message.text())
    return " ".join(text for text in texts if text)


def paths(replay: Replay) -> str:
    return " ".join(f"{each.host}{each.path}" for each in replay.asked())


def tick_streams(module: HydrografModule, *collections: str) -> None:
    for item in module.items():
        if item.data(0, Qt.ItemDataRole.UserRole).id in collections:
            item.setCheckState(0, Qt.CheckState.Checked)
    module.add_button.click()


def layer_items(module: ObserwatorModule, key: str) -> list[Any]:
    role = Qt.ItemDataRole.UserRole
    return [item for item in module.layers.items() if item.data(0, role).key == key]


def add_streams(dock: GoniecDock) -> QgsMapLayer:
    module = next(each for each in dock.modules if isinstance(each, HydrografModule))
    until(module.items)
    tick_streams(module, STREAMS)
    until(lambda: module.added(module.key(STREAMS)))
    (layer,) = module.added(module.key(STREAMS))
    return layer


def add_gauges(dock: GoniecDock) -> QgsMapLayer:
    module = next(each for each in dock.modules if isinstance(each, ObserwatorModule))

    until(lambda: layer_items(module, GAUGES))
    layer_items(module, GAUGES)[0].setCheckState(0, Qt.CheckState.Checked)
    module.layers.add_button.click()
    until(lambda: module.added(module.key(GAUGES)))
    (layer,) = module.added(module.key(GAUGES))
    return layer


# --- which services there are ------------------------------------------------------


def test_obserwator_alone_has_no_tab_word_or_request_of_hydrograf(
    dock: GoniecDock, replay: Replay
) -> None:
    serve(replay, entries("obserwator"))
    opened(dock, ["Obserwator"])
    module = dock.modules[0]
    assert isinstance(module, ObserwatorModule)
    until(lambda: module._all())
    settle()

    assert not dock.tabs.tabBar().isVisibleTo(dock)
    assert said(dock) == ""
    assert "hydrograf" not in paths(replay).lower()


def test_hydrograf_alone_is_a_whole_panel_too(dock: GoniecDock, replay: Replay) -> None:
    serve(replay, entries("hydrograf"))
    opened(dock, ["Hydrograf"])
    until(dock.modules[0].items)

    assert not dock.tabs.tabBar().isVisibleTo(dock)
    assert dock.name.text() == "Hydrograf"
    assert said(dock) == ""
    assert "/stations" not in paths(replay)


def test_both_have_a_tab_and_a_group_each_the_stations_over_the_map(
    dock: GoniecDock, replay: Replay
) -> None:
    serve(replay, list(reversed(entries("obserwator", "hydrograf"))))
    opened(dock, ["Obserwator", "Hydrograf"])
    assert dock.tabs.tabBar().isVisibleTo(dock)
    assert dock.name.text() == "Obserwator"
    dock.tabs.setCurrentIndex(1)
    assert dock.name.text() == "Hydrograf"

    streams = add_streams(dock)
    gauges = add_gauges(dock)

    root = QgsProject.instance().layerTreeRoot()
    assert [each.name() for each in root.children()] == ["Obserwator", "Hydrograf"]
    assert root.layerOrder() == [gauges, streams]
    assert said(dock) == ""


def test_an_address_without_a_service_goniec_knows_says_so(
    dock: GoniecDock, replay: Replay
) -> None:
    serve(replay, entries())
    dock.connect_server()

    until(lambda: said(dock) == "This server has no service that Goniec knows.")


def test_a_tool_and_a_capability_goniec_does_not_know_are_left_out(
    dock: GoniecDock, replay: Replay
) -> None:
    (service, front) = entries("obserwator")
    service["capabilities"].append("something-new")
    unknown = {**service, "tool": "statystyk"}
    another = {"tool": "later", "interfaces": ["described", "in another way"]}
    serve(replay, [unknown, another, service, front])

    opened(dock, ["Obserwator"])

    assert len(dock.modules) == 1


@pytest.mark.parametrize(
    ("changes", "words"),
    [
        ({"state": "unreachable", "capabilities": []}, "unavailable now"),
        ({"api": {"2": "https://hydrograf.example.org/api/v2"}}, "update Goniec"),
    ],
)
def test_one_service_that_cannot_be_used_leaves_the_other_whole(
    dock: GoniecDock, replay: Replay, changes: dict[str, Any], words: str
) -> None:
    services = entries("obserwator", "hydrograf")
    services[1].update(changes)
    serve(replay, services)
    opened(dock, ["Obserwator", "Hydrograf"])
    settle()

    assert words in dock.tabs.widget(1).text()
    assert [type(module) for module in dock.modules] == [ObserwatorModule]
    assert f"{HYDROGRAF}/" not in paths(replay)


def test_a_service_older_than_goniec_is_its_operators_to_update(
    dock: GoniecDock, replay: Replay, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(HydrografModule, "MAJORS", ("3",))
    serve(replay, entries("hydrograf"))
    opened(dock, ["Hydrograf"])

    assert "operator can update it" in dock.tabs.widget(0).text()


def test_each_service_asks_for_its_own_terms_and_waits_for_no_other(
    dock: GoniecDock, replay: Replay
) -> None:
    services = entries("obserwator", "hydrograf")
    for service, host in zip(services, (OBSERWATOR, HYDROGRAF)):
        service["terms"] = {"url": f"https://{host}/terms.html", "version": "1.2"}
    serve(replay, services)
    opened(dock, ["Obserwator", "Hydrograf"])
    asked = [dock.tabs.widget(number) for number in (0, 1)]
    assert all(isinstance(page, TermsPage) for page in asked)

    asked[0].accept_button.click()
    settle()

    assert [type(module) for module in dock.modules] == [ObserwatorModule]
    assert dock.tabs.currentIndex() == 0
    assert dock.tabs.widget(1) is asked[1]


@pytest.mark.parametrize("tool", ["obserwator", "hydrograf"])
def test_a_tools_own_server_needs_no_front(
    dock: GoniecDock, replay: Replay, tool: str
) -> None:
    host = f"{tool}.example.org"
    recorded = "/ogcapi/collections"
    listed = json.loads((FIXTURES / "obserwator" / "ogc-collections.json").read_bytes())
    if tool == "hydrograf":
        listed["collections"] = [
            each for each in listed["collections"] if each["id"].startswith(tool)
        ]
        replay.put(host, recorded, json.dumps(listed))
        tiles = (FIXTURES / tool / f"tiles-{STREAMS}.json").read_bytes()
        replay.put(host, f"{recorded}/{STREAMS}/tiles/WebMercatorQuad", tiles)
    serve_alone(replay, host, tool)
    connections.keep([Connection("Own", replay.url(host, SERVER))], "Own")
    opened(dock, [tool.capitalize()])

    if tool == "hydrograf":
        layer = add_streams(dock)
        source = layer.source().replace("%3A", ":").replace("%2F", "/")
        assert replay.url(host, recorded) in source
    else:
        module = dock.modules[0]
        assert isinstance(module, ObserwatorModule)
        until(lambda: module._datasets)
    assert FRONT not in paths(replay)


# --- a service that comes or goes --------------------------------------------------


def test_a_service_added_later_appears_and_the_work_under_way_stays(
    dock: GoniecDock, replay: Replay
) -> None:
    serve(replay, entries("obserwator"))
    opened(dock, ["Obserwator"])
    former = dock.modules[0]
    dock.show()

    serve(replay, entries("obserwator", "hydrograf"))
    until(lambda: shown(dock) == ["Obserwator", "Hydrograf"])

    assert dock.modules[0] is former
    assert dock.tabs.currentWidget() is former
    until(dock.modules[1].items)


def test_a_service_taken_away_leaves_its_layers_marked_and_the_other_whole(
    dock: GoniecDock, replay: Replay
) -> None:
    serve(replay, entries("obserwator", "hydrograf"))
    opened(dock, ["Obserwator", "Hydrograf"])
    layer = add_streams(dock)
    node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
    view = dock._iface.layerTreeView()
    assert not view.indicators(node)
    dock.tabs.setCurrentIndex(1)
    dock.show()

    serve(replay, entries("obserwator"))
    until(lambda: shown(dock) == ["Obserwator"])

    assert dock.name.text() == "Obserwator"
    assert said(dock) == ""
    assert layer in QgsProject.instance().mapLayers().values()
    (mark,) = view.indicators(node)
    assert mark.toolTip().startswith("Hydrograf gives no data now.")

    serve(replay, entries("obserwator", "hydrograf"))
    until(lambda: shown(dock) == ["Obserwator", "Hydrograf"])
    assert not view.indicators(node)


def test_a_break_marks_the_layers_and_keeps_what_a_person_has_open(
    dock: GoniecDock, replay: Replay
) -> None:
    serve(replay, entries("obserwator", "hydrograf"))
    opened(dock, ["Obserwator", "Hydrograf"])
    layer = add_streams(dock)
    node = QgsProject.instance().layerTreeRoot().findLayer(layer.id())
    view = dock._iface.layerTreeView()
    modules = dock.modules
    dock.show()

    replay.put(FRONT, SERVER, "", 502)  # the whole server
    until(lambda: view.indicators(node))
    assert dock.modules == modules

    # a layer that goes takes its sign along
    QgsProject.instance().removeMapLayer(layer.id())
    settle()

    serve(replay, entries("obserwator", "hydrograf"))
    settle()
    assert dock.modules == modules


def test_a_service_in_a_break_opens_by_itself_when_it_is_back(
    dock: GoniecDock, replay: Replay
) -> None:
    services = entries("hydrograf")
    serve(replay, [{**services[0], "state": "unreachable"}, services[1]])
    opened(dock, ["Hydrograf"])
    assert not dock.modules
    dock.show()

    serve(replay, services)

    until(lambda: dock.modules and dock.modules[0].items())


# --- projects ----------------------------------------------------------------------


@pytest.mark.parametrize("answer", [(404, "{}"), (502, "")])
def test_a_project_opened_without_its_services_keeps_the_layers_and_their_styles(
    dock: GoniecDock, replay: Replay, tmp_path: Path, answer: tuple[int, str]
) -> None:
    serve(replay, entries("obserwator", "hydrograf"))
    opened(dock, ["Obserwator", "Hydrograf"])
    for layer in (add_streams(dock), add_gauges(dock)):
        layer.setOpacity(0.35)  # a style of one's own
    names = layer_names()
    looks = styles()
    path = str(tmp_path / "project.qgz")
    project = QgsProject.instance()
    assert project.write(path)

    status, body = answer
    for each in {(asked.host, asked.path) for asked in replay.asked()}:
        replay.put(*each, body, status)
    project.clear()
    assert project.read(path)
    dock.show()
    if status == 502:
        until(lambda: len(signs(dock)) == 2)
        assert all("gives no data now" in each for each in signs(dock))

    assert layer_names() == names
    assert [layer.opacity() for layer in project.mapLayers().values()] == [0.35, 0.35]
    # saved again while the services are away, and opened once they are back
    assert project.write(path)
    replay.load(FIXTURES / "obserwator")
    replay.load(FIXTURES / "hydrograf")
    until(lambda: all("Open the project again" in each for each in signs(dock)))
    project.clear()
    assert project.read(path)
    assert all(layer.isValid() for layer in project.mapLayers().values())
    assert layer_names() == names
    assert styles() == looks
    until(lambda: not signs(dock))


def test_a_style_is_compared_in_its_canonical_form() -> None:
    """The digest that projects of 0.1.0 hold, made with Python's XML library."""
    texts = '"H" &lt; 5 &amp; "Q" &gt;\n 1 – łąka'
    value = "a &lt; b &quot;c&quot; &amp;\U0001f30a&#xA;d&#x9;"
    style = (
        f'<!DOCTYPE qgis PUBLIC "x" "SYSTEM">\n<qgis version="4" b="{value}" a="">\n'
        f" <!-- no --><rule>{texts}</rule><empty z='1' y='2'/>\n</qgis>\n"
    )
    assert layer_tree._canonical(style) == ET.canonicalize(style)


def signs(dock: GoniecDock) -> list[str]:
    """Return what Goniec says beside the project's layers."""
    nodes = QgsProject.instance().layerTreeRoot().findLayers()
    view = dock._iface.layerTreeView()
    return [each.toolTip() for node in nodes for each in view.indicators(node)]


def layer_names() -> list[str]:
    root = QgsProject.instance().layerTreeRoot()
    return [each.name() for each in root.layerOrder()]


def styles() -> set[tuple[str, str]]:
    found = QgsProject.instance().mapLayers().values()
    return {(layer.name(), layer_tree._look(layer)) for layer in found}


def test_a_server_that_takes_another_name_keeps_its_layers(
    dock: GoniecDock, replay: Replay, tmp_path: Path
) -> None:
    serve(replay, entries("obserwator", "hydrograf"))
    opened(dock, ["Obserwator", "Hydrograf"])
    add_streams(dock)
    add_gauges(dock)
    path = str(tmp_path / "project.qgz")
    project = QgsProject.instance()
    assert project.write(path)
    dock.disconnect_server()

    # the address a person gave still answers, and names the new one for the layers
    for each in json.loads((FIXTURES / "obserwator" / "index.json").read_bytes()):
        if each["host"] == FRONT and each["path"].startswith("/ogcapi"):
            body = (FIXTURES / "obserwator" / each["file"]).read_text("utf-8")
            moved = body.replace(FRONT, RENAMED)
            replay.put(RENAMED, each["path"], moved, 200, each["headers"])
    tiles = "/ogcapi/collections/hydrograf-streams-{}/tiles/WebMercatorQuad"
    for area in ("10000", "100000"):
        file = FIXTURES / "hydrograf" / f"tiles-hydrograf-streams-{area}.json"
        replay.put(RENAMED, tiles.format(area), file.read_bytes())
    services = entries("obserwator", "hydrograf")
    services[2]["ogcapi"] = f"https://{RENAMED}/ogcapi/"
    serve(replay, services)
    project.clear()
    assert project.read(path)
    opened(dock, ["Obserwator", "Hydrograf"])
    obserwator, hydrograf = dock.modules
    assert isinstance(obserwator, ObserwatorModule)
    assert isinstance(hydrograf, HydrografModule)
    until(lambda: hydrograf.items() and layer_items(obserwator, GAUGES))

    layer_items(obserwator, GAUGES)[0].setCheckState(0, Qt.CheckState.Checked)
    obserwator.layers.add_button.click()
    tick_streams(hydrograf, "hydrograf-streams-10000", "hydrograf-streams-100000")
    until(lambda: not hydrograf._coming and not obserwator._coming)

    assert sorted(layer_names()) == [
        "Flow lines from 1 ha",
        "Flow lines from 10 ha",
        "Hydrological",
    ]
    assert "already has" in obserwator.status.text()
    root = project.layerTreeRoot()
    assert [each.name() for each in root.children()] == ["Obserwator", "Hydrograf"]


def test_two_operators_layers_live_in_one_project_side_by_side(
    dock: GoniecDock, replay: Replay
) -> None:
    serve(replay, entries("hydrograf"))
    opened(dock, ["Hydrograf"])
    first = add_streams(dock)

    listed = json.loads((FIXTURES / "obserwator" / "ogc-collections.json").read_bytes())
    replay.put(HYDROGRAF, "/ogcapi/collections", json.dumps(listed))
    tiles = (FIXTURES / "hydrograf" / f"tiles-{STREAMS}.json").read_bytes()
    address = f"/ogcapi/collections/{STREAMS}/tiles/WebMercatorQuad"
    replay.put(HYDROGRAF, address, tiles)
    serve_alone(replay, HYDROGRAF, "hydrograf")
    other = Connection("Other", replay.url(HYDROGRAF, SERVER))
    connections.keep([*connections.connections(), other], "Other")
    dock.settings_changed()
    opened(dock, ["Hydrograf"])
    second = add_streams(dock)

    root = QgsProject.instance().layerTreeRoot()
    names = [each.name() for each in root.children()]
    where = replay.url(HYDROGRAF).partition("//")[2]
    assert sorted(names) == ["Hydrograf", f"Hydrograf ({where})"]
    assert first.source() != second.source()
    # the other server's absence says nothing of this one's layers
    replay.put(FRONT, SERVER, "", 502)
    settle()
    view = dock._iface.layerTreeView()
    for layer in (first, second):
        assert not view.indicators(root.findLayer(layer.id()))
