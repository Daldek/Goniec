"""Obserwator's keys in words, as its page in the browser says them."""

from __future__ import annotations

from collections.abc import Mapping

from qgis.core import QgsCoordinateReferenceSystem

from goniec.obserwator import answers
from goniec.obserwator.answers import Dataset, Station
from goniec.shell.texts import tr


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


def state_text(state: str) -> str:
    """Return a water state in the words of hydro.imgw.pl."""
    return {
        "alarm": tr("Above the alarm level"),
        "warning": tr("Above the warning level"),
        "high": tr("Zone of high levels"),
        "medium": tr("Zone of medium levels"),
        "low": tr("Zone of low levels"),
        "below": tr("Below the lowest level of the period"),
        "no-water-state-data": tr("No data of the water state"),
        "unknown": tr("No characteristic levels"),
    }[state]


def rain_text(name: str) -> str:
    """Return a class of the precipitation of 10 minutes in words."""
    return {
        "heavy": tr("Heavy precipitation (≥ 3.2 mm in 10 min)"),
        "some": tr("Precipitation"),
        "none": tr("No precipitation"),
        "no-data": tr("No data of precipitation"),
    }[name]


def property_text(name: str) -> str:
    """Return the name of a property of the catalog in words, with its unit."""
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
        "gauge_zero_m": tr("Gauge zero [m]"),
        "gauge_zero_datum": tr("Datum of the gauge zero"),
        "gauge_zero_vertical_crs": tr("Datum of the gauge zero"),
        "elevation_m": tr("Elevation [m]"),
        "active": tr("Active"),
        "established_year": tr("Established"),
        "province": tr("Province"),
        "district": tr("District"),
        "warning_level_cm": tr("Warning level [cm]"),
        "alarm_level_cm": tr("Alarm level [cm]"),
        "absolute_min_level_cm": tr("Lowest level [cm]"),
        "absolute_min_level_dates": tr("Lowest level, date"),
        "absolute_max_level_cm": tr("Highest level [cm]"),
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
        "thresholds": tr("Thresholds"),
        "platform": tr("Platform"),
        "tier": tr("Kind of data"),
        "fetched_at": tr("Fetched by the server"),
        "water_state": tr("Water state"),
        "water_state_fetched_at": tr("Water state: fetched by the server"),
        "precipitation_class": tr("Class of precipitation"),
    }.get(name, name)


def variable_words(name: str, definitions: Mapping[str, str]) -> str:
    """Return a variable in the page's few words; a new one as the server has it."""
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
    return known or answers.variable_words(name, definitions)


def variable_text(name: str, definitions: Mapping[str, str]) -> str:
    """Return a variable with its words, if it has any."""
    words = variable_words(name, definitions)
    return f"{name} – {words}" if words != name else name


def field_text(name: str, definitions: Mapping[str, str]) -> str:
    """Return the name of a field of a map layer: a property, or a reading's part."""
    variable, _, part = name.rpartition("_")
    if variable in definitions and part in ("unit", "time", "period"):
        words = variable_text(variable, definitions)
        return {
            "unit": tr("{variable}: unit", variable=words),
            "time": tr("{variable}: time", variable=words),
            "period": tr("{variable}: period", variable=words),
        }[part]
    if name in definitions:
        return variable_text(name, definitions)
    return property_text(name)


def value_text(name: str, value: object) -> str:
    """Return the value of a property in words; a new one as the server gives it."""
    if value is True or value is False:
        return tr("yes") if value else tr("no")
    text = answers.shown(value)
    if name == "kind":
        return kind_text(text)
    if name == "gauge_zero_vertical_crs":
        system = QgsCoordinateReferenceSystem(text)
        return f"{system.description()} ({text})" if system.isValid() else text
    return {
        ("meteo_kind", "climate"): tr("climatological"),
        ("meteo_kind", "precipitation"): tr("precipitation only"),
        ("meteo_kind", "synop"): tr("synoptic"),
        ("groundwater_kind", "bore"): tr("observation borehole"),
        ("groundwater_kind", "spring"): tr("spring"),
        ("location_missing_reason", "none"): tr("the provider gives none"),
        ("location_missing_reason", "zero"): tr("the provider gives zeros"),
        ("location_missing_reason", "outside_country"): tr(
            "outside the provider's country"
        ),
    }.get((name, text), text)


def threshold_text(name: str) -> str:
    """Return a threshold in words; a new one as the server names it."""
    return {
        "spa1": tr("Flood degree 1"),
        "spa2": tr("Flood degree 2"),
        "spa3": tr("Flood degree 3"),
        "q50": tr("50-year flood"),
        "drought": tr("Drought"),
    }.get(name, name)


_LEFT_OUT = (
    "location_source",
    "details_source",
    "river_order",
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


def described(
    station: Station, datasets: Mapping[str, Dataset]
) -> list[tuple[str, str]]:
    """Return the properties of a station that say something to a person, in words.

    Those of its heading are left out. The rest, a provider's own groups among them, is
    in the station's map layer.
    """
    rows = []
    for name, value in station.properties.items():
        if value is None or value == "" or name in _LEFT_OUT:
            continue
        if name == "gauge_zero_vertical_crs" and station.properties.get(
            "gauge_zero_datum"
        ):
            continue  # the older name gives the same datum in the provider's word
        if name == "datasets":
            titles = (
                datasets[key].title if key in datasets else key
                for key in station.datasets
            )
            rows.append((property_text(name), ", ".join(titles)))
        elif name == "thresholds":
            rows += [
                (
                    f"{threshold_text(each.name)}: "
                    f"{each.variable} [{answers.unit_text(each.unit)}]",
                    answers.shown(each.value),
                )
                for each in answers.read_thresholds(value)
            ]
        elif not (isinstance(value, str) and value.startswith("{")):
            rows.append((property_text(name), value_text(name, value)))
    return rows
