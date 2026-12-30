"""The series of a station: a table to read, copy and save, and HEC's forms."""

from __future__ import annotations

import contextlib
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from qgis.PyQt.QtCore import QDate, Qt
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDateEdit,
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
    Hec,
    Hours,
    Provider,
    Remark,
    Selection,
    Station,
)
from goniec.obserwator.downloads import Downloads, FileTransfer, show_fields
from goniec.obserwator.tables import fill, table
from goniec.obserwator.words import (
    datum_text,
    known_datum,
    level_heading,
    variable_text,
)
from goniec.server import AnswerError, Lines
from goniec.shell import look
from goniec.shell.modules import Context
from goniec.shell.network import Answer, Latest, not_understood, why
from goniec.shell.scroll import scrolled
from goniec.shell.texts import tr
from goniec.shell.widgets import ElidedCheckBox, button, emptied, label, tip

PAGE = 1000
_DAY = "yyyy-MM-dd"
_HEC = ("H", "Q")
"""The variables of HEC's forms: the stage comes first."""
_VARIABLES = 6
"""The most variables shown at once; the others scroll."""
_HOURS = "hours"
"""The choice of a station's hours in place of a dataset, which the server names."""
_COLUMNS = "series columns"


def unverified_text() -> str:
    """Return the words of values that are not verified (Nogat DEV-20.8)."""
    return tr("operational data, unverified")


def program_texts(program: str) -> tuple[str, tuple[str, ...]]:
    """Return what the form of a program is in a sentence, and the rest of it."""
    if program == "ras":
        return (
            tr("A table of water level, discharge or both side by side."),
            (
                tr(
                    "Gaps: none are allowed, choose days without them. Only the water "
                    "level may end before the discharge."
                ),
                tr("A day's value has the hour 2400 of the same day."),
                tr(
                    "Where: Unsteady Flow Data → Stage/Flow Hydrograph (one of them "
                    "alone: Stage Hydrograph or Flow Hydrograph) → Enter Table. Set "
                    "the interval and the start (Fixed Start Time) given after "
                    "copying, click the first cell and paste."
                ),
            ),
        )
    return (
        tr("A table of one column: water level or discharge."),
        (
            tr("Gaps: an empty line for each."),
            tr("A day's value has the hour 00:00 of the next day."),
            tr(
                "Where: Time-Series Data Manager → Discharge Gages or Stage Gages, "
                "Manual Entry. Set the unit, the interval and the time window given "
                "after copying, then click the first cell in the tab Table and paste."
            ),
        ),
    )


def hec_columns(hec: Hec, source_datum: str | None) -> list[str]:
    """Return the columns of a table with their units and the stage's height system."""
    if hec.stage == "elevation":
        datum = datum_text({"gauge_zero_datum": hec.datum})
        stage = tr("STAGE [m a.s.l., {datum}]", datum=datum)
    elif source_datum:
        stage = tr("STAGE [m a.s.l., {datum}]", datum=source_datum)
    else:
        stage = tr("STAGE [m above the gauge zero]")
    return [stage if each == "STAGE [m]" else each for each in hec.columns]


