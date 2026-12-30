"""Recorded answers served on loopback, each host of the recording at its own port.

The servers run in a process of their own: QGIS asks from C++ while it holds Python, so
a server in a thread of the tests could not answer. `Replay` starts that process and
shares a directory with it: ``answers.json`` is read again at each request, and each
request is a line of ``requests.jsonl``.

An answer names other addresses of the recording; the server puts its own in their
place.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Asked:
    """A request a server got; the names of its headers are in lower case."""

    host: str
    method: str
    path: str
    headers: Mapping[str, str]
    body: str


class Replay:
    """The servers of some hosts, and what they were asked."""

    def __init__(self, directory: Path, hosts: Iterable[str]) -> None:
        self._directory = directory
        self._answers: dict[str, dict[str, Any]] = {}
        self._write()
        (directory / "requests.jsonl").touch()
        self._process = subprocess.Popen(
            [sys.executable, __file__, str(directory), *hosts],
            stdout=subprocess.PIPE,
            text=True,
        )
        assert self._process.stdout is not None
        self._origins: dict[str, str] = json.loads(self._process.stdout.readline())

    def url(self, host: str, path: str = "") -> str:
        """Return the address of a path of a host as it is served now."""
        return self._origins[host] + path

    def put(
        self,
        host: str,
        path: str,
        body: bytes | str,
        status: int = 200,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        """Answer a path, or a path with its query, with this from now on."""
        content = body.encode() if isinstance(body, str) else body
        given = {"Content-Type": "application/json", **(headers or {})}
        # latin-1 gives each byte a character: a tile is no text
        text = content.decode("latin-1")
        answer = {"status": status, "headers": given, "body": text}
        self._answers[f"{host} {path}"] = answer
        self._write()

    def load(self, recording: Path) -> None:
        """Answer all that a directory with an ``index.json`` recorded."""
        for each in json.loads((recording / "index.json").read_text("utf-8")):
            body = (recording / each["file"]).read_bytes()
            self.put(each["host"], each["path"], body, each["status"], each["headers"])

    def asked(self) -> list[Asked]:
        """Return the requests so far, in their order."""
        lines = (self._directory / "requests.jsonl").read_text("utf-8").splitlines()
        return [Asked(**json.loads(line)) for line in lines]

    def close(self) -> None:
        self._process.terminate()
        self._process.wait(10)
        assert self._process.stdout is not None
        self._process.stdout.close()

    def _write(self) -> None:
        # replaced as a whole: a request never reads half of it
        fresh = self._directory / "answers.new"
        fresh.write_text(json.dumps(self._answers), encoding="utf-8")
        fresh.replace(self._directory / "answers.json")


def _serve(directory: Path, hosts: list[str]) -> None:
    origins: dict[str, str] = {}
    lock = threading.Lock()

    def handler(host: str) -> type[BaseHTTPRequestHandler]:
        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: object) -> None:
                pass

            def answer(self) -> None:
                length = int(self.headers["Content-Length"] or 0)
                asked = {
                    "host": host,
                    "method": self.command,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": self.rfile.read(length).decode("utf-8"),
                }
                with lock, (directory / "requests.jsonl").open("a") as log:
                    log.write(json.dumps(asked) + "\n")
                answers = json.loads((directory / "answers.json").read_text("utf-8"))
                found = answers.get(f"{host} {self.path}") or answers.get(
                    f"{host} {self.path.partition('?')[0]}"
                )
                if found is None:
                    found = {"status": 404, "headers": {}, "body": "{}"}
                status, body = found["status"], found["body"]
                tag = found["headers"].get("ETag")
                if tag is not None and self.headers["If-None-Match"] == tag:
                    status, body = 304, ""
                for name, origin in origins.items():
                    body = body.replace(f"https://{name}", origin)
                content = body.encode("latin-1")
                self.send_response(status)
                for name, value in found["headers"].items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(content)

            do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = answer  # noqa: N815

        return Handler

    for host in hosts:
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(host))
        origins[host] = f"http://127.0.0.1:{server.server_address[1]}"
        threading.Thread(target=server.serve_forever).start()
    print(json.dumps(origins), flush=True)


if __name__ == "__main__":
    _serve(Path(sys.argv[1]), sys.argv[2:])
