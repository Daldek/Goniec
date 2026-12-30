"""What the shell makes of an address and of ``nogat-server/1``, without QGIS."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from goniec.server import (
    Server,
    ServerError,
    document_address,
    is_private,
    origin,
    problem_detail,
    read_server,
)

FIXTURES = Path(__file__).parents[1] / "fixtures"
FRONT = "https://latarnik.example.org/api/v1/server"
SITE = "https://obserwator.example.org/"


def recorded(name: str) -> dict[str, Any]:
    found: dict[str, Any] = json.loads((FIXTURES / "shell" / name).read_bytes())
    return found


def read(document: object, address: str = FRONT) -> Server:
    return read_server(json.dumps(document).encode(), address)


@pytest.mark.parametrize("name", ["front.json", "tool.json"])
def test_the_recorded_documents_are_nogat_server_1(name: str) -> None:
    schema = json.loads(
        (FIXTURES / "nogat" / "server-1.schema.json").read_text("utf-8")
    )
    Draft202012Validator(schema).validate(recorded(name))


def test_a_fronts_own_address_gives_every_service_at_its_site() -> None:
    server = read(recorded("front.json"))

    (service,) = server.services  # the front's own entry is no tool's
    assert (service.tool, service.state) == ("obserwator", "ok")
    assert service.base(["1"]) == f"{SITE}api/v1"
    assert service.ogcapi == f"{SITE}ogcapi/"
    assert service.terms is not None
    assert service.terms.url == f"{SITE}terms.html"
    assert service.name == "Obserwator"
    assert any(
        "IMGW" in line or "Meteorologii" in line for line in service.lines.attribution
    )


def test_a_tools_own_server_is_read_relative_to_its_document() -> None:
    server = read(recorded("tool.json"), "http://127.0.0.1:8001/api/v1/server")

    (service,) = server.services
    assert service.base(["1"]) == "http://127.0.0.1:8001/api/v1"
    assert service.terms is None  # a front gives the regulamin
    assert server.ogcapi_of(service) == "http://127.0.0.1:8001/ogcapi/"


def test_a_document_behind_a_prefix_keeps_the_prefix() -> None:
    document = recorded("tool.json")
    document["services"][0].update(api={"1": "../v1"}, ogcapi="../../ogcapi/")

    (service,) = read(document, "https://example.org/dane/api/v1/server").services

    assert service.base(["1"]) == "https://example.org/dane/api/v1"
    assert service.ogcapi == "https://example.org/dane/ogcapi/"


def test_the_fronts_one_ogc_point_comes_before_a_services_own() -> None:
    document = recorded("front.json")
    own = read(document)
    front = next(s for s in document["services"] if s["tool"] == "latarnik")
    front["ogcapi"] = "https://latarnik.example.org/ogcapi/"
    server = read(document)

    assert own.ogcapi_of(own.services[0]) == f"{SITE}ogcapi/"
    assert server.ogcapi_of(server.services[0]) == front["ogcapi"]
    # A service without collections has none at the front's point either.
    del document["services"][0]["ogcapi"]
    without = read(document)
    assert without.ogcapi_of(without.services[0]) is None


def test_the_newest_major_both_speak_is_used() -> None:
    document = recorded("front.json")
    document["services"][0]["api"] = {
        major: f"{SITE}api/v{major}" for major in ("2", "10", "9")
    }

    (service,) = read(document).services

    assert service.base(["9", "10", "11"]) == f"{SITE}api/v10"
    assert service.base(["1"]) is None


def test_an_unknown_field_is_no_fault() -> None:
    document = recorded("front.json")
    document["later"] = 1
    document["services"][0]["later"] = {"a": 1}

    assert len(read(document).services) == 1


@pytest.mark.parametrize(
    "body",
    [
        b"<!doctype html>",
        b"\xff\xfe",
        b"[]",
        b"{}",
        b'{"schema": "nogat-server/2", "services": []}',
        b'{"schema": "nogat-server/1"}',
        b'{"schema": "nogat-server/1", "services": 1}',
    ],
)
def test_another_answer_is_no_server(body: bytes) -> None:
    with pytest.raises(ServerError) as error:
        read_server(body, FRONT)
    assert error.value.reason == "not_a_server"


@pytest.mark.parametrize("field", ["api", "ogcapi", "terms"])
@pytest.mark.parametrize(
    "address",
    [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://obserwator.example.org/a",  # the document came by https
        "HTTP://obserwator.example.org/a",
        "https://person:secret@obserwator.example.org/a",
        "https://obserwator.example.org:99999/a",
    ],
)
def test_a_service_with_a_reference_goniec_does_not_follow_is_left_out(
    field: str, address: str
) -> None:
    document = recorded("front.json")
    value: object = {
        "api": {"1": address},
        "ogcapi": address,
        "terms": {"url": address, "version": "1.0"},
    }[field]
    document["services"][0][field] = value

    assert read(document).services == ()


def test_an_entry_described_in_another_way_takes_no_other_along() -> None:
    document = recorded("front.json")
    document["services"][:0] = [1, {"tool": "obserwator"}, {"tool": "later", "api": []}]

    (service,) = read(document).services

    assert service.version == "3.12.0"


@pytest.mark.parametrize(
    ("typed", "address"),
    [
        ("http://127.0.0.1:8001", "http://127.0.0.1:8001/api/v1/server"),
        (" https://example.org/ ", "https://example.org/api/v1/server"),
        ("https://example.org/dane/", "https://example.org/dane/api/v1/server"),
        (FRONT, FRONT),
        (f"{FRONT}/", FRONT),
        ("http://[::1]:8001", "http://[::1]:8001/api/v1/server"),
    ],
)
def test_an_address_leads_to_the_document(typed: str, address: str) -> None:
    assert document_address(typed) == address


@pytest.mark.parametrize(
    ("typed", "reason"),
    [
        ("", "address_scheme"),
        ("127.0.0.1:8001", "address_scheme"),
        ("ftp://example.org", "address_scheme"),
        ("https://", "address_host"),
        ("https://example.org:99999", "address_host"),
        ("https://[::1", "address_host"),
        ("https://person:secret@example.org", "address_credentials"),
        ("https://example.org/?key=1", "address_query"),
        ("https://example.org/#a", "address_query"),
    ],
)
def test_an_address_that_cannot_be_used_says_why(typed: str, reason: str) -> None:
    with pytest.raises(ServerError) as error:
        document_address(typed)
    assert error.value.reason == reason
    assert "secret" not in str(error.value)


@pytest.mark.parametrize(
    ("address", "private"),
    [
        ("https://example.org/", True),
        ("http://localhost:8001/", True),
        ("http://127.0.0.1:8001/", True),
        ("http://[::1]:8001/", True),
        ("http://192.168.1.5/", False),
        ("http://nas.local/", False),
        ("http://127.0.0.1.example.org/", False),
        ("http://localhost.example.org/", False),
    ],
)
def test_a_login_goes_by_https_or_to_this_computer(address: str, private: bool) -> None:
    assert is_private(address) is private


def test_an_origin_is_the_scheme_the_host_and_the_port() -> None:
    assert origin("https://Example.org/a") == origin("https://example.org:443/b")
    assert origin("https://example.org") != origin("http://example.org")
    assert origin("https://example.org") != origin("https://example.org:8443")


def test_an_error_document_says_what_failed() -> None:
    problem = {"status": 404, "code": "not_found", "detail": "Nie ma takiej stacji"}

    assert problem_detail(json.dumps(problem).encode()) == "Nie ma takiej stacji"
    for other in (b"<html>", b"[]", b"{}", b'{"detail": [1]}'):
        assert problem_detail(other) is None
