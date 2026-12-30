"""The texts shown to a person: English here, Polish in ``i18n/goniec_pl.ts``."""

from __future__ import annotations

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QCoreApplication

CONTEXT = "Goniec"


def tr(text: str, **values: object) -> str:
    """Return a text in QGIS's language with its ``{fields}`` filled.

    `scripts/translations.py` collects the literal of each call.
    """
    translated: str = QCoreApplication.translate(CONTEXT, text)
    return translated.format(**values)


def language() -> str:
    """Return the language to ask the servers for: they answer Polish or English."""
    shown: str = QgsApplication.instance().translation()
    return "pl" if shown.startswith("pl") else "en"
