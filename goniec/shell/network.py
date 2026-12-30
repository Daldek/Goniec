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
from typing import Any

from qgis.core import (
    QgsApplication,
    QgsNetworkAccessManager,
    QgsNetworkContentFetcherTask,
    QgsTask,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import (
    QCoreApplication,
    QIODevice,
    QObject,
    QSaveFile,
    QStandardPaths,
    QUrl,
)
from qgis.PyQt.QtNetwork import QNetworkReply, QNetworkRequest

from goniec.kept import Kept
from goniec.server import is_private, origin, problem_detail
from goniec.shell.texts import language, tr

_SERVER_ERRORS = (
    QNetworkReply.NetworkError.InternalServerError,
    QNetworkReply.NetworkError.OperationNotImplementedError,
    QNetworkReply.NetworkError.ServiceUnavailableError,
    QNetworkReply.NetworkError.UnknownServerError,
)
"""Qt's errors of the statuses from 500."""
_Redirects = QNetworkRequest.RedirectPolicy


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
    if error == kinds.InsecureRedirectError:
        return tr("The server leads to another address, where Goniec does not follow.")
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
        headers=_headers(reply),
        body=bytes(reply.readAll()),
        error=_failure(reply) if failed else "",
        is_down=failed and (status is None or reply.error() in _SERVER_ERRORS),
    )


def _headers(reply: QNetworkReply) -> dict[str, str]:
    return {
        bytes(name).decode("latin-1").lower(): bytes(value).decode("latin-1")
        for name, value in reply.rawHeaderPairs()
    }


def written(path: str, content: bytes) -> tuple[str, str]:
    """Write a whole file; return its path, or none and why it was not written."""
    file = QSaveFile(path)
    if (
        file.open(QIODevice.OpenModeFlag.WriteOnly)
        and file.write(content) == len(content)
        and file.commit()
    ):
        return path, ""
    error = _not_saved(file)
    _drop(file)
    return "", error


def _not_saved(file: QSaveFile) -> str:
    return tr("The file was not saved: {why}", why=file.errorString())


def _drop(file: QSaveFile) -> None:
    """Take away at once what was written of a file, and leave its place as it was."""
    if file.isOpen():
        file.cancelWriting()
        file.commit()  # it closes the cancelled file and takes it away


def _is_page(reply: QNetworkReply) -> bool:
    """Tell whether an answer is a web page, such as that of a network's login."""
    kind = bytes(reply.rawHeader(b"Content-Type")).lower()
    return kind.startswith((b"text/html", b"application/xhtml+xml"))


_PROBLEM = 64 * 1024
"""The most bytes read of an answer that is an error's document."""


