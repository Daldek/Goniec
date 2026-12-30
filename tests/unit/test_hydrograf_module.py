"""What the module of Hydrograf makes of recorded answers, without QGIS."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from goniec.hydrograf.answers import Collection, read_collections, read_tile_set
from goniec.server import AnswerError

FIXTURES = Path(__file__).parents[1] / "fixtures"
LISTED = "obserwator/ogc-collections.json"
STREAMS = "hydrograf/tiles-hydrograf-streams-10000.json"


def collection(name: str) -> Collection:
    """The collection of the list with this id."""
    found = read_collections(body(LISTED))
    return next(each for each in found if each.id == f"hydrograf-{name}")


def body(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def changed(name: str, change: Any) -> bytes:
    document = json.loads(body(name))
    change(document)
    return json.dumps(document).encode()


def test_only_hydrografs_tiles_of_the_point_are_taken() -> None:
    listed = [each["id"] for each in json.loads(body(LISTED))["collections"]]
    found = read_collections(body(LISTED))

    assert "stations-imgw" in listed
    # in their order on a map, the top one first
    assert [(each.id, each.title) for each in found] == [
        ("hydrograf-sewer", "Storm sewers"),
        ("hydrograf-streams-10000", "Streams from 1 ha"),
        ("hydrograf-streams-100000", "Streams from 10 ha"),
        ("hydrograf-streams-1000000", "Streams from 1 km²"),
        ("hydrograf-streams-10000000", "Streams from 10 km²"),
        ("hydrograf-land-cover", "Land cover"),
        ("hydrograf-terrain", "Terrain"),
    ]
    assert [each.id for each in found if each.is_image] == ["hydrograf-terrain"]


def test_each_collection_goniec_knows_has_its_place() -> None:
    def more(document: Any) -> None:
        streams = next(
            each
            for each in document["collections"]
            if each["id"] == "hydrograf-streams-10000"
        )
        document["collections"] += [
            {**streams, "id": f"hydrograf-{name}"}
            for name in ("water-bodies", "watercourses", "depressions", "streams-new")
        ]

    found = read_collections(changed(LISTED, more))

    assert [(each.id.partition("-")[2], each.kind) for each in found] == [
        ("streams-new", ""),
        ("sewer", "sewer"),
        ("depressions", "depressions"),
        ("watercourses", "watercourses"),
        ("water-bodies", "water-bodies"),
        *((f"streams-1{'0' * zeros}", "streams") for zeros in (4, 5, 6, 7)),
        ("land-cover", "land-cover"),
        ("terrain", "terrain"),
    ]


@pytest.mark.parametrize(
    "name", ["x/../../../admin/secret?", "x%2f..", "x#", "x y", "", "-", "x\n"]
)
def test_an_id_that_leads_elsewhere_is_no_layer(name: str) -> None:
    def rename(document: Any) -> None:
        for each in document["collections"]:
            each["id"] = f"hydrograf-{name}"

    assert read_collections(changed(LISTED, rename)) == []


def test_a_collection_without_tiles_is_no_layer() -> None:
    def features_only(document: Any) -> None:
        ids = [each["id"] for each in document["collections"]]
        links = document["collections"][ids.index("hydrograf-streams-10000")]["links"]
        links[:] = [link for link in links if "tilesets" not in link["rel"]]

    found = read_collections(changed(LISTED, features_only))

    assert "hydrograf-streams-10000" not in [each.id for each in found]
    assert len(found) == 6


def test_a_collection_has_the_line_and_the_terms_of_its_data() -> None:
    streams, cover = collection("streams-10000"), collection("land-cover")

    (line,) = streams.lines.attribution
    assert line.startswith("Źródło: Główny Urząd Geodezji i Kartografii – GUGiK, NMT")
    assert "NMT" not in cover.lines.attribution[0]
    (terms,) = streams.lines.terms_notice
    assert terms.startswith("GUGiK's conditions of reuse: https://www.gov.pl/")
    assert "Computed, not surveyed" in streams.description


def test_a_collections_tiles_are_below_the_point_it_was_listed_at() -> None:
    point = "https://example.org/a/ogcapi/"

    assert [collection(name).tiles(point) for name in ("land-cover", "terrain")] == [
        f"{point}collections/hydrograf-land-cover/tiles/WebMercatorQuad",
        f"{point}collections/hydrograf-terrain/map/tiles/WebMercatorQuad",
    ]


def test_a_tile_set_names_its_layer_its_levels_and_its_place() -> None:
    tile_set = read_tile_set(body(STREAMS))

    assert (tile_set.layers, tile_set.levels) == (("streams",), (7, 18))
    assert tile_set.box is not None
    west, south, east, north = tile_set.box
    assert 14 < west < east < 24.2
    assert 49 < south < north < 54.9


def test_a_tile_set_of_images_has_no_layer_and_one_of_pipes_two() -> None:
    images = read_tile_set(body("hydrograf/tiles-hydrograf-terrain.json"))
    pipes = read_tile_set(body("hydrograf/tiles-hydrograf-sewer.json"))

    assert (images.layers, images.levels) == ((), (8, 16))
    assert (pipes.layers, pipes.levels) == (("sewer_lines", "sewer_nodes"), (9, 20))


def test_a_tile_set_without_data_has_no_level() -> None:
    def empty(document: Any) -> None:
        del document["tileMatrixSetLimits"], document["boundingBox"]

    assert read_tile_set(changed(STREAMS, empty)).levels is None


def test_a_tile_set_without_a_box_in_degrees_has_no_place() -> None:
    def in_metres(document: Any) -> None:
        document["boundingBox"]["crs"] = "http://www.opengis.net/def/crs/EPSG/0/2180"

    without = changed(STREAMS, lambda document: document.pop("boundingBox"))

    assert read_tile_set(without).box is None
    assert read_tile_set(changed(STREAMS, in_metres)).box is None


@pytest.mark.parametrize("given", [b"<html>", b"[]", b'{"layers": 1}'])
def test_another_document_is_refused(given: bytes) -> None:
    for read in (read_collections, read_tile_set):
        with pytest.raises(AnswerError):
            read(given)
