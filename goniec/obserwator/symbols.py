"""The symbols of Obserwator's page: a shape per kind of station, a colour per class.

The shapes, the colours, the classes and their order are those of the page's map, which
has them from hydro.imgw.pl. The panel and the map layers draw the same SVG. This module
imports no QGIS.
"""

from __future__ import annotations

from math import hypot, sqrt

KINDS = ("hydro", "meteo", "groundwater", "sea")
"""The kinds of stations in the page's order."""

KIND_COLOURS = {
    "hydro": "#0a65c0",
    "meteo": "#289613",
    "groundwater": "#a0612a",
    "sea": "#0b8794",
}
DARK_COLOURS = {**KIND_COLOURS, "groundwater": "#c07a3a", "sea": "#35b3bf"}
"""Those of the dark theme."""
NO_DATA = "#ceceff"
WATER_STATES = {
    "alarm": "#ff0000",
    "warning": "#ffa500",
    "high": "#ffeb09",
    "medium": "#0a65c0",
    "low": "#000000",
    "below": "#791919",
    "no-water-state-data": NO_DATA,
    "unknown": "#ffffff",
}
"""The states of hydro.imgw.pl in its order, the gravest first."""
OUTDATED = "Outdated"
"""The suffix of a state measured in the last 26 hours, not in the last 2."""
AGELESS = ("no-water-state-data", "unknown")
"""The states that are never outdated."""
HEAVY_RAIN = sqrt(10)
"""The least heavy rain in 10 minutes [mm]: Chomicz's √t."""
RAIN = {
    "heavy": "#ff0000",
    "some": "#2b60bd",
    "none": "#289613",
    "no-data": NO_DATA,
}
"""The classes of the precipitation of 10 minutes, the gravest first."""
SERVED_RAIN = {
    "high-precip": "heavy",
    "precip": "some",
    "no-precip": "none",
    "no-precip-data": "no-data",
}
"""The classes as a server from Obserwator 3.17 gives them."""

OUTLINE = "#777777"
DARK_OUTLINE = "#a8b1bd"
BOXES = {"hydro": (39, 34)}
_BOX = (38, 38)

_Points = list[tuple[float, float]]


def _rounded(points: _Points, radius: float) -> str:
    """Return a polygon whose corners are curves."""

    def toward(start: tuple[float, float], end: tuple[float, float]) -> str:
        across, down = end[0] - start[0], end[1] - start[1]
        part = radius / hypot(across, down)
        return f"{start[0] + across * part:.2f} {start[1] + down * part:.2f}"

    path = ""
    for number, corner in enumerate(points):
        before = toward(corner, points[number - 1])
        after = toward(corner, points[(number + 1) % len(points)])
        path += f"{'L' if path else 'M'}{before}Q{corner[0]} {corner[1]} {after}"
    return f"{path}Z"


def _smaller(points: _Points, part: float) -> _Points:
    x = sum(point[0] for point in points) / len(points)
    y = sum(point[1] for point in points) / len(points)
    return [(x + (a - x) * part, y + (b - y) * part) for a, b in points]


def _circle(r: int) -> str:
    half = f"a{r} {r} 0 1 0 "
    return f"M{19 - r} 19{half}{2 * r} 0{half}{-2 * r} 0Z"


_TRIANGLE: _Points = [(1.5, 1.5), (37.5, 1.5), (19.5, 32.5)]
_DIAMOND: _Points = [(19, 1.5), (36.5, 19), (19, 36.5), (1.5, 19)]
_SQUARE: _Points = [(4.5, 4.5), (33.5, 4.5), (33.5, 33.5), (4.5, 33.5)]
_SHAPES = {
    "hydro": (_rounded(_TRIANGLE, 3.2), _rounded(_smaller(_TRIANGLE, 0.55), 1.2)),
    "meteo": (_circle(16), _circle(8)),
    "groundwater": (_rounded(_DIAMOND, 3.2), _rounded(_smaller(_DIAMOND, 0.5), 1.4)),
    "sea": (_rounded(_SQUARE, 5.5), _rounded(_smaller(_SQUARE, 0.5), 2.4)),
}
"""The outline of each kind and the hole of a hollow one."""


def shape_of(kind: str) -> str:
    """Return the kind whose shape a station has: a new kind gets the triangle."""
    return kind if kind in _SHAPES else "hydro"


def symbol(
    kind: str,
    colour: str = "",
    is_hollow: bool = False,
    opacity: float = 1,
    for_layer: bool = False,
    is_dark: bool = False,
) -> str:
    """Return a station's symbol as SVG.

    Parameters
    ----------
    kind : str
        The kind of the station, whose shape it has.
    colour : str
        Its fill; empty for the kind's own.
    is_hollow : bool
        Whether its centre is empty.
    opacity : float
        From 0 to 1.
    for_layer : bool
        Whether QGIS puts the colours in, so that a person can change them in the
        layer's style.
    is_dark : bool
        Whether it stands on the dark theme.
    """
    shape = shape_of(kind)
    width, height = BOXES.get(shape, _BOX)
    outline, hole = _SHAPES[shape]
    own = (DARK_COLOURS if is_dark else KIND_COLOURS)[shape]
    fill, stroke, line = colour or own, DARK_OUTLINE if is_dark else OUTLINE, "2"
    if for_layer:
        fill = f"param(fill) {fill}"
        stroke = f"param(outline) {stroke}"
        line = f"param(outline-width) {line}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}"><path d="{outline}'
        f'{hole if is_hollow else ""}" fill="{fill}" fill-rule="evenodd" '
        f'stroke="{stroke}" stroke-width="{line}" stroke-linejoin="round" '
        f'opacity="{opacity}"/></svg>'
    )


def water_state(state: str | None) -> tuple[str, bool]:
    """Return the key of a water state in `WATER_STATES`, and whether it is outdated."""
    key = state or "no-water-state-data"
    is_outdated = key.endswith(OUTDATED)
    if is_outdated:
        key = key[: -len(OUTDATED)]
    if key not in WATER_STATES:  # „no-char-states” is one of them
        key = "unknown"
    return key, is_outdated and key not in AGELESS


def rain(millimetres: float | None) -> str:
    """Return the class in `RAIN` of the precipitation of 10 minutes."""
    if millimetres is None:
        return "no-data"
    if millimetres >= HEAVY_RAIN:
        return "heavy"
    return "some" if millimetres > 0 else "none"
