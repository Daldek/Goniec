"""The servers a person connects to and what they confirmed, in QGIS's settings.

A connection is a name, an address and a configuration of QGIS's authentication manager;
no secret is kept here.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass

from qgis.core import QgsSettings

from goniec.server import Terms

_CONNECTIONS = "goniec/connections"
_CHOSEN = "goniec/connection"
_CONFIRMED = "goniec/confirmed_terms"


@dataclass(frozen=True)
class Connection:
    """A server's name, address and authentication."""

    name: str
    address: str
    authcfg: str = ""


DEFAULT = Connection("Latarnik", "https://latarnik.example.org/api/v1/server")
"""The front's own address; always listed, never changed."""


def connections() -> list[Connection]:
    """Return the connections: the default one, then the person's by their names."""
    kept = json.loads(QgsSettings().value(_CONNECTIONS, "[]", type=str))
    return [DEFAULT, *(Connection(**each) for each in kept)]


def save(connection: Connection, instead_of: str = "") -> None:
    """Keep a connection in place of the one of its name, or of the name it had."""
    kept = [
        each
        for each in connections()[1:]
        if each.name not in (connection.name, instead_of)
    ]
    _keep([*kept, connection])


def remove(name: str) -> None:
    """Forget a person's connection."""
    _keep([each for each in connections()[1:] if each.name != name])


def _keep(kept: list[Connection]) -> None:
    kept.sort(key=lambda each: each.name.lower())
    QgsSettings().setValue(_CONNECTIONS, json.dumps([asdict(each) for each in kept]))


def chosen() -> str:
    """Return the name of the connection used last."""
    return str(QgsSettings().value(_CHOSEN, DEFAULT.name, type=str))


def choose(name: str) -> None:
    """Remember the connection used last."""
    QgsSettings().setValue(_CHOSEN, name)


def is_confirmed(terms: Terms) -> bool:
    """Tell whether the person confirmed this version of a server's regulamin."""
    return _confirmed().get(terms.url) == terms.version


def confirm(terms: Terms) -> None:
    """Remember that the person confirmed this version."""
    confirmed = {**_confirmed(), terms.url: terms.version}
    QgsSettings().setValue(_CONFIRMED, json.dumps(confirmed))


def _confirmed() -> dict[str, str]:
    kept: dict[str, str] = json.loads(QgsSettings().value(_CONFIRMED, "{}", type=str))
    return kept
