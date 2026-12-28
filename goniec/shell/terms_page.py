"""The terms of service of one service, to accept before Goniec asks it for data."""

from __future__ import annotations

from collections.abc import Callable
from html import escape

from qgis.PyQt.QtWidgets import (
    QHBoxLayout,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from goniec.server import Service, Terms
from goniec.shell.scroll import scrolled
from goniec.shell.strip import linked
from goniec.shell.texts import tr
from goniec.shell.widgets import LinkedText, button, label


class TermsPage(QStackedWidget):  # type: ignore[misc]
    """A service's terms with the sources of its data.

    Parameters
    ----------
    service : Service
        The service.
    terms : Terms
        Its terms, not accepted yet.
    accepted : callable
        Called once a person accepts them.
    """

    def __init__(
        self, service: Service, terms: Terms, accepted: Callable[[], None]
    ) -> None:
        super().__init__()
        link = tr("Terms of service, version {version}", version=terms.version)
        self.text = LinkedText(
            f"<h3>{escape(service.name)}</h3>"
            f'<p><a href="{escape(terms.url)}">{escape(link)}</a></p>'
            + "".join(f"<p>{linked(each)}</p>" for each in service.lines.attribution)
        )
        self.accept_button = button(
            tr("I accept the terms of service"), "primary", accepted
        )
        self.decline_button = button(
            tr("I do not accept"), "", lambda: self.setCurrentIndex(1)
        )
        answers = QHBoxLayout()
        answers.addWidget(self.accept_button)
        answers.addWidget(self.decline_button)
        answers.addStretch()
        asked = QWidget()
        above = QVBoxLayout(asked)
        above.setContentsMargins(0, 0, 0, 0)
        above.addWidget(scrolled(self.text), 1)
        above.addLayout(answers)
        self.refused = label(
            tr("The terms of service are not accepted, so Goniec shows no data."),
            "notice",
        )
        back = QHBoxLayout()
        back.addWidget(
            button(tr("Show the terms of service"), "", lambda: self.setCurrentIndex(0))
        )
        back.addStretch()
        declined = QWidget()
        below = QVBoxLayout(declined)
        below.setContentsMargins(0, 0, 0, 0)
        below.addWidget(self.refused)
        below.addLayout(back)
        below.addStretch()
        self.addWidget(asked)
        self.addWidget(declined)

    def restyle(self) -> None:
        """Give the links the theme's colour."""
        self.text.restyle()
