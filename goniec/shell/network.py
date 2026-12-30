"""Requests of the panel through QGIS's own network manager: GET, and a person's report.

QGIS's proxy, its authentication and its disk cache apply: a fresh answer comes from the
cache, another is asked for again with its ETag. The cache knows no ``Vary``, so every
request names one language.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from qgis.core import (
    QgsApplication,
    QgsNetworkAccessManager,
    QgsNetworkContentFetcherTask,
    QgsTask,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QCoreApplication, QObject, QStandardPaths, QUrl
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from goniec.kept import Kept
from goniec.server import origin, problem_detail
from goniec.shell.texts import language, tr

_SERVER_ERRORS = (
    QNetworkReply.NetworkError.InternalServerError,
    QNetworkReply.NetworkError.OperationNotImplementedError,
    QNetworkReply.NetworkError.ServiceUnavailableError,
    QNetworkReply.NetworkError.UnknownServerError,
)
"""Qt's errors of the statuses from 500."""


@dataclass(frozen=True)
class Answer:
    """An answer, or why there is none.

    Attributes
    ----------
    url : str
        Where it came from, after any redirect.
    status : int or None
        The HTTP status; None when no server answered. Not to tell a failure by: Qt
        gives that of its cached answer when the server fails while asked whether it
        still holds.
    headers : Mapping
        By names in lower case.
    error : str
        What failed, in words; empty for a good answer.
    is_down : bool
        Whether the server cannot be reached or cannot answer now.
    kept_since : datetime or None
        When a kept answer came that stands in for a server that cannot answer.
    """

    url: str
    status: int | None
    headers: Mapping[str, str]
    body: bytes
    error: str = ""
    is_down: bool = False
    kept_since: datetime | None = None


def why(answer: Answer) -> str:
    """Return why an answer is no good one, in the server's words where it has some."""
    if answer.status == 429:
        wait = answer.headers.get("retry-after", "")
        if wait.isdigit():
            return tr(
                "Too many requests at once. Try again in {seconds} s.",
                seconds=wait,
            )
    return problem_detail(answer.body) or answer.error


def not_answering(since: datetime) -> str:
    """Return the words of what is shown while a server does not answer."""
    return tr(
        "The server does not answer. You see what it served on {date}.",
        date=since.strftime("%Y-%m-%d %H:%M"),
    )


def not_understood() -> str:
    """Return the words of an answer that is another document than asked for."""
    return tr("The data could not be read: they came in an unknown form.")


def _failure(reply: QNetworkReply) -> str:
    """Return why a request failed, where Qt's own words do not help a person."""
    error = reply.error()
    kinds = QNetworkReply.NetworkError
    if error == kinds.SslHandshakeFailedError:
        return tr(
            "QGIS does not trust the server's certificate. Add the authority that "
            "issued it in QGIS's options: Authentication → Manage Certificates → "
            "Authorities. To ignore the error is not enough: map layers then stay "
            "without data."
        )
    if error in (kinds.OperationCanceledError, kinds.TimeoutError):
        return tr("The server did not answer in time.")
    if error == kinds.ContentNotFoundError:
        return tr("The server has nothing at this address.")
    if error in _SERVER_ERRORS:
        return tr("The server cannot answer now. Try again later.")
    words: str = reply.errorString()
    return words


def _answer(reply: QNetworkReply) -> Answer:
    """Return what a finished request brought."""
    status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
    failed = reply.error() != QNetworkReply.NetworkError.NoError
    return Answer(
        url=reply.url().toString(),
        status=status,
        headers={
            bytes(name).decode("latin-1").lower(): bytes(value).decode("latin-1")
            for name, value in reply.rawHeaderPairs()
        },
        body=bytes(reply.readAll()),
        error=_failure(reply) if failed else "",
        is_down=failed and (status is None or reply.error() in _SERVER_ERRORS),
    )


class _LayerRequest(QgsNetworkContentFetcherTask):  # type: ignore[misc]
    """A request from a background thread, where QGIS's layers make theirs."""

    def __init__(
        self, request: QNetworkRequest, done: Callable[[_LayerRequest], None]
    ) -> None:
        flags = QgsTask.Flag
        super().__init__(
            request, "", flags.CanCancel | flags.Hidden | flags.Silent, "Goniec"
        )
        self._done = done

    def finished(self, result: bool) -> None:
        """Tell the main thread; QGIS calls it there, before it drops the task."""
        self._done(self)


