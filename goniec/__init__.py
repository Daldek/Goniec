"""Goniec: a QGIS plugin over the servers of the Nogat ecosystem's tools.

The modules directly in this package import no QGIS;
`goniec.shell` is the plugin inside QGIS.
"""

from __future__ import annotations

from typing import Any


def classFactory(iface: Any) -> Any:  # noqa: N802 - the name QGIS calls
    """Return the plugin; QGIS calls it when the plugin is turned on."""
    from goniec.shell.plugin import GoniecPlugin

    return GoniecPlugin(iface)
