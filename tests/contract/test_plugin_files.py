"""What QGIS and plugins.qgis.org ask of the plugin's folder, and its copies."""

from __future__ import annotations

import configparser
import re
import subprocess
import zipfile
from pathlib import Path

import build_zip
import tomllib
import translations

ROOT = Path(__file__).parents[2]
FOLDER = ROOT / "goniec"
HOSTS = {
    "github.com",
    "www.w3.org",
    "www.opengis.net",
    "creativecommons.org",
    "example.org",
}
"""Where an address in the plugin may lead: never to a server of an operator."""
COMPILED = {".pyc", ".so", ".dll", ".dylib", ".pyd", ".exe"}


def metadata() -> configparser.SectionProxy:
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(FOLDER / "metadata.txt", encoding="utf-8")
    return parser["general"]


def test_the_metadata_name_what_the_repository_requires() -> None:
    general = metadata()

    for field in ("name", "description", "about", "author", "email", "repository"):
        assert general[field].strip()
    assert general["qgisMinimumVersion"] == "3.44"
    assert general["qgisMaximumVersion"] == "4.99"
    assert (FOLDER / general["icon"]).is_file()
    # 0.x is marked experimental, and only that
    assert general.getboolean("experimental") == general["version"].startswith("0.")


def test_the_version_is_one() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]

    assert project["version"] == metadata()["version"]


def test_the_licence_goes_with_the_folder() -> None:
    assert (FOLDER / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()


def test_every_text_has_its_polish_translation() -> None:
    texts = translations.translated()

    assert sorted(texts) == translations.collected()
    assert [source for source, polish in texts.items() if not polish] == []
    for source, polish in texts.items():
        fields = {part.split("}")[0] for part in source.split("{")[1:]}
        assert fields == {part.split("}")[0] for part in polish.split("{")[1:]}, source


def test_the_zip_holds_the_folder_and_no_binary(tmp_path: Path) -> None:
    path = build_zip.build(tmp_path)

    names = zipfile.ZipFile(path).namelist()
    tracked = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", "HEAD", "goniec"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()
    assert sorted(n for n in names if not n.endswith("/")) == sorted(tracked)
    assert "goniec/metadata.txt" in names
    assert not [name for name in names if Path(name).suffix in COMPILED]
    assert path.stat().st_size < 25_000_000


def test_the_plugin_names_no_server(tmp_path: Path) -> None:
    path = build_zip.build(tmp_path)

    hosts = set()
    with zipfile.ZipFile(path) as packed:
        for name in packed.namelist():
            # the compiled translations hold their texts in UTF-16
            if name == "goniec/LICENSE":
                continue  # the GPL's own words
            text = (
                packed.read(name)
                .replace(b"\0", b"")
                .decode("latin-1")
                .replace("\\.", ".")
            )
            hosts |= set(re.findall(r"https?://([A-Za-z0-9.-]*[A-Za-z0-9])", text))
    assert hosts <= HOSTS
