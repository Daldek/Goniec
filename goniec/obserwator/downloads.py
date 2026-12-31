"""The station's files, in the order of Obserwator's Download section."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import partial
from html import escape
from pathlib import Path
from typing import Optional

from qgis.core import QgsSettings
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from goniec.obserwator import answers, words
from goniec.obserwator.answers import (
    AnalysisFile,
    Card,
    Dataset,
    Definition,
    File,
    Licence,
    Pages,
    Provider,
    SeriesFile,
    Station,
)
from goniec.obserwator.fields import FieldsDialog
from goniec.server import AnswerError, is_address
from goniec.shell import look
from goniec.shell.modules import Context
from goniec.shell.network import Answer, Latest, Network, not_understood, why, written
from goniec.shell.texts import tr
from goniec.shell.widgets import (
    Elided,
    Flow,
    LinkedText,
    Segments,
    button,
    label,
    tip,
)

_DIRECTORY = "goniec/directory"
_SERIES_FORMATS = ("CSV", "JSON", "Parquet")
_ANALYSES_FORMATS = ("JSON", "CSV")
_FREQUENCY = "flood_frequency.Q"
"""The analysis whose annual maxima Hydrolog takes."""
_MAXIMA = "maxima"

_Offer = tuple[str, str, Optional[tuple[int, int]]]
"""A series for Hydrolog: its name, its variable or `_MAXIMA`, and its years."""


class FileTransfer(QWidget):  # type: ignore[misc]
    """The busy state, the cancelling and the result of one file at a time."""

    def __init__(self, network: Network) -> None:
        super().__init__()
        self._network = network
        self._cancel: Callable[[], None] | None = None
        self.status = label("", "muted")
        self.file = Elided("", "muted")
        self.cancel = button(tr("Cancel"), "", self._stop)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.status, 1)
        layout.addWidget(self.file, 1)
        layout.addWidget(self.cancel)
        self._say("")

    def _say(self, text: str, busy: bool = False) -> None:
        """Say something in as many lines as it needs."""
        self._show(self.status, text, busy)

    def _name(self, text: str, path: str, busy: bool = False) -> None:
        """Say something with the name of a file, in one line."""
        self.file.setToolTip(tip(path))
        self._show(self.file, text, busy)

    def _show(self, line: QLabel, text: str, busy: bool) -> None:
        for each in (self.status, self.file):
            each.setText(text if each is line else "")
            each.setVisible(each is line)
        self.cancel.setVisible(busy)
        self.setVisible(bool(text))

    def _stop(self) -> None:
        self.clear()
        self._say(tr("Download cancelled."))

    def clear(self) -> None:
        """Drop the transfer under way and what was said of the last one."""
        if self._cancel is not None:
            cancel, self._cancel = self._cancel, None
            cancel()
        self._say("")

    def _path(self, name: str) -> str:
        directory = Path(QgsSettings().value(_DIRECTORY, str(Path.home()), type=str))
        path: str = QFileDialog.getSaveFileName(
            self, tr("Save as"), str(directory / name)
        )[0]
        return path

    def _done(self, path: str, error: str) -> None:
        self._cancel = None
        if error:
            self._say(error)
            return
        QgsSettings().setValue(_DIRECTORY, str(Path(path).parent))
        self._name(tr("Saved: {path}", path=Path(path).name), path)

    def save(self, url: str, name: str) -> None:
        """Save an answer untouched where a person says, a name suggested.

        They are asked first: an answer that waits for them would run out of time.
        """
        if self._cancel is None and (path := self._path(name)):
            text = tr("Downloading {name}…", name=Path(path).name)
            self._name(text, path, busy=True)
            self._cancel = self._network.download(url, path, self._done)

    def handoff(self, url: str, is_copied: bool) -> None:
        """Take the bare hand-off document out of the API's envelope."""
        if self._cancel is None:
            self._say(tr("Downloading the hand-off…"), busy=True)
            self._cancel = self._network.get_cancellable(
                url, lambda answer: self._handed(answer, is_copied)
            )

    def _handed(self, answer: Answer, is_copied: bool) -> None:
        self._cancel = None
        if answer.error:
            self._say(why(answer))
            return
        try:
            name, document = answers.read_handoff(answer.body)
        except AnswerError:
            self._say(not_understood())
            return
        self._say("")
        if is_copied:
            QApplication.clipboard().setText(document)
            self._say(tr("The hand-off is on the clipboard."))
        elif path := self._path(name):
            self._done(*written(path, document.encode()))


