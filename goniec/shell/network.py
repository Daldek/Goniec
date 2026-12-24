"""Requests of the panel: GET through QGIS's own network manager.

QGIS's proxy, its authentication and its disk cache apply: a fresh answer comes from the
cache, another is asked for again with its ETag. The cache knows no ``Vary``, so every
request names one language.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from qgis.core import QgsApplication, QgsNetworkAccessManager
from qgis.PyQt.QtCore import QObject, QUrl
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from goniec.server import origin, problem_detail
from goniec.shell.texts import language, tr


@dataclass(frozen=True)
class Answer:
    """An answer, or why there is none.

    Attributes
    ----------
    url : str
        Where it came from, after any redirect.
    status : int or None
        The HTTP status; None when no server answered.
    headers : Mapping
        By names in lower case.
    error : str
        What failed, in QGIS's words; empty for a good answer.
    """

    url: str
    status: int | None
    headers: Mapping[str, str]
    body: bytes
    error: str = ""


def why(answer: Answer) -> str:
    """Return why an answer is no good one, in the server's words where it has some."""
    if answer.status == 429:
        wait = answer.headers.get("retry-after", "")
        if wait.isdigit():
            return tr(
                "The server's limit of requests is used up. Try again in {seconds} s.",
                seconds=wait,
            )
    return problem_detail(answer.body) or answer.error


class Network(QObject):  # type: ignore[misc]
    """The requests of one connection; closing it drops those still under way.

    The connection's authentication goes to its own address only (scheme, host and
    port): what a server's document names elsewhere gets none.

    Parameters
    ----------
    address : str
        The connection's address.
    authcfg : str
        The configuration of QGIS's authentication manager; empty for none.
    """

    def __init__(self, address: str, authcfg: str = "") -> None:
        super().__init__()
        self._origin = origin(address)
        self._authcfg = authcfg
        self._pending: dict[QNetworkReply, Callable[[Answer], None]] = {}

    def authcfg_for(self, url: str) -> str:
        """Return the authentication for an address: the connection's own only."""
        return self._authcfg if origin(url) == self._origin else ""

    def get(self, url: str, then: Callable[[Answer], None]) -> None:
        """Ask for an address and give the answer to `then`, unless closed before."""
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"Accept-Language", language().encode())
        policy = QNetworkRequest.RedirectPolicy.NoLessSafeRedirectPolicy
        if authcfg := self.authcfg_for(url):
            # Qt repeats the headers of the authentication at the new address
            policy = QNetworkRequest.RedirectPolicy.SameOriginRedirectPolicy
            QgsApplication.authManager().updateNetworkRequest(request, authcfg)
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute, _number(policy)
        )
        reply = QgsNetworkAccessManager.instance().get(request)
        self._pending[reply] = then
        reply.finished.connect(lambda: self._finished(reply))

    def close(self) -> None:
        """Drop every request under way; none of them is answered any more."""
        pending = list(self._pending)
        self._pending.clear()
        for reply in pending:
            reply.abort()

    def _finished(self, reply: QNetworkReply) -> None:
        then = self._pending.pop(reply, None)
        reply.deleteLater()
        if then is None:
            return
        attribute = QNetworkRequest.Attribute.HttpStatusCodeAttribute
        failed = reply.error() != QNetworkReply.NetworkError.NoError
        then(
            Answer(
                url=reply.url().toString(),
                status=reply.attribute(attribute),
                headers={
                    bytes(name).decode("latin-1").lower(): bytes(value).decode(
                        "latin-1"
                    )
                    for name, value in reply.rawHeaderPairs()
                },
                body=bytes(reply.readAll()),
                error=reply.errorString() if failed else "",
            )
        )


def _number(member: object) -> object:
    """Return an enum's member as Qt stores it: a number, in PyQt 5 and 6 alike."""
    return getattr(member, "value", member)
