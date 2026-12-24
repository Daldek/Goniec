"""Obserwator's collections as QGIS's own layers of an OGC API.

The layer is QGIS's: a project that holds it opens without Goniec too. Goniec adds the
lines of its providers to the layer's metadata and has a layer of latest readings read
again as often as the server renews them.
"""

from __future__ import annotations

from qgis.core import Qgis, QgsDataSourceUri, QgsVectorLayer

from goniec.obserwator.answers import Collection
from goniec.server import Lines

RELOAD_MS = 600_000
"""How long a server keeps its snapshot of current data at the most."""


def ogcapi_layer(
    collection: Collection, ogcapi: str, lines: Lines, authcfg: str = ""
) -> QgsVectorLayer:
    """Return the layer of a collection; QGIS says in it whether it could be read.

    Parameters
    ----------
    collection : Collection
        What it shows.
    ogcapi : str
        The landing page of the OGC API that serves it.
    lines : Lines
        The lines of its data.
    authcfg : str
        The configuration of QGIS's authentication manager; empty for none.
    """
    uri = QgsDataSourceUri()
    uri.setParam("url", ogcapi)
    uri.setParam("typename", collection.id)
    if authcfg:
        uri.setAuthConfigId(authcfg)
    layer = QgsVectorLayer(uri.uri(False), collection.title, "OAPIF")
    if not layer.isValid():
        return layer
    metadata = layer.metadata()
    metadata.setRights([*lines.attribution, *lines.terms_notice])
    layer.setMetadata(metadata)
    layer.serverProperties().setAttribution(" ".join(lines.attribution))
    if collection.is_latest:
        layer.setAutoRefreshInterval(RELOAD_MS)
        layer.setAutoRefreshMode(Qgis.AutoRefreshMode.ReloadData)
    return layer