def _choice(name: str) -> QComboBox:
    box = QComboBox()
    box.setAccessibleName(name)
    box.setSizeAdjustPolicy(
        QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
    )
    box.setMinimumContentsLength(12)
    box.currentTextChanged.connect(lambda text: box.setToolTip(tip(text)))
    return box


def _year(name: str) -> QSpinBox:
    """Take a year typed or changed with the arrows, once it is whole."""
    box = QSpinBox()
    box.setAccessibleName(name)
    box.setKeyboardTracking(False)
    return box


def _layout(widget: QWidget) -> QVBoxLayout:
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    return layout


def _row(title: str, box: QWidget) -> QWidget:
    row = QWidget()
    layout = _layout(row)
    heading = label(title)
    heading.setBuddy(box)
    layout.addWidget(heading)
    layout.addWidget(box)
    return row


def _link(url: str | None, text: str) -> str:
    if url and is_address(url):
        return f'<a href="{escape(url)}">{escape(text)}</a>'
    return escape(text)


class _Part(QWidget):  # type: ignore[misc]
    """A part of the section: its title, what it is and its content."""

    def __init__(self, title: str, about: str) -> None:
        super().__init__()
        self.info_button = button("", "link", self._turn)
        self.info_button.setCheckable(True)
        self.info_button.setToolTip(tr("Explanation"))
        self.info_button.setAccessibleName(tr("Explanation"))
        self.info_text = label(about, "small")
        self.info_text.hide()
        heading = QHBoxLayout()
        heading.addWidget(label(title, "strong"), 1)
        heading.addWidget(self.info_button)
        self.body = _layout(self)
        self.body.addLayout(heading)
        self.body.addWidget(self.info_text)

    def _turn(self) -> None:
        self.info_text.setVisible(self.info_button.isChecked())

    def restyle(self) -> None:
        """Draw the icon in the colour of the theme."""
        self.info_button.setIcon(look.line_icon("info"))


class _Files(QWidget):  # type: ignore[misc]
    """The format, download, field description and command for a choice."""

    def __init__(self, context: Context, formats: tuple[str, ...]) -> None:
        super().__init__()
        self._base = context.base
        self._asking = Latest(context.network)
        self._files: dict[str, File] = {}
        self.transfer = FileTransfer(context.network)
        self._formats = formats
        self._format = formats[0]
        self.format = Segments(formats, self._choose)
        self.format.setAccessibleName(tr("Format of the file"))
        self.save = button(tr("Download the file"), "primary", self._save)
        self.name = Elided("", "muted")
        self.fields = button(tr("What the fields are"), "link", self._describe)
        self._has_fields = False
        self._fields_status = label("", "muted")
        self._fields_status.hide()
        self.fold = button(tr("The same from the command line"), "link", self._unfold)
        self.fold.setCheckable(True)
        self.copy = button(tr("Copy"), "", self._copy)
        self.line = QPlainTextEdit()
        self.line.setAccessibleName(tr("Command of the program Obserwator"))
        self.line.setReadOnly(True)
        self.line.setFixedHeight(self.line.fontMetrics().lineSpacing() * 5 + 10)
        self._command = QWidget()
        command = _layout(self._command)
        command.addWidget(label(tr("Command of the program Obserwator")))
        command.addWidget(self.line)
        command.addWidget(self.copy)
        command.addWidget(
            label(
                tr(
                    "For those who have the program Obserwator on their computer: "
                    "without --root the command reads its default data root."
                ),
                "muted",
            )
        )
        layout = _layout(self)
        layout.addWidget(label(tr("Format of the file")))
        layout.addWidget(self.format)
        layout.addWidget(self.save)
        layout.addWidget(self.name)
        layout.addWidget(self.transfer)
        layout.addWidget(self.fields)
        layout.addWidget(self._fields_status)
        layout.addWidget(self.fold)
        layout.addWidget(self._command)
        self._paint()

    def set_files(self, files: dict[str, File]) -> None:
        """Offer a file in each format."""
        self._say("")
        self._files = files
        self._paint()

    def with_fields(self, enabled: bool) -> None:
        """Offer what the columns of the file are."""
        self._has_fields = enabled
        self._paint()

    def reset(self) -> None:
        """Forget the files and drop what is under way."""
        self._asking.drop()
        self.transfer.clear()
        self.fold.setChecked(False)
        self.format.choose(0)
        self.set_files({})

    def _say(self, text: str) -> None:
        self._fields_status.setText(text)
        self._fields_status.setVisible(bool(text))

    def _choose(self, number: int) -> None:
        self._format = self._formats[number]
        self._say("")
        self._paint()

    def _file(self) -> File | None:
        return self._files.get(self._format)

    def _paint(self) -> None:
        file = self._file()
        self.setVisible(file is not None)
        if file is None:
            return
        self.name.setText(file.name)
        self.name.setToolTip(file.name)
        self.fields.setVisible(self._has_fields)
        self.fold.setVisible(file.has_command_line)
        if file.has_command_line:
            self.line.setPlainText(file.command_line())
        self._unfold()

    def _unfold(self) -> None:
        file = self._file()
        self._command.setVisible(
            file is not None and file.has_command_line and self.fold.isChecked()
        )

    def _save(self) -> None:
        if file := self._file():
            self.transfer.save(file.url(self._base), file.name)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.line.toPlainText())

    def _describe(self) -> None:
        if file := self._file():
            url = answers.query(self._base, "series columns", **file.options)
            self._asking.get(
                url,
                lambda answer: show_fields(self, answer, self._say),
            )


