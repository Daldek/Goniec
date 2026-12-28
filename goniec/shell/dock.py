"""The panel: a connection, its server's regulamin to confirm, and the modules."""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from qgis.gui import QgsDockWidget
from qgis.PyQt.QtCore import QEvent, Qt, QTimer
from qgis.PyQt.QtGui import QShowEvent
from qgis.PyQt.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QStackedWidget,
    QTabWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from goniec.server import (
    Lines,
    ServerError,
    Service,
    Terms,
    document_address,
    read_server,
)
from goniec.shell import connections, look
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, Network, not_answering, why
from goniec.shell.options import address_text
from goniec.shell.scroll import scrolled
from goniec.shell.strip import LinesStrip, linked
from goniec.shell.texts import tr
from goniec.shell.widgets import button, frame, label

GUIDE = (
    "https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md"
    "#deploying-an-instance-for-an-operator"
)
"""How to run a service of one's own."""
PAUSE_MS = 10_000
"""How long before a service that reads its data is asked again."""


class GoniecDock(QgsDockWidget):  # type: ignore[misc]
    """The panel of the plugin: it connects by itself once a person sees it.

    Parameters
    ----------
    iface : QgisInterface
        QGIS's window.
    kinds : sequence of Module subclasses
        The modules it knows.
    open_settings : callable
        Opens the page of the connections.
    """

    def __init__(
        self,
        iface: Any,
        kinds: Sequence[type[Module]],
        open_settings: Callable[[], None],
    ) -> None:
        super().__init__("Goniec")
        self.setObjectName("GoniecDock")
        self._iface = iface
        self._kinds = {kind.TOOL: kind for kind in kinds}
        self._connection: connections.Connection | None = None
        self._is_new = False
        self._network: Network | None = None
        self._asked: list[Terms] = []
        self._services: list[tuple[Service, str | None]] = []
        self._shown: list[tuple[Service, Lines]] = []
        self.modules: list[Module] = []

        self._mark = QLabel()
        self.name = label("Goniec", "tool")
        self.name.setWordWrap(False)
        self.settings_button = QToolButton()
        self.settings_button.setToolTip(tr("Settings of Goniec"))
        self.settings_button.clicked.connect(lambda: open_settings())
        head = QHBoxLayout()
        head.addWidget(self._mark)
        head.addWidget(self.name)
        head.addStretch()
        head.addWidget(self.settings_button)

        self.notice = label("", "notice")
        self.notice.hide()
        self.message = label()
        self.ways = QWidget()
        self.again_button = button(tr("Try again"), "primary", self.connect_server)
        self.way_button = button(tr("Settings…"), "", open_settings)
        ways = QHBoxLayout(self.ways)
        ways.setContentsMargins(0, 0, 0, 0)
        ways.addWidget(self.again_button)
        ways.addWidget(self.way_button)
        ways.addStretch()
        self.message_page = QWidget()
        message = QVBoxLayout(self.message_page)
        message.setContentsMargins(0, 0, 0, 0)
        message.addWidget(self.message)
        message.addWidget(self.ways)
        message.addStretch()
        self.start_page = self._start_page(open_settings)
        self.terms_page = QWidget()
        self.terms_text = QLabel()
        self.terms_text.setWordWrap(True)
        self.terms_text.setTextFormat(Qt.TextFormat.RichText)
        self.terms_text.setOpenExternalLinks(True)
        self.terms_text.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.confirm_button = button(
            tr("I accept the terms of service"), "primary", self._confirm
        )
        self.decline_button = button(tr("I do not accept"), "", self._decline)
        answers = QHBoxLayout()
        answers.addWidget(self.confirm_button)
        answers.addWidget(self.decline_button)
        answers.addStretch()
        terms = QVBoxLayout(self.terms_page)
        terms.setContentsMargins(0, 0, 0, 0)
        terms.addWidget(scrolled(self.terms_text), 1)
        terms.addLayout(answers)
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.pages = QStackedWidget()
        for page in (self.message_page, self.start_page, self.terms_page, self.tabs):
            self.pages.addWidget(page)
        self.strip = LinesStrip()

        self._body = QWidget()
        self._body.setObjectName("goniec")
        self._body.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(self._body)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.addLayout(head)
        layout.addWidget(frame("rule"))
        layout.addWidget(self.notice)
        layout.addWidget(self.pages, 1)
        layout.addWidget(frame("rule"))
        layout.addWidget(self.strip)
        self.setWidget(self._body)
        self._style = ""
        self._restyle()
        self.disconnect_server()

    def _start_page(self, open_settings: Callable[[], None]) -> QWidget:
        """Return the page of the first use: it asks for the address of a service."""
        page = QWidget()
        self.address = QLineEdit()
        self.address.setPlaceholderText("https://example.org")
        self.address.returnPressed.connect(self._take_address)
        self.connect_button = button(tr("Connect"), "primary", self._take_address)
        self.fault = label("", "notice")
        self.fault.hide()
        self.guide = QLabel()
        self.guide.setWordWrap(True)
        self.guide.setTextFormat(Qt.TextFormat.RichText)
        self.guide.setOpenExternalLinks(True)
        guide = escape(tr("How to run an Obserwator service of your own"))
        self.guide.setText(f'<a href="{GUIDE}">{guide}</a>')
        buttons = QHBoxLayout()
        buttons.addWidget(self.connect_button)
        buttons.addWidget(button(tr("Settings…"), "", open_settings))
        buttons.addStretch()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label(tr("Address of an Obserwator service"), "strong"))
        layout.addWidget(
            label(
                tr(
                    "Goniec shows the stations and measurements of an Obserwator "
                    "service. Ask its operator for the address, or run a service of "
                    "your own. One that asks for a password is added in the settings."
                )
            )
        )
        layout.addWidget(self.address)
        layout.addWidget(self.fault)
        layout.addLayout(buttons)
        layout.addWidget(self.guide)
        layout.addStretch()
        return page

    # --- how it looks ---------------------------------------------------------

    def changeEvent(self, event: QEvent) -> None:  # noqa: N802
        """Follow QGIS's theme and font."""
        super().changeEvent(event)
        kinds = QEvent.Type
        if event.type() in (
            kinds.PaletteChange,
            kinds.ApplicationPaletteChange,
            kinds.StyleChange,
            kinds.FontChange,
            kinds.ApplicationFontChange,
        ):
            self._restyle()

    def _restyle(self) -> None:
        style = look.sheet(QApplication.font())
        if style == self._style:
            return  # its own change comes back as an event
        self._style = style
        self._body.setStyleSheet(style)
        self.settings_button.setIcon(look.line_icon("settings"))
        look.colour_links(self.terms_text, self.strip.text, self.guide)
        for module in self.modules:
            module.restyle()
        self._show_name()

    def _show_name(self) -> None:
        """Show the mark and the name of the tool of the service shown, as its page."""
        number = self.tabs.currentIndex()
        height = self.fontMetrics().height() * 1.4
        if not 0 <= number < len(self._shown):
            self.name.setText("Goniec")
            self.name.setStyleSheet("")
            svg = (Path(__file__).parents[1] / "icon.svg").read_text("utf-8")
            self._mark.setPixmap(look.pixmap(svg, height))
            return
        service, _ = self._shown[number]
        kind = self._kinds[service.tool]
        self.name.setText(service.name)
        self.name.setStyleSheet(f"color: {kind.COLOURS[look.is_dark()]}")
        self._mark.setPixmap(look.pixmap(kind.MARK.read_text("utf-8"), height))

    # --- when it connects -----------------------------------------------------

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        """Connect as the panel comes into sight for the first time."""
        super().showEvent(event)
        if self._connection is None:
            QTimer.singleShot(0, self._connect_shown)

    def _connect_shown(self) -> None:
        if self._connection is None and self.isVisible():
            self.connect_server()

    def settings_changed(self) -> None:
        """Take the connection in use now; the one shown stays when it is the same."""
        if self._connection not in (None, connections.current()):
            self.disconnect_server()
        if self.isVisible() and (self._network is None or self.has_failed()):
            self.connect_server()

    def has_failed(self) -> bool:
        """Tell whether the panel says what is wrong in place of the server's data."""
        return self.pages.currentWidget() is self.message_page

    # --- a server -------------------------------------------------------------

    def disconnect_server(self) -> None:
        """Close the modules and drop every request under way."""
        self._leave()
        self._connection = None
        self._say(tr("Not connected."), has_ways=True)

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

    def _say(self, text: str, has_ways: bool = False) -> None:
        """Say something in place of the data, with the ways out of it."""
        self.message.setText(text)
        self.message.setProperty("role", "notice" if has_ways else "")
        self.message.style().unpolish(self.message)
        self.message.style().polish(self.message)
        self.ways.setVisible(has_ways)
        self.pages.setCurrentWidget(self.message_page)
        self._show_name()

    def connect_server(self) -> None:
        """Connect to the server in use; without one ask for its address."""
        if (connection := connections.current()) is None:
            self._leave()
            self._connection = None
            self.pages.setCurrentWidget(self.start_page)
        else:
            self._connect(connection, is_new=False)

    def _take_address(self) -> None:
        """Try the address a person gave; it is kept once a service answers there."""
        try:
            address = document_address(self.address.text())
        except ServerError as error:
            self._show_fault(address_text(error))
            return
        name = urlsplit(address).netloc
        self._connect(connections.Connection(name, address), is_new=True)

    def _show_fault(self, text: str) -> None:
        """Say under the address why it does not do."""
        self.fault.setText(text)
        self.fault.show()
        self.pages.setCurrentWidget(self.start_page)

    def _refuse(self, text: str) -> None:
        """Say why a server cannot be shown, a new one where its address stands."""
        if self._is_new:
            self._leave()
            self._connection = None
            self._show_fault(text)
        else:
            self._say(text, has_ways=True)

    def _connect(self, connection: connections.Connection, is_new: bool) -> None:
        """Ask a server what it serves; nothing else before its regulamin."""
        self._leave()
        self._connection, self._is_new = connection, is_new
        self._say(tr("Connecting to {name}…", name=connection.name))
        self._network = Network(connection.address, connection.authcfg)
        self._network.get_kept(connection.address, self._described)

    def _described(self, answer: Answer) -> None:
        assert self._connection is not None
        if answer.error:
            name = self._connection.name
            text = tr("No connection to {name}: {why}", name=name, why=why(answer))
            self._refuse(text)
            return
        try:
            server = read_server(answer.body, answer.url)
        except ServerError:
            self._refuse(tr("This address is no server of a Nogat tool."))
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
            self._refuse(tr("This server has no service that Goniec knows."))
            return
        if self._is_new:
            self._is_new = False
            self.fault.hide()
            kept = [*connections.connections(), self._connection]
            connections.keep(kept, self._connection.name)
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
                f'<p><a href="{escape(service.terms.url)}">{escape(link)}</a></p>'
                + "".join(
                    f"<p>{linked(each)}</p>" for each in service.lines.attribution
                )
            )
        return "".join(parts)

    def _confirm(self) -> None:
        for terms in self._asked:
            connections.confirm(terms)
        self._open()

    def _decline(self) -> None:
        self._leave()
        self._say(
            tr("The terms of service are not accepted, so Goniec shows no data."),
            has_ways=True,
        )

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
                    "{name} is starting. Its stations and series appear here by "
                    "themselves in a while.",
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
            self._show_name()


def _notice(text: str) -> QLabel:
    """Return a page of a tab that only says something."""
    notice = label(text)
    notice.setAlignment(Qt.AlignmentFlag.AlignTop)
    return notice
