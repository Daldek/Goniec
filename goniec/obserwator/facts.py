"""The facts a provider's catalog nests in one property of a station, taken apart.

Obserwator serves what only one provider says of its stations as one property that holds
JSON: ČHMÚ's ``thresholds``, PIG-PIB's ``hydrogeology``. Here each fact of such a group
has the name Obserwator gives it from 3.19 on, where it serves the fact flat too: a
column, a row of the card and the server have the same one.

Left out are the facts that say nothing to a person or are said elsewhere: the server's
and the provider's internal keys, and the codes of what is measured, which the
station's series name.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Fact:
    """One fact of a group.

    Attributes
    ----------
    name : str
        Its name as a property of its own, with its unit.
    group : str
        The property that holds it.
    path : tuple of str
        The keys that lead to it.
    form : str
        ``text``, ``number``, ``whole`` (a whole number), ``flag``, ``day``, ``time``
        (UTC), ``names`` (texts by a key that is left out) or ``depths`` (depths [m]
        by the variable measured at them).
    """

    name: str
    group: str
    path: tuple[str, ...]
    form: str = "text"


def _thresholds() -> Iterator[Fact]:
    # the units are the server's own for these variables, whatever the provider writes
    for variable, unit in (("H", "cm"), ("Q", "m3_per_s")):
        for key in ("spa1", "spa2", "spa3", "drought", "q50"):
            name = f"threshold_{variable.lower()}_{key}_{unit}"
            yield Fact(name, "thresholds", (variable, key), "number")


def _of(group: str, form: str, *names: str) -> Iterator[Fact]:
    """Return facts whose key in the group is a good name already."""
    return (Fact(name, group, (name,), form) for name in names)


def _span(group: str) -> Iterator[Fact]:
    yield Fact("provider_first_day", group, ("first",), "day")
    yield Fact("provider_last_day", group, ("last",), "day")


_WELL = "hydrogeology"

FACTS: tuple[Fact, ...] = (
    *_thresholds(),
    Fact("threshold_quantity", "thresholds", ("type",)),
    *_of(_WELL, "text", "confinement", "stratigraphy", "lithology", "medium"),
    *_of(_WELL, "number", "bore_depth_m", "final_depth_m"),
    *_of(_WELL, "number", "water_struck_m", "water_rest_m"),
    *_of(_WELL, "number", "screen_top_m", "screen_bottom_m"),
    *_of(_WELL, "whole", "observed_from", "observed_to"),
    *_of(_WELL, "flag", "automatic"),
    *_of(_WELL, "text", "voivodeship", "county", "commune", "jcwpd", "point_type"),
    *_of(_WELL, "text", "psh_number", "cbdh_number", "eu_code", "chemical_number"),
    *_of(_WELL, "text", "chemical_analyses", "research_monitoring"),
    *_of(_WELL, "text", "research_number", "border_number", "pressure_number"),
    Fact("platform_types", "platform", ("types",)),
    *_of("platform", "text", "institution", "institution_edmo_code"),
    Fact("wmo_code", "platform", ("wmo_platform_code",)),
    *_of("platform", "time", "last_observation"),
    *_of("platform", "text", "data_mode", "sea_level_datum"),
    Fact("depths_m", "platform", ("levels",), "depths"),
    Fact("networks", "fmi", ("networks",), "names"),
    Fact("region", "fmi", ("region",)),
    Fact("wmo_code", "fmi", ("wmo",)),
    Fact("icao_code", "fmi", ("icao",)),
    *_span("fmi"),
    *_of("smhi", "text", "catchment_name", "catchment_number"),
    *_span("smhi"),
    *_of("syke", "text", "basin", "sub_basin", "lake", "municipality"),
    *_of("syke", "text", "quantities", "running_quantities"),
    *(
        Fact(
            f"gauge_zero_{datum.lower()}_cm", "syke", ("height_systems", datum), "whole"
        )
        for datum in ("N2000", "N60", "N43", "NN", "LN")
    ),
    *_span("syke"),
)
"""Every fact, those of one group in the order a person reads them."""


def nested(value: object) -> Any:
    """Return what a property nests, or None when it is a plain value."""
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str) and value[:1] in ("{", "["):
        try:
            return json.loads(value)
        except ValueError:
            return None  # a text that only begins like one
    return None


def _found(held: Any, path: tuple[str, ...]) -> Any:
    for key in path:
        if not isinstance(held, dict):
            return None
        held = held.get(key)
    return held


def taken_apart(properties: Mapping[str, Any]) -> dict[str, Any]:
    """Return a station's properties with the facts of its groups in the groups' place.

    What a server serves flat already stays as it is.
    """
    flat: dict[str, Any] = {}
    for name, value in properties.items():
        held = nested(value)
        if held is None:
            flat[name] = value
            continue
        for fact in FACTS:
            if fact.group == name and fact.name not in properties:
                flat[fact.name] = _found(held, fact.path)
    return flat
