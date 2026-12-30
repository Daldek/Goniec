"""„Send feedback”: a person's report to the operator of a service, as on its page."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from configparser import ConfigParser
from html import escape
from pathlib import Path
from typing import Any

from qgis.core import Qgis, QgsProject
from qgis.PyQt.QtCore import QSysInfo
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QPlainTextEdit,
    QVBoxLayout,
    QWidget,
)

from goniec.shell import layer_tree
from goniec.shell.network import Answer, why
from goniec.shell.texts import tr
from goniec.shell.widgets import LinkedText, label

ISSUES = "https://github.com/Daldek/Goniec/issues"
"""Where a report goes when no service takes it."""
MESSAGE_MAX = 5000
"""The longest text a service takes (Nogat DEV-15.12)."""


def version() -> str:
    """Return the version of the plugin."""
    metadata = ConfigParser(interpolation=None)
    metadata.read(Path(__file__).parents[1] / "metadata.txt", encoding="utf-8")
    return metadata["general"]["version"]


def surroundings(iface: Any, address: str) -> dict[str, str]:
    """Return what a report says of the plugin, QGIS and the map; nothing of a person.

    Parameters
    ----------
    iface : QgisInterface
        QGIS's window.
    address : str
        The connection's address, to know its layers in the project by.
    """
    canvas = iface.mapCanvas()
    layers = [layer for layer, _ in layer_tree.of_server(address)]
    return {
        "goniec": version(),
        "qgis": Qgis.QGIS_VERSION,
        "system": QSysInfo.prettyProductName(),
        "crs": QgsProject.instance().crs().authid(),
        "scale": f"1:{canvas.scale():.0f}",
        "layers": ", ".join(sorted(layer.name() for layer in layers)),
    }


class FeedbackDialog(QDialog):  # type: ignore[misc]
    """A text, and what goes with it for the person to see.

    Parameters
    ----------
    parent : QWidget
        The panel.
    service : str
        The name of the service whose operator gets the report.
    host : str
        The server it goes to.
    station : str or None
        The code of the station the panel shows.
    parameters : Mapping
        What `surroundings` says.
    send : callable
        Sends the report, gives the answer to its second argument and returns a way to
        stop.
    """

    def __init__(
        self,
        parent: QWidget,
        service: str,
        host: str,
        station: str | None,
        parameters: Mapping[str, str],
        send: Callable[[dict[str, Any], Callable[[Answer], None]], Callable[[], None]],
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Send feedback"))
        self.resize(460, 480)
        self._send = send
        self._cancel: Callable[[], None] | None = None
        self._context = {
            "view": "goniec",
            "station": station,
            "parameters": dict(parameters),
        }
        self.message = QPlainTextEdit()
        self.message.setPlaceholderText(
            tr("Describe what happened or what could be better…")
        )
        self.message.setTabChangesFocus(True)
        self.message.textChanged.connect(self._typed)
        self.counter = label()
        self.fault = label("", "notice")
        self.fault.hide()
        names = {
            "goniec": tr("Version of Goniec"),
            "qgis": tr("Version of QGIS"),
            "system": tr("Operating system"),
            "crs": tr("Coordinate system of the project"),
            "scale": tr("Scale of the map"),
            "layers": tr("Layers of Goniec"),
        }
        form = QFormLayout()
        form.addRow(label(tr("Station")), label(station or "—"))
        for name, value in parameters.items():
            form.addRow(label(names[name]), label(value or "—"))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.send_button = buttons.addButton(
            tr("Send"), QDialogButtonBox.ButtonRole.AcceptRole
        )
        buttons.accepted.connect(self._submit)
        buttons.rejected.connect(self.reject)
        public = escape(tr("Report on GitHub instead, in public"))
        layout = QVBoxLayout(self)
        layout.addWidget(
            label(
                tr(
                    "Describe a bug or an idea. The report goes to the operator of "
                    "{name}, to the server {host}.",
                    name=service,
                    host=host,
                )
            )
        )
        layout.addWidget(self.message, 1)
        layout.addWidget(self.counter)
        layout.addWidget(label(tr("Do not enter personal data.")))
        layout.addWidget(self.fault)
        layout.addWidget(label(tr("Sent with the report:")))
        layout.addLayout(form)
        layout.addWidget(LinkedText(f'<a href="{ISSUES}">{public}</a>'))
        layout.addWidget(buttons)
        self._typed()

    def _typed(self) -> None:
        """Count the characters; a text the service would refuse cannot be sent."""
        text = self.message.toPlainText()
        self.counter.setText(
            tr("{count} of {most} characters", count=len(text), most=MESSAGE_MAX)
        )
        is_good = bool(text.strip()) and len(text) <= MESSAGE_MAX
        self.send_button.setEnabled(is_good and self._cancel is None)

    def _submit(self) -> None:
        self.fault.hide()
        text = self.message.toPlainText().strip()
        self._cancel = self._send(
            {"message": text, "context": self._context}, self._sent
        )
        self.message.setReadOnly(True)
        self._typed()

    def _sent(self, answer: Answer) -> None:
        """Close with a thank-you; else say why, and keep the text."""
        self._cancel = None
        if not answer.error and answer.status is not None and answer.status // 100 == 2:
            self.accept()
            return
        reason = why(answer) or tr("The server did not say that it saved it.")
        self.fault.setText(tr("The report was not sent. {why}", why=reason))
        self.fault.show()
        self.message.setReadOnly(False)
        self._typed()

    def reject(self) -> None:
        """Close the form; a report under way is not sent any more."""
        if self._cancel is not None:
            self._cancel()
        super().reject()