class _LayerTask(QgsTask):  # type: ignore[misc]
    """Makes a layer in a background thread.

    QGIS asks a server seven times before it has a layer of an OGC API. In the main
    thread each time takes a connection of its own, some five seconds in all, in which
    its window stands still.
    """

    def __init__(
        self, uri: str, provider: str, done: Callable[[_LayerTask], None]
    ) -> None:
        super().__init__("Goniec", QgsTask.Flag.CanCancel | QgsTask.Flag.Silent)
        self._uri, self._provider, self._done = uri, provider, done
        self.layer: QgsVectorLayer | None = None

    def run(self) -> bool:
        """Make the layer and hand it over to the main thread."""
        self.layer = QgsVectorLayer(self._uri, "", self._provider)
        self.layer.moveToThread(QCoreApplication.instance().thread())
        return True

    def finished(self, result: bool) -> None:
        """Tell the main thread; QGIS calls it there."""
        self._done(self)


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
        self._tasks: dict[_LayerRequest, Callable[[Answer], None]] = {}
        self._layers: dict[_LayerTask, Callable[[QgsVectorLayer], None]] = {}
        place = QStandardPaths.StandardLocation.CacheLocation
        self._kept = Kept(Path(QStandardPaths.writableLocation(place)) / "goniec")

    def authcfg_for(self, url: str) -> str:
        """Return the authentication for an address: the connection's own only."""
        return self._authcfg if origin(url) == self._origin else ""

    def _request(self, url: str) -> QNetworkRequest:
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
        return request

    def get(self, url: str, then: Callable[[Answer], None]) -> None:
        """Ask for an address and give the answer to `then`, unless closed before."""
        self._wait_for(QgsNetworkAccessManager.instance().get(self._request(url)), then)

    def post(
        self, url: str, document: Mapping[str, object], then: Callable[[Answer], None]
    ) -> None:
        """Send a document that a person wants sent, and give the answer to `then`."""
        request = self._request(url)
        request.setRawHeader(b"Content-Type", b"application/json")
        body = json.dumps(document, ensure_ascii=False).encode()
        self._wait_for(QgsNetworkAccessManager.instance().post(request, body), then)

    def _wait_for(self, reply: QNetworkReply, then: Callable[[Answer], None]) -> None:
        self._pending[reply] = then
        reply.finished.connect(lambda: self._finished(reply))

    def get_as_layer(self, url: str, then: Callable[[Answer], None]) -> None:
        """Ask as QGIS's layers do, to learn whether a layer would get its data.

        They ask from background threads, where QGIS may fail although `get` does not:
        a certificate error that a person ignored counts in the main thread only (seen
        in QGIS 4.4), and the layer stays empty without a word.
        """
        task = _LayerRequest(self._request(url), self._layer_answered)
        self._tasks[task] = then
        QgsApplication.taskManager().addTask(task)

    def _layer_answered(self, task: _LayerRequest) -> None:
        if then := self._tasks.pop(task, None):
            then(_answer(task.reply()))

    def make_layer(
        self, uri: str, provider: str, then: Callable[[QgsVectorLayer], None]
    ) -> None:
        """Have QGIS make a layer without its window waiting, and give it to `then`.

        One at a time: two that begin together break the place where QGIS caches their
        features (its `QgsCacheDirectoryManager::singleton` has a lock it never takes),
        and the map then waits for them for ever.
        """
        task = _LayerTask(uri, provider, self._layer_made)
        self._layers[task] = then
        if len(self._layers) == 1:
            QgsApplication.taskManager().addTask(task)

    def _layer_made(self, task: _LayerTask) -> None:
        then = self._layers.pop(task, None)
        if self._layers:
            QgsApplication.taskManager().addTask(next(iter(self._layers)))
        if then is not None and task.layer is not None:
            then(task.layer)

    def get_kept(self, url: str, then: Callable[[Answer], None]) -> None:
        """Ask for an address and keep the answer for when the server cannot give one.

        Its last answer then stands in, with `Answer.kept_since`.
        """

        def answered(answer: Answer) -> None:
            if not answer.error and QUrl(answer.url) == QUrl(url):
                # not one of another address: its references are relative to that
                self._kept.keep(url, answer.body)
            elif answer.is_down and (last := self._kept.last(url)):
                answer = Answer(url, None, {}, last[0], kept_since=last[1])
            then(answer)

        self.get(url, answered)

    def close(self) -> None:
        """Drop every request under way; none of them is answered any more."""
        pending = list(self._pending)
        tasks: list[QgsTask] = [*self._tasks, *self._layers]
        self._pending.clear()
        self._tasks.clear()
        self._layers.clear()
        for task in tasks:
            task.cancel()
        for reply in pending:
            reply.abort()

    def _finished(self, reply: QNetworkReply) -> None:
        then = self._pending.pop(reply, None)
        reply.deleteLater()
        if then is not None:
            then(_answer(reply))


class Latest:
    """The requests for one place of the panel: only the newest is answered.

    Parameters
    ----------
    network : Network
        The connection's requests.
    """

    def __init__(self, network: Network) -> None:
        self._network = network
        self._turn = 0

    def get(self, url: str, then: Callable[[Answer], None]) -> None:
        """Ask for an address; the answer to a former request is dropped."""
        self.drop()
        turn = self._turn

        def answered(answer: Answer) -> None:
            if turn == self._turn:
                then(answer)

        self._network.get(url, answered)

    def drop(self) -> None:
        """Leave the request under way without its answer."""
        self._turn += 1


def _number(member: object) -> object:
    """Return an enum's member as Qt stores it: a number, in PyQt 5 and 6 alike."""
    return getattr(member, "value", member)
