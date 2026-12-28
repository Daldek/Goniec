"""The fields of a map layer as a person reads them, in the layer's own style.

A provider's nested group becomes a column for each of its facts, a key of the server
its words, a unit a part of the column's name; what holds nothing for a person is out
of sight. All of it is QGIS's own and stays in the project without Goniec: expression
fields, value maps, names of fields and the choice of columns. The values are the
server's.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping, Sequence
from typing import Any

from qgis.core import (
    QgsEditorWidgetSetup,
    QgsExpression,
    QgsField,
    QgsValueMapFieldFormatter,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QMetaType

from goniec.obserwator import answers, words
from goniec.obserwator.answers import Station
from goniec.obserwator.facts import FACTS, Fact, taken_apart
from goniec.obserwator.words import Registry
from goniec.shell.texts import tr

_BOOKKEEPING = frozenset(
    # `id` is QGIS's name of the feature's id, which is the station's code
    ("id", "location_source", "details_source", "border_check", "river_order")
)
"""Fields that repeat another one or are keys of the server, not a fact of a station."""

_EMPTIED = (QMetaType.Type.Int, QMetaType.Type.LongLong, QMetaType.Type.Bool)
"""The types whose empty value QGIS's cache of features loses."""

_FORMATS = {
    QMetaType.Type.QDate: "yyyy-MM-dd",
    QMetaType.Type.QDateTime: "yyyy-MM-dd HH:mm",
}
"""How a day and a time are shown, the time in the computer's zone, as QGIS gives it."""

_TYPES = {
    "number": QMetaType.Type.Double,
    "whole": QMetaType.Type.LongLong,
    "flag": QMetaType.Type.Bool,
    "day": QMetaType.Type.QDate,
}
"""The types of the facts that are no text."""

_IN_WORDS = ("time", "names", "depths")
"""The forms whose expression gives the words itself."""

_MOST_WORDS = 64
"""The most values of a field that are keys and not a text of the provider."""


def set_fields(
    layer: QgsVectorLayer,
    stations: Sequence[Station],
    registry: Registry,
    is_latest: bool,
) -> None:
    """Give a new layer readable columns.

    Parameters
    ----------
    layer : QgsVectorLayer
        The layer QGIS made.
    stations : sequence of Station
        The features of it, as the panel has read them.
    registry : Registry
        What the server says of its keys.
    is_latest : bool
        Whether it holds the latest readings. A column without a value stays in such a
        layer: the next reading may bring one.
    """
    served = layer.fields().names()
    flat = [taken_apart(each.properties) for each in stations]
    known = {name for each in stations for name in each.properties}
    values = _values(flat)
    groups = known.difference(*flat) if flat else set()

    hidden = _BOOKKEEPING | groups
    if not is_latest:
        hidden |= known - values.keys()
    if "gauge_zero_datum" in values:
        hidden |= {"gauge_zero_vertical_crs"}  # the same datum by its number
    if "sea_level_datum" in values:
        hidden |= {"sea_level_vertical_crs"}
    for level in ("absolute_min_level", "absolute_max_level"):
        if f"{level}_first_day" in values:
            # QGIS loses each text that is no plain day; the station's card has them
            hidden |= {f"{level}_dates"}
    units = {}
    for name in served:
        found = values.get(f"{name}_unit", set())
        if f"{name}_unit" in served and len(found) <= 1:
            hidden |= {f"{name}_unit"}
            for unit in found:
                units[name] = answers.unit_text(str(unit))

    added: dict[str, list[str]] = {}
    mended = {}
    nested = {fact.name: fact for fact in FACTS if fact.group in served}
    for field in layer.fields():
        name, kind = field.name(), field.type()
        if name not in values or name in hidden:
            continue
        column = QgsExpression.quotedColumnRef(name)
        if kind == QMetaType.Type.QString and _are_numbers(values[name]):
            # QGIS guesses a type from the first features: without a value it is text
            kind = QMetaType.Type.Double
            expression = f"to_real(nullif({column}, ''))"
        elif kind in _EMPTIED and any(each.get(name) is None for each in flat):
            # QGIS's own cache of features gives an empty whole number as 0 and an
            # empty flag as false from the second reading on (seen in 3.44 and 4.4)
            if fact := nested.get(name):
                kind = _TYPES.get(fact.form, QMetaType.Type.QString)
                expression = _expression(fact, flat, registry)
            elif 0 not in values[name]:
                expression = f"nullif({column}, 0)"
            else:
                continue  # a 0 of the server is a value here
        else:
            continue
        given = f"{name}_given"
        mended[given] = name
        added[name] = [given]
        hidden |= {name}
        layer.addExpressionField(expression, QgsField(given, kind))
    if "depths_m" in served and "depths_m" in values:
        # as the server has it flat, by the codes of the variables
        mended["depths_in_words"] = "depths_m"
        added["depths_m"] = ["depths_in_words"]
        hidden |= {"depths_m"}
        variables = {
            key for each in flat for key in words.depths_of(each.get("depths_m") or "")
        }
        expression = f'replace("depths_m", map({_named(variables, registry, ": ")}))'
        text = QMetaType.Type.QString
        layer.addExpressionField(expression, QgsField("depths_in_words", text))
    in_words = {"depths_in_words"}
    for fact in FACTS:
        if fact.group in served and fact.name in values and fact.name not in served:
            kind = _TYPES.get(fact.form, QMetaType.Type.QString)
            expression = _expression(fact, flat, registry)
            layer.addExpressionField(expression, QgsField(fact.name, kind))
            added.setdefault(fact.group, []).append(fact.name)
            if fact.form in _IN_WORDS:
                in_words.add(fact.name)

    for number, field in enumerate(layer.fields()):
        name = field.name()
        source = mended.get(name, name)
        text = words.field_text(source, registry.definitions)
        if name == "last_observation" and field.type() == QMetaType.Type.QDateTime:
            text = tr("Last observation, local time")  # as QGIS shows it
        unit = f" [{units[source]}]" if source in units else ""
        layer.setFieldAlias(number, text + unit)
        if name in hidden:
            layer.setEditorWidgetSetup(number, QgsEditorWidgetSetup("Hidden", {}))
        elif shown := _FORMATS.get(field.type()):
            form = {"display_format": shown, "field_format": shown, "allow_null": True}
            layer.setEditorWidgetSetup(number, QgsEditorWidgetSetup("DateTime", form))
        elif name not in in_words:
            pairs = _in_words(source, values.get(source, set()), registry)
            if pairs:
                setup = QgsEditorWidgetSetup("ValueMap", {"map": pairs})
                layer.setEditorWidgetSetup(number, setup)
    _set_columns(layer, served, added, hidden)


