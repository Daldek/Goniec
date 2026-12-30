"""The panel: a connection, its server's regulamin to confirm, and the modules."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Sequence
from dataclasses import replace
from functools import partial
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from qgis.core import QgsProject
from qgis.gui import QgsDockWidget
from qgis.PyQt.QtCore import QEvent, Qt, QTimer, QUrl
from qgis.PyQt.QtGui import QDesktopServices, QShowEvent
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
    Server,
    ServerError,
    Service,
    document_address,
    is_private,
    read_server,
)
from goniec.shell import connections, layer_tree, look
from goniec.shell.feedback import ISSUES, FeedbackDialog, surroundings
from goniec.shell.marks import Marks
from goniec.shell.modules import Context, Module
from goniec.shell.network import Answer, Network, not_answering, why
from goniec.shell.options import address_text, open_login_text
from goniec.shell.strip import LinesStrip
from goniec.shell.terms_page import TermsPage
from goniec.shell.texts import tr
from goniec.shell.widgets import LinkedText, button, frame, label

GUIDE = (
    "https://github.com/Daldek/Obserwator/blob/main/docs/USAGE.md"
    "#deploying-an-instance-for-an-operator"
)
"""How to run a service of one's own."""
PAUSE_MS = 10_000
"""How long before a service that reads its data is asked again."""
SOON_MS, LATER_MS = 60_000, 600_000
"""How long before the server is asked again what it serves: while something does not
answer, and else."""