def show_fields(parent: QWidget, answer: Answer, say: Callable[[str], None]) -> None:
    """Open the server's column description or say why it could not be read."""
    if answer.error:
        say(why(answer))
        return
    try:
        found = answers.read_columns(answer.body)
    except AnswerError:
        say(not_understood())
        return
    dialog = FieldsDialog(parent, found)
    dialog.exec()
    dialog.deleteLater()


class Downloads(QWidget):  # type: ignore[misc]
    """The files of a station: its series, HEC's forms, its analyses, the hand-off.

    Parameters
    ----------
    context : Context
        The module's context.
    hec : QWidget
        The forms for HEC, which take the choice of the series' section.
    """

    def __init__(self, context: Context, hec: QWidget) -> None:
        super().__init__()
        self._base = context.base
        self._asking = Latest(context.network)
        self._has_year_type = answers.is_since(context.service.version, 3, 18)
        self._has_hydrolog = context.hydrolog is not None
        self._station: Station | None = None
        self._card: Card | None = None
        self._analyses: list[AnalysisFile] | None = None
        self._datasets: Mapping[str, Dataset] = {}
        self._definitions: Mapping[str, Definition] = {}
        self._provider: Provider | None = None
        self._is_open = self._is_asked = False

        self.series = _Part(
            tr("The station's measurements"),
            tr(
                "The station's series of the whole period, in its current version, as "
                "CSV, JSON or Parquet: the date, the year and each variable with its "
                "unit and flag.\n\n"
                "The CSV is text for a spreadsheet (UTF-8, comma as separator, decimal "
                "point); JSON and Parquet have the same columns, Parquet also their "
                "types. Every file carries the provider's lines and terms: keep them "
                "when you use the data further."
            ),
        )
        self.dataset = _choice(tr("Dataset"))
        self.dataset.currentIndexChanged.connect(self._show_series)
        self._dataset_row = _row(tr("Dataset"), self.dataset)
        self._only_dataset = label()
        self.series_files = _Files(context, _SERIES_FORMATS)
        self.licence = LinkedText()
        self.terms = label("", "muted")
        self.version = label("", "muted")
        for each in (
            self._dataset_row,
            self._only_dataset,
            self.series_files,
            self.licence,
            self.terms,
            self.version,
        ):
            self.series.body.addWidget(each)

        self.results = _Part(
            tr("Results of the analyses"),
            tr(
                "The stored results of the station's analyses, computed with the "
                "default options: all of them in one file (JSON or CSV) or each "
                "analysis on its own.\n\n"
                "The CSV is a long table, one value of a result per row; the JSON also "
                "gives the computation's options and the versions of the program and "
                "of the series, needed to cite a result."
            ),
        )
        self.results_status = label("", "muted")
        self.analysis = _choice(tr("Analysis"))
        self.analysis.currentIndexChanged.connect(self._show_analysis)
        self._analysis_row = _row(tr("Analysis"), self.analysis)
        self.analysis_files = _Files(context, _ANALYSES_FORMATS)
        self.results_version = label("", "muted")
        for each in (
            self.results_status,
            self._analysis_row,
            self.analysis_files,
            self.results_version,
        ):
            self.results.body.addWidget(each)

        self.handoff = _Handoff(context)
        self.status = label("", "muted")
        layout = _layout(self)
        layout.setSpacing(12)
        for each in (self.status, self.series, hec, self.results, self.handoff):
            layout.addWidget(each)
        for each in (self.series, self.results, self.handoff):
            each.hide()

    def restyle(self) -> None:
        """Draw what has the colours of the theme."""
        for each in (self.series, self.results, self.handoff, self.licence):
            each.restyle()

    # --- the station ----------------------------------------------------------

    def clear(self) -> None:
        """Drop what is under way, as a person leaves the station."""
        self._asking.drop()
        self.series_files.reset()
        self.analysis_files.reset()
        self.handoff.reset()

    def set_station(self, station: Station, provider: Provider | None) -> None:
        """Forget the files of another station; `set_card` brings those of this one."""
        self.clear()
        self._station, self._provider = station, provider
        self._card = self._analyses = None
        self._is_asked = False
        self.series.hide()
        self.results.hide()
        self._say(tr("Reading the list of files…"))

    def set_card(self, card: Card, error: str) -> None:
        """Offer what the station's document names, or say why there is none."""
        assert self._station is not None
        self._card = card
        self.dataset.blockSignals(True)
        self.dataset.clear()
        for entry in card.series:
            self.dataset.addItem(self._title(entry.key))
        self.dataset.blockSignals(False)
        has_choice = len(card.series) > 1
        self._dataset_row.setVisible(has_choice)
        self._only_dataset.setVisible(not has_choice)
        self._show_series()
        self.series.setVisible(bool(card.series))
        has_any = bool(card.series) or card.has_profiles
        if not has_any and not error:
            error = tr(
                "The server has no measurements of this station, so there is nothing "
                "to download. What is known of the station is in „Information on the "
                "station”."
            )
        self._say(error)
        self.results.setVisible(has_any and self._station.kind != "groundwater")
        self._show_analyses()
        self._offer_handoff()
        self.set_open(self._is_open)

    def _say(self, text: str) -> None:
        self.status.setText(text)
        self.status.setVisible(bool(text))

    def set_datasets(self, datasets: Mapping[str, Dataset]) -> None:
        """Take the titles and the licences of the series."""
        self._datasets = datasets
        if self._card is not None:
            for number, entry in enumerate(self._card.series):
                self.dataset.setItemText(number, self._title(entry.key))
            self._show_series()

    def set_definitions(self, definitions: Mapping[str, Definition]) -> None:
        """Take the words of the variables."""
        self._definitions = definitions
        for number, result in enumerate(self._analyses or (), 1):
            self.analysis.setItemText(number, self._name(result))
        self._offer_handoff()

    def set_provider(self, provider: Provider | None) -> None:
        """Take the provider's terms and whether it is a state service."""
        self._provider = provider
        self._show_series()
        self._offer_handoff()

    # --- the series -----------------------------------------------------------

    def with_fields(self, enabled: bool) -> None:
        """Offer what the columns of a series' file are."""
        self.series_files.with_fields(enabled)

    def _title(self, key: str) -> str:
        return self._datasets[key].title if key in self._datasets else key

    def _show_series(self) -> None:
        number = self.dataset.currentIndex()
        if self._station is None or self._card is None or number < 0:
            return
        entry = self._card.series[number]
        self._only_dataset.setText(self._title(entry.key))
        code, both = self._station.code, self._has_year_type
        self.series_files.set_files(
            {
                name: answers.series_file(entry, code, name.lower(), both)
                for name in _SERIES_FORMATS
            }
        )
        self.version.setText(tr("Series version: {version}", version=entry.version))
        dataset = self._datasets.get(entry.key)
        licence = dataset.licence if dataset else None
        self.licence.setVisible(licence is not None)
        if licence is not None:
            self.licence.setText(self._licence_html(licence))
        self.terms.setText(self._provider.notice if self._provider else "")
        self.terms.setVisible(bool(self.terms.text()))

    def _licence_html(self, licence: Licence) -> str:
        """Return the links to a licence, or to a provider's own terms."""
        assert self._station is not None
        name = self._provider.name if self._provider else self._station.provider
        if licence.id == name:
            text = tr("{provider}'s terms", provider=name)
        else:
            text = tr("Licence {licence}", licence=licence.id.replace("-", " "))
        html = _link(licence.url, text)
        if licence.terms_url:
            further = _link(licence.terms_url, name)
            html += f"<br>{escape(tr('Terms and disclaimer'))}: {further}"
        return html

    # --- the results of the analyses ------------------------------------------

    def set_open(self, is_open: bool) -> None:
        """Ask for the list of the analyses once a person unfolds the section."""
        self._is_open = is_open
        if is_open and not self._is_asked and not self.results.isHidden():
            self._is_asked = True
            self._show_analyses()
            self._ask_analyses(Pages(), None, [])

    def _ask_analyses(
        self, pages: Pages, cursor: str | None, found: list[AnalysisFile]
    ) -> None:
        assert self._station is not None
        url = answers.query(
            self._base, "analyses list", station=self._station.code, cursor=cursor
        )
        self._asking.get(url, lambda answer: self._listed(pages, answer, found))

    def _listed(self, pages: Pages, answer: Answer, found: list[AnalysisFile]) -> None:
        if answer.status == 404:  # the server has no analyses of this provider
            self._analyses = []
            self._show_analyses()
            return
        page: list[AnalysisFile] = []
        cursor, error = None, why(answer) if answer.error else ""
        if not error:
            try:
                page, cursor = answers.read_analyses(answer.body)
            except AnswerError:
                error = not_understood()
        if error:
            self._is_asked = False  # the next unfolding asks again
            self.results_status.setText(error)
            return
        found += page
        if following := pages.next(cursor):
            self._ask_analyses(pages, following, found)
            return
        self._analyses = found
        self._show_analyses()
        self._offer_handoff()

    def _name(self, result: AnalysisFile) -> str:
        return words.analysis_text(result.id, self._definitions)

    def _show_analyses(self) -> None:
        found = self._analyses
        self.analysis.blockSignals(True)
        self.analysis.clear()
        if found:
            self.analysis.addItem(tr("all the analyses"))
            self.analysis.addItems([self._name(each) for each in found])
        self.analysis.blockSignals(False)
        self._show_analysis()
        self._analysis_row.setVisible(bool(found))
        self.results_version.setVisible(bool(found))
        text = ""
        if found is None:
            text = tr("Reading the list of the analyses…")
        elif not found:
            text = tr("The server holds no stored analyses of this station.")
        else:
            self.results_version.setText(
                tr(
                    "Analyses version {version}, computed by {programs} on {when}.",
                    version=found[0].version,
                    programs=", ".join(sorted({each.program for each in found})),
                    when=found[0].computed_at,
                )
            )
        self.results_status.setText(text)
        self.results_status.setVisible(bool(text))

    def _show_analysis(self) -> None:
        number = self.analysis.currentIndex()
        if self._station is None or not self._analyses or number < 0:
            self.analysis_files.set_files({})
            return
        code = self._station.code
        chosen = self._analyses[number - 1].id if number else None
        self.analysis_files.set_files(
            {
                name: answers.analysis_file(code, chosen, name.lower())
                for name in _ANALYSES_FORMATS
            }
        )

    # --- the hand-off ---------------------------------------------------------

    def _offer_handoff(self) -> None:
        """Offer what Hydrolog takes: of a state service's gauge, where there is one."""
        station, card = self._station, self._card
        is_state = self._provider is not None and self._provider.source_class == "state"
        if (
            station is None
            or card is None
            or not (self._has_hydrolog and is_state and station.kind == "hydro")
        ):
            self.handoff.hide()
            return
        held = {entry.key: entry for entry in card.series}
        daily = next((k for k in held if k.endswith(".hydro_daily")), None)
        offers: list[_Offer] = []
        for name in ("Q", "H"):
            if daily is not None and name in held[daily].spans:
                if name == "H" and (station.level_datum or card.level_datum):
                    text = words.level_heading().lower()
                else:
                    text = words.variable_label(name, self._definitions)
                text = tr("{variable}, daily values", variable=text)
                offers.append((text, name, held[daily].hydro_years(name)))
        for result in self._analyses or ():
            if result.id == _FREQUENCY:
                source: SeriesFile | None = held.get(
                    result.input_dataset or daily or ""
                )
                years = source.hydro_years("Q") if source else None
                offers.append((tr("annual highest discharges"), _MAXIMA, years))
        self.handoff.offer(station.code, offers)