def _values(flat: Iterable[Mapping[str, Any]]) -> dict[str, set[Hashable]]:
    """Return the values of each property that has any."""
    found: dict[str, set[Hashable]] = {}
    for each in flat:
        for name, value in each.items():
            if value not in (None, "", {}, []):
                known = value if isinstance(value, Hashable) else str(value)
                found.setdefault(name, set()).add(known)
    return found


def _are_numbers(values: set[Hashable]) -> bool:
    """Tell whether every value is a number; a flag is none."""
    return all(
        isinstance(each, (int, float)) and not isinstance(each, bool) for each in values
    )


def _in_words(
    name: str, values: set[Hashable], registry: Registry
) -> list[dict[str, str]]:
    """Return the words and the key of each value; nothing where no words differ."""
    keys = [each for each in values if isinstance(each, (str, bool))]
    if len(keys) > _MOST_WORDS:
        return []
    if True in keys or False in keys:
        # QGIS compares a boolean by its text
        pairs = [
            (words.value_text(name, key), str(key).lower()) for key in (True, False)
        ]
    else:
        pairs = [(words.value_text(name, key, registry), str(key)) for key in keys]
    if all(text == key for text, key in pairs):
        return []
    # without these two QGIS shows a missing value as „(NULL)” or „()”
    nothing = [{"": QgsValueMapFieldFormatter.NULL_VALUE}, {"": ""}]
    return [{text: key} for text, key in sorted(pairs)] + nothing


def _named(variables: Iterable[str], registry: Registry, after: str = "") -> str:
    """Return the arguments of an expression's map: each variable and its words."""
    return ", ".join(
        QgsExpression.quotedString(text + after)
        for key in sorted(variables)
        for text in (key, words.variable_words(key, registry.definitions))
    )


def _expression(
    fact: Fact, flat: Iterable[Mapping[str, Any]], registry: Registry
) -> str:
    """Return the expression that takes a fact out of its group."""
    held = f"from_json({QgsExpression.quotedColumnRef(fact.group)})"
    for key in fact.path:
        held = f"map_get({held}, {QgsExpression.quotedString(key)})"
    if fact.form == "text":
        return f"to_string({held})"
    if fact.form == "day":
        return f"to_date({held})"
    if fact.form == "time":
        return f"format_date(to_datetime({held}), 'yyyy-MM-dd HH:mm')"
    if fact.form == "names":
        return f"array_to_string(map_avals({held}), '; ')"
    if fact.form == "depths":
        variables = {key for each in flat for key in each.get(fact.name) or ()}
        named = _named(variables, registry)
        return (
            f"array_to_string(array_foreach(map_akeys({held}), "
            f"coalesce(map_get(map({named}), @element), @element) || ': ' || "
            f"replace(map_get({held}, @element), ' ', ', ')), '; ')"
        )
    return held


def _set_columns(
    layer: QgsVectorLayer,
    served: Iterable[str],
    added: Mapping[str, Sequence[str]],
    hidden: Iterable[str],
) -> None:
    """Order the attribute table: the facts stand where their group is."""
    config = layer.attributeTableConfig()
    config.update(layer.fields())
    columns = config.columns()
    order = [name for each in served for name in (each, *added.get(each, ()))]
    places = {name: number for number, name in enumerate(order)}
    columns.sort(key=lambda column: places.get(column.name, len(order)))
    for column in columns:
        if column.name in hidden:
            column.hidden = True
    config.setColumns(columns)
    layer.setAttributeTableConfig(config)
