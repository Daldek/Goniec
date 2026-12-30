"""Obserwator's collections as QGIS's own layers of an OGC API, styled as its page.

The layer is QGIS's: a project that holds it opens without Goniec too, with the symbols
in it. Goniec gives it a style once, as it adds it; from then on the style is the
person's.
"""

from __future__ import annotations

from base64 import b64encode
from collections.abc import Iterable, Mapping, Sequence
from html import escape
from zlib import crc32

from qgis.core import (
    Qgis,
    QgsCategorizedSymbolRenderer,
    QgsDataSourceUri,
    QgsExpression,
    QgsFeatureRequest,
    QgsMarkerSymbol,
    QgsPalLayerSettings,
    QgsProperty,
    QgsRendererCategory,
    QgsSimpleMarkerSymbolLayer,
    QgsSvgMarkerSymbolLayer,
    QgsSymbolLayer,
    QgsTextBufferSettings,
    QgsTextFormat,
    QgsVectorLayer,
    QgsVectorLayerSimpleLabeling,
)
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor

from goniec.obserwator import symbols, words
from goniec.obserwator.answers import (
    CURRENT,
    STATION_PAGE,
    UNITS,
    Definition,
    StationPage,
)
from goniec.obserwator.attributes import set_fields
from goniec.obserwator.catalog import Offer
from goniec.obserwator.words import Registry
from goniec.shell.texts import tr

RELOAD_MS = 600_000
"""How long a server keeps its snapshot of current data at the most."""
_SPREAD_MS = 60_000
"""Layers of one project are read again at moments this far apart at the most."""

