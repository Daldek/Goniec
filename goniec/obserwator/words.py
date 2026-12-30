"""Obserwator's keys in words, as its page in the browser says them."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from qgis.core import QgsCoordinateReferenceSystem

from goniec.obserwator import answers, symbols
from goniec.obserwator.answers import Dataset, Definition, Provider, Station
from goniec.obserwator.facts import taken_apart
from goniec.shell.texts import language, tr


@dataclass(frozen=True)
class Registry:
    """What the server says of its keys.

    Attributes
    ----------
    definitions : Mapping
        What each variable is.
    datasets : Mapping
        The datasets by their keys.
    providers : Mapping
        The providers by their identifiers.
    """

    definitions: Mapping[str, Definition] = field(default_factory=dict)
    datasets: Mapping[str, Dataset] = field(default_factory=dict)
    providers: Mapping[str, Provider] = field(default_factory=dict)


def kind_text(kind: str) -> str:
    """Return the kind of a station in words; a new one as the server names it."""
    return {
        "hydro": tr("hydrological"),
        "meteo": tr("meteorological"),
        "groundwater": tr("hydrogeological"),
        "sea": tr("oceanographic"),
    }.get(kind, kind)


def kinds_text(kind: str) -> str:
    """Return a kind of stations as a title; a new one as the server names it."""
    return {
        "hydro": tr("Hydrological"),
        "meteo": tr("Meteorological"),
        "groundwater": tr("Hydrogeological"),
        "sea": tr("Oceanographic"),
    }.get(kind, kind)


def latest_text(kind: str) -> str:
    """Return the name of a layer of the latest readings of a kind."""
    return {
        "hydro": tr("Hydrological, live"),
        "meteo": tr("Meteorological, live"),
        "groundwater": tr("Hydrogeological, live"),
        "sea": tr("Oceanographic, live"),
    }.get(kind, tr("{kind}, live", kind=kind))


def country_text(country: str | None) -> str:
    """Return the name of a country the server gives by its code (ISO 3166-1).

    Neither the server nor Qt has the names in Polish; a new code is shown as it is.
    """
    if country is None:
        return tr("Other")
    return {
        "": tr("International"),
        "AT": tr("Austria"),
        "BE": tr("Belgium"),
        "BY": tr("Belarus"),
        "CH": tr("Switzerland"),
        "CZ": tr("Czechia"),
        "DE": tr("Germany"),
        "DK": tr("Denmark"),
        "EE": tr("Estonia"),
        "FI": tr("Finland"),
        "FR": tr("France"),
        "GB": tr("United Kingdom"),
        "HU": tr("Hungary"),
        "IE": tr("Ireland"),
        "LT": tr("Lithuania"),
        "LV": tr("Latvia"),
        "NL": tr("Netherlands"),
        "NO": tr("Norway"),
        "PL": tr("Poland"),
        "SE": tr("Sweden"),
        "SK": tr("Slovakia"),
        "UA": tr("Ukraine"),
    }.get(country, country)


def state_text(state: str, is_outdated: bool = False) -> str:
    """Return a water state in the words of hydro.imgw.pl."""
    text = {
        "alarm": tr("Above the alarm level"),
        "warning": tr("Above the warning level"),
        "high": tr("Zone of high levels"),
        "medium": tr("Zone of medium levels"),
        "low": tr("Zone of low levels"),
        "below": tr("Below the lowest level of the period"),
        "no-water-state-data": tr("No data of the water state"),
        "unknown": tr("No characteristic levels"),
    }[state]
    return f"{text} ({tr('of the last 26 hours')})" if is_outdated else text


def rain_text(name: str) -> str:
    """Return a class of the precipitation of 10 minutes in words."""
    return {
        "heavy": tr("Heavy precipitation (≥ 3.2 mm in 10 min)"),
        "some": tr("Precipitation"),
        "none": tr("No precipitation"),
        "no-data": tr("No data of precipitation"),
    }[name]


_THRESHOLD = re.compile(r"threshold_([hq])_([a-z0-9]+)_(cm|m3_per_s)")
_ZERO = re.compile(r"gauge_zero_([a-z0-9]+)_cm")


def property_text(name: str) -> str:
    """Return the name of a property of the catalog in words, with its unit.

    A fact of a provider's own group has the name of `goniec.obserwator.facts`.
    """
    if found := _THRESHOLD.fullmatch(name):
        unit = {"cm": "cm", "m3_per_s": "m³/s"}[found[3]]
        return f"{threshold_text(found[2])}: {found[1].upper()} [{unit}]"
    if found := _ZERO.fullmatch(name):
        return tr("Gauge zero in {datum} [cm]", datum=found[1].upper())
    return {
        "id": tr("Identifier"),
        "station_code": tr("Code"),
        "name": tr("Name"),
        "kind": tr("Kind"),
        "provider": tr("Provider"),
        "river": tr("River or lake"),
        "river_km": tr("River kilometre [km]"),
        "hydrographic_code": tr("Hydrographic code"),
        "catchment_area_km2": tr("Catchment area [km²]"),
        "gauge_zero_m": tr("Gauge zero [m a.s.l.]"),
        "gauge_zero_datum": tr("Datum of the gauge zero"),
        "gauge_zero_vertical_crs": tr("Datum of the gauge zero"),
        "level_datum": tr("Height system of the water level"),
        "elevation_m": tr("Elevation [m a.s.l.]"),
        "active": tr("Active"),
        "established_year": tr("Established"),
        "province": tr("Province"),
        "district": tr("District"),
        "warning_level_cm": tr("Warning level [cm]"),
        "alarm_level_cm": tr("Alarm level [cm]"),
        "absolute_min_level_cm": tr("Lowest level [cm]"),
        "absolute_min_level_dates": tr("Lowest level, date"),
        "absolute_max_level_cm": tr("Highest level [cm]"),
        "absolute_min_level_first_day": tr("Lowest level, first day"),
        "absolute_min_level_last_day": tr("Lowest level, last day"),
        "absolute_max_level_first_day": tr("Highest level, first day"),
        "absolute_max_level_last_day": tr("Highest level, last day"),
        "absolute_max_level_dates": tr("Highest level, date"),
        "datasets": tr("Series"),
        "first_year": tr("First year of the series"),
        "last_year": tr("Last year of the series"),
        "meteo_kind": tr("Type of station"),
        "groundwater_kind": tr("Type of point"),
        "location_uncertainty_m": tr("Uncertainty of the location [m]"),
        "location_missing_reason": tr("Why there is no location"),
        "location_source": tr("Source of the location"),
        "details_source": tr("Source of the details"),
        "river_order": tr("Number in the provider's list"),
        "profiles": tr("Profiles"),
        "owner": tr("Owner"),
        "border_check": tr("Location checked against the border"),
        "thresholds": tr("Thresholds"),
        "threshold_quantity": tr("Flood degrees are set by"),
        "hydrogeology": tr("Hydrogeology"),
        "confinement": tr("Character of the point"),
        "stratigraphy": tr("Stratigraphy"),
        "lithology": tr("Lithology"),
        "medium": tr("Type of the medium"),
        "bore_depth_m": tr("Depth of the borehole [m below ground]"),
        "final_depth_m": tr("Final depth [m below ground]"),
        "water_struck_m": tr("Water table struck [m below ground]"),
        "water_rest_m": tr("Water table at rest [m below ground]"),
        "screen_top_m": tr("Top of the aquifer [m below ground]"),
        "screen_bottom_m": tr("Bottom of the aquifer [m below ground]"),
        "observed_from": tr("Observed from the year"),
        "observed_to": tr("Observed to the year"),
        "automatic": tr("Automatic measurement"),
        "voivodeship": tr("Province"),
        "county": tr("District"),
        "commune": tr("Commune"),
        "jcwpd": tr("Groundwater body (JCWPd)"),
        "point_type": tr("Type of point, as the provider has it"),
        "psh_number": tr("PSH number"),
        "cbdh_number": tr("CBDH number"),
        "eu_code": tr("EU identifier"),
        "chemical_number": tr("Number in the chemical monitoring"),
        "chemical_analyses": tr("Chemical analyses"),
        "research_monitoring": tr("Research monitoring"),
        "research_number": tr("Number in the research monitoring"),
        "border_number": tr("Number in the border monitoring"),
        "pressure_number": tr("Number in the monitoring of strong human pressure"),
        "platform": tr("Platform"),
        "platform_types": tr("Type of platform"),
        "institution": tr("Institution"),
        "institution_edmo_code": tr("Institution, EDMO code"),
        "wmo_code": tr("WMO code"),
        "icao_code": tr("ICAO code"),
        "last_observation": tr("Last observation [UTC]"),
        "data_mode": tr("Mode of the data"),
        "sea_level_datum": tr("Datum of the sea level"),
        "sea_level_vertical_crs": tr("Datum of the sea level"),
        "depths_m": tr("Depths of the measurements [m]"),
        "networks": tr("Networks, as the provider names them"),
        "region": tr("Region"),
        "provider_first_day": tr("First day, as the provider has it"),
        "provider_last_day": tr("Last day, as the provider has it"),
        "catchment_name": tr("Catchment"),
        "catchment_number": tr("Catchment, the provider's number"),
        "basin": tr("Main river basin"),
        "sub_basin": tr("Sub-basin"),
        "lake": tr("Lake"),
        "municipality": tr("Commune"),
        "quantities": tr("Quantities measured"),
        "running_quantities": tr("Quantities measured now"),
        "tier": tr("Kind of data"),
        "fetched_at": tr("Read from the provider"),
        "water_state": tr("Water state"),
        "water_state_fetched_at": tr("Water state: read from the provider"),
        "precipitation_class": tr("Class of precipitation"),
    }.get(name, name)


def known_datum(properties: Mapping[str, object]) -> str | None:
    """Return the height system of a gauge zero in the provider's word, if any."""
    for name in ("gauge_zero_datum", "gauge_zero_vertical_crs"):
        if properties.get(name):
            return value_text(name, properties[name])
    return None


