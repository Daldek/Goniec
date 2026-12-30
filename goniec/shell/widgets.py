"""The parts of Nogat's pages made of QGIS's own widgets."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from functools import partial
from html import escape

from qgis.PyQt.QtCore import QPoint, QRect, QSize, Qt
from qgis.PyQt.QtGui import QPaintEvent
from qgis.PyQt.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyleOptionButton,
    QStylePainter,
    QVBoxLayout,
    QWidget,
)

from goniec.shell import look


def label(text: str = "", role: str = "") -> QLabel:
    """Return a label that shows a text of a server as text, in the look of a role."""
    made = QLabel(text)
    made.setTextFormat(Qt.TextFormat.PlainText)
    made.setWordWrap(role != "chip")
    made.setProperty("role", role)
    return made


def tip(text: str) -> str:
    """Return a text of a server for a tooltip, where Qt takes a text for HTML."""
    if "<" not in text and "&" not in text:
        return text
    return f'<p style="white-space: pre-wrap">{escape(text)}</p>'


class LinkedText(QLabel):  # type: ignore[misc]
    """Text with links, in the theme's colour: Qt takes one for the whole of QGIS."""

    def __init__(self, html: str = "") -> None:
        super().__init__()
        self._html = html
        self.setWordWrap(True)
        self.setTextFormat(Qt.TextFormat.RichText)
        self.setOpenExternalLinks(True)
        self.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.restyle()

    def text(self) -> str:
        """Return the text as it was given."""
        return self._html

    def setText(self, html: str) -> None:  # noqa: N802
        """Show another text."""
        self._html = html
        self.restyle()

    def restyle(self) -> None:
        """Give the links the colour of the theme QGIS shows now."""
        accent = look.tokens()["accent"]
        super().setText(f"<style>a {{ color: {accent}; }}</style>{self._html}")


class Elided(QLabel):  # type: ignore[misc]
    """A label of one line that ends with „…” where the panel does."""

    def __init__(self, text: str, role: str = "") -> None:
        super().__init__(text)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setProperty("role", role)
        self.setToolTip(tip(text))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """Return a height alone: any width does."""
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Draw what fits."""
        box = self.contentsRect()
        text = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, box.width()
        )
        painter = QStylePainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, text)


class ElidedCheckBox(QCheckBox):  # type: ignore[misc]
    """A check box whose text ends with „…” where the panel does."""

    def __init__(self, text: str = "") -> None:
        super().__init__(text)
        # a check box is else never narrower than its text
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        """Return a height alone: any width does."""
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802
        """Draw what fits."""
        option = QStyleOptionButton()
        self.initStyleOption(option)
        room = self.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxContents, option, self
        )
        icon = 0 if self.icon().isNull() else option.iconSize.width() + 4
        option.text = option.fontMetrics.elidedText(
            option.text, Qt.TextElideMode.ElideRight, room.width() - icon
        )
        painter = QStylePainter(self)
        painter.drawControl(QStyle.ControlElement.CE_CheckBox, option)


def button(text: str, role: str, clicked: Callable[[], None]) -> QPushButton:
    """Return a button in the look of a role."""
    made = QPushButton(text)
    made.setProperty("role", role)
    made.clicked.connect(lambda: clicked())
    return made


def frame(role: str) -> QFrame:
    """Return a frame in the look of a role."""
    made = QFrame()
    made.setProperty("role", role)
    return made


class Segments(QFrame):  # type: ignore[misc]
    """A switch of a few choices in one row (`<nogat-seg>` of the pages).

    Parameters
    ----------
    texts : sequence of str
        The choices.
    chosen : callable
        Gets the number of a choice as a person takes it.
    """

    def __init__(self, texts: Sequence[str], chosen: Callable[[int], None]) -> None:
        super().__init__()
        self.setProperty("role", "segments")
        self._group = QButtonGroup(self)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        for number, text in enumerate(texts):
            each = button(text, "segment", partial(chosen, number))
            each.setCheckable(True)
            each.setChecked(number == 0)
            self._group.addButton(each, number)
            layout.addWidget(each, 1)

    def choose(self, number: int) -> None:
        """Take a choice, as a click does."""
        self._group.button(number).click()


class Card(QFrame):  # type: ignore[misc]
    """A section that folds under its title.

    Attributes
    ----------
    body : QVBoxLayout
        Where its content goes.
    """

    def __init__(self, title: str, is_open: bool) -> None:
        super().__init__()
        self.setProperty("role", "card")
        self.title = title
        self.fold = button(title, "fold", self._turned)
        self.fold.setCheckable(True)
        self.fold.setChecked(is_open)
        self._arrow = QLabel()
        self._arrow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        beside = QHBoxLayout(self.fold)
        beside.setContentsMargins(0, 0, 10, 0)
        beside.addStretch()
        beside.addWidget(self._arrow)
        self.content = QWidget()
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(12, 2, 12, 12)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.fold)
        layout.addWidget(self.content)
        self._turned()

    def _turned(self) -> None:
        self.content.setVisible(self.fold.isChecked())
        self.paint_arrow()

    def paint_arrow(self) -> None:
        """Draw the arrow in the colour of the theme."""
        name = "up" if self.fold.isChecked() else "down"
        self._arrow.setPixmap(look.line_pixmap(name, look.tokens()["muted"]))


class Flow(QLayout):  # type: ignore[misc]
    """A row of small widgets that goes on in the next line where the panel ends."""

    def __init__(self, parent: QWidget, spacing: int = 5) -> None:
        super().__init__(parent)
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)
        self._items: list[QLayoutItem] = []

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802
        """Take a widget's item."""
        self._items.append(item)

    def count(self) -> int:
        """Return how many there are."""
        return len(self._items)

    def itemAt(self, number: int) -> QLayoutItem | None:  # noqa: N802
        """Return one of them."""
        return self._items[number] if 0 <= number < len(self._items) else None

    def takeAt(self, number: int) -> QLayoutItem | None:  # noqa: N802
        """Take one of them away."""
        return self._items.pop(number) if 0 <= number < len(self._items) else None

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        """Tell that it is higher where the panel is narrower."""
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        """Return its height in a panel so wide."""
        return self._place(QRect(0, 0, width, 0), is_real=False)

    def setGeometry(self, box: QRect) -> None:  # noqa: N802
        """Place the widgets."""
        super().setGeometry(box)
        self._place(box, is_real=True)

    def sizeHint(self) -> QSize:  # noqa: N802
        """Return the size of the widest one."""
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        """Return the size of the widest one."""
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, box: QRect, is_real: bool) -> int:
        x, y, line = box.x(), box.y(), 0
        for item in self._items:
            size = item.sizeHint()
            if x > box.x() and x + size.width() > box.right() + 1:
                x, y, line = box.x(), y + line + self.spacing(), 0
            if is_real:
                item.setGeometry(QRect(QPoint(x, y), size))
            x += size.width() + self.spacing()
            line = max(line, size.height())
        height: int = y + line - box.y()
        return height


def emptied(layout: QLayout) -> None:
    """Take the widgets of a layout away, out of sight at once."""
    while layout.count():
        widget = layout.takeAt(0).widget()
        widget.hide()
        widget.deleteLater()
