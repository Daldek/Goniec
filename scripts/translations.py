"""Keep ``goniec/i18n/goniec_pl.ts`` in step with the texts of the code.

Usage: ``uv run scripts/translations.py [--check]``. Each literal of a call ``tr("…")``
in `goniec` is one message. The script adds the new ones, unfinished, drops those the
code no longer has and keeps every translation. Write the Polish text into the file,
then run the script again: with Qt's ``lrelease`` on ``PATH``, or named by
``LRELEASE``, it compiles ``goniec_pl.qm``, which the plugin loads. ``--check`` writes
nothing and fails when a text is missing, left over or without its translation.
"""

from __future__ import annotations

import ast
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "goniec" / "i18n" / "goniec_pl.ts"
CONTEXT = "Goniec"


def collected() -> list[str]:
    """Return the texts of the code, sorted.

    Raises
    ------
    ValueError
        When a call of `tr` has no literal, so that nothing could collect it.
    """
    found = set()
    for path in (ROOT / "goniec").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "tr"
            ):
                continue
            text = node.args[0]
            if not (isinstance(text, ast.Constant) and isinstance(text.value, str)):
                raise ValueError(f"{path}:{node.lineno}: tr() without a literal")
            found.add(text.value)
    return sorted(found)


def translated() -> dict[str, str]:
    """Return the Polish text of each message of the file, empty where unfinished."""
    if not FILE.exists():
        return {}
    return {
        message.findtext("source", ""): message.findtext("translation", "")
        for message in ET.parse(FILE).iter("message")  # noqa: S314 (the repository's own)
    }


def written(messages: dict[str, str]) -> str:
    """Return the file with these messages."""
    root = ET.Element("TS", version="2.1", language="pl_PL", sourcelanguage="en")
    context = ET.SubElement(root, "context")
    ET.SubElement(context, "name").text = CONTEXT
    for source, polish in messages.items():
        message = ET.SubElement(context, "message")
        ET.SubElement(message, "source").text = source
        translation = ET.SubElement(message, "translation")
        if polish:
            translation.text = polish
        else:
            translation.set("type", "unfinished")
    ET.indent(root, "    ")
    body = ET.tostring(root, encoding="unicode")
    return f'<?xml version="1.0" encoding="utf-8"?>\n<!DOCTYPE TS>\n{body}\n'


def main() -> int:
    """Write the file, or check it."""
    known = translated()
    messages = {text: known.get(text, "") for text in collected()}
    unfinished = [text for text, polish in messages.items() if not polish]
    for text in unfinished:
        print(f"no translation: {text}")
    if "--check" in sys.argv[1:]:
        return int(bool(unfinished) or known.keys() != messages.keys())
    FILE.write_text(written(messages), encoding="utf-8", newline="\n")
    lrelease = os.environ.get("LRELEASE") or shutil.which("lrelease")
    if unfinished or lrelease is None:
        print("goniec_pl.qm not compiled", file=sys.stderr)
        return 1
    subprocess.run([lrelease, "-silent", str(FILE)], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
