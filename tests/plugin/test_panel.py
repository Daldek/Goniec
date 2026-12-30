"""The plugin and its panel in QGIS against a recorded ``/api/v1/server``."""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from in_qgis import FIXTURES, Window, colours, settle, until
from qgis.core import (
    Qgis,
    QgsApplication,
    QgsAuthMethodConfig,
    QgsSettings,
)
from qgis.PyQt.QtCore import QCoreApplication, Qt, QTranslator
from qgis.PyQt.QtGui import QColor, QDesktopServices, QPalette, QTextDocument
from qgis.PyQt.QtNetwork import QNetworkReply
from qgis.PyQt.QtWidgets import QApplication, QDialog, QLabel
from replay import Replay

import goniec
from goniec.obserwator.panel import ObserwatorModule
from goniec.server import Lines, Terms
from goniec.shell import connections
from goniec.shell.connections import Connection
from goniec.shell.dock import GoniecDock
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, Network
from goniec.shell.options import PAGE, ConnectionDialog, OptionsPage
from goniec.shell.strip import linked
from goniec.shell.terms_page import TermsPage
from goniec.shell.texts import CONTEXT
from goniec.shell.widgets import LinkedText, tip

FRONT = "latarnik.example.org"
SITE = "obserwator.example.org"
SERVER = "/api/v1/server"


class Stub(Module):
    """A module that asks for its stations as soon as it opens."""

    TOOL = "obserwator"
    MAJORS = ("1",)
    MARK = ObserwatorModule.MARK
    COLOURS = ObserwatorModule.COLOURS
    left = 0

    def __init__(self, context: Context) -> None:
        super().__init__(context)
        context.network.get(f"{context.base}/stations/find", lambda answer: None)

    def leave(self) -> None:
        Stub.left += 1


def document(name: str = "front.json") -> dict[str, Any]:
    found: dict[str, Any] = json.loads((FIXTURES / "shell" / name).read_bytes())
    return found


@pytest.fixture
def dock(replay: Replay, window: Window) -> Iterator[GoniecDock]:
    """A panel that knows Obserwator, with a connection to the recorded front."""
    replay.put(FRONT, SERVER, json.dumps(document()), headers={"ETag": '"a"'})
    connections.keep([Connection("Front", replay.url(FRONT, SERVER))], "Front")
    panel = GoniecDock(window, [Stub], lambda: window.showOptionsDialog(None, PAGE))
    yield panel
    panel.disconnect_server()
    panel.deleteLater()


def paths(replay: Replay) -> list[tuple[str, str]]:
    return [(each.host, each.path) for each in replay.asked()]


def shows(panel: GoniecDock, page: Any) -> Callable[[], bool]:
    return lambda: panel.pages.currentWidget() is page


def terms(panel: GoniecDock) -> TermsPage:
    """Return the terms of service the panel asks for in the tab a person is on."""
    page = panel.tabs.currentWidget()
    assert isinstance(page, TermsPage)
    return page


def asks_terms(panel: GoniecDock) -> Callable[[], bool]:
    return lambda: isinstance(panel.tabs.currentWidget(), TermsPage)


def says(panel: GoniecDock, text: str) -> Callable[[], bool]:
    return lambda: (
        panel.pages.currentWidget() is panel.message_page
        and text in panel.message.text()
    )


def opened(dock: GoniecDock) -> GoniecDock:
    """Show the panel and accept the terms of its service."""
    dock.show()
    until(asks_terms(dock))
    terms(dock).accept_button.click()
    until(lambda: dock.modules)
    return dock


