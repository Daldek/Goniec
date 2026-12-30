"""The module's tables: read-only, each cell a text of the server."""

from __future__ import annotations

from collections.abc import Sequence

from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
)

from goniec.shell.widgets import tip

_WIDEST = 14
"""The most characters of a line in the first column of a table that wraps."""


def table(wraps: bool = False) -> QTableWidget:
    """Return an empty table; one that wraps shows whole texts in the panel's width."""
    made = QTableWidget()
    made.setWordWrap(wraps)
    if wraps:
        # a few rows: they follow the panel's width while a person changes it
        made.horizontalHeader().sectionResized.connect(
            lambda *_: made.resizeRowsToContents()
        )
    made.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    made.verticalHeader().hide()
    made.horizontalHeader().setStretchLastSection(not wraps)
    return made


def fill(
    made: QTableWidget, header: Sequence[str], rows: Sequence[Sequence[str]]
) -> None:
    """Show these rows under this header in place of the former ones.

    Where the table wraps, the first column is at most `_WIDEST` characters wide and the
    last one takes the rest, so that no value is beyond the edge of the panel.
    """
    made.clear()
    made.setColumnCount(len(header))
    made.setHorizontalHeaderLabels(list(header))
    made.setRowCount(len(rows))
    for row, cells in enumerate(rows):
        for column, cell in enumerate(cells):
            item = QTableWidgetItem(cell)
            item.setToolTip(tip(cell))  # the whole text of a cell too narrow for it
            made.setItem(row, column, item)
    made.resizeColumnsToContents()
    if made.wordWrap() and header:
        widest = _WIDEST * made.fontMetrics().averageCharWidth()
        made.setColumnWidth(0, min(made.columnWidth(0), widest))
        made.horizontalHeader().setSectionResizeMode(
            len(header) - 1, QHeaderView.ResizeMode.Stretch
        )
        made.resizeRowsToContents()