def datum_text(properties: Mapping[str, object]) -> str:
    """Return the height system of a gauge zero as a word of its own in a list."""
    return known_datum(properties) or tr("unknown height system")


def old_text(days: int) -> str:
    """Return for how many days a value is no current one any more, in words."""
    if days == 1:
        return tr("not current: 1 d ago")
    return tr("not current: {days} d ago", days=days)


def level_heading() -> str:
    """Return the name of a level that is an elevation already."""
    return tr("Water surface elevation")


def level_value(metres: str, datum: str) -> str:
    """Return an elevation of the water as a person writes it: „92,30 m n.p.m. (NN)”."""
    if language() == "pl":
        metres = metres.replace(".", ",")
    return tr("{value} m a.s.l. ({datum})", value=metres, datum=datum)


def variable_words(name: str, definitions: Mapping[str, Definition]) -> str:
    """Return a variable's label as a heading; its name where nothing says more.

    A server without labels (before Obserwator 3.20) has the words known here, else the
    first ones of its definition.
    """
    definition = definitions.get(name, Definition(""))
    if definition.label:
        return definition.label[:1].upper() + definition.label[1:]
    known = {
        "H": tr("Water level"),
        "Q": tr("Discharge"),
        "T": tr("Water temperature"),
        "Tair": tr("Air temperature"),
        "P": tr("Precipitation"),
        "wind_speed": tr("Wind"),
        "humidity": tr("Relative humidity"),
        "depth_to_water": tr("Depth to water"),
    }.get(name)
    return known or definition.first_words or name


