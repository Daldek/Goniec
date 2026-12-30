"""The attribution lines of a server as the panel shows them, without QGIS."""

from __future__ import annotations

import pytest

from goniec.sources import Shared, grouped

BY = "https://creativecommons.org/licenses/by/4.0/"
CHMU = (
    "Źródło danych: Český hydrometeorologický ústav (ČHMÚ), https://opendata.chmi.cz, "
    f"licencja CC BY 4.0 ({BY})"
)
SYKE = (
    "Źródło danych: Suomen ympäristökeskus (Syke), Hydrologiarajapinta, "
    f"licencja CC BY 4.0 ({BY})"
)
CUZK = (
    "Źródło: Český úřad zeměměřický a katastrální (ČÚZK), RÚIAN "
    f"(pozyskano 2026-11-13), licencja CC BY 4.0 ({BY}); dane przetworzone"
)
IMGW = (
    "Źródłem pochodzenia danych jest Instytut Meteorologii i Gospodarki Wodnej – "
    "Państwowy Instytut Badawczy"
)


def test_a_licence_stands_once_with_everyone_who_shares_it() -> None:
    lines = [CHMU, "Dane ČHMÚ zostały przetworzone", IMGW, SYKE, CUZK, CUZK]

    assert grouped(lines) == [
        Shared(
            "CC BY 4.0",
            BY,
            (("ČHMÚ", "https://opendata.chmi.cz"), ("Syke", None), ("ČÚZK", None)),
        ),
        IMGW,
    ]


def test_another_licence_is_another_entry() -> None:
    other = "https://creativecommons.org/licenses/by-nc/4.0/"
    line = f"Źródło danych: Example Institute, Series, licencja CC BY-NC 4.0 ({other})"

    first, second = grouped([CHMU, line])

    assert isinstance(first, Shared)
    assert second == Shared("CC BY-NC 4.0", other, (("Example Institute", None),))


@pytest.mark.parametrize(
    "line",
    [
        IMGW,
        "Dane Instytutu Meteorologii i Gospodarki Wodnej – Państwowego Instytutu "
        "Badawczego zostały przetworzone",
        "Generated using E.U. Copernicus Marine Service Information; "
        "https://doi.org/10.48670/moi-00032",
        "Data source: Example (EX), licence CC BY 4.0",
    ],
)
def test_a_line_of_another_form_stays_whole(line: str) -> None:
    assert grouped([line, CHMU])[0] == line
