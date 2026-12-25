"""The module's tables: read-only, each cell a text of the server."""

from __future__ import annotations

from collections.abc import Sequence

from qgis.PyQt.QtWidgets import QAbstractItemView, QTableWidget, QTableWidgetItem


def table() -> QTableWidget:
    """Return an empty table."""
    made = QTableWidget()
    made.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    made.verticalHeader().hide()
    made.horizontalHeader().setStretchLastSection(True)
    return made


def fill(
    made: QTableWidget, header: Sequence[str], rows: Sequence[Sequence[str]]
) -> None:
    """Show these rows under this header in place of the former ones."""
    made.clear()
    made.setColumnCount(len(header))
    made.setHorizontalHeaderLabels(list(header))
    made.setRowCount(len(rows))
    for row, cells in enumerate(rows):
        for column, cell in enumerate(cells):
            item = QTableWidgetItem(cell)
            item.setToolTip(cell)  # the whole text of a cell too narrow for it
            made.setItem(row, column, item)
    made.resizeColumnsToContents()
