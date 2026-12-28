"""The window that says what each field of a file is, in the server's words."""

from __future__ import annotations

from qgis.PyQt.QtWidgets import (
    QApplication,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from goniec.obserwator.answers import Description, tab_separated
from goniec.obserwator.tables import fill, table
from goniec.shell.texts import tr


class FieldsDialog(QDialog):  # type: ignore[misc]
    """A table of a file's columns: name, meaning and unit.

    Attributes
    ----------
    rows : list of tuple
        The rows of the table; the codes of a column are lines of its meaning.
    """

    def __init__(self, parent: QWidget, described: Description) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("What the fields are"))
        self.resize(680, 460)
        self._header = (tr("Column"), tr("Meaning"), tr("Unit"))
        self.rows = [
            (
                each.name,
                "\n".join(
                    (each.meaning, *(f"{code}: {text}" for code, text in each.values))
                ),
                each.unit,
            )
            for each in described.columns
        ]
        self.rows += [
            (tr("Pathname, part {name}", name=name), meaning, "")
            for name, meaning in described.parts
        ]
        self.table = table()
        self.table.setWordWrap(True)
        fill(self.table, self._header, self.rows)
        columns = self.table.horizontalHeader()
        columns.setStretchLastSection(False)
        columns.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        columns.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        columns.sectionResized.connect(lambda *_: self.table.resizeRowsToContents())
        self.copy_button = QPushButton(tr("Copy"))
        self.copy_button.clicked.connect(self._copy)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.addButton(self.copy_button, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(buttons)

    def _copy(self) -> None:
        """Copy the table, each row in a line of its own."""
        rows = [[cell.replace("\n", "; ") for cell in row] for row in self.rows]
        QApplication.clipboard().setText(tab_separated(self._header, rows))