def variable_label(name: str, definitions: Mapping[str, Definition]) -> str:
    """Return a variable's label inside a sentence; its name where nothing says more."""
    words = variable_words(name, definitions)
    return words[:1].lower() + words[1:] if words != name else name


def variable_text(name: str, definitions: Mapping[str, Definition]) -> str:
    """Return a variable with its label as the page writes it: „H — water level”."""
    words = variable_label(name, definitions)
    return f"{name} — {words}" if words != name else name


def _methods() -> dict[str, str]:
    return {
        "baseflow": tr("Baseflow"),
        "characteristic": tr("Characteristic values"),
        "current_rose": tr("Current roses by depth"),
        "daily": tr("Daily regime"),
        "duration_curve": tr("Duration curve"),
        "flood_frequency": tr("Maximum discharges of a given probability"),
        "harmonics": tr("Annual cycle and harmonics"),
        "homogeneity": tr("Homogeneity of the annual maxima"),
        "hydrothermal": tr("Hydrothermal coefficient"),
        "low_flow": tr("Minimum discharges of a given probability"),
        "low_flow_sequences": tr("Low-flow periods"),
        "mann_kendall": tr("Mann–Kendall trend"),
        "monthly": tr("Monthly statistics"),
        "precipitation_days": tr("Days with precipitation"),
        "precipitation_heavy": tr("Heavy precipitation"),
        "precipitation_intensity": tr("Intensity of the wet days"),
        "precipitation_maxima": tr("Maximum precipitation of 1–10 days"),
        "precipitation_quantiles": tr("Maximum precipitation of a given probability"),
        "precipitation_seasonality": tr("Regime and seasonality of precipitation"),
        "precipitation_sums": tr("Precipitation totals and the normal"),
        "profile_monthly": tr(
            "Monthly depth profiles of temperature, salinity and density"
        ),
        "rating_curve": tr("Rating curve"),
        "regime": tr("Regime type and Pardé's coefficients"),
        "runoff_volume": tr("Runoff volume"),
        "sea_wind_rose": tr("Wind rose above the sea"),
        "seasonality": tr("Seasonality of the annual extremes"),
        "snow": tr("Snow cover"),
        "spells_dry": tr("Dry spells"),
        "spells_wet": tr("Wet spells"),
        "spi": tr("Standardized precipitation index (SPI)"),
        "temperature_days": tr("Characteristic days of temperature"),
        "temperature_degree_days": tr("Degree days"),
        "temperature_means": tr("Mean air temperatures and the normal"),
        "temperature_range": tr("Daily temperature range"),
        "threshold_events": tr("Days beyond a level"),
        "water_level_zones": tr("Rybczyński's zones"),
        "wave_rose": tr("Wave rose"),
        "wind_rose": tr("Wind rose"),
    }


