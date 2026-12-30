"""The latest values of a station, as „Pomiary bieżące” of Obserwator's page."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime, timedelta, timezone
from functools import partial

from qgis.PyQt.QtWidgets import QGridLayout, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from goniec.obserwator import answers, symbols, words
from goniec.obserwator.answers import Current, Pages, Reading, Station
from goniec.obserwator.series import unverified_text
from goniec.server import AnswerError, Lines
from goniec.shell import look
from goniec.shell.modules import Context
from goniec.shell.network import Answer, Latest, not_understood, why
from goniec.shell.texts import tr
from goniec.shell.widgets import Elided, button, emptied, frame, label

_WITH_STATES = "IMGW"
"""The provider whose water states ``current hydro-states`` gives, and no other's."""
_STATES_HOLD = timedelta(minutes=10)
"""How long the states serve: the command gives those of every station at once."""


class CurrentValues(QWidget):  # type: ignore[misc]
    """The latest values of the chosen station.

    Parameters
    ----------
    context : Context
        The module's context.
    show_lines : callable
        Takes the lines of the values shown.
    """

    def __init__(self, context: Context, show_lines: Callable[[Lines], None]) -> None:
        super().__init__()
        self._base = context.base
        self._show_lines = show_lines
        self._asking = Latest(context.network)
        self._asking_states = Latest(context.network)
        self._station: Station | None = None
        self._is_served = True
        self._states: dict[str, str] = {}
        self._states_at: datetime | None = None
        self.definitions: Mapping[str, answers.Definition] = {}
        self.values: list[tuple[str, str, str]] = []

        self._mark = QLabel()
        self.state = label("", "strong")
        self._heading = QWidget()
        heading = QHBoxLayout(self._heading)
        heading.setContentsMargins(0, 0, 0, 0)
        heading.addWidget(self._mark)
        heading.addWidget(self.state, 1)
        figures = QWidget()
        self._figures = QGridLayout(figures)
        self._figures.setContentsMargins(0, 0, 0, 0)
        self._figures.setSpacing(6)
        for column in (0, 1):
            self._figures.setColumnStretch(column, 1)
        self.text = label("", "muted")
        self.refresh_button = button(tr("Refresh"), "", self.ask)
        below = QHBoxLayout()
        below.addWidget(self.refresh_button)
        below.addWidget(self.text, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self._heading)
        layout.addWidget(figures)
        layout.addLayout(below)

    def set_station(self, station: Station, is_served: bool) -> None:
        """Ask for the values of a station.

        Parameters
        ----------
        station : Station
            The station.
        is_served : bool
            Whether the server names a layer of the latest readings of its kind.
        """
        self._station, self._is_served = station, is_served
        self.ask()

    def drop(self) -> None:
        """Show nothing and take no answer that is still to come."""
        self._station = None
        self._asking.drop()
        self._asking_states.drop()
        self._show(Current((), Lines()))

    def ask(self) -> None:
        """Ask for the values again."""
        if self._station is None:
            return
        self._asking_states.drop()
        self._show(Current((), Lines()))
        self.text.setText(tr("Reading…"))
        url = answers.query(
            self._base,
            "current read",
            provider=self._station.provider,
            kind=self._station.kind,
            station=self._station.code,
        )
        self._asking.get(url, self._answered)

    def _answered(self, answer: Answer) -> None:
        if answer.error:
            self.text.setText(self._no_values(answer))
            return
        try:
            current = answers.read_current(answer.body)
        except AnswerError:
            self.text.setText(not_understood())
            return
        if not current.readings:
            self.text.setText(tr("No current measurements of this station."))
            return
        self._show(current)
        self._show_lines(current.lines)
        assert self._station is not None
        if (self._station.provider, self._station.kind) == (_WITH_STATES, "hydro"):
            self._ask_states()

    def _no_values(self, answer: Answer) -> str:
        """Return why there are no latest values.

        A server refuses those it does not offer in the words of its options; the list
        of its collections says for whose stations it has them.
        """
        if answer.status in (400, 403) and not self._is_served:
            return tr("No current measurements of this provider's stations.")
        return why(answer)

    # --- the values -----------------------------------------------------------

    def _show(self, current: Current) -> None:
        self._show_lines(Lines())
        self._heading.hide()
        emptied(self._figures)
        now = datetime.now(timezone.utc)
        self.values = []
        for number, each in enumerate(current.readings):
            datum = self._station.level_datum if self._station else None
            name = words.variable_words(each.variable, self.definitions)
            text = f"{answers.shown(each.value)} {answers.unit_text(each.unit)}".strip()
            if datum and each.variable == "H":
                name = words.level_heading()
                if each.unit == "cm" and each.value is not None:
                    text = words.level_value(answers.level_metres(each.value), datum)
            row = (
                name,
                text,
                f"{answers.time_text(each.time)} UTC",
            )
            self.values.append(row)
            tile = _tile(*row, each.days_old(now))
            self._figures.addWidget(tile, number // 2, number % 2)
            if each.variable == "P" and each.period == "PT10M":
                self._show_rain(each, now)
        is_verified = all(each.tier == "verified" for each in current.readings)
        self.text.setText("" if is_verified else unverified_text())

    def _show_rain(self, reading: Reading, now: datetime) -> None:
        name = symbols.rain(None if reading.days_old(now) else reading.value)
        self._show_class("meteo", symbols.RAIN[name], False, words.rain_text(name))

    def _show_class(self, kind: str, colour: str, is_hollow: bool, text: str) -> None:
        height = self.fontMetrics().height() * 1.1
        self._mark.setPixmap(
            look.pixmap(
                symbols.symbol(kind, colour, is_hollow, is_dark=look.is_dark()), height
            )
        )
        self.state.setText(text)
        self._heading.show()

    # --- the water state ------------------------------------------------------

    def _ask_states(self) -> None:
        now = datetime.now(timezone.utc)
        if self._states_at is not None and now - self._states_at < _STATES_HOLD:
            self._show_state()
            return
        self._states = {}
        self._ask_states_from(Pages(), None)

    def _ask_states_from(self, pages: Pages, cursor: str | None) -> None:
        url = answers.query(
            self._base, "current hydro-states", limit=1000, cursor=cursor
        )
        self._asking_states.get(url, partial(self._states_answered, pages))

    def _states_answered(self, pages: Pages, answer: Answer) -> None:
        """Take the states; the values stand without them."""
        if answer.error:
            return
        try:
            states, cursor = answers.read_water_states(answer.body)
        except AnswerError:
            return
        self._states |= states
        if following := pages.next(cursor):
            self._ask_states_from(pages, following)
            return
        self._states_at = datetime.now(timezone.utc)
        self._show_state()

    def _show_state(self) -> None:
        assert self._station is not None
        key, is_outdated = symbols.water_state(self._states.get(self._station.code))
        text = words.state_text(key, is_outdated)
        self._show_class("hydro", symbols.WATER_STATES[key], is_outdated, text)


def _tile(name: str, value: str, time: str, days_old: int | None) -> QWidget:
    """Return a value with its name over it and its time under it."""
    tile = frame("figure")
    layout = QVBoxLayout(tile)
    layout.setContentsMargins(8, 6, 8, 6)
    layout.setSpacing(1)
    shown = label(value, "value")
    layout.addWidget(Elided(name, "small"))
    layout.addWidget(shown)
    layout.addWidget(label(time, "small"))
    if days_old is not None:
        font = shown.font()
        font.setStrikeOut(True)
        shown.setFont(font)
        shown.setProperty("state", "old")
        layout.addWidget(label(tr("not current: {days} d ago", days=days_old), "small"))
    layout.addStretch()
    return tile
