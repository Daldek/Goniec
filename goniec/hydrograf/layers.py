"""Hydrograf's collections as QGIS's own tile layers.

The layer is QGIS's: a project that holds it opens without Goniec too. Goniec gives it
the colours of Hydrograf's map, the extent of its data and the lines of their providers.
"""

from __future__ import annotations

from collections.abc import Mapping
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
from goniec.hydrograf.words import description, title
from goniec.present import present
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
    first, last = present(tile_set.levels)
    uri = QgsDataSourceUri()
    uri.setParam("type", "xyz")
    uri.setParam("url", f"{tiles}/{{z}}/{{y}}/{{x}}")
    uri.setParam("zmin", str(first))
    uri.setParam("zmax", str(last))
    if authcfg:
        uri.setAuthConfigId(authcfg)
    source = bytes(uri.encodedUri()).decode()
    name = title(collection)
    if collection.is_image:
        layer = QgsRasterLayer(source, name, "wms")
    else:
        layer = QgsVectorTileLayer(source, name)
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
    metadata.setTitle(name)
    metadata.setAbstract(description(collection))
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
    if collection.kind == "land-cover":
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
        return [_style(tr("Flow lines"), name, line, stream)]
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
    if name == "watercourses":
        ditch = "NOT (\"source_layer\" IN ('OT_SWRS_L', 'OT_SWKN_L'))"
        kinds = (
            (tr("Ditches"), ditch, {"line_width": "0.26", "customdash": "1;1"}),
            (
                tr("Canals"),
                "\"source_layer\" = 'OT_SWKN_L'",
                {"line_width": "0.4", "customdash": "1.6;0.8"},
            ),
            (
                tr("Rivers and streams"),
                "\"source_layer\" = 'OT_SWRS_L'",
                {"line_width": "0.53"},
            ),
        )
        return [
            _style(title, name, line, _water_line(look), only)
            for title, only, look in kinds
        ]
    if name == "water_bodies":
        water = {
            "color": _transparent(STREAM, 0.4),
            "outline_color": STREAM,
            "outline_width": "0.26",
        }
        area = Qgis.GeometryType.Polygon
        water_area = QgsFillSymbol.createSimple(water)
        return [_style(tr("Water bodies"), name, area, water_area)]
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
                (tr("Junctions and storages"), "#6b6565", f"NOT ({inlet} OR {outlet})"),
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


def _water_line(look: Mapping[str, str]) -> QgsLineSymbol:
    dashed = {"use_custom_dash": "1"} if "customdash" in look else {}
    return QgsLineSymbol.createSimple({"color": STREAM, **look, **dashed})


def _transparent(colour: str, opacity: float) -> str:
    """Return a colour as QGIS writes one that lets so much through."""
    red, green, blue = (int(colour[at : at + 2], 16) for at in (1, 3, 5))
    return f"{red},{green},{blue},{round(255 * opacity)}"


def _node(colour: str) -> QgsMarkerSymbol:
    return QgsMarkerSymbol.createSimple(
        {"color": colour, "outline_color": "#ffffff", "size": "2.1"}
    )