def test_a_report_goes_to_the_service_with_what_the_form_shows(
    dock: GoniecDock, window: Window, replay: Replay, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = "/api/feedback"
    monkeypatch.setattr(Stub, "shown_station", lambda self: "149190310")
    opened(dock).feedback_button.click()
    form = dock.feedback
    assert form is not None
    assert not form.send_button.isEnabled()  # an empty text is no report
    form.message.setPlainText("  Stacje znikają  ")

    refusal = json.dumps({"detail": "Za dużo zgłoszeń."})
    replay.put(SITE, path, refusal, 429, {"Retry-After": "30"})
    form.send_button.click()
    assert not form.send_button.isEnabled()  # not twice
    until(lambda: not form.fault.isHidden())
    assert "30 s" in form.fault.text()
    assert form.message.toPlainText() == "  Stacje znikają  "

    replay.put(SITE, path, '{"id": 21, "status": "ok"}')
    form.send_button.click()
    until(lambda: window.bar.currentItem() is not None)
    assert not form.isVisible()

    sent = [each for each in replay.asked() if each.method == "POST"][-1]
    assert (sent.host, sent.path) == (SITE, path)
    assert sent.headers["content-type"] == "application/json"
    report = json.loads(sent.body)
    assert report["message"] == "Stacje znikają"
    # Latarnik refuses any other field
    assert set(report) == {"message", "context"}
    context = report["context"]
    assert set(context) == {"view", "station", "parameters"}
    assert (context["view"], context["station"]) == ("goniec", "149190310")
    shown = [each.text() for each in form.findChildren(QLabel)]
    assert all((value or "—") in shown for value in context["parameters"].values())
    assert context["parameters"]["qgis"] == Qgis.QGIS_VERSION


def test_a_report_is_sent_once_and_not_after_the_form_is_closed(
    dock: GoniecDock, window: Window, replay: Replay
) -> None:
    path = "/api/feedback"
    replay.put(SITE, path, "", 302, {"Location": replay.url(SITE, "/login")})
    replay.put(SITE, "/login", "{}")
    opened(dock).feedback_button.click()
    form = dock.feedback
    assert form is not None
    host = urlsplit(replay.url(SITE)).netloc
    assert [each for each in form.findChildren(QLabel) if host in each.text()]

    form.message.setPlainText("a")
    form.send_button.click()
    form.message.setPlainText("ab")
    assert not form.send_button.isEnabled()
    until(lambda: not form.fault.isHidden())  # a page it leads to saved nothing
    assert "did not say" in form.fault.text()
    assert "/login" not in [each.path for each in replay.asked()]

    replay.put(SITE, path, '{"id": 21, "status": "ok"}')
    assert dock._network is not None
    form.send_button.click()
    assert dock._network._pending
    form.reject()
    assert not dock._network._pending
    settle()
    assert window.bar.currentItem() is None


def test_a_text_too_long_for_the_service_cannot_be_sent(
    dock: GoniecDock, replay: Replay
) -> None:
    opened(dock).feedback_button.click()
    form = dock.feedback
    assert form is not None

    form.message.setPlainText("a" * 5001)
    assert not form.send_button.isEnabled()
    form.message.setPlainText("a" * 5000)
    assert form.send_button.isEnabled()
    form.reject()


@pytest.mark.parametrize("has_server", [True, False])
def test_without_a_page_of_the_service_a_report_goes_to_the_issues(
    dock: GoniecDock,
    replay: Replay,
    monkeypatch: pytest.MonkeyPatch,
    has_server: bool,
) -> None:
    led: list[str] = []
    monkeypatch.setattr(
        QDesktopServices, "openUrl", lambda url: led.append(url.toString())
    )
    if has_server:
        served = document()
        for each in served["services"]:
            each["gui"] = None
        replay.put(FRONT, SERVER, json.dumps(served))
        opened(dock)

    dock.feedback_button.click()

    assert led == ["https://github.com/Daldek/Goniec/issues"]
    assert dock.feedback is None


def test_the_plugin_adds_its_panel_and_takes_all_of_it_back(window: Window) -> None:
    plugin = goniec.classFactory(window)

    plugin.initGui()
    (panel,) = window.docks
    assert panel.isHidden()  # it opens when a person asks, and asks no server
    assert window.icons == [plugin.action]
    assert window.menu == [
        plugin.action,
        plugin.settings_action,
        plugin.feedback_action,
    ]
    assert not plugin.action.icon().isNull()
    (factory,) = window.options
    assert isinstance(factory.createWidget(), OptionsPage)
    plugin.settings_action.trigger()
    panel.settings_button.click()
    assert window.opened == [PAGE, PAGE]
    plugin.unload()

    assert (window.docks, window.icons, window.menu) == ([], [], [])
    assert not window.options


@pytest.fixture
def new(dock: GoniecDock, window: Window) -> GoniecDock:
    """The panel of a person who opens it for the first time."""
    connections.keep([], "")
    window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
    window.window.show()
    dock.show()
    until(shows(dock, dock.start_page))
    return dock


def test_the_first_use_asks_for_an_address_and_no_server(
    new: GoniecDock, replay: Replay
) -> None:
    settle()
    assert connections.connections() == []
    assert connections.current() is None
    assert not replay.asked()
    assert "github.com/Daldek/Obserwator" in new.guide.text()

    new.address.setText(replay.url(FRONT))
    new.connect_button.click()
    until(asks_terms(new))

    assert paths(replay) == [(FRONT, SERVER)]
    address = replay.url(FRONT, SERVER)
    name = urlsplit(address).netloc
    assert connections.current() == Connection(name, address)


def is_told(panel: GoniecDock, text: str) -> bool:
    return text in panel.fault.text()


def test_an_address_that_does_not_do_is_not_kept_and_can_be_corrected(
    new: GoniecDock, replay: Replay
) -> None:
    replay.put(SITE, SERVER, "<html>")
    for typed, told in (
        ("obserwator.example.org", "http://"),
        (replay.url(SITE), "no server"),
        (replay.url(SITE, "/nothing"), "No connection"),
    ):
        new.address.setText(typed)
        new.connect_button.click()
        until(partial(is_told, new, told))
        assert shows(new, new.start_page)()
        assert new.address.text() == typed
        assert connections.connections() == []

    new.address.setText(replay.url(FRONT))
    new.connect_button.click()
    until(asks_terms(new))
    assert len(connections.connections()) == 1


def test_no_data_are_asked_for_before_the_regulamin_is_confirmed(
    dock: GoniecDock, replay: Replay
) -> None:
    dock.connect_server()
    until(asks_terms(dock))
    settle()

    assert paths(replay) == [(FRONT, SERVER)]
    assert f'href="{replay.url(SITE, "/terms.html")}"' in terms(dock).text.text()
    assert "1.2" in terms(dock).text.text()
    assert "Meteorologii i Gospodarki Wodnej" in terms(dock).text.text()

    terms(dock).accept_button.click()
    until(lambda: len(replay.asked()) == 2)

    assert paths(replay)[1] == (SITE, "/api/v1/stations/find")
    assert shows(dock, dock.tabs)()
    assert len(dock.modules) == 1


def test_a_version_is_confirmed_once_and_a_new_one_again(
    dock: GoniecDock, replay: Replay
) -> None:
    dock.connect_server()
    until(asks_terms(dock))
    terms(dock).accept_button.click()
    dock.connect_server()
    until(shows(dock, dock.tabs))

    changed = document()
    changed["services"][0]["terms"]["version"] = "1.3"
    replay.put(FRONT, SERVER, json.dumps(changed), headers={"ETag": '"b"'})
    dock.connect_server()
    until(asks_terms(dock))
    assert "1.3" in terms(dock).text.text()

    terms(dock).decline_button.click()
    settle()
    assert terms(dock).currentIndex() == 1  # says that it shows no data
    assert "not accepted" in terms(dock).refused.text()
    assert not dock.modules
    assert not connections.is_confirmed(Terms(replay.url(SITE, "/terms.html"), "1.3"))


def test_a_tools_own_server_has_no_regulamin_to_confirm(
    dock: GoniecDock, replay: Replay
) -> None:
    replay.put(FRONT, SERVER, json.dumps(document("tool.json")))
    dock.connect_server()
    until(shows(dock, dock.tabs))
    until(lambda: len(replay.asked()) == 2)

    assert paths(replay)[1] == (FRONT, "/api/v1/stations/find")
    assert not dock.strip.regulamin.isEnabled()


def test_the_strip_shows_the_lines_and_the_regulamin(
    dock: GoniecDock, replay: Replay
) -> None:
    dock.connect_server()
    until(asks_terms(dock))
    terms(dock).accept_button.click()
    until(shows(dock, dock.tabs))
    assert "Państwowy Instytut Badawczy" in dock.strip.text.text()
    assert "danepubliczne.imgw.pl/regulations" in dock.strip.sources_html()
    assert dock.strip.regulamin.isEnabled()

    dock.modules[0].context.show_lines(Lines(("ČHMÚ <b>",), ("CC BY 4.0",)))
    assert dock.strip.text.text() == "ČHMÚ &lt;b&gt;"

    dock.disconnect_server()
    assert dock.strip.text.text() == ""
    assert not dock.strip.regulamin.isEnabled()


def test_a_service_of_another_major_is_refused_with_both_versions(
    dock: GoniecDock, replay: Replay
) -> None:
    changed = document()
    service = changed["services"][0]
    service["api"] = {"2": f"https://{SITE}/api/v2", "3": f"https://{SITE}/api/v3"}
    del service["terms"]
    replay.put(FRONT, SERVER, json.dumps(changed))
    dock.connect_server()
    until(shows(dock, dock.tabs))
    settle()

    notice = dock.tabs.widget(0).text()
    assert "2, 3" in notice
    assert "1" in notice.replace(service["version"], "")
    assert paths(replay) == [(FRONT, SERVER)]


def test_an_unreachable_service_gets_no_request(
    dock: GoniecDock, replay: Replay
) -> None:
    changed = document()
    changed["services"][0].update(state="unreachable", version="unknown")
    del changed["services"][0]["terms"]
    replay.put(FRONT, SERVER, json.dumps(changed))
    dock.connect_server()
    until(shows(dock, dock.tabs))
    settle()

    assert not dock.modules
    assert paths(replay) == [(FRONT, SERVER)]


def test_a_service_goniec_does_not_know_gets_no_module(
    dock: GoniecDock, replay: Replay
) -> None:
    changed = document()
    changed["services"][0]["tool"] = "statystyk"
    replay.put(FRONT, SERVER, json.dumps(changed))
    dock.connect_server()

    until(says(dock, "no service that Goniec knows"))


def test_a_failure_is_told_in_the_servers_words_with_the_way_to_the_settings(
    dock: GoniecDock, replay: Replay, window: Window
) -> None:
    problem = json.dumps({"status": 503, "detail": "Przerwa techniczna"})
    kind = {"Content-Type": "application/problem+json"}
    replay.put(FRONT, SERVER, problem, 503, kind)
    dock.connect_server()
    until(says(dock, "Przerwa techniczna"))
    dock.way_button.click()
    assert window.opened == [PAGE]

    replay.put(FRONT, SERVER, problem, 429, {**kind, "Retry-After": "17"})
    dock.connect_server()
    until(says(dock, "17 s"))

    replay.put(FRONT, SERVER, "<!doctype html>")
    dock.connect_server()
    until(says(dock, "no server of a Nogat tool"))

    replay.put(FRONT, SERVER, "", 404)
    dock.connect_server()
    until(says(dock, "nothing at this address"))


def test_a_front_that_answers_502_is_down_also_when_qgis_has_its_answer(
    dock: GoniecDock, replay: Replay
) -> None:
    dock.connect_server()
    until(asks_terms(dock))
    # Qt then gives the cached status, 200, with the error of the new one
    replay.put(FRONT, SERVER, "", 502)
    dock.connect_server()
    until(lambda: not shows(dock, dock.message_page)())

    assert "does not answer" in dock.notice.text()


def test_the_panel_speaks_the_language_qgis_shows(window: Window) -> None:
    QgsApplication.setTranslation("pl")  # as `qgis --lang pl` does, without a setting
    plugin = goniec.classFactory(window)
    try:
        plugin.initGui()
        assert plugin.dock.connect_button.text() == "Połącz"
        plugin.unload()
    finally:
        QgsApplication.setTranslation("")


_HTTPS = """
import http.server, ssl, sys
server = http.server.ThreadingHTTPServer(
    ("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler
)
context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain(*sys.argv[1:])
server.socket = context.wrap_socket(server.socket, server_side=True)
print(server.server_address[1], flush=True)
server.serve_forever()
"""


@pytest.fixture
def untrusted(tmp_path: Path) -> Iterator[str]:
    """The address of a server whose certificate nobody trusts."""
    key, certificate = str(tmp_path / "key.pem"), str(tmp_path / "cert.pem")
    subprocess.run(
        ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"]
        + ["-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"]
        + ["-keyout", key, "-out", certificate],
        check=True,
        capture_output=True,
    )
    server = subprocess.Popen(
        [sys.executable, "-c", _HTTPS, certificate, key],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert server.stdout is not None
    yield f"https://localhost:{int(server.stdout.readline())}/"
    server.kill()
    server.wait(10)
    server.stdout.close()


def test_a_layers_own_request_tells_of_an_ignored_certificate_error(
    untrusted: str,
) -> None:
    network = Network(untrusted)
    answers: list[Answer] = []
    network.get(untrusted, answers.append)
    (reply,) = network._pending
    reply.sslErrors.connect(lambda errors: reply.ignoreSslErrors())  # „Ignore”
    until(lambda: answers)
    network.get_as_layer(untrusted, answers.append)
    until(lambda: len(answers) == 2)

    panel, layer = answers
    assert not panel.error
    assert "Authorities" in layer.error


def test_layers_are_made_one_at_a_time_beside_the_window(replay: Replay) -> None:
    network = Network(replay.url(SITE))
    made: list[Any] = []
    for _ in range(3):
        network.make_layer("Point?field=a:int", "memory", made.append)
    assert not made
    assert QgsApplication.taskManager().count() <= 1
    until(lambda: len(made) == 3)
    assert all(layer.isValid() for layer in made)
    assert {layer.thread() for layer in made} == {network.thread()}

    network.make_layer("Point?field=a:int", "memory", made.append)
    network.close()
    settle()
    assert len(made) == 3


def test_a_closed_connection_answers_no_request_of_a_layer(replay: Replay) -> None:
    replay.put(SITE, "/a", "{}")
    network = Network(replay.url(SITE))
    answers: list[Answer] = []
    network.get_as_layer(replay.url(SITE, "/a"), answers.append)
    network.close()
    settle()

    assert not answers


def test_a_certificate_qgis_does_not_trust_is_told_with_the_way_to_trust_it(
    replay: Replay, monkeypatch: pytest.MonkeyPatch
) -> None:
    network = Network(replay.url(FRONT))
    untrusted = QNetworkReply.NetworkError.SslHandshakeFailedError
    monkeypatch.setattr(QNetworkReply, "error", lambda _: untrusted)

    assert "Authorities" in ask(network, replay.url(FRONT, SERVER)).error


def test_no_answer_of_a_server_left_behind_opens_anything(
    dock: GoniecDock, replay: Replay
) -> None:
    dock.connect_server()
    dock.disconnect_server()
    settle()

    assert shows(dock, dock.message_page)()
    assert not dock.modules


def test_the_module_leaves_with_its_connection(
    dock: GoniecDock, replay: Replay
) -> None:
    replay.put(FRONT, SERVER, json.dumps(document("tool.json")))
    dock.connect_server()
    until(shows(dock, dock.tabs))
    left = Stub.left

    front = connections.current()
    assert front is not None
    other = Connection("Other", replay.url(SITE, SERVER))
    connections.keep([front, other], front.name)
    page = OptionsPage(None, dock.settings_changed)
    page.list.topLevelItem(1).setCheckState(0, Qt.CheckState.Checked)
    page.apply()

    assert connections.current() == other
    assert Stub.left == left + 1
    assert not dock.tabs.count()


def test_the_panel_connects_by_itself_once_a_person_sees_it(
    dock: GoniecDock, replay: Replay, window: Window
) -> None:
    window.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, dock)
    dock.hide()
    window.window.show()
    settle()
    assert not replay.asked()

    dock.show()
    until(asks_terms(dock))
    dock.hide()
    dock.show()
    settle()

    assert paths(replay) == [(FRONT, SERVER)]


def ask(network: Network, url: str) -> Answer:
    answers: list[Answer] = []
    network.get(url, answers.append)
    until(lambda: answers)
    return answers[0]


def test_requests_are_get_in_one_language_and_asked_again_with_the_etag(
    replay: Replay,
) -> None:
    headers = {"ETag": '"a"', "Cache-Control": "public, no-cache"}
    replay.put(FRONT, SERVER, "{}", headers=headers)
    network = Network(replay.url(FRONT))

    first = ask(network, replay.url(FRONT, SERVER))
    second = ask(network, replay.url(FRONT, SERVER))

    assert first.body == second.body == b"{}"
    assert first.status == second.status == 200
    asked = replay.asked()
    assert [each.method for each in asked] == ["GET", "GET"]
    assert [each.headers["accept-language"] for each in asked] == ["en", "en"]
    assert asked[1].headers["if-none-match"] == '"a"'


def test_a_fresh_answer_is_not_asked_for_again(replay: Replay) -> None:
    headers = {"ETag": '"a"', "Cache-Control": "public, max-age=600"}
    replay.put(SITE, "/a", "{}", headers=headers)
    network = Network(replay.url(SITE))

    ask(network, replay.url(SITE, "/a"))
    assert ask(network, replay.url(SITE, "/a")).body == b"{}"

    assert len(replay.asked()) == 1


def test_the_authentication_goes_to_the_connections_own_address_only(
    replay: Replay,
) -> None:
    manager = QgsApplication.authManager()
    manager.setMasterPassword("only-for-this-test", True)
    config = QgsAuthMethodConfig("APIHeader")
    config.setName("operator")
    config.setConfig("X-Example-Key", "example")
    stored = manager.storeAuthenticationConfig(config)
    assert stored[0] if isinstance(stored, tuple) else stored
    replay.put(FRONT, "/a", "{}")
    replay.put(SITE, "/a", "{}")
    network = Network(replay.url(FRONT), config.id())

    ask(network, replay.url(FRONT, "/a"))
    ask(network, replay.url(SITE, "/a"))

    own, other = replay.asked()
    assert own.headers["x-example-key"] == "example"
    assert "x-example-key" not in other.headers


def test_a_redirect_elsewhere_takes_no_authentication_along(replay: Replay) -> None:
    manager = QgsApplication.authManager()
    manager.setMasterPassword("only-for-this-test", True)
    config = QgsAuthMethodConfig("APIHeader")
    config.setName("redirected")
    config.setConfig("X-Example-Key", "example")
    manager.storeAuthenticationConfig(config)
    replay.put(FRONT, "/a", "", 302, {"Location": replay.url(SITE, "/a")})
    replay.put(SITE, "/a", "{}")

    answer = ask(Network(replay.url(FRONT), config.id()), replay.url(FRONT, "/a"))

    assert answer.error
    assert [each.host for each in replay.asked()] == [FRONT]


def test_connections_are_kept_by_name_without_a_secret() -> None:
    own = [
        Connection("b", "https://example.org/api/v1/server"),
        Connection("A", "https://example.org/api/v1/server", "abc1234"),
    ]
    connections.keep(own, "b")

    assert [each.name for each in connections.connections()] == ["A", "b"]
    assert connections.current() == own[0]
    kept = QgsSettings().value("goniec/connections", type=str)
    assert json.loads(kept)[0] == {
        "name": "A",
        "address": "https://example.org/api/v1/server",
        "authcfg": "abc1234",
    }


def test_the_settings_change_nothing_before_they_are_accepted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    mine = Connection("Mine", "http://127.0.0.1:8001/api/v1/server")

    def filled(form: ConnectionDialog) -> QDialog.DialogCode:
        form.connection = mine
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ConnectionDialog, "exec", filled)
    changes: list[int] = []
    page = OptionsPage(None, lambda: changes.append(1))
    assert not page.edit_button.isEnabled()  # there is none
    assert not page.remove_button.isEnabled()

    page.add_button.click()
    assert connections.connections() == []
    page.apply()
    assert connections.current() == mine  # a new one is for use
    assert changes == [1]

    page = OptionsPage(None, lambda: None)
    page.remove_button.click()
    page.apply()
    assert connections.connections() == []
    assert connections.current() is None