def _statistics() -> dict[tuple[str, str], str]:
    return {
        ("H", "min"): tr("lowest water level"),
        ("H", "mean"): tr("mean water level"),
        ("H", "max"): tr("highest water level"),
        ("Q", "min"): tr("lowest discharge"),
        ("Q", "mean"): tr("mean discharge"),
        ("Q", "max"): tr("highest discharge"),
        ("T", "min"): tr("lowest water temperature"),
        ("T", "mean"): tr("mean water temperature"),
        ("T", "max"): tr("highest water temperature"),
    }


def _analysis_parts() -> dict[str, str]:
    return {
        "winter": tr("winter (XI–IV)"),
        "summer": tr("summer (V–X)"),
        "half_years": tr("of the half-year characteristics"),
        "periods": tr("successive periods"),
        "seasons": tr("by season"),
        "swx": tr("mean annual maximum"),
        "ssx": tr("annual mean"),
        "snx": tr("mean annual minimum"),
        "spa1": tr("alert"),
        "spa2": tr("readiness"),
        "spa3": tr("danger"),
        "drought": tr("drought level"),
        "q50": tr("50-year flood"),
        "2d": tr("2 days"),
        "3d": tr("3 days"),
        "5d": tr("5 days"),
        "10d": tr("10 days"),
        # the annual series of a trend
        "precipitation.days": tr("Days with precipitation ≥ 10 mm"),
        "precipitation.maxima": tr("Highest daily precipitation"),
        "precipitation.sums": tr("Annual precipitation total"),
        "spells.dry": tr("Longest dry spell (daily precipitation < 1 mm)"),
        "temperature.frost_days": tr("Frost days (daily minimum < 0 °C)"),
        "temperature.means": tr("Annual mean temperature"),
        "temperature.summer_days": tr("Summer days (daily maximum > 25 °C)"),
    }


