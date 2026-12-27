"""Hydrograf's collections as QGIS's own tile layers.

The layer is QGIS's: a project that holds it opens without Goniec too. Goniec gives it
the colours of Hydrograf's map, the extent of its data and the lines of their providers.
"""

from __future__ import annotations

from typing import Any

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDataSourceUri,
    QgsFillSymbol,
    QgsLineSymbol,
    QgsMapLayer,
    QgsMarkerSymbol,
    QgsProject,
    QgsProperty,
    QgsRasterLayer,
    QgsRectangle,
    QgsSymbolLayer,
    QgsVectorTileBasicRenderer,
    QgsVectorTileBasicRendererStyle,
    QgsVectorTileLayer,
)

from goniec.hydrograf.answers import Collection, TileSet
from goniec.shell.texts import tr

STREAM = "#1d4ed8"
STREAM_WIDTH = (
    'scale_linear(log10(max(coalesce("upstream_area_km2", 0), 0.0001)),'
    " -4, 1.3, 0.2, 1.1)"
)
"""The width of a stream in millimetres by the logarithm of the area it drains, from
100 m² to 20 km², as on Hydrograf's map."""


_LEVEL_0 = 559_082_264
"""The scale of the first matrix of the web's tiles, the whole world in one."""


def land_cover_classes() -> list[tuple[str, str, str]]:
    """Return each class of the land cover: its name in the tiles, words and colour."""
    return [
        ("las", tr("Forest"), "#5f8a80"),
        ("łąka", tr("Meadow and pasture"), "#8bd1a5"),
        ("grunt_orny", tr("Arable land"), "#d97706"),
        ("zabudowa_mieszkaniowa", tr("Residential buildings"), "#6b6565"),
        ("zabudowa_przemysłowa", tr("Industrial buildings"), "#4e4e4e"),
        ("droga", tr("Road or square"), "#b5b2b2"),
        ("woda", tr("Water"), "#1d4ed8"),
        ("inny", tr("Other"), "#d4cfcf"),
    ]


def tile_layer(
    collection: Collection, tiles: str, tile_set: TileSet, authcfg: str = ""
) -> QgsMapLayer:
    """Return the layer of a collection.

    Parameters
    ----------
    collection : Collection
        What it shows.
    tiles : str
        The address of its tile set.
    tile_set : TileSet
        What the server says of its tiles, of which there are some.
    authcfg : str
        The configuration of QGIS's authentication manager; empty for none.
    """
    assert tile_set.levels is not None
    first, last = tile_set.levels
    uri = QgsDataSourceUri()
    uri.setParam("type", "xyz")
    uri.setParam("url", f"{tiles}/{{z}}/{{y}}/{{x}}")
    uri.setParam("zmin", str(first))
    uri.setParam("zmax", str(last))
    if authcfg:
        uri.setAuthConfigId(authcfg)
    source = bytes(uri.encodedUri()).decode()
    if collection.is_image:
        layer = QgsRasterLayer(source, collection.title, "wms")
    else:
        layer = QgsVectorTileLayer(source, collection.title)
    if not layer.isValid():
        return layer
    if tile_set.box:
        to_layer = QgsCoordinateTransform(
            QgsCoordinateReferenceSystem("EPSG:4326"),
            layer.crs(),
            QgsProject.instance(),
        )
        layer.setExtent(to_layer.transformBoundingBox(QgsRectangle(*tile_set.box)))
    # At a smaller scale QGIS would ask for each tile of the first matrix in sight: in a
    # project opened again „Zoom to layer” shows the world, thousands of them.
    layer.setMinimumScale(_LEVEL_0 / 2**first)
    layer.setScaleBasedVisibility(True)
    metadata = layer.metadata()
    metadata.setTitle(collection.title)
    metadata.setAbstract(collection.description)
    lines = collection.lines
    metadata.setRights([*lines.attribution, *lines.terms_notice])
    layer.setMetadata(metadata)
    layer.serverProperties().setAttribution(" ".join(lines.attribution))
    if collection.is_image:
        layer.setOpacity(0.7)
        return layer
    if styles := [style for name in tile_set.layers for style in _styles(name)]:
        renderer = QgsVectorTileBasicRenderer()
        renderer.setStyles(styles)
        layer.setRenderer(renderer)
    if collection.is_land_cover:
        layer.setOpacity(0.6)
    return layer


def _styles(name: str) -> list[QgsVectorTileBasicRendererStyle]:
    """Return the styles of Hydrograf's map for a layer of its tiles, if it has any."""
    line, point = Qgis.GeometryType.Line, Qgis.GeometryType.Point
    ends = {"capstyle": "round", "joinstyle": "round"}
    if name == "streams":
        stream = QgsLineSymbol.createSimple({"color": STREAM, **ends})
        stream.symbolLayer(0).setDataDefinedProperty(
            QgsSymbolLayer.Property.StrokeWidth,
            QgsProperty.fromExpression(STREAM_WIDTH),
        )
        return [_style(tr("Streams"), name, line, stream)]
    if name == "landcover":
        return [
            _style(
                title,
                name,
                Qgis.GeometryType.Polygon,
                QgsFillSymbol.createSimple({"color": colour, "outline_style": "no"}),
                f"\"category\" = '{category}'",
            )
            for category, title, colour in land_cover_classes()
        ]
    if name == "sewer_lines":
        pipe = QgsLineSymbol.createSimple(
            {"color": "#4e4e4e", "line_width": "0.5", **ends}
        )
        return [_style(tr("Pipes"), name, line, pipe)]
    if name == "sewer_nodes":
        inlet, outlet = "\"node_type\" = 'inlet'", "\"node_type\" = 'outlet'"
        return [
            _style(title, name, point, _node(colour), only)
            for title, colour, only in (
                (tr("Inlets"), "#1d4ed8", inlet),
                (tr("Outlets"), "#dc2626", outlet),
                (tr("Other nodes"), "#6b6565", f"NOT ({inlet} OR {outlet})"),
            )
        ]
    return []


def _style(
    title: str, name: str, kind: Qgis.GeometryType, symbol: Any, only: str = ""
) -> QgsVectorTileBasicRendererStyle:
    style = QgsVectorTileBasicRendererStyle(title, name, kind)
    style.setFilterExpression(only)
    style.setSymbol(symbol)
    return style


def _node(colour: str) -> QgsMarkerSymbol:
    return QgsMarkerSymbol.createSimple(
        {"color": colour, "outline_color": "#ffffff", "size": "2.1"}
    )