def test_the_form_takes_only_an_address_that_can_be_used(
    qgis_app: QgsApplication,
) -> None:
    form = ConnectionDialog(["Front"])
    form.name.setText("front")
    form.address.setText("http://127.0.0.1:8001")
    form.accept()
    assert "name" in form.fault.text()

    form.name.setText("Mine")
    form.address.setText("127.0.0.1:8001")
    form.accept()
    assert "http://" in form.fault.text()
    assert form.connection is None

    form.address.setText("http://127.0.0.1:8001")
    form.accept()
    assert form.connection == Connection("Mine", "http://127.0.0.1:8001/api/v1/server")


def test_a_login_is_not_sent_over_http(
    dock: GoniecDock, monkeypatch: pytest.MonkeyPatch
) -> None:
    form = ConnectionDialog([])
    form.name.setText("Mine")
    monkeypatch.setattr(form.authcfg, "configId", lambda: "abc1234")
    form.address.setText("http://nas.example.org")
    form.accept()
    assert "not encrypted" in form.fault.text()
    assert form.connection is None
    form.address.setText("https://nas.example.org")
    form.accept()
    assert form.connection is not None

    address = "http://nas.example.org/api/v1/server"
    assert Network(address, "abc1234").authcfg_for(address) == ""
    # one kept in the settings all the same
    connections.keep([Connection("Mine", address, "abc1234")], "Mine")
    dock.connect_server()
    assert says(dock, "not encrypted")()
    assert dock._network is None


