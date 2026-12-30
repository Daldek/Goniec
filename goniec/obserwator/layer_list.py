"""The map layers a server offers, by country, to tick and add to the map."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget

from goniec.obserwator import catalog
from goniec.obserwator.answers import Provider
from goniec.obserwator.catalog import Offer
from goniec.obserwator.symbols import symbol
from goniec.obserwator.words import country_text, kinds_text, latest_text
from goniec.shell import look
from goniec.shell.texts import tr
from goniec.shell.widgets import button, label

_OFFER = Qt.ItemDataRole.UserRole


def layer_name(offer: Offer, providers: Mapping[str, Provider]) -> str:
    """Return a layer's short name: its country is the group's."""
    is_latest = offer.collection.is_latest
    name = latest_text(offer.kind) if is_latest else kinds_text(offer.kind)
    if not offer.has_others:
        return name
    provider = offer.collection.provider
    whose = providers[provider].name if provider in providers else provider
    return f"{name} ({whose})"


class LayerList(QWidget):  # type: ignore[misc]
    """The layers of a server.

    Parameters
    ----------
    add : callable
        Gets the ticked offers, in the list's order, at „Add to the map”; without a tick
        the one of the line a person is on.
    """

    def __init__(self, add: Callable[[list[Offer]], None]) -> None:
        super().__init__()
        self._add = add
        self._offers: Sequence[Offer] = ()
        self._names: list[str] = []
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setUniformRowHeights(True)
        self.add_button = button(tr("Add to the map"), "primary", self._take)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(
            label(
                tr(
                    "The layers go into the group „Obserwator” of your project, by "
                    "country, with the symbols of Obserwator's map."
                ),
                "muted",
            )
        )
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.add_button)

    def offer(self, offers: Sequence[Offer], providers: Mapping[str, Provider]) -> None:
        """Show these layers in place of the former ones; a tick stays."""
        names = [layer_name(each, providers) for each in offers]
        if (offers, names) == (self._offers, self._names):
            return
        ticked = {item.data(0, _OFFER).key for item in self._ticked()}
        self._offers, self._names = offers, names
        self.tree.clear()
        by_country: dict[str | None, list[tuple[str, str, Offer]]] = {}
        for each, name in zip(offers, names):
            rows = by_country.setdefault(each.country, [])
            rows.append((each.rank, name, each))
        for country in sorted(
            by_country, key=lambda each: catalog.place(each, country_text(each))
        ):
            top = QTreeWidgetItem([country_text(country)])
            top.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self.tree.addTopLevelItem(top)
            for _, name, each in sorted(by_country[country], key=lambda row: row[:2]):
                item = QTreeWidgetItem([name])
                item.setData(0, _OFFER, each)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                is_ticked = each.key in ticked
                item.setCheckState(
                    0,
                    Qt.CheckState.Checked if is_ticked else Qt.CheckState.Unchecked,
                )
                top.addChild(item)
        self.tree.expandAll()
        self.restyle()

    def restyle(self) -> None:
        """Draw the symbols in the colours of the theme."""
        for item in self.items():
            svg = symbol(item.data(0, _OFFER).kind, is_dark=look.is_dark())
            item.setIcon(0, QIcon(look.pixmap(svg, 14)))

    def items(self) -> list[QTreeWidgetItem]:
        """Return the lines of the layers."""
        tops = [
            self.tree.topLevelItem(row) for row in range(self.tree.topLevelItemCount())
        ]
        return [top.child(row) for top in tops for row in range(top.childCount())]

    def _ticked(self) -> list[QTreeWidgetItem]:
        return [
            item for item in self.items() if item.checkState(0) == Qt.CheckState.Checked
        ]

    def _take(self) -> None:
        """Hand the ticked layers over and take their ticks away."""
        taken = self._ticked() or self.tree.selectedItems()
        for item in taken:
            item.setCheckState(0, Qt.CheckState.Unchecked)
        self._add([item.data(0, _OFFER) for item in taken])
