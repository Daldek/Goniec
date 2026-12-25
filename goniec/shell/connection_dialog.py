"""The form of a person's connection."""

from __future__ import annotations

from collections.abc import Collection

from qgis.gui import QgsAuthConfigSelect
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QWidget,
)

from goniec.server import ServerError, document_address
from goniec.shell.connections import Connection
from goniec.shell.texts import tr


def address_text(error: ServerError) -> str:
    """Return why an address cannot be used."""
    return {
        "address_scheme": tr("The address starts with http:// or https://."),
        "address_host": tr("The address names no server."),
        "address_credentials": tr(
            "The address holds no user name or password: choose an authentication."
        ),
        "address_query": tr("The address has no part after ? or #."),
    }[error.reason]


class ConnectionDialog(QDialog):  # type: ignore[misc]
    """Name, address and authentication; `connection` holds them once accepted.

    Parameters
    ----------
    taken : collection of str
        The names of the other connections.
    connection : Connection, optional
        The connection to change.
    """

    def __init__(
        self,
        taken: Collection[str],
        connection: Connection | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("Connection"))
        self._taken = {name.lower() for name in taken}
        self.connection = connection
        self.name = QLineEdit(connection.name if connection else "")
        self.address = QLineEdit(connection.address if connection else "")
        self.address.setPlaceholderText("http://127.0.0.1:8001")
        self.authcfg = QgsAuthConfigSelect()
        if connection and connection.authcfg:
            self.authcfg.setConfigId(connection.authcfg)
        self.fault = QLabel()
        self.fault.setWordWrap(True)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout = QFormLayout(self)
        layout.addRow(tr("Name"), self.name)
        layout.addRow(tr("Address"), self.address)
        layout.addRow(tr("Authentication"), self.authcfg)
        layout.addRow(self.fault)
        layout.addRow(buttons)

    def accept(self) -> None:
        """Take the form when its name and its address can be used, else say why not."""
        name = self.name.text().strip()
        if not name or name.lower() in self._taken:
            self.fault.setText(tr("Give a name that no other connection has."))
            return
        try:
            address = document_address(self.address.text())
        except ServerError as error:
            self.fault.setText(address_text(error))
            return
        self.connection = Connection(name, address, self.authcfg.configId())
        super().accept()