_DOTS_FROM = 1_500_000
"""The scale from which on a station is a dot, about level 7.5 of the page's map."""
_WHOLE_TO = 550_000
"""The scale up to which a symbol has its whole size, about level 9."""
_FARTHEST = 17_500_000
"""The scale from which on a dot has its least size, about level 4."""
_NAMES_TO = 200_000
"""The scale up to which the stations have their names."""
_PIXEL = 25.4 / 96
"""A pixel of the page [mm]."""
_FRESH_HOURS = 2
"""The age up to which a reading's symbol is full."""
_CURRENT_HOURS = int(CURRENT.total_seconds() // 3600)
_column = QgsExpression.quotedColumnRef
_literal = QgsExpression.quotedString


def layer_uri(offer: Offer, ogcapi: str, authcfg: str = "") -> str:
    """Return the address of a layer in the form of QGIS's OGC API provider.

    A page holds a provider's whole catalog, so that QGIS asks for it once and with the
    same address as the panel and everybody else.
    """
    uri = QgsDataSourceUri()
    uri.setParam("url", ogcapi)
    uri.setParam("typename", offer.collection.id)
    uri.setParam("pagingEnabled", "enabled")
    uri.setParam("pageSize", str(STATION_PAGE))
    if not offer.is_only:
        # QGIS sends it to a server whose definition names `kind`, else filters itself
        uri.setParam("filter", f'"kind" = {_literal(offer.kind)}')
    if authcfg:
        uri.setAuthConfigId(authcfg)
    text: str = uri.uri(False)
    return text


def furnish(
    layer: QgsVectorLayer,
    offer: Offer,
    page: StationPage,
    registry: Registry,
    has_names: bool = True,
) -> None:
    """Give a new layer its sources, its style and its names.

    Parameters
    ----------
    layer : QgsVectorLayer
        The layer QGIS made.
    offer : Offer
        What it shows.
    page : StationPage
        Its stations with the lines of its data.
    registry : Registry
        What the server says of its keys, for the names and the values of the fields.
    has_names : bool
        Whether its labels name the stations; not where another layer does.
    """
    lines = page.lines
    metadata = layer.metadata()
    metadata.setRights([*lines.attribution, *lines.terms_notice])
    layer.setMetadata(metadata)
    layer.serverProperties().setAttribution(" ".join(lines.attribution))
    if offer.collection.is_latest:
        keep_fresh(layer, offer)
    fields = [field.name() for field in layer.fields()]
    set_fields(layer, page.stations, registry, offer.collection.is_latest)
    layer.setRenderer(_renderer(offer, fields))
    layer.setLabeling(_labels(_variables(fields), has_names))
    layer.setLabelsEnabled(True)
    layer.setDisplayExpression(_NAME)
    layer.setMapTipTemplate(_tip(offer, fields, registry.definitions))


def keep_fresh(layer: QgsVectorLayer, offer: Offer) -> None:
    """Have QGIS read a layer of current measurements again and again.

    QGIS asks the server only where the layer is drawn: not for a hidden one.
    """
    # not every layer in the same second, also after the project is opened again
    spread = crc32(offer.key.encode()) % _SPREAD_MS
    layer.setAutoRefreshInterval(RELOAD_MS + spread)
    layer.setAutoRefreshMode(Qgis.AutoRefreshMode.ReloadData)


def leave_as_is(layer: QgsVectorLayer) -> None:
    """Have QGIS read a layer again no more."""
    layer.setAutoRefreshMode(Qgis.AutoRefreshMode.Disabled)


# --- the symbols --------------------------------------------------------------


def _by_scale(near: float, far: float, start: int, end: int) -> str:
    """Return the expression of a size that falls evenly from a scale to another."""
    return (
        f"scale_linear(ln(@map_scale), ln({start}), ln({end}), {near:.3f}, {far:.3f})"
    )


def _marker(
    kind: str, colour: str, is_hollow: bool = False, opacity: float = 1
) -> QgsMarkerSymbol:
    """Return a symbol of the page's map: a dot from afar, then a shape that grows."""
    # the legend draws every part at its plain size: of the dot nothing
    dot = QgsSimpleMarkerSymbolLayer(Qgis.MarkerShape.Circle, 0.01)
    dot.setColor(QColor(colour))
    dot.setStrokeStyle(Qt.PenStyle.NoPen)
    _define(dot, "LayerEnabled", f"coalesce(@map_scale, 0) > {_DOTS_FROM}")
    _define(
        dot,
        "Size",
        _by_scale(6.4 * _PIXEL, 1.8 * _PIXEL, _DOTS_FROM, _FARTHEST),
    )
    width, height = symbols.BOXES.get(symbols.shape_of(kind), (38, 38))
    size = 16 * width / height * _PIXEL
    svg = symbols.symbol(kind, colour, is_hollow, for_layer=True)
    path = f"base64:{b64encode(svg.encode()).decode()}"
    shape = QgsSvgMarkerSymbolLayer(path, size)
    shape.setFillColor(QColor(colour))
    shape.setStrokeColor(QColor(symbols.OUTLINE))
    shape.setStrokeWidth(2 * size / width)
    _define(shape, "LayerEnabled", f"coalesce(@map_scale, 0) <= {_DOTS_FROM}")
    _define(shape, "Size", _by_scale(size, size / 2, _WHOLE_TO, _DOTS_FROM))
    symbol = QgsMarkerSymbol([dot, shape])
    symbol.setOpacity(opacity)
    return symbol


def _define(layer: QgsSymbolLayer, name: str, expression: str) -> None:
    found = getattr(QgsSymbolLayer.Property, name)
    layer.setDataDefinedProperty(found, QgsProperty.fromExpression(expression))


def _renderer(offer: Offer, fields: Sequence[str]) -> QgsCategorizedSymbolRenderer:
    """Return the classes of a layer: the gravest is drawn on top, as on the page."""
    kind = offer.kind
    if not offer.collection.is_latest:
        classes = _station_classes(kind)
        expression = _station_class(fields)
    elif "water_state" in fields:
        classes = _state_classes()
        expression = _state_class(key for key, _, _ in classes)
    elif kind == "meteo" and "P" in fields:
        classes = [
            (key, words.rain_text(key), _marker(kind, colour))
            for key, colour in symbols.RAIN.items()
        ]
        expression = _rain_class(fields)
    else:
        classes = _age_classes(kind)
        expression = _age_class(fields)
    renderer = QgsCategorizedSymbolRenderer(
        expression,
        [QgsRendererCategory(key, symbol, text) for key, text, symbol in classes],
    )
    keys = ", ".join(f"'{key}'" for key, _, _ in reversed(classes))
    order = QgsFeatureRequest.OrderByClause(
        f"array_find(array({keys}), {expression})", True
    )
    renderer.setOrderBy(QgsFeatureRequest.OrderBy([order]))
    renderer.setOrderByEnabled(True)
    return renderer


_Classes = list[tuple[str, str, QgsMarkerSymbol]]


def _station_classes(kind: str) -> _Classes:
    colour = symbols.KIND_COLOURS[symbols.shape_of(kind)]
    return [
        ("data", tr("with measurements"), _marker(kind, colour)),
        ("catalog", tr("in the catalog only"), _marker(kind, colour, True)),
        ("closed", tr("closed, with measurements"), _marker(kind, colour, False, 0.5)),
        (
            "closed-catalog",
            tr("closed, in the catalog only"),
            _marker(kind, colour, True, 0.5),
        ),
    ]


_HAS_YEARS = 'coalesce(to_int("first_year"), 0) > 0'
"""Whether a station has years: QGIS's cache of features gives an empty one as 0."""


def _station_class(fields: Sequence[str]) -> str:
    held = [
        f"coalesce(\"{name}\", '') <> ''"
        for name in ("datasets", "profiles")
        if name in fields
    ]
    if "first_year" in fields:
        held.append(_HAS_YEARS)
    is_open = 'coalesce("active", true)' if "active" in fields else "true"
    return (
        f"if({is_open}, '', 'closed') || "
        f"CASE WHEN {' OR '.join(held) or 'true'} "
        f"THEN if({is_open}, 'data', '') ELSE if({is_open}, 'catalog', '-catalog') END"
    )


def _state_class(keys: Iterable[str]) -> str:
    known = ", ".join(f"'{key}'" for key in keys)
    return (
        "CASE WHEN \"water_state\" IS NULL THEN 'no-water-state-data' "
        f'WHEN "water_state" IN ({known}) THEN "water_state" ELSE \'unknown\' END'
    )


def _state_classes() -> _Classes:
    found = []
    for key, colour in symbols.WATER_STATES.items():
        text = words.state_text(key)
        found.append((key, text, _marker("hydro", colour)))
        if key not in symbols.AGELESS:
            older = words.state_text(key, True)
            symbol = _marker("hydro", colour, True)
            found.append((key + symbols.OUTDATED, older, symbol))
    return found


def _variables(fields: Sequence[str]) -> list[str]:
    """Return the variables of a layer of latest readings, which have a time each.

    The precipitation comes first: it gives a meteorological station its colour. A name
    that is no plain word is none: „%]” ends an expression of a map tip also in quotes,
    and one that fails stands there as it is written.
    """
    found = [
        name for name in fields if f"{name}_time" in fields and name.isidentifier()
    ]
    return sorted(found, key=lambda name: name != "P")


def _hours_old(variable: str) -> str:
    return f"(epoch(now()) - epoch({_column(f'{variable}_time')})) / 3600000"


def _rain_class(fields: Sequence[str]) -> str:
    """Return the class the server gives, or that of its value where it gives none."""
    if "precipitation_class" in fields:
        found = " ".join(
            f"WHEN \"precipitation_class\" = '{served}' THEN '{key}'"
            for served, key in symbols.SERVED_RAIN.items()
        )
        return f"CASE {found} ELSE 'no-data' END"
    old = f"{_hours_old('P')} > {_CURRENT_HOURS}"
    other = " OR \"P_period\" <> 'PT10M'" if "P_period" in fields else ""
    return (
        f"CASE WHEN \"P\" IS NULL OR {old}{other} THEN 'no-data' "
        f"WHEN \"P\" >= {symbols.HEAVY_RAIN:.4f} THEN 'heavy' "
        "WHEN \"P\" > 0 THEN 'some' ELSE 'none' END"
    )


def _age_classes(kind: str) -> _Classes:
    colour = symbols.KIND_COLOURS[symbols.shape_of(kind)]
    return [
        ("fresh", tr("measured in the last 2 hours"), _marker(kind, colour)),
        ("day", tr("measured in the last 26 hours"), _marker(kind, colour, True)),
        ("old", tr("no current measurement"), _marker(kind, symbols.NO_DATA)),
    ]


def _age_class(fields: Sequence[str]) -> str:
    """Return the class of the newest reading's age."""
    ages = [
        f"if({_column(name)} IS NULL, 1e9, coalesce({_hours_old(name)}, 1e9))"
        for name in _variables(fields)
    ]
    age = f"array_min(array({', '.join(ages)}))"
    return (
        f"CASE WHEN {age} <= {_FRESH_HOURS} THEN 'fresh' "
        f"WHEN {age} <= {_CURRENT_HOURS} THEN 'day' ELSE 'old' END"
    )


# --- names and map tips -------------------------------------------------------


_NAME = 'coalesce("name", "station_code")'


def _labels(variables: Sequence[str], has_names: bool) -> QgsVectorLayerSimpleLabeling:
    """Return the stations' names, a value with its time, or both, near enough."""
    text = QgsTextFormat()
    text.setSize(8)
    text.setSizeUnit(Qgis.RenderUnit.Points)
    text.setColor(QColor("#2b2b2b"))
    halo = QgsTextBufferSettings()
    halo.setEnabled(True)
    halo.setSize(0.7)
    halo.setColor(QColor("#ffffff"))
    text.setBuffer(halo)
    settings = QgsPalLayerSettings()
    settings.setFormat(text)
    settings.fieldName = _NAME
    if variables:
        reading = f"coalesce({', '.join(_reading(name) for name in variables)})"
        settings.fieldName = (
            f"{_NAME} || coalesce('\\n' || {reading}, '')" if has_names else reading
        )
    settings.isExpression = True
    settings.placement = Qgis.LabelPlacement.OrderedPositionsAroundPoint
    settings.offsetType = Qgis.LabelOffsetType.FromSymbolBounds
    settings.dist = 0.6
    settings.scaleVisibility = True
    settings.minimumScale = _NAMES_TO
    settings.maximumScale = 0
    return QgsVectorLayerSimpleLabeling(settings)


def _reading(variable: str) -> str:
    """Return the expression of a value with its hour, or its day when it is old."""
    time = _column(f"{variable}_time")
    form = f"if({_hours_old(variable)} > {_CURRENT_HOURS}, 'dd.MM.yyyy', 'HH:mm')"
    return f"{_value(variable)} || ' · ' || format_date({time}, {form})"


def _value(variable: str) -> str:
    """Return the expression of a value with its unit as a person writes it."""
    unit = _column(f"{variable}_unit")
    for served, text in UNITS.items():
        unit = f"replace({unit}, '{served}', '{text}')"
    return f"to_string({_column(variable)}) || coalesce(' ' || {unit}, '')"


def _age(variable: str) -> str:
    """Return the expression of how old a value is, in words for a map tip."""
    hours = _hours_old(variable)
    ways = (
        (f"{hours} < 1", tr("{count} min ago", count="@"), f"round(60 * {hours})"),
        (
            f"{hours} <= {_CURRENT_HOURS}",
            tr("{count} h ago", count="@"),
            f"floor({hours})",
        ),
        (f"{hours} < 48", words.old_text(1), "1"),
    )
    found = "CASE "
    for when, text, count in ways:
        found += f"WHEN {when} THEN replace({_quoted(text)}, '@', {count}) "
    old = _quoted(tr("not current: {days} d ago", days="@"))
    return f"{found}ELSE replace({old}, '@', floor({hours} / 24)) END"


def _escaped(expression: str) -> str:
    """Return the expression of a server's text that a map tip shows as text."""
    return f"replace(replace({expression}, '&', '&amp;'), '<', '&lt;')"


def _quoted(text: str) -> str:
    """Return a text as an expression's literal, for a map tip."""
    # „%]” ends an expression of a map tip also in quotes
    return str(_literal(escape(text).replace("]", "&#93;")))


def _tip(
    offer: Offer, fields: Sequence[str], definitions: Mapping[str, Definition]
) -> str:
    """Return what QGIS shows at the pointer: name, river, provider, last values."""

    def line(*parts: str) -> str:
        return f"[% coalesce({' || '.join(parts)}, '') %]"

    name, code = _escaped('"name"'), _escaped('"station_code"')
    kind = _quoted(words.kind_text(offer.kind))
    lines = [f"<b>[% coalesce({name}, {code}) %]</b>"]
    if "river" in fields:
        lines.append(line("'<br>'", _escaped('"river"')))
    dot = "' · '"
    lines.append(line("'<br>'", code, dot, _escaped('"provider"'), dot, kind))
    if "first_year" in fields:
        series = _quoted(tr("series {years}", years=""))
        lines.append(
            line(
                f"if({_HAS_YEARS}, '<br>', NULL)",
                series,
                _escaped('"first_year"'),
                "'–'",
                _escaped('"last_year"'),
            ),
        )
    for name in _variables(fields):
        text = _quoted(words.field_text(name, definitions))
        # QGIS gives a time in the computer's zone, so the age stands beside it
        when = f"format_date({_column(f'{name}_time')}, 'dd.MM.yyyy, HH:mm')"
        lines.append(
            line(
                "'<br>'",
                text,
                "': <b>'",
                _escaped(_value(name)),
                "'</b>, '",
                when,
                "', '",
                _age(name),
            )
        )
    return "".join(lines)
