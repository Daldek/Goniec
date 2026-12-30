"""Goniec's page in QGIS's options: the connections and the one in use."""

from __future__ import annotations

from collections.abc import Callable, Collection

from qgis.gui import (
    QgsAuthConfigSelect,
    QgsOptionsPageWidget,
    QgsOptionsWidgetFactory,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from goniec.server import ServerError, document_address, is_private
from goniec.shell import connections
from goniec.shell.connections import Connection
from goniec.shell.texts import tr

PAGE = "goniecOptions"
"""The name by which QGIS opens its options at this page."""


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


def open_login_text() -> str:
    """Return why a login does not go to an address of http."""
    return tr(
        "An address with http:// is not encrypted: others could read the login on its "
        "way. Use one with https://; without it Goniec sends a login to this computer "
        "only."
    )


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
        self.address.setPlaceholderText("https://example.org")
        self.address.setMinimumWidth(self.fontMetrics().averageCharWidth() * 48)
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
        authcfg = self.authcfg.configId()
        if authcfg and not is_private(address):
            self.fault.setText(open_login_text())
            return
        self.connection = Connection(name, address, authcfg)
        super().accept()


class OptionsPage(QgsOptionsPageWidget):  # type: ignore[misc]
    """The connections, one of them in use; nothing changes before `apply`.

    Parameters
    ----------
    changed : callable
        Called once the changes are kept.
    """

    def __init__(self, parent: QWidget | None, changed: Callable[[], None]) -> None:
        super().__init__(parent)
        self.setObjectName(PAGE)
        self._changed = changed
        used = connections.current()
        self._used = used.name if used else ""
        self._own = connections.connections()

        about = QLabel(
            tr(
                "Goniec reads an Obserwator service at the address you give. The "
                "connection marked is in use."
            )
        )
        about.setWordWrap(True)
        self.list = QTreeWidget()
        self.list.setHeaderLabels([tr("Name"), tr("Address")])
        self.list.setRootIsDecorated(False)
        self.list.itemChanged.connect(self._marked)
        self.list.currentItemChanged.connect(self._selected)
        self.list.itemDoubleClicked.connect(self._edit)
        self.add_button = QPushButton(tr("Add…"))
        self.add_button.clicked.connect(self._add)
        self.edit_button = QPushButton(tr("Edit…"))
        self.edit_button.clicked.connect(self._edit)
        self.remove_button = QPushButton(tr("Remove"))
        self.remove_button.clicked.connect(self._remove)
        buttons = QHBoxLayout()
        for button in (self.add_button, self.edit_button, self.remove_button):
            buttons.addWidget(button)
        buttons.addStretch()
        trust = QLabel(
            tr(
                "A server with a certificate of its own authority: add the authority "
                "in Authentication → Manage Certificates → Authorities."
            )
        )
        trust.setWordWrap(True)
        plain = QLabel(
            tr(
                "An address with http:// is for a server on your own network: what "
                "goes there is not encrypted."
            )
        )
        plain.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addWidget(about)
        layout.addWidget(self.list, 1)
        layout.addLayout(buttons)
        layout.addWidget(trust)
        layout.addWidget(plain)
        self._show(self._used)

    def _show(self, selected: str) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for each in self._own:
            item = QTreeWidgetItem([each.name, each.address])
            item.setData(0, Qt.ItemDataRole.UserRole, each)
            is_used = each.name == self._used
            item.setCheckState(
                0, Qt.CheckState.Checked if is_used else Qt.CheckState.Unchecked
            )
            self.list.addTopLevelItem(item)
            if each.name == selected:
                self.list.setCurrentItem(item)
        self.list.resizeColumnToContents(0)
        self.list.blockSignals(False)
        self._selected()

    def _connection(self) -> Connection | None:
        item = self.list.currentItem()
        return item.data(0, Qt.ItemDataRole.UserRole) if item else None

    def _selected(self, *_: object) -> None:
        is_one = self._connection() is not None
        self.edit_button.setEnabled(is_one)
        self.remove_button.setEnabled(is_one)

    def _marked(self, item: QTreeWidgetItem, column: int) -> None:
        """Take the marked connection into use; exactly one stays marked."""
        self._used = item.data(0, Qt.ItemDataRole.UserRole).name
        self._show(self._used)

    def _add(self) -> None:
        self._change(None)

    def _edit(self, *_: object) -> None:
        if former := self._connection():
            self._change(former)

    def _change(self, former: Connection | None) -> None:
        taken = [each.name for each in self._own if each != former]
        dialog = ConnectionDialog(taken, former, self)
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        if accepted and dialog.connection is not None:
            self._own = [each for each in self._own if each != former]
            self._own.append(dialog.connection)
            self._own.sort(key=lambda each: each.name.lower())
            if former is None or former.name == self._used:
                self._used = dialog.connection.name  # a new one is for use
            self._show(dialog.connection.name)
        dialog.deleteLater()

    def _remove(self) -> None:
        former = self._connection()
        assert former is not None
        self._own = [each for each in self._own if each != former]
        if former.name == self._used:
            self._used = self._own[0].name if self._own else ""
        self._show(self._used)

    def apply(self) -> None:
        """Keep the changes; QGIS calls it when its options are accepted."""
        connections.keep(self._own, self._used)
        self._changed()


class OptionsFactory(QgsOptionsWidgetFactory):  # type: ignore[misc]
    """What gives QGIS the page whenever its options are opened."""

    def __init__(self, icon: QIcon, changed: Callable[[], None]) -> None:
        super().__init__("Goniec", icon)
        self._changed = changed

    def createWidget(  # noqa: N802 - the name QGIS calls
        self, parent: QWidget | None = None
    ) -> OptionsPage:
        """Return a new page."""
        return OptionsPage(parent, self._changed)