class _Tab:
    """A service the server names, and what the panel shows for it."""

    def __init__(self, service: Service, ogcapi: str | None) -> None:
        self.service = service
        self.ogcapi = ogcapi
        self.lines = service.lines
        self.page: QWidget = QWidget()
        self.module: Module | None = None
        self.network: Network | None = None

    def leave(self) -> None:
        """Drop the module's requests and have it give back what it took of QGIS."""
        if self.network is not None:
            self.network.close()
        if self.module is not None:
            self.module.leave()
        self.network = self.module = None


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
        self._tabs: list[_Tab] = []
        self._answers = True
        self._asked_at = 0.0
        self._again = QTimer(self)
        self._again.setSingleShot(True)
        self._again.timeout.connect(self._ask_again)
        self._marks = Marks(iface)
        QgsProject.instance().readProject.connect(self._mark_layers)

        self._mark = QLabel()
        self.name = label("Goniec", "tool")
        self.name.setWordWrap(False)
        self.settings_button = QToolButton()
        self.settings_button.setToolTip(tr("Settings of Goniec"))
        self.settings_button.clicked.connect(lambda: open_settings())
        self.feedback_button = QToolButton()
        self.feedback_button.setToolTip(tr("Send feedback"))
        self.feedback_button.clicked.connect(lambda: self.give_feedback())
        self.feedback: FeedbackDialog | None = None
        head = QHBoxLayout()
        head.addWidget(self._mark)
        head.addWidget(self.name)
        head.addStretch()
        head.addWidget(self.feedback_button)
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
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.pages = QStackedWidget()
        for page in (self.message_page, self.start_page, self.tabs):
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
        guide = escape(tr("How to run an Obserwator service of your own"))
        self.guide = LinkedText(f'<a href="{GUIDE}">{guide}</a>')
        buttons = QHBoxLayout()
        buttons.addWidget(self.connect_button)
        buttons.addWidget(button(tr("Settings…"), "", open_settings))
        buttons.addStretch()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(label(tr("Address of a server"), "strong"))
        layout.addWidget(
            label(
                tr(
                    "Goniec shows what a server of Nogat's tools has: for now the "
                    "stations and measurements of Obserwator and the map layers of "
                    "Hydrograf; more tools will follow. Ask the server's operator for "
                    "the address, or run a service of your own. A server that asks for "
                    "a password is added in the settings."
                )
            )
        )
        layout.addWidget(self.address)
        layout.addWidget(self.fault)
        layout.addLayout(buttons)
        layout.addWidget(self.guide)
        layout.addStretch()
        return page

    @property
    def modules(self) -> list[Module]:
        """The modules open now, in the order of their tabs."""
        return [tab.module for tab in self._tabs if tab.module is not None]

    def _current(self) -> _Tab | None:
        """Return the tab a person is on; None while there is none."""
        number = self.tabs.currentIndex()
        return self._tabs[number] if 0 <= number < len(self._tabs) else None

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
        self.feedback_button.setIcon(look.line_icon("feedback"))
        self.strip.text.restyle()
        self.guide.restyle()
        for tab in self._tabs:
            if isinstance(tab.page, (Module, TermsPage)):
                tab.page.restyle()
        self._show_name()
        self._mark_layers()

    def _show_name(self) -> None:
        """Show the mark and the name of the tool of the service shown, as its page."""
        tab = self._current()
        height = self.fontMetrics().height() * 1.4
        if tab is None:
            self.name.setText("Goniec")
            self.name.setStyleSheet("")
            svg = (Path(__file__).parents[1] / "icon.svg").read_text("utf-8")
            self._mark.setPixmap(look.pixmap(svg, height))
            return
        kind = self._kinds[tab.service.tool]
        self.name.setText(tab.service.name)
        self.name.setStyleSheet(f"color: {kind.COLOURS[look.is_dark()]}")
        self._mark.setPixmap(look.pixmap(kind.MARK.read_text("utf-8"), height))

    # --- when it connects -----------------------------------------------------

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802
        """Connect as the panel comes into sight for the first time."""
        super().showEvent(event)
        if self._connection is None:
            QTimer.singleShot(0, self._connect_shown)
        elif time.monotonic() - self._asked_at > SOON_MS / 1000:
            self._again.start(0)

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

    # --- a person's report ----------------------------------------------------

    def give_feedback(self) -> None:
        """Open the form of a report; without a service that takes one, the tracker."""
        shown = self._current()
        tabs = [shown, *self._tabs] if shown else []
        tab = next((each for each in tabs if each.service.gui), None)
        if tab is None or self._network is None or self._connection is None:
            QDesktopServices.openUrl(QUrl(ISSUES))
            return
        address = f"{tab.service.gui}api/feedback"
        self.feedback = FeedbackDialog(
            self,
            tab.service.name,
            urlsplit(address).netloc,
            tab.module.shown_station() if tab.module else None,
            surroundings(self._iface, self._connection.address),
            partial(self._network.post, address),
        )
        self.feedback.accepted.connect(self._thank)
        self.feedback.open()

    def _thank(self) -> None:
        self._iface.messageBar().pushSuccess(
            "Goniec", tr("Thank you! The report has been saved.")
        )

    # --- a server -------------------------------------------------------------

    def disconnect_server(self) -> None:
        """Close the modules and drop every request under way."""
        self._leave()
        self._connection = None
        self._say(tr("Not connected."), has_ways=True)

    def close_down(self) -> None:
        """Give back what the panel took of QGIS; called once, before it goes."""
        self.disconnect_server()
        QgsProject.instance().readProject.disconnect(self._mark_layers)
        self._marks.close()

    def _leave(self) -> None:
        self._again.stop()
        if self._network is not None:
            self._network.close()
            self._network = None
        self._drop_tabs(self._tabs)
        self._marks.clear()
        self.strip.show_lines(Lines(), None)
        self.notice.hide()

    def _drop_tabs(self, gone: Sequence[_Tab]) -> None:
        """Take services out of the panel."""
        self.tabs.blockSignals(True)
        for tab in list(gone):
            tab.leave()
            self.tabs.removeTab(self._tabs.index(tab))
            self._tabs.remove(tab)
            tab.page.deleteLater()
        self.tabs.blockSignals(False)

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
        self._asked_at = time.monotonic()
        if connection.authcfg and not is_private(connection.address):
            self._refuse(open_login_text())
            return
        self._say(tr("Connecting to {name}…", name=connection.name))
        self._network = Network(connection.address, connection.authcfg)
        self._network.get_kept(connection.address, self._described)

    def _described(self, answer: Answer) -> None:
        assert self._connection is not None
        self._answers = not answer.is_down and answer.kept_since is None
        if answer.error:
            name = self._connection.name
            text = tr("No connection to {name}: {why}", name=name, why=why(answer))
            self._refuse(text)
        else:
            try:
                server = read_server(answer.body, answer.url)
            except ServerError:
                self._refuse(tr("This address is no server of a Nogat tool."))
            else:
                if answer.kept_since is not None:
                    self.notice.setText(not_answering(answer.kept_since))
                    self.notice.show()
                self._take(server)
        self._mark_layers()
        self._look_again_later()

    def _take(self, server: Server) -> None:
        """Show the services the server names now; what a person has open stays."""
        pages = [each.gui for each in server.services if each.tool == "hydrolog"]
        self._hydrolog = next(filter(None, pages), None)
        order = list(self._kinds)
        known = [each for each in server.services if each.tool in self._kinds]
        named: dict[tuple[str, str], Service] = {}
        for service in sorted(known, key=lambda each: order.index(each.tool)):
            named.setdefault(self._place_of(service), service)
        if not named:
            self._drop_tabs(self._tabs)
            self.strip.show_lines(Lines(), None)
            self._refuse(tr("This server has no service that Goniec knows."))
            return
        if self._is_new:
            assert self._connection is not None
            self._is_new = False
            self.fault.hide()
            kept = [*connections.connections(), self._connection]
            connections.keep(kept, self._connection.name)
        self._drop_tabs(
            [tab for tab in self._tabs if self._place_of(tab.service) not in named]
        )
        shown = {self._place_of(tab.service): tab for tab in self._tabs}
        for number, (place, service) in enumerate(named.items()):
            ogcapi = server.ogcapi_of(service)
            tab = shown.get(place)
            if tab is None:
                tab = _Tab(service, ogcapi)
                self._tabs.insert(number, tab)
                self._put(tab, self._page(tab))
            elif self._has_changed(tab, service, ogcapi):
                tab.leave()
                tab.service, tab.ogcapi, tab.lines = service, ogcapi, service.lines
                self._put(tab, self._page(tab))
        self._name_tabs()
        self.pages.setCurrentWidget(self.tabs)
        self._tab_changed()

    def _place_of(self, service: Service) -> tuple[str, str]:
        """Return what tells a service of a server from the others."""
        return service.tool, service.base(self._kinds[service.tool].MAJORS) or ""

    def _has_changed(self, tab: _Tab, service: Service, ogcapi: str | None) -> bool:
        """Tell whether a tab is to be made anew for what the server says now.

        An open module stays, also while its service does not answer: a person works
        with it. It goes for terms of service not accepted yet, and for map layers it
        did not have.
        """
        if tab.module is None:
            return (service, ogcapi) != (tab.service, tab.ogcapi)
        is_asked = service.terms is not None and not connections.is_confirmed(
            service.terms
        )
        return is_asked or ogcapi not in (None, tab.ogcapi)

    def _name_tabs(self) -> None:
        """Name the tabs as their operator does, the same names by their tools."""
        names = [tab.service.name for tab in self._tabs]
        for number, tab in enumerate(self._tabs):
            name = names[number]
            if names.count(name) > 1:
                name = tab.service.tool.capitalize()
            self.tabs.setTabText(number, name)
        self.tabs.tabBar().setVisible(self.tabs.count() > 1)

    def _page(self, tab: _Tab) -> QWidget:
        """Return what a service's tab shows: its module, or why there is none."""
        service = tab.service
        kind = self._kinds[service.tool]
        base = service.base(kind.MAJORS)
        if service.state == "unreachable":
            return _notice(
                tr(
                    "{name} is unavailable now. It appears here by itself when it "
                    "answers again.",
                    name=service.name,
                )
            )
        if base is None:
            return _notice(_refusal(service, kind))
        if service.terms is not None and not connections.is_confirmed(service.terms):
            return TermsPage(service, service.terms, partial(self._confirm, tab))
        if service.is_reading:
            self._look_later(tab, base)
            return _notice(
                tr(
                    "{name} is starting. Its stations and series appear here by "
                    "themselves in a while.",
                    name=service.name,
                )
            )
        if kind.AFTER_READING and kind.AFTER_READING.isdisjoint(service.capabilities):
            self._look(tab, base)
            return _notice(tr("Reading…"))
        return self._module(tab, base)

    def _module(self, tab: _Tab, base: str) -> Module:
        assert self._connection is not None
        tab.network = Network(self._connection.address, self._connection.authcfg)
        context = Context(
            server=self._connection.address,
            service=tab.service,
            base=base,
            ogcapi=tab.ogcapi,
            network=tab.network,
            iface=self._iface,
            show_lines=partial(self._show_lines, tab),
            hydrolog=self._hydrolog,
        )
        tab.module = self._kinds[tab.service.tool](context)
        return tab.module

    def _put(self, tab: _Tab, page: QWidget) -> None:
        """Show a page in a tab, a new one or in place of its former page."""
        number = self._tabs.index(tab)
        current, former = self._current_page(), tab.page
        self.tabs.blockSignals(True)
        if (place := self.tabs.indexOf(former)) >= 0:
            self.tabs.removeTab(place)
        tab.page = page
        page.setContentsMargins(0, 8, 0, 0)  # off the line of the tabs
        self.tabs.insertTab(number, page, tab.service.name)
        self.tabs.setCurrentWidget(page if current in (None, former) else current)
        self.tabs.blockSignals(False)
        former.deleteLater()

    def _current_page(self) -> QWidget | None:
        page: QWidget | None = self.tabs.currentWidget()
        return page

    def _confirm(self, tab: _Tab) -> None:
        """Open the service, and any other with the same terms of service."""
        terms = tab.service.terms
        assert terms is not None
        connections.confirm(terms)
        for each in self._tabs:
            if isinstance(each.page, TermsPage) and each.service.terms == terms:
                self._put(each, self._page(each))
        self._name_tabs()
        self._tab_changed()

    # --- what the server serves later on ---------------------------------------

    def _look_again_later(self) -> None:
        """Ask the server again after a while: a service may come, go or come back."""
        if self._network is None:
            return  # an address that is not kept
        is_well = self._answers and bool(self._tabs)
        is_well &= all(tab.service.state != "unreachable" for tab in self._tabs)
        self._again.start(LATER_MS if is_well else SOON_MS)

    def _ask_again(self) -> None:
        """Ask what the server serves, while a person sees the panel."""
        if self._network is None or self._connection is None or not self.isVisible():
            return  # it is asked as the panel is shown
        self._asked_at = time.monotonic()
        self._network.get_kept(self._connection.address, self._seen_again)

    def _seen_again(self, answer: Answer) -> None:
        """Take what the server says now; without its answer all stays as it is."""
        self._answers = not answer.is_down and answer.kept_since is None
        if not answer.error and self._answers:
            with contextlib.suppress(ServerError):
                server = read_server(answer.body, answer.url)
                if not self.notice.isHidden():
                    # opened with the last known answers of a server that was down
                    self._drop_tabs(self._tabs)
                    self.notice.hide()
                self._take(server)
        self._mark_layers()
        self._look_again_later()

    def _mark_layers(self) -> None:
        """Mark the project's layers whose service of this server gives no data."""
        if self._connection is None:
            return
        served = {
            tab.service.tool
            for tab in self._tabs
            if self._answers and tab.service.state != "unreachable"
        }
        reasons = {}
        for layer, tool in layer_tree.of_server(self._connection.address):
            name = tool.capitalize()
            if tool not in served:
                reasons[layer] = tr(
                    "{name} gives no data now. The layer stays in the project and "
                    "works again when the service is back.",
                    name=name,
                )
            elif not layer.isValid():
                reasons[layer] = tr(
                    "{name} did not answer when the project was opened. Open the "
                    "project again to read this layer.",
                    name=name,
                )
        self._marks.show(reasons)

    # --- a service that still reads its data ----------------------------------

    def _look_later(self, tab: _Tab, base: str) -> None:
        def look() -> None:
            if tab in self._tabs:  # still the same connection
                self._look(tab, base)

        QTimer.singleShot(PAUSE_MS, look)

    def _look(self, tab: _Tab, base: str) -> None:
        """Ask the service itself what it serves: a front does not say that it reads."""
        assert self._network is not None
        self._network.get(f"{base}/server", partial(self._looked, tab, base))

    def _looked(self, tab: _Tab, base: str, answer: Answer) -> None:
        """Open the module once the data are read; without an answer as it was."""
        if tab not in self._tabs or tab.module is not None:
            return
        service = tab.service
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
        tab.service, tab.lines = service, service.lines
        page = self._page(tab) if service.is_reading else self._module(tab, base)
        self._put(tab, page)
        self._name_tabs()
        self._tab_changed()

    def _show_lines(self, tab: _Tab, lines: Lines) -> None:
        tab.lines = lines
        if tab is self._current():
            self.strip.show_lines(lines, tab.service.terms)

    def _tab_changed(self, *_: object) -> None:
        if (tab := self._current()) is None:
            return
        if isinstance(tab.page, TermsPage):
            self.strip.show_lines(Lines(), None)  # the page itself has them
        else:
            self.strip.show_lines(tab.lines, tab.service.terms)
        self._show_name()


def _refusal(service: Service, kind: type[Module]) -> str:
    """Say which side is to be updated when Goniec does not speak a service's API."""
    is_newer = max(map(int, service.api)) > max(map(int, kind.MAJORS))
    given = {
        "name": service.name,
        "version": service.version,
        "served": ", ".join(sorted(service.api, key=int)),
        "spoken": ", ".join(kind.MAJORS),
    }
    if is_newer:
        return tr(
            "{name} {version} is newer than this Goniec: update Goniec in „Plugins → "
            "Manage and Install Plugins…”. (The service speaks version {served} of its "
            "API, Goniec version {spoken}.)",
            **given,
        )
    return tr(
        "{name} {version} is older than this Goniec needs: its operator can update it. "
        "(The service speaks version {served} of its API, Goniec version {spoken}.)",
        **given,
    )


def _notice(text: str) -> QLabel:
    """Return a page of a tab that only says something."""
    notice = label(text)
    notice.setAlignment(Qt.AlignmentFlag.AlignTop)
    return notice
