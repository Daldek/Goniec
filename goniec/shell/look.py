"""How the panel looks: the tokens of Nogat's pages on QGIS's own widgets.

A tool's part of the panel is to look like its page in the browser, so the colours,
the corners and the steps of the text's size are those of Nogat's ``tokens.css``. The
light or the dark set follows QGIS's theme, and every size follows its font.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from string import Template

from qgis.PyQt.QtCore import QByteArray, QRectF, Qt
from qgis.PyQt.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QIcon,
    QPainter,
    QPalette,
    QPixmap,
)
from qgis.PyQt.QtSvg import QSvgRenderer
from qgis.PyQt.QtWidgets import QApplication, QLabel

LIGHT: Mapping[str, str] = {
    "surface": "#ffffff",
    "surface-2": "#f4f1f1",
    "line": "#e5e5e5",
    "line-strong": "#d4cfcf",
    "text": "#2b2b2b",
    "text-2": "#4e4e4e",
    "muted": "#6b6565",
    "accent": "#284b63",
    "on-accent": "#ffffff",
    "accent-soft": "#e4ecf1",
    "warn": "#b35c00",
    "ok": "#2f6f3e",
}
DARK: Mapping[str, str] = {
    "surface": "#161b22",
    "surface-2": "#21262d",
    "line": "#30363d",
    "line-strong": "#3d444d",
    "text": "#e6edf3",
    "text-2": "#9da7b3",
    "muted": "#8b949e",
    "accent": "#58a6ff",
    "on-accent": "#0d1117",
    "accent-soft": "#132a44",
    "warn": "#d29922",
    "ok": "#3fb950",
}

SMALLEST, SMALL, LARGE, LARGEST = 11 / 13, 12 / 13, 15 / 13, 18 / 13
"""The steps of the text's size, as parts of the usual one."""

_FOLDER = Path(__file__).parent
_ICONS = {
    "search": '<circle cx="8.5" cy="8.5" r="5.5"/><path d="M13 13l4 4"/>',
    "down": '<path d="M5 7.5l5 5 5-5"/>',
    "up": '<path d="M5 12.5l5-5 5 5"/>',
    "back": '<path d="M12.5 5l-5 5 5 5"/>',
    "pin": '<path d="M10 17.5s5.5-5 5.5-9.5a5.5 5.5 0 0 0-11 0'
    'c0 4.5 5.5 9.5 5.5 9.5z"/>'
    '<circle cx="10" cy="8" r="2"/>',
    "info": '<circle cx="10" cy="10" r="7.5"/><path d="M10 9v4.8M10 6.2v.3"/>',
    "settings": '<circle cx="10" cy="10" r="2.6"/><path d="M10 2.8v2.4M10 14.8v2.4'
    "M2.8 10h2.4M14.8 10h2.4M4.9 4.9l1.7 1.7M13.4 13.4l1.7 1.7M4.9 15.1l1.7-1.7"
    'M13.4 6.6l1.7-1.7"/>',
}


def is_dark() -> bool:
    """Tell whether QGIS shows a dark theme."""
    lightness: int = QApplication.palette().color(QPalette.ColorRole.Window).lightness()
    return lightness < 128


def tokens() -> Mapping[str, str]:
    """Return the colours for the theme QGIS shows."""
    return DARK if is_dark() else LIGHT


def colour_links(*labels: QLabel) -> None:
    """Give the links of rich text the theme's colour, which no style sheet reaches."""
    for each in labels:
        palette = each.palette()
        palette.setColor(QPalette.ColorRole.Link, QColor(tokens()["accent"]))
        each.setPalette(palette)
        each.setText(each.text())


def sized(font: QFont, step: float, bold: bool = False) -> QFont:
    """Return a font a step larger or smaller."""
    made = QFont(font)
    if font.pointSizeF() > 0:
        made.setPointSizeF(font.pointSizeF() * step)
    else:
        made.setPixelSize(round(font.pixelSize() * step))
    made.setBold(bold)
    return made


def pixmap(svg: str, height: float) -> QPixmap:
    """Return an SVG drawn so many pixels high, sharp on any screen."""
    renderer = QSvgRenderer(QByteArray(svg.encode()))
    box = renderer.defaultSize()
    ratio = QApplication.instance().devicePixelRatio()
    width = height * box.width() / box.height()
    made = QPixmap(round(width * ratio), round(height * ratio))
    made.fill(Qt.GlobalColor.transparent)
    painter = QPainter(made)
    renderer.render(painter, QRectF(0, 0, made.width(), made.height()))
    painter.end()
    made.setDevicePixelRatio(ratio)
    return made


def line_pixmap(name: str, colour: str, height: float = 16) -> QPixmap:
    """Return one of the line icons of Nogat's pages in a colour."""
    return pixmap(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" width="20" '
        f'height="20" fill="none" stroke="{colour}" stroke-width="1.6" '
        f'stroke-linecap="round" stroke-linejoin="round">{_ICONS[name]}</svg>',
        height,
    )


def line_icon(name: str, colour: str | None = None) -> QIcon:
    """Return a line icon in the text's colour, unless in another."""
    return QIcon(line_pixmap(name, colour or tokens()["text-2"], 16))