def analysis_text(identifier: str, definitions: Mapping[str, Definition]) -> str:
    """Return the name of a stored analysis as the page writes it.

    Its identifier holds the method, then what it is of: ``mann_kendall.Q.winter.min``.
    One of a method that is not known here stays as it is.
    """
    methods, tokens = _methods(), identifier.split(".")
    for length in range(len(tokens), 0, -1):
        if method := methods.get("_".join(tokens[:length])):
            of = _analysed(tokens[length:], definitions)
            return f"{method}: {of}" if of else method
    return identifier


def _analysed(tokens: list[str], definitions: Mapping[str, Definition]) -> str:
    known = _analysis_parts()
    if whole := known.get(".".join(tokens)):
        return whole
    parts = []
    for name, extreme in _statistics().items():
        if tokens[:1] == [name[0]] and name[1] in tokens[1:]:
            parts.append(extreme)
            tokens = [each for each in tokens[1:] if each != name[1]]
    for token in tokens:
        if degrees := re.fullmatch(r"(ge|lt)(\d+)", token):
            sign = "≥" if degrees[1] == "ge" else "<"
            parts.append(f"{sign} {degrees[2]} °C")
        else:
            parts.append(known.get(token) or variable_label(token, definitions))
    return ", ".join(parts)


def field_text(name: str, definitions: Mapping[str, Definition]) -> str:
    """Return the name of a field of a map layer: a property, or a reading's part."""
    variable, _, part = name.rpartition("_")
    if variable in definitions and part in ("unit", "time", "period"):
        words = variable_text(variable, definitions)
        return {
            "unit": tr("{variable}: unit", variable=words),
            "time": tr("{variable}: local time", variable=words),
            "period": tr("{variable}: period", variable=words),
        }[part]
    if name in definitions:
        return variable_text(name, definitions)
    return property_text(name)


def depths_of(text: str) -> dict[str, str]:
    """Return the depths by the variable from a text of both."""
    return dict(each.split(": ", 1) for each in text.split("; ") if ": " in each)


def value_text(name: str, value: object, registry: Registry | None = None) -> str:
    """Return the value of a property in words; a new one as the server gives it."""
    registry = registry or Registry()
    if value is True or value is False:
        return tr("yes") if value else tr("no")
    if isinstance(value, dict) and name != "depths_m":
        return "; ".join(answers.shown(each) for each in value.values())
    if name == "depths_m" and value:
        # „T: 0 5; salinity: 0” of a server that serves it flat
        depths_by = value if isinstance(value, dict) else depths_of(str(value))
        return "; ".join(
            f"{variable_words(key, registry.definitions)}: {depths.replace(' ', ', ')}"
            for key, depths in depths_by.items()
        )
    text = answers.shown(value)
    if name == "kind":
        return kind_text(text)
    if name == "provider":
        known = registry.providers.get(text)
        return known.name if known else text
    if name in ("datasets", "profiles"):
        held = registry.datasets
        keys = [key for key in text.split(";") if key]
        return ", ".join(held[key].title if key in held else key for key in keys)
    if name == "water_state":
        return state_text(*symbols.water_state(text))
    if name == "precipitation_class" and text in symbols.SERVED_RAIN:
        return rain_text(symbols.SERVED_RAIN[text])
    if name == "last_observation":
        return answers.time_text(text)
    if name == "gauge_zero_vertical_crs":
        system = QgsCoordinateReferenceSystem(text)
        return f"{system.description()} ({text})" if system.isValid() else text
    if name.endswith("_period") and (minutes := re.fullmatch(r"PT(\d+)M", text)):
        return f"{minutes[1]} min"
    if name in ("platform_types", "quantities", "running_quantities"):
        return ", ".join(_code_text(name, code) for code in text.split())
    return _code_text(name, text)


