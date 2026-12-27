"""The strip with the lines of what the panel shows (Nogat DEV-20.5)."""

from __future__ import annotations

import re
from html import escape

from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QDesktopServices
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from goniec.server import Lines, Terms
from goniec.shell.scroll import scrolled
from goniec.shell.texts import tr
from goniec.shell.widgets import button
from goniec.sources import Shared, grouped

_LINES = 3
"""The height of the strip; more of its text scrolls."""
_ADDRESS = re.compile(r"https?://[^\s<>\"]*[^\s<>\".,;)]")


def linked(line: str) -> str:
    """Return a server's line as HTML: its addresses as links, the rest as it is."""
    html, end = "", 0
    for found in _ADDRESS.finditer(line):
        address = escape(found[0])
        html += escape(line[end : found.start()])
        html += f'<a href="{address}">{address}</a>'
        end = found.end()
    return html + escape(line[end:])


def _short(line: str | Shared) -> str:
    """Return a line of the strip as HTML: a licence and its sources, else as it is."""
    if isinstance(line, str):
        return linked(line)

    def link(text: str, address: str | None) -> str:
        shown = escape(text)
        return f'<a href="{escape(address)}">{shown}</a>' if address else shown

    licence = link(line.licence, line.address)
    names = ", ".join(link(name, address) for name, address in line.sources)
    if len(line.sources) == 1:
        return tr("Source: {name}, {licence}", name=names, licence=licence)
    return tr("Sources under {licence}: {names}", licence=licence, names=names)


class LinesStrip(QWidget):  # type: ignore[misc]
    """The attribution, with buttons to the full lines and to the regulamin."""

    def __init__(self) -> None:
        super().__init__()
        self._lines = Lines()
        self._terms: Terms | None = None
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.RichText)
        self.text.setOpenExternalLinks(True)
        self.text.setProperty("role", "small")
        self.sources = button(tr("Sources and terms"), "link", self._show_sources)
        self.regulamin = button(tr("Terms of service"), "link", self._open_terms)
        buttons = QHBoxLayout()
        buttons.addWidget(self.sources)
        buttons.addWidget(self.regulamin)
        buttons.addStretch()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.text.setAlignment(Qt.AlignmentFlag.AlignTop)
        area = scrolled(self.text)
        area.setFixedHeight(_LINES * self.fontMetrics().lineSpacing())
        layout.addWidget(area)
        layout.addLayout(buttons)
        self.show_lines(Lines(), None)

    def show_lines(self, lines: Lines, terms: Terms | None) -> None:
        """Show the lines of what the panel shows and the regulamin of its server."""
        self._lines = lines
        self._terms = terms
        self.setVisible(terms is not None or bool(lines.attribution))
        self.text.setText("<br>".join(map(_short, grouped(lines.attribution))))
        self.sources.setEnabled(bool(lines.attribution or lines.terms_notice))
        self.regulamin.setEnabled(terms is not None)

    def sources_html(self) -> str:
        """Return the full lines and the terms of the providers, as HTML."""
        parts = [
            (tr("Sources"), self._lines.attribution),
            (tr("Terms of the providers"), self._lines.terms_notice),
        ]
        return "".join(
            f"<h3>{escape(title)}</h3>"
            + "".join(f"<p>{linked(line)}</p>" for line in lines)
            for title, lines in parts
            if lines
        )

    def _show_sources(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Sources and terms"))
        dialog.resize(520, 360)
        text = QTextBrowser()
        text.setOpenExternalLinks(True)
        text.setHtml(self.sources_html())
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(dialog.reject)
        layout = QVBoxLayout(dialog)
        layout.addWidget(text)
        layout.addWidget(close)
        dialog.exec()
        dialog.deleteLater()

    def _open_terms(self) -> None:
        if self._terms is not None:
            QDesktopServices.openUrl(QUrl(self._terms.url))