_SHEET = Template("""
#goniec, #goniec QWidget { color: ${text}; }
#goniec, #goniec QStackedWidget, #goniec QScrollArea, #goniec QTabWidget,
#goniec [role="page"] { background: ${surface}; border: 0; }
#goniec QLabel, #goniec QCheckBox { background: transparent; padding: 0; margin: 0; }
#goniec QCheckBox::indicator, #goniec QTreeWidget::indicator { width: ${box};
    height: ${box}; border: 1px solid ${lineStrong}; border-radius: 3px;
    background: ${surface}; }
#goniec QCheckBox::indicator:checked, #goniec QTreeWidget::indicator:checked {
    background: ${accent}; border-color: ${accent}; image: url("${check}"); }
#goniec QCheckBox::indicator:focus { border-color: ${accent}; }
#goniec QLabel[role="tool"] { font-size: ${large}; font-weight: 600; }
#goniec QLabel[role="title"] { font-size: ${largest}; font-weight: 600; }
#goniec QLabel[role="value"] { font-size: ${large}; font-weight: 600; }
#goniec QLabel[role="strong"] { font-weight: 600; }
#goniec QLabel[role="heading"] { font-size: ${smallest}; font-weight: 600;
    color: ${text2}; }
#goniec QLabel[role="muted"] { font-size: ${small}; color: ${muted}; }
#goniec QLabel[role="small"] { font-size: ${smallest}; color: ${text2}; }
#goniec QLabel[role="chip"] { font-size: ${smallest}; color: ${text2};
    background: ${surface2}; border: 1px solid ${line}; border-radius: 8px;
    padding: 1px 6px; }
#goniec QLabel[role="chip"][state="ok"] { color: ${ok}; border-color: ${ok};
    background: transparent; }
#goniec QLabel[role="notice"] { background: ${surface2}; border: 0;
    border-left: 3px solid ${warn}; padding: 6px 8px; }
#goniec QFrame[role="rule"] { background: ${line}; border: 0; max-height: 1px;
    min-height: 1px; }
#goniec QFrame[role="box"] { background: ${surface2}; border: 1px solid ${line};
    border-radius: 6px; }
#goniec QFrame[role="card"] { background: ${surface}; border: 1px solid ${line};
    border-radius: 8px; }
#goniec QFrame[role="figure"] { background: ${surface}; border: 1px solid ${line};
    border-radius: 6px; }
#goniec QPushButton { background: ${surface}; color: ${text};
    border: 1px solid ${lineStrong}; border-radius: 6px; padding: 4px 10px; }
#goniec QPushButton:hover { background: ${surface2}; }
#goniec QPushButton:focus { border-color: ${accent}; }
#goniec QPushButton:disabled { color: ${muted}; background: ${surface2};
    border-color: ${line}; }
#goniec QPushButton:checked { border-color: ${accent}; background: ${accentSoft}; }
#goniec QPushButton[role="primary"] { background: ${accent}; color: ${onAccent};
    border-color: ${accent}; font-weight: 600; }
#goniec QPushButton[role="primary"]:disabled { background: ${surface2};
    color: ${muted}; border-color: ${line}; }
#goniec QPushButton[role="link"] { background: transparent; border: 0; padding: 1px;
    color: ${accent}; font-size: ${smallest}; text-decoration: underline; }
#goniec QPushButton[role="link"]:disabled { color: ${muted}; text-decoration: none; }
#goniec QPushButton[role="fold"] { background: transparent; border: 0;
    text-align: left; font-weight: 600; padding: 8px 12px; }
#goniec QPushButton[role="chip"] { padding: 2px 7px; font-size: ${smallest}; }
#goniec QFrame[role="segments"] { background: ${surface2}; border: 1px solid ${line};
    border-radius: 8px; }
#goniec QPushButton[role="segment"] { background: transparent; border: 1px solid
    transparent; padding: 3px 10px; color: ${text2}; }
#goniec QPushButton[role="segment"]:checked { background: ${surface};
    border-color: ${line}; color: ${text}; font-weight: 600; }
#goniec QToolButton { background: transparent; border: 0; border-radius: 6px;
    padding: 4px; }
#goniec QToolButton:hover { background: ${surface2}; }
#goniec QLineEdit { background: ${surface}; color: ${text};
    border: 1px solid ${lineStrong}; border-radius: 6px; padding: 4px 6px;
    selection-background-color: ${accent}; selection-color: ${onAccent}; }
#goniec QLineEdit:focus { border-color: ${accent}; }
#goniec QListView, #goniec QTreeWidget, #goniec QTableWidget {
    background: ${surface}; alternate-background-color: ${surface2};
    color: ${text}; border: 0; gridline-color: ${line}; }
#goniec QTreeWidget::item { padding: 3px 0; }
#goniec QTreeWidget::item:selected { background: ${accentSoft}; color: ${text}; }
#goniec QHeaderView::section { background: ${surface2}; color: ${text2}; border: 0;
    border-bottom: 1px solid ${line}; padding: 3px 6px; }
""")


def sheet(font: QFont) -> str:
    """Return the style sheet of the panel, whose body is named ``goniec``."""

    def step(part: float) -> str:
        if font.pointSizeF() > 0:
            return f"{font.pointSizeF() * part:.2f}pt"
        return f"{round(font.pixelSize() * part)}px"

    found = tokens()
    return _SHEET.substitute(
        {
            "smallest": step(SMALLEST),
            "small": step(SMALL),
            "large": step(LARGE),
            "largest": step(LARGEST),
            "box": f"{round(QFontMetrics(font).height() * 0.8)}px",
            "check": (
                _FOLDER / f"check-{'dark' if is_dark() else 'light'}.svg"
            ).as_posix(),
            "surface2": found["surface-2"],
            "text2": found["text-2"],
            "lineStrong": found["line-strong"],
            "onAccent": found["on-accent"],
            "accentSoft": found["accent-soft"],
            **{name: value for name, value in found.items() if "-" not in name},
        }
    )