class _Handoff(_Part):
    """The hand-off of a series to Hydrolog: which, its years, a copy or a file."""

    def __init__(self, context: Context) -> None:
        super().__init__(
            tr("Hand-off to Hydrolog"),
            tr(
                "The station's series for Hydrolog, the application for hydrological "
                "computations: the daily values of the whole period, or the annual "
                "maxima the flood frequency analysis used, with its result.\n\n"
                "Hydrolog's page is in Polish. Open there „Statystyka przepływów”, in "
                "the panel „Dane” choose „Wczytaj szereg stacji”, then „Wklej ze "
                "schowka” or „Plik przekazania…”. An included result stands there "
                "beside its own, for comparison. The hand-off carries the provider's "
                "lines and terms."
            ),
        )
        self._base = context.base
        self._code = ""
        self._offers: list[_Offer] = []
        self.transfer = FileTransfer(context.network)
        self.choice = _choice(tr("Series to hand off"))
        self.choice.currentIndexChanged.connect(self._show_years)
        self.first = _year(tr("From the year"))
        self.last = _year(tr("To the year"))
        self.first.valueChanged.connect(partial(self._order, self.last))
        self.last.valueChanged.connect(partial(self._order, self.first))
        self.copy = button(
            tr("Copy to Hydrolog"), "primary", lambda: self._take(is_copied=True)
        )
        self.save = button(tr("Hand-off file"), "", lambda: self._take(is_copied=False))
        self.years = QWidget()
        years = QHBoxLayout(self.years)
        years.setContentsMargins(0, 0, 0, 0)
        years.addWidget(_row(tr("From the year"), self.first))
        years.addWidget(_row(tr("To the year"), self.last))
        actions = QWidget()
        flow = Flow(actions)
        flow.addWidget(self.copy)
        flow.addWidget(self.save)
        address = f"{context.hydrolog}#statistics"
        self.link = LinkedText(_link(address, tr("Open Hydrolog")))
        for each in (
            _row(tr("Series to hand off"), self.choice),
            self.years,
            actions,
            self.transfer,
            self.link,
        ):
            self.body.addWidget(each)

    def restyle(self) -> None:
        """Draw what has the colours of the theme."""
        super().restyle()
        self.link.restyle()

    def reset(self) -> None:
        """Forget the series and drop what is under way."""
        self.transfer.clear()
        self.offer("", [])

    def offer(self, code: str, offers: list[_Offer]) -> None:
        """Offer series; the choice made stays while its series does."""
        number = self.choice.currentIndex()
        chosen = self._offers[number][1:] if number >= 0 else None
        same = [n for n, each in enumerate(offers) if each[1:] == chosen]
        self._code, self._offers = code, offers
        self.choice.blockSignals(True)
        self.choice.clear()
        self.choice.addItems([text for text, *_ in offers])
        if same:
            self.choice.setCurrentIndex(same[0])
        self.choice.blockSignals(False)
        if not same:
            self._show_years()
        self.setVisible(bool(offers))

    def _show_years(self) -> None:
        number = self.choice.currentIndex()
        span = self._offers[number][2] if number >= 0 else None
        self.years.setVisible(span is not None)
        for box in (self.first, self.last):
            box.blockSignals(True)
            if span is not None:
                box.setRange(*span)
                box.setValue(span[0] if box is self.first else span[1])
                box.setToolTip(f"{span[0]}–{span[1]}")
            box.blockSignals(False)

    def _order(self, other: QSpinBox, year: int) -> None:
        """Take the other end along when one passes it."""
        if self.first.value() > self.last.value():
            other.setValue(year)

    def _take(self, is_copied: bool) -> None:
        _, name, span = self._offers[self.choice.currentIndex()]
        # a year typed counts though Enter was not pressed
        self.first.interpretText()
        self.last.interpretText()
        first, last = self.first.value(), self.last.value()
        options: dict[str, object] = {"station": self._code}
        if name == _MAXIMA:
            # the years only where they are not those of the stored result
            ends = zip(("first_year", "last_year"), (first, last), span or ())
            changed = [f"{end}={year}" for end, year, own in ends if year != own]
            options |= {
                "variable": "Q",
                "resolution": "annual",
                "analysis": _FREQUENCY,
                "options": ";".join(changed) or None,
            }
        else:
            years = f"{first}-{last}" if span else None
            options |= {"variable": name, "resolution": "daily", "years": years}
        url = answers.query(self._base, "series handoff", **options)
        self.transfer.handoff(url, is_copied)
