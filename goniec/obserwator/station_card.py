"""The card of a station: its heading and its sections, as on Obserwator's page."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace
from functools import partial

from qgis.PyQt.QtCore import pyqtSignal
from qgis.PyQt.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from goniec.obserwator.answers import Dataset, Definition, Provider, Station
from goniec.obserwator.current import CurrentValues
from goniec.obserwator.series import SeriesSection
from goniec.obserwator.words import Registry, described, kind_text
from goniec.server import Lines
from goniec.shell import look
from goniec.shell.modules import Context
from goniec.shell.scroll import scrolled
from goniec.shell.texts import tr
from goniec.shell.widgets import Card, Flow, button, emptied, label


class StationCard(QWidget):  # type: ignore[misc]
    """What there is of the chosen station.

    Attributes
    ----------
    left : pyqtSignal
        A person goes back to the list.

    Parameters
    ----------
    context : Context
        The module's context.
    show_lines : callable
        Takes the place, ``current`` or ``series``, and the lines of what is there.
    """

    left = pyqtSignal()

    def __init__(
        self, context: Context, show_lines: Callable[[str, Lines], None]
    ) -> None:
        super().__init__()
        capabilities = context.service.capabilities
        self.station: Station | None = None
        self._datasets: Mapping[str, Dataset] = {}
        self._definitions: Mapping[str, Definition] = {}
        self._is_live = self._has_current = False
        self._detailed_datum: str | None = None

        self.back_button = button(tr("Stations"), "", self.left.emit)
        self.center_button = QPushButton(tr("Show on the map"))
        self.title = label("", "title")
        self.river = label("", "muted")
        chips = QWidget()
        self._chips = Flow(chips)
        above = QHBoxLayout()
        above.addWidget(self.back_button)
        above.addStretch()
        above.addWidget(self.center_button)

        self.about: list[tuple[str, str]] = []
        self._about = QFormLayout()
        self._about.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self._about.setVerticalSpacing(5)
        about = Card(tr("Information on the station"), False)
        about.body.addLayout(self._about)
        self.cards = [about]
        self.current: CurrentValues | None = None
        self.series: SeriesSection | None = None
        if "current" in capabilities:
            self.current = CurrentValues(context, partial(show_lines, "current"))
            self._current_card = Card(tr("Current measurements"), True)
            self._current_card.body.addWidget(self.current)
            self.cards.append(self._current_card)
        if "series" in capabilities:
            self.series = SeriesSection(
                context, partial(show_lines, "series"), self._show_datum
            )
            card = Card(tr("Measurement data"), True)
            card.body.addWidget(self.series)
            files = Card(tr("Download"), False)
            files.body.addWidget(self.series.files)
            files.fold.toggled.connect(self.series.files.set_open)
            self.cards += [card, files]

        body = QWidget()
        body.setProperty("role", "page")
        sections = QVBoxLayout(body)
        sections.setContentsMargins(0, 0, 0, 0)
        for each in self.cards:
            sections.addWidget(each)
        sections.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(above)
        layout.addWidget(self.title)
        layout.addWidget(self.river)
        layout.addWidget(chips)
        layout.addWidget(scrolled(body), 1)
        self.restyle()

    def restyle(self) -> None:
        """Draw the icons in the colours of the theme."""
        self.back_button.setIcon(look.line_icon("back"))
        self.center_button.setIcon(look.line_icon("pin"))
        for card in self.cards:
            card.paint_arrow()
        if self.series is not None:
            self.series.restyle()

    def set_station(
        self, station: Station, provider: Provider | None, has_current: bool
    ) -> None:
        """Show a station: its description, its latest values and its series."""
        self.station = station
        self._detailed_datum = None
        self.title.setText(station.name)
        self.river.setText(station.river)
        self.river.setVisible(bool(station.river))
        self.center_button.setEnabled(station.point is not None)
        emptied(self._chips)
        for text in (
            station.code,
            provider.name if provider else station.provider,
            kind_text(station.kind),
            station.years,
        ):
            if text:
                self._chips.addWidget(label(text, "chip"))
        state = label(tr("in operation") if station.is_active else tr("closed"), "chip")
        state.setProperty("state", "ok" if station.is_active else "closed")
        self._chips.addWidget(state)
        self._describe()
        self._has_current = has_current
        self._ask_current()
        if self.series is not None:
            self.series.set_station(station, provider)

    def set_provider(self, provider: Provider | None) -> None:
        """Take the provider, whose registry came after the station was chosen."""
        if self.series is not None:
            self.series.files.set_provider(provider)

    def _show_datum(self, datum: str) -> None:
        """Show the level as an elevation: only the station's own document says so."""
        self._detailed_datum = datum
        self._describe()
        self._ask_current()

    def leave_station(self) -> None:
        """Drop what is under way, as a person goes back to the list."""
        self.station = None
        self._ask_current()
        if self.series is not None:
            self.series.leave_station()

    def _detailed_station(self, station: Station) -> Station:
        if self._detailed_datum:
            return replace(
                station,
                properties={**station.properties, "level_datum": self._detailed_datum},
            )
        return station

    def set_live(self, is_live: bool) -> None:
        """Show the current measurements, or ask for none."""
        self._is_live = is_live
        if self.current is not None:
            self._current_card.setVisible(is_live)
            self._ask_current()

    def _ask_current(self) -> None:
        if self.current is None:
            return
        if self._is_live and self.station is not None:
            self.current.set_station(
                self._detailed_station(self.station), self._has_current
            )
        else:
            self.current.drop()

    def set_datasets(self, datasets: Mapping[str, Dataset]) -> None:
        """Take the registry of the data."""
        self._datasets = datasets
        if self.series is not None:
            self.series.set_datasets(datasets)
        self._describe()

    def set_definitions(self, definitions: Mapping[str, Definition]) -> None:
        """Take what each variable is, in the words of the server."""
        self._definitions = definitions
        if self.current is not None:
            self.current.definitions = definitions
        if self.series is not None:
            self.series.set_definitions(definitions)
        self._describe()

    def _describe(self) -> None:
        if self.station is None:
            return
        self.about = described(
            self._detailed_station(self.station),
            Registry(self._definitions, self._datasets),
        )
        while self._about.rowCount():
            self._about.removeRow(0)
        for name, value in self.about:
            self._about.addRow(label(name, "muted"), label(value))