def stage_text(hec: Hec, source_datum: str | None) -> str:
    """Return what to know of the stage of a copied table.

    `source_datum` is that of a level that is an elevation as the server has it.
    """
    if source_datum:
        if hec.stage != "elevation":
            return tr(
                "The water level is already an elevation in {datum}.",
                datum=source_datum,
            )
        offset = answers.shown(hec.zero)
        datum = known_datum({"gauge_zero_datum": hec.datum})
        if datum is None:
            return tr(
                "The elevation is in an unknown height system: the server added the "
                "correction of {offset} m to the one in {source}.",
                offset=offset,
                source=source_datum,
            )
        return tr(
            "The elevation is in {datum}: the server added the correction of "
            "{offset} m to the one in {source}.",
            datum=datum,
            offset=offset,
            source=source_datum,
        )
    if hec.stage != "elevation":
        return tr(
            "The programs take a water level as an elevation: these metres above the "
            "gauge zero are none."
        )
    return tr(
        "The elevation has the gauge zero {zero} m a.s.l. If the zero was changed in "
        "the past, older values are off by the difference.",
        zero=answers.shown(hec.zero),
    )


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
    files : Downloads
        The files of the station and HEC's forms, which the module lays out in a
        section of their own.

    Parameters
    ----------
    context : Context
        The module's context.
    show_lines : callable
        Takes the lines of the series shown.
    show_datum : callable
        Takes the height system of a level that is an elevation, where only the
        station's own document gives it.
    """

    def __init__(
        self,
        context: Context,
        show_lines: Callable[[Lines], None],
        show_datum: Callable[[str], None],
    ) -> None:
        super().__init__()
        self._base = context.base
        # from 3.18 on `year_type=both` leaves the column `year` out of a file: it only
        # repeats one of the two beside it; an older server refuses the option
        self._has_year_type = answers.is_since(context.service.version, 3, 18)
        self._show_lines = show_lines
        self._show_datum = show_datum
        self._level_datum: str | None = None
        self._asking = Latest(context.network)
        self._taking = Latest(context.network)
        self._datasets: Mapping[str, Dataset] = {}
        self._station: Station | None = None
        self._card = Card()
        self._key: str | None = None
        self._definitions: Mapping[str, answers.Definition] = {}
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
        for each in (self.show_button, self.copy_button):
            buttons.addWidget(each)
        buttons.addStretch()
        self.status = label("", "muted")
        self.table: QTableWidget = table()
        self.table.setMinimumHeight(180)
        self.more_button = QPushButton(tr("Show more"))
        self.more_button.clicked.connect(self._show_more)

        self.program = QComboBox()
        self.program.addItem("HEC-RAS", "ras")
        self.program.addItem("HEC-HMS", "hms")
        self.program.currentIndexChanged.connect(self._show_program)
        self.program_text = label("", "small")
        self.info_button = button("", "link", self._turn_info)
        self.info_button.setCheckable(True)
        self.info_button.setToolTip(tr("More on this form"))
        self.info_text = label("", "small")
        self.info_text.hide()
        self.stage = QComboBox()
        self.zero_text = label("", "small")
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
        self._has_dss = "hec-dss" in capabilities
        self.dss_button.setVisible(self._has_dss)
        self.csv_fields = button(tr("What the fields are"), "link", self._describe_csv)
        self.dss_fields = button(tr("What the fields are"), "link", self._describe_dss)
        for each in (self.csv_fields, self.dss_fields):
            each.hide()
        self.hec_text = label("", "muted")
        self.hec_text.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        self._csv_transfer = FileTransfer(context.network)
        self._hec_transfer = FileTransfer(context.network)
        self.hec = QWidget()
        self._has_hec = "hec-table" in capabilities
        grows = QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow
        form = QFormLayout(self.hec)
        form.setContentsMargins(0, 0, 0, 0)
        form.setFieldGrowthPolicy(grows)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.addRow(label(tr("Water level and discharge for HEC"), "strong"))
        self.chosen = label("", "muted")
        form.addRow(self.chosen)
        program = QHBoxLayout()
        program.addWidget(self.program, 1)
        program.addWidget(self.info_button)
        form.addRow(tr("Program"), program)
        form.addRow(self.program_text)
        form.addRow(self.info_text)
        form.addRow(tr("Stage"), self.stage)
        form.addRow(self.zero_text)
        form.addRow(tr("Time zone"), self.zone)
        form.addRow(self.hec_button)
        form.addRow(self.dss_button)
        form.addRow(self.dss_fields)
        form.addRow(self._hec_transfer)
        form.addRow(self.hec_text)

        choice = QFormLayout()
        choice.setFieldGrowthPolicy(grows)
        choice.addRow(tr("Data"), self.dataset)
        choice.addRow(label(tr("Variables")))
        choice.addRow(self._variables_area)
        choice.addRow(label(tr("Days")))
        choice.addRow(days)
        self.csv_text = label("", "muted")
        self.files = Downloads(context, self.hec)
        context.network.get(answers.query(self._base, "commands list"), self._listed)
        for edit in (self.start, self.end):
            edit.dateChanged.connect(self._show_choice)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(choice)
        layout.addLayout(buttons)
        layout.addWidget(self.status)
        layout.addWidget(self.table, 1)
        layout.addWidget(self.more_button)
        layout.addWidget(self.csv_button)
        layout.addWidget(self.csv_fields)
        layout.addWidget(self._csv_transfer)
        layout.addWidget(self.csv_text)
        self._show_program()
        self.restyle()
        self._clear()

    def restyle(self) -> None:
        """Draw the icon in the colour of the theme."""
        self.info_button.setIcon(look.line_icon("info"))
        self.files.restyle()

    def _show_program(self) -> None:
        short, more = program_texts(self.program.currentData())
        self.program_text.setText(short)
        self.info_text.setText("\n".join(more))

    def _turn_info(self) -> None:
        self.info_text.setVisible(self.info_button.isChecked())

    # --- the choice -----------------------------------------------------------

    def set_datasets(self, datasets: Mapping[str, Dataset]) -> None:
        """Take the registry: the titles, the units and which data have HEC's forms."""
        self._datasets = datasets
        self.files.set_datasets(datasets)
        for row in range(self.dataset.count()):
            self.dataset.setItemText(row, self._title(self.dataset.itemData(row)))
        self._show_choice()
        self._show_hec()

    def set_definitions(self, definitions: Mapping[str, answers.Definition]) -> None:
        """Take what each variable is, in the words of the server."""
        self._definitions = definitions
        self.files.set_definitions(definitions)
        for name, box in self.variables.items():
            self._name_box(name, box)

    def _name_box(self, name: str, box: QCheckBox) -> None:
        box.setText(
            f"{name} — {level_heading().lower()}"
            if name == "H" and self._level_datum
            else variable_text(name, self._definitions)
        )
        definition = self._definitions.get(name)
        box.setToolTip(tip(definition.text if definition else name))

    def _title(self, key: str) -> str:
        if key == _HOURS:
            return tr("Hourly values")
        return self._datasets[key].title if key in self._datasets else key

    def set_station(self, station: Station, provider: Provider | None = None) -> None:
        """Ask what series there are of a station; its first one is then chosen."""
        self._station = station
        self._level_datum = station.level_datum
        self.files.set_station(station, provider)
        self._offer_stages(station)
        self._offer_datasets(())
        self._clear()
        self.status.setText(tr("Reading…"))
        url = answers.query(self._base, "stations read", station=station.code)
        self._asking.get(url, self._carded)

    def leave_station(self) -> None:
        """Drop what is under way, as a person leaves the station."""
        self._asking.drop()
        self._taking.drop()
        self.files.clear()
        self._csv_transfer.clear()
        self._hec_transfer.clear()

    def _offer_stages(self, station: Station) -> None:
        """Offer an elevation where the gauge has a zero, and choose it there."""
        zero = station.properties.get("gauge_zero_m")
        datum = datum_text(station.properties)
        self.stage.clear()
        if self._level_datum:
            self.stage.addItem(
                tr("elevation [m a.s.l., {datum}]", datum=self._level_datum), "gauge"
            )
            if zero is not None and datum != self._level_datum:
                self.stage.addItem(
                    tr("elevation [m a.s.l., {datum}]", datum=datum), "elevation"
                )
            self.zero_text.setText(
                tr(
                    "The water level is already an elevation in {datum}.",
                    datum=self._level_datum,
                )
            )
            return
        if zero is None:
            self.stage.addItem(tr("elevation [m a.s.l.]"), "elevation")
            self.stage.model().item(0).setEnabled(False)
            text = tr("No elevation: the source gives no gauge zero.")
        else:
            self.stage.addItem(
                tr("elevation [m a.s.l., {datum}]", datum=datum), "elevation"
            )
            shown = answers.shown(zero)
            text = tr("Gauge zero: {zero} m a.s.l., {datum}", zero=shown, datum=datum)
        self.stage.addItem(tr("above the gauge zero [m]"), "gauge")
        self.stage.setCurrentIndex(1 if zero is None else 0)
        self.zero_text.setText(text)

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
        error = ""
        if answer.error:
            error = why(answer)
        else:
            try:
                self._card = answers.read_card(answer.body)
            except AnswerError:
                error = not_understood()
        if self._card.level_datum and not self._level_datum:
            self._level_datum = self._card.level_datum
            self._offer_stages(self._station)
            self._show_datum(self._level_datum)
        self.files.set_card(self._card, error)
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
        self._csv_transfer.clear()
        self._hec_transfer.clear()
        self._show_choice()
        self._show_lines(Lines())
        emptied(self._boxes)
        self.variables = {}
        self._fit_variables()
        for each in (self.show_button, self.csv_button):
            each.setEnabled(False)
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
            self.status.setText(tr("No series of this station."))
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
            self.status.setText(tr("No hourly values of this station."))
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
        for each in (self.show_button, self.csv_button):
            each.setEnabled(True)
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
        page = self._read(
            answer, lambda body: answers.read_series(body, names, self._level_datum)
        )
        if page is None:
            self.more_button.setEnabled(True)
            return
        dataset = self._dataset()
        units = dataset.variables if dataset else {}
        header = (
            tr("Time (UTC)") if page.is_hourly else tr("Date"),
            *(
                tr("H [m a.s.l. ({datum})]", datum=self._level_datum)
                if name == "H" and self._level_datum
                else f"{name} [{answers.unit_text(units[name])}]"
                if name in units
                else name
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
        if self._level_datum and "H" in names:
            datum = self._level_datum
            said = tr(
                "The water level is already an elevation in {datum}.", datum=datum
            )
            text += f"\n{said}"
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

    def _csv_url(self, command: str) -> str | None:
        options = self._options()
        if options is None:
            return None
        dataset = self._dataset()
        # other tools read a file of half-years by its `year`
        is_plain = not self._has_year_type or dataset is None or dataset.is_half_yearly
        return answers.query(
            self._base,
            command,
            **options,
            format="csv",
            year_type=None if is_plain else "both",
        )

    def _save_csv(self) -> None:
        if url := self._csv_url("series export"):
            assert self._station is not None
            name = f"obserwator_series_{self._key}_{self._station.code}"
            self._csv_transfer.save(url, answers.file_name(name, "csv"))

    def _describe_csv(self) -> None:
        self._describe(self._csv_url(_COLUMNS), self.csv_text)

    def _describe_dss(self) -> None:
        self._describe(self._hec_url("dss", _COLUMNS), self.hec_text)

    def _describe(self, url: str | None, status: QLabel) -> None:
        """Ask what the file is that the same choice would save, and show it."""
        if url:
            self._taking.get(
                url, lambda answer: show_fields(self, answer, status.setText)
            )

    def _listed(self, answer: Answer) -> None:
        """Offer the descriptions of the files where the server has them."""
        if answer.error:
            return
        with contextlib.suppress(AnswerError):
            has = _COLUMNS in answers.read_commands(answer.body)
            self.csv_fields.setVisible(has)
            self.dss_fields.setVisible(has and self._has_dss)
            self.files.with_fields(has)

    def _hec_url(self, form: str, command: str = "series hec") -> str | None:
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
            command,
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
            tr(
                "Columns: {columns}",
                columns=", ".join(hec_columns(hec, self._level_datum)),
            ),
            tr("Rows: {count}", count=hec.count),
            tr("Start: {start} ({zone})", start=hec.start, zone=hec.time_zone),
            tr("End: {end}", end=hec.end),
            tr(
                "Interval: {interval}, type: {type}",
                interval=hec.interval,
                type=hec.hec_type,
            ),
            tr("The numbers have a decimal point: set the program to it."),
            *hec.notices,
        ]
        if hec.stage is not None:
            parts.append(stage_text(hec, self._level_datum))
        if hec.unverified:
            parts.insert(1, unverified_text())
        self.hec_text.setText("\n".join(parts))
        self._show_lines(hec.lines)

    def _save_dss(self) -> None:
        if url := self._hec_url("dss"):
            assert self._station is not None
            program = self.program.currentData()
            name = f"obserwator_hec_{self._key}_{self._station.code}_{program}"
            self._hec_transfer.save(url, answers.file_name(name, "zip"))
