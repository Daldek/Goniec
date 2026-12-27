"""The series of a station: a table to read and copy, a CSV and HEC's forms to take."""

from __future__ import annotations

import contextlib
import os
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from qgis.core import QgsSettings
from qgis.PyQt.QtCore import QDate, Qt
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

from goniec.obserwator import answers
from goniec.obserwator.answers import (
    Card,
    Dataset,
    Hours,
    Remark,
    Selection,
    Station,
)
from goniec.obserwator.tables import fill, table
from goniec.obserwator.words import variable_text
from goniec.server import AnswerError, Lines
from goniec.shell.modules import Context
from goniec.shell.network import Answer, Latest, not_understood, why
from goniec.shell.scroll import scrolled
from goniec.shell.texts import tr
from goniec.shell.widgets import ElidedCheckBox, emptied, label

PAGE = 1000
_DIRECTORY = "goniec/directory"
_DAY = "yyyy-MM-dd"
_HEC = ("H", "Q")
"""The variables of HEC's forms: the stage comes first."""
_VARIABLES = 6
"""The most variables shown at once; the others scroll."""
_HOURS = "hours"
"""The choice of a station's hours in place of a dataset, which the server names."""


def unverified_text() -> str:
    """Return the words of values that are not verified (Nogat DEV-20.8)."""
    return tr("operational data, unverified")


def remark_text(remark: Remark) -> str:
    """Return a remark in words; a new flag as the server names it."""
    words = []
    if remark.flag is not None:
        known = {
            "accumulated": tr("sum of several days"),
            "provider_error": tr("the provider's error"),
        }
        words.append(known.get(remark.flag, remark.flag))
    if remark.quality is not None:
        words.append(tr("quality {code}", code=remark.quality))
    return f"{remark.variable}: {', '.join(words)}"


