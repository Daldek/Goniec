"""The servers a person connects to and what they confirmed, in QGIS's settings.

A connection is a name, an address and a configuration of QGIS's authentication manager;
no secret is kept here.
"""

from __future__ import annotations

import json
from collections.abc import Iterable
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


def connections() -> list[Connection]:
    """Return the person's connections by their names; none before the first use."""
    kept = json.loads(QgsSettings().value(_CONNECTIONS, "[]", type=str))
    return [Connection(**each) for each in kept]


def current() -> Connection | None:
    """Return the connection in use, else the first one; None without any."""
    name = QgsSettings().value(_CHOSEN, "", type=str)
    found = connections()
    first = found[0] if found else None
    return next((each for each in found if each.name == name), first)


def keep(own: Iterable[Connection], chosen: str) -> None:
    """Keep the person's connections and the name of the one in use."""
    kept = sorted(own, key=lambda each: each.name.lower())
    settings = QgsSettings()
    settings.setValue(_CONNECTIONS, json.dumps([asdict(each) for each in kept]))
    settings.setValue(_CHOSEN, chosen)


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
