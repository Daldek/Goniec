"""The list of stations with its filters, as the panel „Stacje” of Obserwator's page."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from functools import partial

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QRect,
    QSize,
    Qt,
    pyqtSignal,
)
from qgis.PyQt.QtGui import QColor, QIcon, QPainter
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLineEdit,
    QListView,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from goniec.obserwator import answers, catalog
from goniec.obserwator.answers import Provider, Station
from goniec.obserwator.symbols import symbol
from goniec.obserwator.words import country_text, kind_text, kinds_text
from goniec.shell import look
from goniec.shell.scroll import scrolled
from goniec.shell.texts import tr
from goniec.shell.widgets import (
    Elided,
    ElidedCheckBox,
    button,
    emptied,
    frame,
    label,
    tip,
)

_ACTIVE = "goniec/active_only"
_FILTERS = "goniec/filters_open"
_LEAST_ROWS = 4
"""The rows of the list that stay in sight in the lowest panel."""


class Stations(QAbstractListModel):  # type: ignore[misc]
    """The stations the search and the filters leave."""

    def __init__(self) -> None:
        super().__init__()
        self.stations: list[Station] = []

    def show(self, stations: list[Station]) -> None:
        """Show these stations."""
        self.beginResetModel()
        self.stations = stations
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | None = None) -> int:  # noqa: N802
        """Return how many there are."""
        return len(self.stations)

    def data(self, index: QModelIndex, role: int = 0) -> str | None:
        """Return a station's name and code; `Row` draws the rest."""
        station = self.stations[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return f"{station.name} · {station.code}"
        return None


class Row(QStyledItemDelegate):  # type: ignore[misc]
    """Draws a station as the page's list does: symbol, name, code and a second line."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.providers: Mapping[str, Provider] = {}
        self._symbols: dict[tuple[object, ...], object] = {}

    def facts(self, station: Station) -> str:
        """Return the second line: river or kind, provider, years, what it lacks."""
        provider = self.providers.get(station.provider)
        parts = (
            station.river or kind_text(station.kind),
            provider.name if provider else station.provider,
            station.years or ("" if station.has_data else tr("in the catalog only")),
            "" if station.is_active else tr("closed"),
            "" if station.point else tr("no coordinates"),
        )
        return " · ".join(part for part in parts if part)

    def sizeHint(  # noqa: N802
        self, option: QStyleOptionViewItem, index: QModelIndex
    ) -> QSize:
        """Return two lines and their margins."""
        return QSize(160, int(option.fontMetrics.height() * 1.95) + 9)

    def paint(
        self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex
    ) -> None:
        """Draw a row."""
        station = index.model().stations[index.row()]
        found, box = look.tokens(), option.rect
        painter.save()
        if option.state & QStyle.StateFlag.State_Selected:
            painter.fillRect(box, QColor(found["accent-soft"]))
            painter.fillRect(
                QRect(box.x(), box.y(), 3, box.height()), QColor(found["accent"])
            )
        elif option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(box, QColor(found["surface-2"]))
        size = option.fontMetrics.height()
        inside = box.adjusted(size * 2, 4, -6, -4)
        self._draw_symbol(painter, station, box, size)

        base = option.font
        first = QRect(inside.x(), inside.y(), inside.width(), size)
        small = look.sized(base, look.SMALL)
        painter.setFont(small)
        painter.setPen(QColor(found["text-2"]))
        sides = Qt.AlignmentFlag.AlignVCenter
        code = painter.fontMetrics().horizontalAdvance(station.code)
        painter.drawText(first, sides | Qt.AlignmentFlag.AlignRight, station.code)
        painter.setPen(QColor(found["text"]))
        painter.setFont(look.sized(base, 1, bold=True))
        self._write(painter, first.adjusted(0, 0, -code - 8, 0), station.name)
        second = first.translated(0, int(size * 1.02))
        painter.setFont(small)
        painter.setPen(QColor(found["text-2"]))
        self._write(painter, second, self.facts(station))
        painter.restore()

    def _draw_symbol(
        self, painter: QPainter, station: Station, box: QRect, size: int
    ) -> None:
        ratio = QApplication.instance().devicePixelRatio()
        height = round(size * 0.85)
        is_dark = look.is_dark()
        key = (
            station.kind,
            station.has_data,
            station.is_active,
            is_dark,
            height * ratio,
        )
        if key not in self._symbols:
            svg = symbol(
                station.kind,
                is_hollow=not station.has_data,
                opacity=1 if station.is_active else 0.5,
                is_dark=is_dark,
            )
            self._symbols[key] = look.pixmap(svg, height)
        shown = self._symbols[key]
        width = shown.width() / shown.devicePixelRatio()  # type: ignore[attr-defined]
        x = box.x() + size + 1 - width / 2
        painter.drawPixmap(int(x), box.y() + (box.height() - height) // 2, shown)

    @staticmethod
    def _write(painter: QPainter, box: QRect, text: str) -> None:
        elided = painter.fontMetrics().elidedText(
            text, Qt.TextElideMode.ElideRight, box.width()
        )
        painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, elided)


class StationList(QWidget):  # type: ignore[misc]
    """The search, the filters, the count and the list.

    Attributes
    ----------
    chosen : pyqtSignal
        The station a person clicked, or went to with the keys.
    """

    chosen = pyqtSignal(object)

    def __init__(self) -> None:
        super().__init__()
        self._all: list[Station] = []
        self._countries: dict[str, str | None] = {}
        self._without: set[str] = set()
        self._groups: set[tuple[str | None, str]] = set()
        self.kinds: dict[str, QCheckBox] = {}
        self.chips: dict[tuple[str | None, str], QPushButton] = {}

        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Name, river or code"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._list)
        self._lens = self.search.addAction(
            QIcon(), QLineEdit.ActionPosition.LeadingPosition
        )
        self.fold = button("", "link", self._fold)
        self.fold.setCheckable(True)
        self.fold.setChecked(QgsSettings().value(_FILTERS, True, type=bool))
        above = QHBoxLayout()
        above.addWidget(self.search, 1)
        above.addWidget(self.fold)

        self.filters = QWidget()
        self.filters.setProperty("role", "page")
        self._kinds_box = frame("box")
        self._kinds = QVBoxLayout(self._kinds_box)
        self._kinds.setContentsMargins(8, 6, 8, 6)
        self._kinds.setSpacing(3)
        self.all_button = button(tr("check all"), "link", self._check_all)
        self.none_button = button(tr("uncheck all"), "link", self._check_none)
        links = QHBoxLayout()
        links.addWidget(self.all_button)
        links.addWidget(self.none_button)
        links.addStretch()
        self._kinds.addLayout(links)
        self._rows = QWidget()
        self._chips = QVBoxLayout(self._rows)
        self._chips.setContentsMargins(0, 0, 0, 0)
        self._chips.setSpacing(3)
        self.active = QCheckBox(tr("in operation only"))
        self.active.setChecked(QgsSettings().value(_ACTIVE, True, type=bool))
        self.active.toggled.connect(self._active_changed)
        filters = QVBoxLayout(self.filters)
        filters.setContentsMargins(0, 0, 0, 0)
        filters.setSpacing(6)
        filters.addWidget(self._kinds_box)
        filters.addWidget(label(tr("Stations with series of measurements"), "heading"))
        filters.addWidget(self._rows)
        filters.addWidget(self.active)

        self._filters_area = scrolled(self.filters)
        self._filters_area.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        self._filters_area.setMinimumHeight(4 * self.fontMetrics().height())

        self.count = label("", "muted")
        self.pick_button = QPushButton(tr("Pick on the map"))
        self.pick_button.setCheckable(True)
        self.pick_button.setProperty("role", "chip")
        counts = QHBoxLayout()
        counts.addWidget(self.count, 1)
        counts.addWidget(self.pick_button)
        self.none = label("", "muted")
        self.clear_button = QPushButton(tr("Clear the filters"))
        self.clear_button.clicked.connect(self.clear)
        self.model = Stations()
        self.list = QListView()
        self.list.setModel(self.model)
        self.list.setUniformItemSizes(True)
        self.list.setMouseTracking(True)
        self.list.setFrameShape(QFrame.Shape.NoFrame)
        self.list.setVerticalScrollMode(QListView.ScrollMode.ScrollPerPixel)
        self.row = Row(self.list)
        self.list.setItemDelegate(self.row)
        self.list.clicked.connect(self._clicked)
        self.list.activated.connect(self._clicked)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(above)
        layout.addWidget(self._filters_area)
        layout.addLayout(counts)
        layout.addWidget(frame("rule"))
        layout.addWidget(self.none)
        layout.addWidget(self.clear_button)
        layout.addWidget(self.list, 1)
        # the filters have their whole height first
        self.list.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored
        )
        self.list.setMinimumHeight(_LEAST_ROWS * 2 * self.fontMetrics().height())
        self.restyle()
        self._fold()

    def restyle(self) -> None:
        """Draw the icons in the colours of the theme."""
        self._lens.setIcon(look.line_icon("search"))
        for kind, box in self.kinds.items():
            box.setIcon(_icon(kind, box))
        for (_, kind), chip in self.chips.items():
            chip.setIcon(_icon(kind, chip))
        self.list.viewport().update()

    # --- what there is --------------------------------------------------------

    def set_stations(
        self, stations: Sequence[Station], providers: Mapping[str, Provider]
    ) -> None:
        """Take every station of the server; the filters stay as they are."""
        self._all = catalog.in_order(stations)
        self.row.providers = providers
        self._countries = {
            each: catalog.country_of(each, providers)
            for each in {station.provider for station in stations}
        }
        self._offer_kinds()
        self._list()

    def _offer_kinds(self) -> None:
        found = catalog.by_kind(each.kind for each in self._all)
        if found == list(self.kinds):
            return
        for box in self.kinds.values():
            box.deleteLater()
        self.kinds = {}
        for number, kind in enumerate(found):
            box = ElidedCheckBox(kinds_text(kind))
            box.setChecked(kind not in self._without)
            box.setIcon(_icon(kind, box))
            box.toggled.connect(partial(self._kind_changed, kind))
            self.kinds[kind] = box
            self._kinds.insertWidget(number, box)

    def _offer_chips(self) -> None:
        """Offer each country's kinds with data under the kinds checked."""
        under = catalog.Filters(frozenset(self._without), is_active=False)
        held = catalog.held(under.leave(self._all, self._countries), self._countries)
        self._groups &= held.keys()
        if {key: str(count) for key, count in held.items()} == {
            key: chip.text() for key, chip in self.chips.items()
        }:
            return
        emptied(self._chips)
        self.chips = {}
        countries = {country for country, _ in held}
        for country in sorted(
            countries, key=lambda each: catalog.place(each, country_text(each))
        ):
            line = QWidget()
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(4)
            row.addWidget(Elided(country_text(country), "small"), 1)
            for kind in catalog.by_kind(each for of, each in held if of == country):
                key = (country, kind)
                chip = button(str(held[key]), "chip", partial(self._group, key))
                chip.setCheckable(True)
                chip.setChecked(key in self._groups)
                chip.setIcon(_icon(kind, chip))
                chip.setToolTip(tip(f"{country_text(country)}: {kinds_text(kind)}"))
                row.addWidget(chip)
                self.chips[key] = chip
            self._chips.addWidget(line)

    # --- the filters ----------------------------------------------------------

    def _fold(self) -> None:
        is_open = self.fold.isChecked()
        QgsSettings().setValue(_FILTERS, is_open)
        self._filters_area.setVisible(is_open)
        self.fold.setText(tr("hide the filters") if is_open else tr("filters"))

    def _kind_changed(self, kind: str, is_checked: bool) -> None:
        (self._without.discard if is_checked else self._without.add)(kind)
        self._list()

    def _check(self, is_checked: bool) -> None:
        self._without = set() if is_checked else set(self.kinds)
        for box in self.kinds.values():
            box.blockSignals(True)
            box.setChecked(is_checked)
            box.blockSignals(False)
        self._list()

    def _check_all(self) -> None:
        self._check(True)

    def _check_none(self) -> None:
        self._check(False)

    def _group(self, key: tuple[str | None, str]) -> None:
        self._groups ^= {key}
        self._list()

    def _active_changed(self, is_checked: bool) -> None:
        QgsSettings().setValue(_ACTIVE, is_checked)
        self._list()

    def clear(self) -> None:
        """Take every filter and the search away."""
        self._groups = set()
        for each in (self.search, self.active):
            each.blockSignals(True)
        self.search.clear()
        self.active.setChecked(False)
        for each in (self.search, self.active):
            each.blockSignals(False)
        self._check(True)

    # --- the list -------------------------------------------------------------

    def _list(self) -> None:
        """List what the search and the filters leave; the chosen one stays chosen."""
        self._offer_chips()
        for key, chip in self.chips.items():
            chip.setChecked(key in self._groups)
        self.all_button.setEnabled(bool(self._without))
        self.none_button.setEnabled(len(self._without) < len(self.kinds))
        filters = catalog.Filters(
            frozenset(self._without), frozenset(self._groups), self.active.isChecked()
        )
        left = filters.leave(self._all, self._countries)
        found = answers.matching(left, self.search.text())
        self.model.show(found)
        located = sum(each.point is not None for each in found)
        text = tr("1 station")
        if len(found) != 1:
            text = tr("{count} stations", count=len(found))
        if located < len(found):
            text += " · " + tr("no coordinates: {count}", count=len(found) - located)
        self.count.setText(text)
        is_empty = bool(self._all) and not found
        without_kinds = bool(self.kinds) and len(self._without) == len(self.kinds)
        self.none.setText(
            tr("No kind of stations is checked.")
            if without_kinds
            else tr("No station fits.")
        )
        self.none.setVisible(is_empty)
        self.clear_button.setVisible(is_empty)

    def _clicked(self, index: QModelIndex) -> None:
        self.chosen.emit(self.model.stations[index.row()])

    def go_to(self, station: Station) -> None:
        """Bring a station's row into sight, also when a filter hides it."""
        if station not in self.model.stations:
            self.clear()
        self.list.setCurrentIndex(self.model.index(self.model.stations.index(station)))


def _icon(kind: str, on: QWidget) -> QIcon:
    svg = symbol(kind, is_dark=look.is_dark())
    height = round(on.fontMetrics().height() * 0.75)
    return QIcon(look.pixmap(svg, height))
