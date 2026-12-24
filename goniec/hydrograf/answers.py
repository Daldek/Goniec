"""Hydrograf's OGC API - Tiles as the panel shows it, without QGIS."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from goniec.server import Lines, reading

_PREFIX = "hydrograf-"
_TILE_SETS = "http://www.opengis.net/def/rel/ogc/1.0/tilesets-"
_KINDS = ("vector", "map")
_ORDER = ("sewer", "streams-", "land-cover", "terrain")
"""The order of the collections on a map, the top one first; a new one is over them."""
_CRS84 = "http://www.opengis.net/def/crs/OGC/1.3/CRS84"


@dataclass(frozen=True)
class Collection:
    """One of Hydrograf's collections, among those of every tool at the point.

    Attributes
    ----------
    description : str
        What it shows, as the server says it, its sources included.
    lines : Lines
        The attribution of its data and the terms it links.
    is_image : bool
        Whether its tiles are images, not vector tiles.
    """

    id: str
    title: str
    description: str
    lines: Lines
    is_image: bool

    @property
    def is_land_cover(self) -> bool:
        """Whether it holds the land cover, whose classes have a colour each."""
        return self.id == f"{_PREFIX}land-cover"

    def tiles(self, ogcapi: str) -> str:
        """Return the address of its tile set at an OGC API.

        A tile is below it, at its matrix, row and column (OGC API - Tiles). The address
        is made here, not taken from the server's links, so that a layer never leaves
        the server a person chose.
        """
        kind = "map/tiles" if self.is_image else "tiles"
        return f"{ogcapi}collections/{self.id}/{kind}/WebMercatorQuad"


def read_collections(body: bytes) -> list[Collection]:
    """Return Hydrograf's collections of tiles of a list, in their order on a map.

    The other tools' are left out by their ids, each unique in the ecosystem.
    """

    def read(document: Any) -> list[Collection]:
        found = []
        for each in document["collections"]:
            kinds = {link["rel"].rpartition(_TILE_SETS)[2] for link in each["links"]}
            if not each["id"].startswith(_PREFIX) or kinds.isdisjoint(_KINDS):
                continue
            title = each.get("title") or each["id"]
            description = each.get("description") or ""
            is_image = "vector" not in kinds
            found.append(
                Collection(each["id"], title, description, _lines(each), is_image)
            )
        return sorted(found, key=_height)

    return reading(read, body)


def _height(collection: Collection) -> int:
    name = collection.id[len(_PREFIX) :]
    return next((n for n, each in enumerate(_ORDER) if name.startswith(each)), -1)


def _lines(collection: Mapping[str, Any]) -> Lines:
    attribution = collection.get("attribution")
    return Lines(
        (attribution,) if attribution else (),
        tuple(
            f"{link['title']}: {link['href']}" if link.get("title") else link["href"]
            for link in collection["links"]
            if link["rel"] == "license"
        ),
    )


@dataclass(frozen=True)
class TileSet:
    """The tiles of a collection.

    Attributes
    ----------
    layers : tuple of str
        The names of the layers inside vector tiles; empty for images.
    levels : tuple of int
        The first and the last matrix with tiles; None for a collection without data.
    box : tuple of float or None
        West, south, east and north of the data (WGS 84); None where the server does
        not say.
    """

    layers: tuple[str, ...]
    levels: tuple[int, int] | None
    box: tuple[float, float, float, float] | None


def read_tile_set(body: bytes) -> TileSet:
    """Read the description of a tile set."""

    def read(document: Any) -> TileSet:
        limits = document.get("tileMatrixSetLimits", [])
        matrices = [int(each["tileMatrix"]) for each in limits]
        levels = (min(matrices), max(matrices)) if matrices else None
        layers = tuple(each["id"] for each in document.get("layers", []))
        bounds = document.get("boundingBox")
        box = None
        if bounds and bounds.get("crs", _CRS84) == _CRS84:
            west, south = bounds["lowerLeft"]
            east, north = bounds["upperRight"]
            box = (float(west), float(south), float(east), float(north))
        return TileSet(layers, levels, box)

    return reading(read, body)