class SeriesSection(QWidget):  # type: ignore[misc]
    """The series of the chosen station.

    Attributes
    ----------
    files : QWidget
        Its CSV and HEC's forms, which the module lays out in a section of their own.

    Parameters
    ----------
    context : Context
        The module's context.
    show_lines : callable
        Takes the lines of the series shown.
    """

    def __init__(self, context: Context, show_lines: Callable[[Lines], None]) -> None:
        super().__init__()
        self._base = context.base
        # from 3.18 on `year_type=both` leaves the column `year` out of a file: it only
        # repeats one of the two beside it; an older server refuses the option
        self._has_year_type = answers.is_since(context.service.version, 3, 18)
        self._show_lines = show_lines
        self._asking = Latest(context.network)
        self._taking = Latest(context.network)
        self._datasets: Mapping[str, Dataset] = {}
        self._station: Station | None = None
        self._card = Card()
        self._key: str | None = None
        self._definitions: Mapping[str, str] = {}
        self._rows: list[tuple[str, ...]] = []
        self._header: tuple[str, ...] = ()
        self._shown: dict[str, object] = {}
        self._cursor: str | None = None
        capabilities = context.service.capabilities

        self.dataset = QComboBox()
        self.dataset.currentIndexChanged.connect(self._dataset_chosen)
        self.variables: dict[str, QCheckBox] = {}
        boxes = QWidget()
        boxes.setProperty("role", "page")
        self._boxes = QVBoxLayout(boxes)
        self._boxes.setContentsMargins(0, 0, 0, 0)
        self._variables_area = scrolled(boxes)
        self.start = QDateEdit()
        self.end = QDateEdit()
        for day in (self.start, self.end):
            day.setDisplayFormat(_DAY)
            day.setCalendarPopup(True)
        days = QHBoxLayout()
        days.addWidget(self.start)
        days.addWidget(self.end)
        self.show_button = QPushButton(tr("Show"))
        self.show_button.clicked.connect(self._show)
        self.copy_button = QPushButton(tr("Copy"))
        self.copy_button.clicked.connect(self._copy)
        self.csv_button = QPushButton(tr("Save CSV…"))
        self.csv_button.clicked.connect(self._save_csv)
        buttons = QHBoxLayout()
        for button in (self.show_button, self.copy_button):
            buttons.addWidget(button)
        buttons.addStretch()
        self.status = label("", "muted")
        self.table: QTableWidget = table()
        self.table.setMinimumHeight(180)
        self.more_button = QPushButton(tr("Show more"))
        self.more_button.clicked.connect(self._show_more)

        self.program = QComboBox()
        self.program.addItem("HEC-RAS", "ras")
        self.program.addItem("HEC-HMS", "hms")
        self.stage = QComboBox()
        self.stage.addItem(tr("as the server chooses"), None)
        self.stage.addItem(tr("elevation"), "elevation")
        self.stage.addItem(tr("above the gauge zero"), "gauge")
        self.zone = QComboBox()
        self.zone.addItem("UTC", "UTC")
        self.zone.addItem(tr("UTC+01:00, no summer time"), "UTC+01:00")
        for box in (self.dataset, self.program, self.stage, self.zone):
            # a long text in it must not make the tab wider than the panel
            box.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            box.setMinimumContentsLength(10)
        self.hec_button = QPushButton(tr("Copy the table"))
        self.hec_button.clicked.connect(self._copy_hec)
        self.dss_button = QPushButton(tr("Save HEC-DSS…"))
        self.dss_button.clicked.connect(self._save_dss)
        self.dss_button.setVisible("hec-dss" in capabilities)
        self.hec_text = label("", "muted")
        self.hec_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        taking = QHBoxLayout()
        taking.addWidget(self.hec_button)
        taking.addWidget(self.dss_button)
        self.hec = QWidget()
        self._has_hec = "hec-table" in capabilities
        grows = QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        form = QFormLayout(self.hec)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(grows)
        form.addRow(label(tr("Water level and discharge for HEC"), "strong"))
        form.addRow(tr("Program"), self.program)
        form.addRow(tr("Stage"), self.stage)
        form.addRow(tr("Time zone"), self.zone)
        form.addRow(taking)
        form.addRow(self.hec_text)

        choice = QFormLayout()
        choice.setFieldGrowthPolicy(grows)
        choice.addRow(tr("Data"), self.dataset)
        choice.addRow(label(tr("Variables")))
        choice.addRow(self._variables_area)
        choice.addRow(label(tr("Days")))
        choice.addRow(days)
        self.files = QWidget()
        self.chosen = label("", "muted")
        self.csv_text = label("", "muted")
        files = QVBoxLayout(self.files)
        files.setContentsMargins(0, 0, 0, 0)
        files.addWidget(self.chosen)
        files.addWidget(self.csv_button, 0, Qt.AlignmentFlag.AlignLeft)
        files.addWidget(self.csv_text)
        files.addWidget(self.hec)
        for edit in (self.start, self.end):
            edit.dateChanged.connect(self._show_choice)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(choice)
        layout.addLayout(buttons)
        layout.addWidget(self.status)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.more_button)
        self._clear()

    # --- the choice -----------------------------------------------------------

    def set_datasets(self, datasets: Mapping[str, Dataset]) -> None:
        """Take the registry: the titles, the units and which data have HEC's forms."""
        self._datasets = datasets
        for row in range(self.dataset.count()):
            self.dataset.setItemText(row, self._title(self.dataset.itemData(row)))
        self._show_choice()
        self._show_hec()

    def set_definitions(self, definitions: Mapping[str, str]) -> None:
        """Take what each variable is, in the words of the server."""
        self._definitions = definitions
        for name, box in self.variables.items():
            self._name_box(name, box)

    def _name_box(self, name: str, box: QCheckBox) -> None:
        box.setText(variable_text(name, self._definitions))
        box.setToolTip(self._definitions.get(name, name))

    def _title(self, key: str) -> str:
        if key == _HOURS:
            return tr("Hourly values")
        return self._datasets[key].title if key in self._datasets else key

    def set_station(self, station: Station) -> None:
        """Ask what series there are of a station; its first one is then chosen."""
        self._station = station
        self._offer_datasets(())
        self._clear()
        self.status.setText(tr("Reading…"))
        url = answers.query(self._base, "stations read", station=station.code)
        self._asking.get(url, self._carded)

    def _offer_datasets(self, keys: Sequence[str]) -> None:
        self.dataset.blockSignals(True)
        self.dataset.clear()
        for key in keys:
            self.dataset.addItem(self._title(key), key)
        self.dataset.blockSignals(False)

    def _carded(self, answer: Answer) -> None:
        """Offer the station's series; without its card those its collection names."""
        assert self._station is not None
        self._card = Card()
        if not answer.error:
            with contextlib.suppress(AnswerError):
                self._card = answers.read_card(answer.body)
        hours = (_HOURS,) if self._card.has_hours else ()
        self._offer_datasets((*self._station.datasets, *hours))
        self._dataset_chosen()

    def _clear(self) -> None:
        """Forget the dataset chosen before and what was shown of it."""
        self._asking.drop()
        self._taking.drop()
        self._key = None
        self._show_rows((), [], None)
        self.status.clear()
        self.hec_text.clear()
        self.csv_text.clear()
        self._show_choice()
        self._show_lines(Lines())
        emptied(self._boxes)
        self.variables = {}
        self._fit_variables()
        for button in (self.show_button, self.csv_button):
            button.setEnabled(False)
        self._show_hec()

    def _show_hec(self) -> None:
        dataset = self._dataset()
        self.hec.setVisible(self._has_hec and dataset is not None and dataset.has_hec)
        self.hec.setEnabled(bool(self.variables))
        # a daily value keeps its source's day in every zone
        self.zone.setEnabled(dataset is not None and dataset.is_hourly)

    def _dataset(self) -> Dataset | None:
        return self._datasets.get(self._key) if self._key is not None else None

    def _dataset_chosen(self) -> None:
        self._clear()
        if self._station is None:
            return
        key = self.dataset.currentData()
        if key is None:
            self.status.setText(tr("The server has no series of this station."))
            return
        if key == _HOURS:
            today = QDate.currentDate().toString(_DAY)
            url = answers.query(
                self._base, "series subdaily", station=self._station.code, start=today
            )
            self._asking.get(url, self._hours_found)
            return
        self._key = key
        self._show_hec()
        url = answers.query(
            self._base, "series select", dataset=key, stations=self._station.code
        )
        self._asking.get(url, self._selected)

    def _selected(self, answer: Answer) -> None:
        selection: Selection | None = self._read(answer, answers.read_selection)
        if selection is None:
            return
        assert self._key is not None
        days = selection.last_year(self._card.last_days.get(self._key))
        self._offer(selection.variables, days)

    def _hours_found(self, answer: Answer) -> None:
        """Offer the last week of the stored hours, which the files hold too."""
        hours: Hours | None = self._read(answer, answers.read_hours)
        if hours is None:
            return
        if hours.last_day is None:
            self.status.setText(tr("The server has no stored hours of this station."))
            return
        self._key = hours.dataset
        week = QDate.fromString(hours.last_day, _DAY).addDays(-6).toString(_DAY)
        self._offer(hours.variables, (week, hours.last_day))

    def _offer(self, variables: Sequence[str], days: tuple[str, str] | None) -> None:
        """Offer the variables and the days of the chosen series."""
        for name in variables:
            box = ElidedCheckBox()
            self._name_box(name, box)
            box.setChecked(True)
            self.variables[name] = box
            self._boxes.addWidget(box)
        self._fit_variables()
        if days:
            for edit, day in zip((self.start, self.end), days):
                edit.setDate(QDate.fromString(day, _DAY))
        for button in (self.show_button, self.csv_button):
            button.setEnabled(True)
        self._show_choice()
        self._show_hec()

    def _show_choice(self) -> None:
        """Say in the section of the files what they are to hold."""
        if not self.variables:
            self.chosen.setText(tr("Choose the data above."))
            return
        days = [edit.date().toString(_DAY) for edit in (self.start, self.end)]
        self.chosen.setText(" · ".join((self.dataset.currentText(), " – ".join(days))))

    def _fit_variables(self) -> None:
        """Show up to `_VARIABLES` lines; a synoptic station has some forty."""
        lines = [box.sizeHint().height() for box in self.variables.values()]
        shown = lines[:_VARIABLES]
        spaces = self._boxes.spacing() * len(shown)
        self._variables_area.setFixedHeight(sum(shown) + spaces)

    def _options(self) -> dict[str, object] | None:
        """Return the options of the commands; None, and why, without a variable."""
        assert self._station is not None
        chosen = [name for name, box in self.variables.items() if box.isChecked()]
        if not chosen:
            self.status.setText(tr("Choose a variable."))
            return None
        return {
            "dataset": self._key,  # its current version, of each month of an hourly one
            "station": self._station.code,
            "variables": chosen,
            "start": self.start.date().toString(_DAY),
            "end": self.end.date().toString(_DAY),
        }

    def _read(self, answer: Answer, read: Callable[[bytes], Any]) -> Any:
        """Return an answer read, or None after saying why there is none."""
        if answer.error:
            self.status.setText(why(answer))
            return None
        try:
            return read(answer.body)
        except AnswerError:
            self.status.setText(not_understood())
            return None

    # --- the table ------------------------------------------------------------

    def _show(self) -> None:
        options = self._options()
        if options is None:
            return
        self._shown = options
        self._show_rows((), [], None)
        self.status.setText(tr("Reading…"))
        url = answers.query(self._base, "series read", **options, limit=PAGE)
        self._asking.get(url, self._shown_page)

    def _show_more(self) -> None:
        self.more_button.setEnabled(False)
        url = answers.query(
            self._base, "series read", **self._shown, limit=PAGE, cursor=self._cursor
        )
        self._asking.get(url, self._shown_page)

    def _shown_page(self, answer: Answer) -> None:
        names = self._shown["variables"]
        assert isinstance(names, list)
        page = self._read(answer, lambda body: answers.read_series(body, names))
        if page is None:
            self.more_button.setEnabled(True)
            return
        dataset = self._dataset()
        units = dataset.variables if dataset else {}
        header = (
            tr("Time (UTC)") if page.is_hourly else tr("Date"),
            *(
                f"{name} [{answers.unit_text(units[name])}]" if name in units else name
                for name in names
            ),
        )
        remarks = ["; ".join(map(remark_text, row)) for row in page.remarks]
        rows = [(*row, remark) for row, remark in zip(page.rows, remarks)]
        self._show_rows((*header, tr("Remarks")), [*self._rows, *rows], page.cursor)
        text = tr("{shown} of {total}", shown=len(self._rows), total=page.total)
        if page.unverified or (dataset is not None and dataset.unverified):
            text += f" · {unverified_text()}"
        if dataset is not None and dataset.is_model:
            text += f" · {tr('output of a model, not observations')}"
        self.status.setText(text)
        self._show_lines(page.lines)

    def _show_rows(
        self, header: tuple[str, ...], rows: list[tuple[str, ...]], cursor: str | None
    ) -> None:
        """Show rows, the last cell of each its remarks."""
        self._header, self._rows, self._cursor = header, rows, cursor
        self.table.setVisible(bool(rows))
        fill(self.table, *self._table())
        self.copy_button.setEnabled(bool(rows))
        self.more_button.setVisible(cursor is not None)
        self.more_button.setEnabled(cursor is not None)

    def _table(self) -> tuple[tuple[str, ...], list[tuple[str, ...]]]:
        """Return the header and the rows, the remarks only where a row has one."""
        if any(row[-1] for row in self._rows):
            return self._header, self._rows
        return self._header[:-1], [row[:-1] for row in self._rows]

    def _copy(self) -> None:
        QApplication.clipboard().setText(answers.tab_separated(*self._table()))

    # --- files and HEC --------------------------------------------------------

    def _save_csv(self) -> None:
        options = self._options()
        if options is None:
            return
        dataset = self._dataset()
        # other tools read a file of half-years by its `year`
        is_plain = not self._has_year_type or dataset is None or dataset.is_half_yearly
        url = answers.query(
            self._base,
            "series export",
            **options,
            format="csv",
            year_type=None if is_plain else "both",
        )
        self._taking.get(url, lambda answer: self._save(answer, self.csv_text))

    def _hec_url(self, form: str) -> str | None:
        options = self._options()
        if options is None:
            return None
        chosen = options["variables"]
        assert isinstance(chosen, list)
        variables = [name for name in _HEC if name in chosen]
        if not variables:
            self.hec_text.setText(tr("Choose H or Q."))
            return None
        if form == "table" and self.program.currentData() == "hms" and variables[1:]:
            self.hec_text.setText(
                tr("HEC-HMS takes one table at a time: leave H or Q ticked, not both.")
            )
            return None
        return answers.query(
            self._base,
            "series hec",
            **{**options, "variables": variables},
            program=self.program.currentData(),
            form=form,
            stage=self.stage.currentData() if "H" in variables else None,
            tz=self.zone.currentData() if self.zone.isEnabled() else None,
        )

    def _copy_hec(self) -> None:
        if url := self._hec_url("table"):
            self.hec_text.setText(tr("Reading…"))
            self._taking.get(url, self._hec_table)

    def _hec_table(self, answer: Answer) -> None:
        if answer.error:
            self.hec_text.setText(why(answer))
            return
        try:
            hec = answers.read_hec(answer.body)
        except AnswerError:
            self.hec_text.setText(not_understood())
            return
        QApplication.clipboard().setText(hec.table)
        parts = [
            tr("Copied for {program}.", program=self.program.currentText()),
            tr("Columns: {columns}", columns=", ".join(hec.columns)),
            tr("Start: {start} ({zone})", start=hec.start, zone=hec.time_zone),
            tr("End: {end}", end=hec.end),
            tr(
                "Interval: {interval}, values: {count}, type: {type}",
                interval=hec.interval,
                count=hec.count,
                type=hec.hec_type,
            ),
            tr("The numbers have a decimal point: set the program to it."),
            *hec.notices,
        ]
        if hec.unverified:
            parts.insert(1, unverified_text())
        self.hec_text.setText("\n".join(parts))
        self._show_lines(hec.lines)

    def _save_dss(self) -> None:
        if url := self._hec_url("dss"):
            self.hec_text.setText(tr("Reading…"))
            self._taking.get(url, lambda answer: self._save(answer, self.hec_text))

    def _save(self, answer: Answer, status: QLabel) -> None:
        """Save the bytes of an answer where the person says, under its own name."""
        if answer.error:
            status.setText(why(answer))
            return
        name = answers.file_name(answer.headers.get("content-disposition", ""))
        directory = QgsSettings().value(_DIRECTORY, str(Path.home()), type=str)
        path, _ = QFileDialog.getSaveFileName(
            self, tr("Save as"), os.path.join(directory, name)
        )
        if not path:
            status.clear()
            return
        try:
            Path(path).write_bytes(answer.body)
        except OSError as error:
            status.setText(tr("The file was not saved: {why}", why=error.strerror))
            return
        QgsSettings().setValue(_DIRECTORY, str(Path(path).parent))
        status.setText(tr("Saved: {path}", path=path))
