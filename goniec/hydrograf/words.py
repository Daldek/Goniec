"""Hydrograf's map layers in words: the server names them in English only."""

from __future__ import annotations

from goniec.hydrograf.answers import Collection
from goniec.shell.texts import tr


def title(collection: Collection) -> str:
    """Return a layer's name; one Goniec does not know has the server's."""
    if collection.kind == "streams":
        area = _area(collection.drained_m2)
        return tr("Flow lines from {area}", area=area)
    known = {
        "depressions": tr("Terrain depressions"),
        "land-cover": tr("Land cover"),
        "sewer": tr("Storm sewers"),
        "terrain": tr("Terrain model"),
        "water-bodies": tr("Water bodies"),
        "watercourses": tr("Watercourses"),
    }
    return known.get(collection.kind, collection.title)


def description(collection: Collection) -> str:
    """Return what a layer shows."""
    if collection.kind == "streams":
        return tr(
            "Lines along which water runs down, computed from the terrain model, each "
            "from the place where it drains {area}. Computed, not surveyed: a line may "
            "be dry, or a ditch. The more a line drains, the wider it is.",
            area=_area(collection.drained_m2),
        )
    known = {
        "depressions": tr(
            "Places of the terrain model without an outflow: the darker, the deeper, "
            "down to 2 m and more. It is an image: depths cannot be read from it."
        ),
        "land-cover": tr(
            "The land cover of the topographic database BDOT10k, in the classes from "
            "which Hydrograf takes the curve number (CN)."
        ),
        "sewer": tr(
            "The storm sewers the operator of this server added: pipes, inlets, "
            "outlets and other nodes."
        ),
        "terrain": tr(
            "The heights of the terrain model in colours, with hill shading. It is an "
            "image: heights cannot be read from it."
        ),
        "water-bodies": tr(
            "The lakes, ponds and broad rivers of the topographic database BDOT10k. "
            "The smallest ones appear as you zoom in."
        ),
        "watercourses": tr(
            "The rivers, canals and ditches of the topographic database BDOT10k. The "
            "ditches appear as you zoom in."
        ),
    }
    return known.get(collection.kind, collection.description)


def _area(square_metres: int) -> str:
    """Return an area as Hydrograf's page writes it: hectares below 1 km²."""
    if square_metres < 1_000_000:
        return f"{square_metres / 10_000:g} ha"
    return f"{square_metres / 1_000_000:g} km²"
