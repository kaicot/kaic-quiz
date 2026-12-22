"""학번·이름 tab: the counted answers of a saved quiz, with 학번 and 이름 the teacher may correct."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from quiz_reporter.errors import Ok
from quiz_reporter.quiz.bank import normalize
from quiz_reporter.quiz.corrections import Correction, corrected, correction_problems
from quiz_reporter.quiz.grading import select, valid_student_id
from quiz_reporter.quiz.responses import FormResponse, FormResponses
from quiz_reporter.ui.theme import TOKENS

STUDENT_COLUMNS = ("학생이 적은 학번", "학번", "이름", "상태")
_ID, _NAME, _STATE = 1, 2, 3
HINT = (
    "학번이나 이름 칸을 두 번 눌러 고칩니다. 응답 원본은 그대로 두고 고친 값만 따로 저장합니다."
    " 이미 보낸 PDF는 바뀌지 않으니, 고친 학생에게는 다시 보내세요."
)


class _CellEditor(QStyledItemDelegate):
    typing = Signal()

    def createEditor(  # noqa: N802 - Qt's name
        self,
        parent: QWidget,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> QWidget:
        editor = super().createEditor(parent, option, index)
        if isinstance(editor, QLineEdit):
            editor.textEdited.connect(self.typing)
        return editor


class StudentPanel(QWidget):
    changed = Signal()
    # Typing in a cell that is not taken over yet.
    typing = Signal()

    def __init__(
        self,
        responses: FormResponses,
        corrections: tuple[Correction, ...],
        cutoff: datetime | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._responses = responses
        self._cutoff = cutoff
        self._typed = {row.row: row for row in responses.rows}
        # 학번 and 이름 as they stand now, by line of the response file.
        self._values = {item.row: (item.student_id, item.name) for item in corrections}
        self._lines: list[int] = []
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)
        hint = QLabel(HINT, self)
        hint.setProperty("role", "hint")
        hint.setWordWrap(True)
        root.addWidget(hint)
        self.table = QTableWidget(0, len(STUDENT_COLUMNS), self)
        self.table.setHorizontalHeaderLabels(list(STUDENT_COLUMNS))
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self._editor = _CellEditor(self.table)
        self._editor.typing.connect(self.typing)
        self.table.setItemDelegate(self._editor)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        header = self.table.horizontalHeader()
        for column, width in enumerate((150, 130, 130)):
            header.resizeSection(column, width)
        header.setSectionResizeMode(_STATE, QHeaderView.ResizeMode.Stretch)
        root.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.reset_button = QPushButton("처음 값으로", self)
        self.reset_button.setToolTip("고른 줄의 학번과 이름을 학생이 적은 대로 되돌립니다.")
        self.reset_button.setAutoDefault(False)
        row.addWidget(self.reset_button)
        row.addStretch(1)
        root.addLayout(row)
        self.table.itemChanged.connect(self._edited)
        self.table.itemSelectionChanged.connect(self._refresh_reset)
        self.reset_button.clicked.connect(self._reset)
        self._list()

    def corrections(self) -> tuple[Correction, ...]:
        """Only what differs from what the student typed."""
        found = []
        for line, (student_id, name) in sorted(self._values.items()):
            typed = self._typed[line]
            if (student_id, name) != (typed.student_id, typed.name):
                found.append(Correction(line, typed.student_id, typed.name, student_id, name))
        return tuple(found)

    def problem(self) -> str:
        """The first correction that can't be used, with the student's name."""
        found = correction_problems(self._responses, self.corrections(), self._cutoff)
        for line, reason in sorted(found.items()):
            who = self._now(line)[1] or self._typed[line].name or "이름 없음"
            return f"{who} - {reason}"
        return ""

    def set_cutoff(self, cutoff: datetime | None) -> None:
        self._cutoff = cutoff
        self._list()

    def finish_editing(self) -> None:
        """Take over a cell that is still being typed in."""
        self.table.setCurrentCell(-1, -1)

    def _now(self, line: int) -> tuple[str, str]:
        typed = self._typed[line]
        return self._values.get(line, (typed.student_id, typed.name))

    def _list(self) -> None:
        """The answers up to the cutoff, those to look at first; typing never moves a row."""
        selection = select(self._responses, self._cutoff)
        repeats = {row.row for row in selection.repeats}

        def place(row: FormResponse) -> tuple[bool, bool, str, str, int]:
            ok = valid_student_id(row.student_id)
            return ok, row.row not in repeats, row.name, row.student_id, row.row

        rows = sorted((*selection.kept, *selection.repeats), key=place)
        self._lines = [row.row for row in rows]
        blocked = self.table.blockSignals(True)
        self.table.setRowCount(len(rows))
        for index, row in enumerate(rows):
            for column in range(len(STUDENT_COLUMNS)):
                item = QTableWidgetItem(row.student_id if column == 0 else "")
                if column not in (_ID, _NAME):
                    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(index, column, item)
        self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(blocked)
        self._show()

    def _show(self) -> None:
        """The values and what each means now; one change can settle another row's state."""
        corrections = self.corrections()
        problems = correction_problems(self._responses, corrections, self._cutoff)
        changed = {item.row for item in corrections}
        fixed = corrected(self._responses, corrections)
        assert isinstance(fixed, Ok)
        selection = select(fixed.value, self._cutoff)
        first = {row.student_id: row for row in selection.kept if row.student_id}
        repeats = {row.row: row for row in selection.repeats}
        blocked = self.table.blockSignals(True)
        for index, line in enumerate(self._lines):
            student_id, name = self._now(line)
            color = TOKENS.text
            if line in problems:
                state, color = problems[line], TOKENS.error
            elif line in repeats:
                same = normalize(first[student_id].name) == normalize(name)
                state = (
                    "두 번째 응답이라 채점하지 않음"
                    if same
                    else f"{first[student_id].name}의 학번과 같아 채점하지 않음"
                )
                color = TOKENS.muted if same else TOKENS.warning
            elif not valid_student_id(student_id):
                state, color = "확인 필요 (8자리 숫자가 아님)", TOKENS.warning
            elif line in changed:
                state, color = "고침", TOKENS.success
            else:
                state = ""
            for column, text in ((_ID, student_id), (_NAME, name), (_STATE, state)):
                item = self.table.item(index, column)
                assert item is not None
                item.setText(text)
                item.setForeground(QColor(color if column == _STATE else TOKENS.text))
        self.table.blockSignals(blocked)
        self._refresh_reset()

    def _edited(self, item: QTableWidgetItem) -> None:
        line = self._lines[item.row()]
        student_id, name = self._now(line)
        text = normalize(item.text())
        if item.column() == _ID:
            # An emptied 학번 means "as the student typed it".
            student_id = text or self._typed[line].student_id
        elif item.column() == _NAME:
            name = text
        self._values[line] = (student_id, name)
        self._show()
        self.changed.emit()

    def _selected_line(self) -> int | None:
        rows = {index.row() for index in self.table.selectedIndexes()}
        return self._lines[min(rows)] if rows else None

    def _refresh_reset(self) -> None:
        line = self._selected_line()
        self.reset_button.setEnabled(
            line is not None and any(item.row == line for item in self.corrections())
        )

    def _reset(self) -> None:
        line = self._selected_line()
        if line is not None:
            self._values.pop(line, None)
            self._show()
            self.changed.emit()


__all__ = ["STUDENT_COLUMNS", "StudentPanel"]
