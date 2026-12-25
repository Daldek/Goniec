"""The panel: a connection, its server's regulamin to confirm, and the modules."""

from __future__ import annotations

import contextlib
from collections.abc import Sequence
from dataclasses import replace
from functools import partial
from html import escape
from typing import Any

from qgis.gui import QgsDockWidget
from qgis.PyQt.QtCore import Qt, QTimer
from qgis.PyQt.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from goniec.server import (
    Lines,
    ServerError,
    Service,
    Terms,
    read_server,
)
from goniec.shell import connections
from goniec.shell.connection_dialog import ConnectionDialog
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, Network, not_answering, why
from goniec.shell.scroll import scrolled
from goniec.shell.strip import LinesStrip, linked
from goniec.shell.texts import tr

PAUSE_MS = 10_000
"""How long before a service that reads its data is asked again."""


class GoniecDock(QgsDockWidget):  # type: ignore[misc]
    """The panel of the plugin.

    Parameters
    ----------
    iface : QgisInterface
        QGIS's window.
    kinds : sequence of Module subclasses
        The modules it knows.
    """

    def __init__(self, iface: Any, kinds: Sequence[type[Module]]) -> None:
        super().__init__("Goniec")
        self.setObjectName("GoniecDock")
        self._iface = iface
        self._kinds = {kind.TOOL: kind for kind in kinds}
        self._network: Network | None = None
        self._asked: list[Terms] = []
        self._services: list[tuple[Service, str | None]] = []
        self._shown: list[tuple[Service, Lines]] = []
        self.modules: list[Module] = []

        self.choice = QComboBox()
        self.choice.currentIndexChanged.connect(self._chosen)
        self.connect_button = QPushButton(tr("Connect"))
        self.connect_button.clicked.connect(self.connect_server)
        self.add_button = QPushButton(tr("Add…"))
        self.add_button.clicked.connect(self._add)
        self.edit_button = QPushButton(tr("Edit…"))
        self.edit_button.clicked.connect(self._edit)
        self.remove_button = QPushButton(tr("Remove"))
        self.remove_button.clicked.connect(self._remove)
        buttons = QHBoxLayout()
        for button in (
            self.connect_button,
            self.add_button,
            self.edit_button,
            self.remove_button,
        ):
            buttons.addWidget(button)

        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.hide()
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.terms_page = QWidget()
        self.terms_text = QLabel()
        self.terms_text.setWordWrap(True)
        self.terms_text.setTextFormat(Qt.TextFormat.RichText)
        self.terms_text.setOpenExternalLinks(True)
        self.confirm_button = QPushButton(tr("I accept the terms of service"))
        self.confirm_button.clicked.connect(self._confirm)
        self.decline_button = QPushButton(tr("Disconnect"))
        self.decline_button.clicked.connect(self.disconnect_server)
        answers = QHBoxLayout()
        answers.addWidget(self.confirm_button)
        answers.addWidget(self.decline_button)
        self.terms_text.setAlignment(Qt.AlignmentFlag.AlignTop)
        terms = QVBoxLayout(self.terms_page)
        terms.addWidget(scrolled(self.terms_text), 1)
        terms.addLayout(answers)
        self.tabs = QTabWidget()
        self.tabs.currentChanged.connect(self._tab_changed)
        self.pages = QStackedWidget()
        for page in (self.message, self.terms_page, self.tabs):
            self.pages.addWidget(page)
        self.strip = LinesStrip()

        body = QWidget()
        layout = QVBoxLayout(body)
        layout.addWidget(self.choice)
        layout.addLayout(buttons)
        layout.addWidget(self.notice)
        layout.addWidget(self.pages, 1)
        layout.addWidget(self.strip)
        self.setWidget(body)
        self._list_connections(connections.chosen())
        self.disconnect_server()

    # --- connections ----------------------------------------------------------

    def _connection(self) -> connections.Connection:
        found: connections.Connection = self.choice.currentData()
        return found

    def _list_connections(self, chosen: str) -> None:
        self.choice.blockSignals(True)
        self.choice.clear()
        for connection in connections.connections():
            self.choice.addItem(connection.name, connection)
        self.choice.setCurrentIndex(max(0, self.choice.findText(chosen)))
        self.choice.blockSignals(False)
        self._chosen()

    def _chosen(self) -> None:
        """Leave the server of the former choice."""
        own = self._connection() != connections.DEFAULT
        self.edit_button.setEnabled(own)
        self.remove_button.setEnabled(own)
        self.disconnect_server()

    def _add(self) -> None:
        self._change(None)

    def _edit(self) -> None:
        self._change(self._connection())

    def _change(self, connection: connections.Connection | None) -> None:
        former = connection.name if connection else ""
        names = [each.name for each in connections.connections()]
        taken = [name for name in names if name != former]
        dialog = ConnectionDialog(taken, connection, self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted and dialog.connection is not None:
            connections.save(dialog.connection, former)
            self._list_connections(dialog.connection.name)
        dialog.deleteLater()

    def _remove(self) -> None:
        connections.remove(self._connection().name)
        self._list_connections(connections.DEFAULT.name)

    # --- a server -------------------------------------------------------------

    def disconnect_server(self) -> None:
        """Close the modules and drop every request under way."""
        self._leave()
        self._say(tr("Choose a server and connect."))

    def _leave(self) -> None:
        if self._network is not None:
            self._network.close()
            self._network = None
        for module in self.modules:
            module.leave()
        self.modules, self._shown = [], []
        self._services, self._asked = [], []
        while self.tabs.count():
            page = self.tabs.widget(0)
            self.tabs.removeTab(0)
            page.deleteLater()
        self.strip.show_lines(Lines(), None)
        self.notice.hide()

    def _say(self, text: str) -> None:
        self.message.setText(text)
        self.pages.setCurrentWidget(self.message)

    def connect_server(self) -> None:
        """Ask the chosen server what it serves; nothing else before its regulamin."""
        self._leave()
        connection = self._connection()
        connections.choose(connection.name)
        self._say(tr("Connecting to {name}…", name=connection.name))
        self._network = Network(connection.address, connection.authcfg)
        self._network.get_kept(connection.address, self._described)

    def _described(self, answer: Answer) -> None:
        if answer.error:
            self._say(tr("The server did not answer: {why}", why=why(answer)))
            return
        try:
            server = read_server(answer.body, answer.url)
        except ServerError:
            self._say(tr("This address is no server of a Nogat tool."))
            return
        if answer.kept_since is not None:
            self.notice.setText(not_answering(answer.kept_since))
            self.notice.show()
        self._services = [
            (service, server.ogcapi_of(service))
            for service in server.services
            if service.tool in self._kinds
        ]
        if not self._services:
            self._say(tr("This server has no service that Goniec knows."))
            return
        found = dict.fromkeys(each.terms for each, _ in self._services if each.terms)
        self._asked = [each for each in found if not connections.is_confirmed(each)]
        if self._asked:
            self.terms_text.setText(self._terms_html())
            self.pages.setCurrentWidget(self.terms_page)
        else:
            self._open()

    def _terms_html(self) -> str:
        """Return each service whose regulamin is to confirm, with its sources."""
        parts = []
        for service, _ in self._services:
            if service.terms not in self._asked:
                continue
            version = service.terms.version
            link = tr("Terms of service, version {version}", version=version)
            parts.append(
                f"<h3>{escape(service.name)}</h3>"
                + "".join(
                    f"<p>{linked(each)}</p>" for each in service.lines.attribution
                )
                + f'<p><a href="{escape(service.terms.url)}">{escape(link)}</a></p>'
            )
        return "".join(parts)

    def _confirm(self) -> None:
        for terms in self._asked:
            connections.confirm(terms)
        self._open()

    def _open(self) -> None:
        """Open a tab for each service: its module, or why there is none."""
        assert self._network is not None
        self._asked = []
        self.tabs.blockSignals(True)
        for number, (service, _) in enumerate(self._services):
            self._shown.append((service, service.lines))
            self.tabs.addTab(self._page(number), service.name)
        self.tabs.blockSignals(False)
        self.tabs.tabBar().setVisible(self.tabs.count() > 1)
        self.pages.setCurrentWidget(self.tabs)
        self._tab_changed(self.tabs.currentIndex())

    def _page(self, number: int) -> QWidget:
        """Return what a service's tab shows: its module, or why there is none."""
        service, _ = self._services[number]
        kind = self._kinds[service.tool]
        base = service.base(kind.MAJORS)
        if service.state == "unreachable":
            name = service.name
            return _notice(tr("{name} is unavailable now. Try again later.", name=name))
        if base is None:
            return _notice(self._refusal(service, kind))
        if service.is_reading:
            self._look_later(number, base)
            return _notice(
                tr(
                    "{name} is reading its data after a start. Its stations and series "
                    "come in a while: Goniec asks again by itself.",
                    name=service.name,
                )
            )
        if kind.AFTER_READING and kind.AFTER_READING.isdisjoint(service.capabilities):
            self._look(number, base)
            return _notice(tr("Reading…"))
        return self._module(number, base)

    def _module(self, number: int, base: str) -> Module:
        assert self._network is not None
        service, ogcapi = self._services[number]
        context = Context(
            service=service,
            base=base,
            ogcapi=ogcapi,
            network=self._network,
            iface=self._iface,
            show_lines=partial(self._show_lines, number),
        )
        module = self._kinds[service.tool](context)
        self.modules.append(module)
        return module

    # --- a service that still reads its data ----------------------------------

    def _look_later(self, number: int, base: str) -> None:
        network = self._network

        def look() -> None:
            if self._network is network:  # still the same connection
                self._look(number, base)

        QTimer.singleShot(PAUSE_MS, look)

    def _look(self, number: int, base: str) -> None:
        """Ask the service itself what it serves: a front does not say that it reads."""
        assert self._network is not None
        self._network.get(f"{base}/server", partial(self._looked, number, base))

    def _looked(self, number: int, base: str, answer: Answer) -> None:
        """Open the module once the data are read; without an answer as it was."""
        service, ogcapi = self._services[number]
        if not answer.error:
            with contextlib.suppress(ServerError):
                found = read_server(answer.body, answer.url).services
                own = next((each for each in found if each.tool == service.tool), None)
                if own is not None:
                    service = replace(
                        service,
                        capabilities=own.capabilities,
                        lines=own.lines,
                        is_reading=own.is_reading,
                    )
        self._services[number] = (service, ogcapi)
        self._shown[number] = (service, service.lines)
        page = self._page(number) if service.is_reading else self._module(number, base)
        self._put(number, page)

    def _put(self, number: int, page: QWidget) -> None:
        """Show another page in a tab; the tab a person is on stays."""
        current, former = self.tabs.currentIndex(), self.tabs.widget(number)
        self.tabs.blockSignals(True)
        self.tabs.removeTab(number)
        self.tabs.insertTab(number, page, self._shown[number][0].name)
        self.tabs.setCurrentIndex(current)
        self.tabs.blockSignals(False)
        former.deleteLater()
        self._tab_changed(current)

    def _refusal(self, service: Service, kind: type[Module]) -> str:
        return tr(
            "{name} {version} serves version {served} of its API and Goniec knows "
            "version {spoken}. Update Goniec or choose another server.",
            name=service.name,
            version=service.version,
            served=", ".join(sorted(service.api, key=int)),
            spoken=", ".join(kind.MAJORS),
        )

    def _show_lines(self, number: int, lines: Lines) -> None:
        service, _ = self._shown[number]
        self._shown[number] = (service, lines)
        if self.tabs.currentIndex() == number:
            self.strip.show_lines(lines, service.terms)

    def _tab_changed(self, number: int) -> None:
        if 0 <= number < len(self._shown):
            service, lines = self._shown[number]
            self.strip.show_lines(lines, service.terms)


def _notice(text: str) -> QLabel:
    """Return a page of a tab that only says something."""
    notice = QLabel(text)
    notice.setWordWrap(True)
    notice.setTextFormat(Qt.TextFormat.PlainText)
    notice.setAlignment(Qt.AlignmentFlag.AlignTop)
    return notice
