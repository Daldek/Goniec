"""Parts of the panel that scroll instead of squeezing or hiding what they hold."""

from __future__ import annotations

from qgis.PyQt.QtCore import QEvent, QObject, QSize, Qt
from qgis.PyQt.QtWidgets import QFrame, QScrollArea, QWidget


class _Area(QScrollArea):  # type: ignore[misc]
    """A scrolling area that asks for the whole height of what it holds."""

    def sizeHint(self) -> QSize:  # noqa: N802
        """Return the size at which nothing scrolls."""
        held: QSize = self.widget().sizeHint()
        return held

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802
        """Tell the panel when what it holds changes its size."""
        if event.type() == QEvent.Type.LayoutRequest:
            self.updateGeometry()
        return bool(super().eventFilter(watched, event))


def scrolled(widget: QWidget) -> QScrollArea:
    """Return an area as wide as the panel, in which a tall widget scrolls."""
    area = _Area()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(widget)
    return area