@pytest.mark.parametrize("text", ["<b>a</b> & b\n  c", "a & b", "&lt;b&gt;", "a\nb"])
def test_a_servers_text_is_itself_in_a_tooltip(text: str) -> None:
    label = QLabel(tip(text))  # it tells HTML from a text as a tooltip does
    document = QTextDocument()
    document.setHtml(label.text())

    assert label.text() == text or document.toPlainText() == text
    assert "<b>" not in label.text()


def test_a_line_of_a_server_is_text_and_only_its_addresses_are_links() -> None:
    line = 'Terms <img src="x">: https://example.org/a?b=1&c=2.'

    assert linked(line) == (
        "Terms &lt;img src=&quot;x&quot;&gt;: "
        '<a href="https://example.org/a?b=1&amp;c=2">'
        "https://example.org/a?b=1&amp;c=2</a>."
    )
    # what stands before the @ is not where it leads
    assert "href" not in linked("https://example.org@elsewhere.example.org/")


@pytest.mark.parametrize(
    ("window_colour", "accent"), [("#ffffff", "#284b63"), ("#161b22", "#58a6ff")]
)
def test_a_link_has_the_colour_of_the_theme(window_colour: str, accent: str) -> None:
    before = QApplication.palette()
    palette = QApplication.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor(window_colour))
    QApplication.setPalette(palette)
    try:
        text = LinkedText('<a href="https://example.org">██████</a>')
        assert colours(text.grab().toImage())[accent] > 50
        assert text.text().startswith("<a ")
    finally:
        QApplication.setPalette(before)


def test_the_compiled_translation_is_that_of_the_file() -> None:
    from translations import translated

    translator = QTranslator()
    assert translator.load("goniec_pl", str(FIXTURES.parents[1] / "goniec/i18n"))

    QCoreApplication.installTranslator(translator)
    try:
        found = {
            each: QCoreApplication.translate(CONTEXT, each) for each in translated()
        }
    finally:
        QCoreApplication.removeTranslator(translator)

    assert found == translated()