def _code_text(name: str, code: str) -> str:
    """Return a code of a property in words; a new one as the server gives it."""
    water = {
        "W": tr("water level"),
        "Q": tr("discharge"),
        "T": tr("water temperature"),
    }
    return {
        "meteo_kind": {
            "climate": tr("climatological"),
            "precipitation": tr("precipitation only"),
            "synop": tr("synoptic"),
        },
        "groundwater_kind": {
            "bore": tr("observation borehole"),
            "spring": tr("spring"),
        },
        "location_missing_reason": {
            "none": tr("the provider gives none"),
            "zero": tr("the provider gives zeros"),
            "outside_country": tr("outside the provider's country"),
        },
        "tier": {
            "verified": tr("verified"),
            "telemetry": tr("telemetry, unverified"),
            "operational": tr("operational, unverified"),
        },
        "threshold_quantity": {"H": tr("water level"), "Q": tr("discharge")},
        "platform_types": {
            "TG": tr("tide gauge"),
            "MO": tr("buoy or moored station"),
            "RF": tr("river flow station"),
            "AD": tr("ADCP current profiler"),
        },
        "data_mode": {
            "R": tr("real time"),
            "M": tr("mixed"),
            "D": tr("delayed"),
        },
        "quantities": water,
        "running_quantities": water,
    }.get(name, {}).get(code, code)


def threshold_text(name: str) -> str:
    """Return a threshold in words; a new one as the server names it."""
    return {
        "spa1": tr("Threshold of flood degree 1 (vigilance)"),
        "spa2": tr("Threshold of flood degree 2 (readiness)"),
        "spa3": tr("Threshold of flood degree 3 (danger)"),
        "q50": tr("50-year flood"),
        "drought": tr("Threshold of drought"),
    }.get(name, name)


_LEFT_OUT = (
    "location_source",
    "details_source",
    "border_check",
    "river_order",
    # what another property says in the provider's own words
    "sea_level_vertical_crs",
    "absolute_min_level_first_day",
    "absolute_min_level_last_day",
    "absolute_max_level_first_day",
    "absolute_max_level_last_day",
    "profiles",
    # in the station's heading
    "station_code",
    "name",
    "kind",
    "provider",
    "river",
    "active",
    "first_year",
    "last_year",
)
"""Properties that are keys of the server, not words for a person, or shown already."""


def _elevations() -> dict[str, str]:
    """Return the levels of a catalog as elevations, not readings of a gauge."""
    return {
        "warning_level_cm": tr("Warning level"),
        "alarm_level_cm": tr("Alarm level"),
        "absolute_min_level_cm": tr("Lowest water surface elevation"),
        "absolute_max_level_cm": tr("Highest water surface elevation"),
    }


def described(station: Station, registry: Registry) -> list[tuple[str, str]]:
    """Return the properties of a station that say something to a person, in words.

    Those of its heading are left out.
    """
    flat = taken_apart(station.properties)
    datum = station.level_datum
    rows = []
    for name, value in flat.items():
        if value in (None, "", {}) or name in _LEFT_OUT:
            continue
        if name == "gauge_zero_vertical_crs" and flat.get("gauge_zero_datum"):
            continue  # the older name gives the same datum in the provider's word
        row = (property_text(name), value_text(name, value, registry))
        if datum is None:
            rows.append(row)
        elif told := _as_elevation(name, row, flat, datum):
            rows.append(told)
    return rows


def _as_elevation(
    name: str, row: tuple[str, str], flat: Mapping[str, Any], datum: str
) -> tuple[str, str] | None:
    """Return a row of a station whose level is an elevation already.

    What the catalog calls the zero of a gauge is there the correction from its height
    system to another; None for one that says nothing more.
    """
    if name == "gauge_zero_m":
        zero = known_datum(flat)
        if zero == datum:
            return None
        if zero is None:
            title = tr(
                "Correction from {datum} to an unknown height system [m]", datum=datum
            )
        else:
            title = tr(
                "Correction from {datum} to {other} [m]", datum=datum, other=zero
            )
        return title, row[1]
    if name in ("gauge_zero_datum", "gauge_zero_vertical_crs"):
        return None
    if found := _ZERO.fullmatch(name):
        other = found[1].upper()
        if other in (datum, flat.get("gauge_zero_datum")):
            return None  # none, or the one in metres again
        return tr(
            "Correction from {datum} to {other} [cm]", datum=datum, other=other
        ), row[1]
    if level := _elevations().get(name):
        return level, level_value(answers.level_metres(flat[name]), datum)
    return row