class _Download:
    """An answer on its way into a file, which is there only once it is whole."""

    def __init__(
        self, reply: QNetworkReply, file: QSaveFile, done: Callable[[str, str], None]
    ) -> None:
        self._reply = reply
        self._file: QSaveFile | None = file
        self._done = done
        self._problem = b""
        reply.readyRead.connect(self._receive)
        reply.finished.connect(self._receive)

    def cancel(self) -> None:
        """Stop, and leave the place of the file as it was."""
        self._finish("", "")

    def _finish(self, path: str, error: str) -> None:
        if self._file is None:
            return
        file, self._file = self._file, None
        if not path:
            _drop(file)
        self._reply.abort()
        self._reply.deleteLater()
        self._done(path, error)

    def _receive(self) -> None:
        file, reply = self._file, self._reply
        if file is None:
            return
        data = reply.readAll()
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute)
        failed = reply.error() != QNetworkReply.NetworkError.NoError
        if failed or status != 200:
            self._problem += bytes(data)[: _PROBLEM - len(self._problem)]
            if reply.isFinished() or len(self._problem) == _PROBLEM:
                error = _failure(reply) if failed else tr("The download failed.")
                url, headers = reply.url().toString(), _headers(reply)
                answer = Answer(url, status, headers, self._problem, error)
                self._finish("", why(answer))
        elif _is_page(reply):
            text = tr("The server sent a web page in place of the file.")
            self._finish("", text)
        elif file.write(data) != data.size():
            self._finish("", _not_saved(file))
        elif reply.isFinished():
            if not file.pos():
                self._finish("", tr("The server sent an empty file."))
            elif file.commit():
                self._finish(file.fileName(), "")
            else:
                self._finish("", _not_saved(file))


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
    port): what a server's document names elsewhere gets none. It goes encrypted or to
    this computer: another address of http gets none either.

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
        self._authcfg = authcfg if is_private(address) else ""
        self._pending: dict[QNetworkReply, Callable[[Answer], None]] = {}
        self._downloads: set[_Download] = set()
        self._tasks: dict[_LayerRequest, Callable[[Answer], None]] = {}
        self._layers: dict[_LayerTask, Callable[[QgsVectorLayer], None]] = {}
        place = QStandardPaths.StandardLocation.CacheLocation
        self._kept = Kept(Path(QStandardPaths.writableLocation(place)) / "goniec")

    def authcfg_for(self, url: str) -> str:
        """Return the authentication for an address: the connection's own only."""
        return self._authcfg if origin(url) == self._origin else ""

    def _request(
        self, url: str, redirects: Any = _Redirects.NoLessSafeRedirectPolicy
    ) -> QNetworkRequest:
        request = QNetworkRequest(QUrl(url))
        request.setRawHeader(b"Accept-Language", language().encode())
        if authcfg := self.authcfg_for(url):
            if redirects == _Redirects.NoLessSafeRedirectPolicy:
                # Qt repeats the headers of the authentication at the new address
                redirects = _Redirects.SameOriginRedirectPolicy
            QgsApplication.authManager().updateNetworkRequest(request, authcfg)
        request.setAttribute(
            QNetworkRequest.Attribute.RedirectPolicyAttribute, _number(redirects)
        )
        return request

    def get(self, url: str, then: Callable[[Answer], None]) -> None:
        """Ask for an address and give the answer to `then`, unless closed before."""
        self.get_cancellable(url, then)

    def get_cancellable(
        self, url: str, then: Callable[[Answer], None]
    ) -> Callable[[], None]:
        """Ask for an address; return a way to stop, after which `then` gets nothing."""
        reply = QgsNetworkAccessManager.instance().get(self._request(url))
        return self._wait_for(reply, then)

    def download(
        self, url: str, path: str, then: Callable[[str, str], None]
    ) -> Callable[[], None] | None:
        """Put an answer into a file as it arrives, untouched and only whole.

        An empty answer, a web page and one of another address are no file. `then` gets
        its path, or none and why there is no file. Return a way to stop,
        after which `then` gets neither; None where the file cannot be written.
        """
        file = QSaveFile(path)
        if not file.open(QIODevice.OpenModeFlag.WriteOnly):
            then("", _not_saved(file))
            return None
        request = self._request(url, _Redirects.SameOriginRedirectPolicy)
        request.setAttribute(QNetworkRequest.Attribute.CacheSaveControlAttribute, False)

        def done(path: str, error: str) -> None:
            if transfer in self._downloads:
                self._downloads.remove(transfer)
                if path or error:
                    then(path, error)

        reply = QgsNetworkAccessManager.instance().get(request)
        transfer = _Download(reply, file, done)
        self._downloads.add(transfer)
        return transfer.cancel

    def post(
        self, url: str, document: Mapping[str, object], then: Callable[[Answer], None]
    ) -> Callable[[], None]:
        """Send a document that a person wants sent, and give the answer to `then`.

        Return a way to stop, after which `then` gets nothing.
        """
        # Qt follows a redirect with a GET, whose answer says nothing of the document
        request = self._request(url, _Redirects.ManualRedirectPolicy)
        request.setRawHeader(b"Content-Type", b"application/json")
        body = json.dumps(document, ensure_ascii=False).encode()
        reply = QgsNetworkAccessManager.instance().post(request, body)
        return self._wait_for(reply, then)

    def _wait_for(
        self, reply: QNetworkReply, then: Callable[[Answer], None]
    ) -> Callable[[], None]:
        self._pending[reply] = then
        reply.finished.connect(lambda: self._finished(reply))

        def cancel() -> None:
            if self._pending.pop(reply, None) is not None:
                reply.abort()

        return cancel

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
        downloads, self._downloads = self._downloads, set()
        for transfer in downloads:
            transfer.cancel()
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
