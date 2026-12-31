"""A value that is optional by its type and there by the time it is asked for."""

from __future__ import annotations

from typing import TypeVar

_T = TypeVar("_T")


def present(value: _T | None) -> _T:
    """Return a value that is there; without one the caller is at fault.

    Raises
    ------
    RuntimeError
        When there is none.
    """
    if value is None:
        raise RuntimeError("a value was asked for before it is there")
    return value
