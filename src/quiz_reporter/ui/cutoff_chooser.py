"""채점할 응답: which answers count - up to the end of a sitting, all of them, or a typed time."""

from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QDateTime, Signal
from PySide6.QtWidgets import QAbstractSpinBox, QDateTimeEdit, QHBoxLayout, QWidget

from quiz_reporter.quiz.grading import (
    Selection,
    select,
    sittings,
    suggest_cutoff,
    valid_student_id,
)
from quiz_reporter.quiz.responses import KST, FormResponses
from quiz_reporter.ui.combo_box import ComboBox

# The last two choices: every answer, or a time the teacher types.
ALL_ANSWERS, TYPED_TIME = "all", "typed"
CUTOFF_HINT = (
    "응답 시각이 30분 넘게 비면 다른 시간대로 봅니다. 응답이 가장 많은 시간대(수업 시간)까지를"
    " 추천하고, 그 뒤 응답(다음 날 복습 등)은 빠집니다."
)


def same_cutoff(left: datetime | None, right: datetime | None) -> bool:
    """Grading looks at whole seconds, so times within the same second are one cutoff."""
    if left is None or right is None:
        return left is right
    return left.replace(microsecond=0) == right.replace(microsecond=0)


def describe_selection(selection: Selection) -> str:
    times = [row.submitted_at for row in selection.kept if row.submitted_at]
    span = ""
    if times:
        first, last = min(times).astimezone(KST), max(times).astimezone(KST)
        span = f" ({first:%m/%d %H:%M}~{last:%H:%M})"
    parts = [f"채점할 응답 {len(selection.kept)}명{span}"]
    if selection.late:
        parts.append(f"마감 뒤 {len(selection.late)}건 제외")
    if selection.repeats:
        parts.append(f"같은 학번 두 번째 응답 {len(selection.repeats)}건 제외")
    flagged = sum(not valid_student_id(row.student_id) for row in selection.kept)
    if flagged:
        parts.append(f"학번이 8자리 숫자가 아닌 응답 {flagged}건(결과에 노랗게 표시)")
    return " · ".join(parts)


def _label(choice: datetime | str, responses: FormResponses, suggested: datetime | None) -> str:
    if choice == TYPED_TIME:
        return "직접 시각 입력…"
    if not isinstance(choice, datetime):
        return f"모든 응답 ({len(select(responses, None).kept)}명)"
    kept = len(select(responses, choice).kept)
    label = f"{choice.astimezone(KST):%m/%d %H:%M}까지 낸 응답 ({kept}명)"
    return f"{label} · 추천" if choice == suggested else label


class CutoffChooser(QWidget):
    changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("cutoffChooser")
        self._choices: list[datetime | str] = []
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.combo = ComboBox(self)
        self.combo.setMinimumWidth(300)
        # Typed only: the arrows stepped the year first, which was never what anyone wanted.
        self.edit = QDateTimeEdit(self)
        self.edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.edit.setCalendarPopup(False)
        self.edit.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.edit.setToolTip("이 시각까지 낸 응답만 채점합니다. 숫자를 눌러 고치세요.")
        self.edit.setDateTime(QDateTime.currentDateTime())
        self.edit.hide()
        row.addWidget(self.combo)
        row.addWidget(self.edit)
        row.addStretch()
        self.set_responses(None)
        self.combo.currentIndexChanged.connect(self._chosen)
        self.edit.dateTimeChanged.connect(lambda _: self.changed.emit())

    def set_responses(self, responses: FormResponses | None) -> None:
        """One choice per sitting (answers up to its end), then all answers, then a typed time."""
        combo = self.combo
        blocked = combo.blockSignals(True)
        combo.clear()
        self._choices = []
        self.edit.hide()
        if responses is None:
            combo.addItem("응답 파일을 고르면 시간대가 나옵니다")
            combo.setEnabled(False)
            combo.blockSignals(blocked)
            return
        found = sittings(responses)
        suggested = suggest_cutoff(responses)
        current = len(found) - 1  # all answers
        for index, sitting in enumerate(found[:-1]):
            if sitting.end == suggested:
                current = index
            self._choices.append(sitting.end)
        self._choices += [ALL_ANSWERS, TYPED_TIME]
        combo.addItems([_label(choice, responses, suggested) for choice in self._choices])
        combo.setCurrentIndex(max(current, 0))
        combo.setEnabled(True)
        combo.blockSignals(blocked)
        self._show(suggested or (found[-1].end if found else None))

    def recount(self, responses: FormResponses) -> None:
        """The same answers with corrected 학번: only the number of students can differ."""
        suggested = suggest_cutoff(responses)
        for index, choice in enumerate(self._choices):
            self.combo.setItemText(index, _label(choice, responses, suggested))

    def set_cutoff(self, cutoff: datetime | None) -> None:
        """Show the cutoff a saved quiz was graded with."""
        if cutoff is None:
            self.combo.setCurrentIndex(self._choices.index(ALL_ANSWERS))
            return
        for index, choice in enumerate(self._choices):
            if isinstance(choice, datetime) and same_cutoff(choice, cutoff):
                self.combo.setCurrentIndex(index)
                return
        self._show(cutoff)
        self.combo.setCurrentIndex(self._choices.index(TYPED_TIME))

    def cutoff(self) -> datetime | None:
        choice = self._choice()
        if isinstance(choice, datetime):
            return choice
        if choice != TYPED_TIME:
            return None
        value = self.edit.dateTime()
        date, time = value.date(), value.time()
        return datetime(
            date.year(),
            date.month(),
            date.day(),
            time.hour(),
            time.minute(),
            time.second(),
            tzinfo=KST,
        )

    def _choice(self) -> datetime | str | None:
        index = self.combo.currentIndex()
        return self._choices[index] if 0 <= index < len(self._choices) else None

    def _show(self, moment: datetime | None) -> None:
        if moment is None:
            return
        local = moment.astimezone(KST)
        blocked = self.edit.blockSignals(True)
        self.edit.setDateTime(
            QDateTime(local.year, local.month, local.day, local.hour, local.minute, local.second)
        )
        self.edit.blockSignals(blocked)

    def _chosen(self, _index: int) -> None:
        choice = self._choice()
        if isinstance(choice, datetime):
            self._show(choice)
        self.edit.setVisible(choice == TYPED_TIME)
        self.changed.emit()


__all__ = ["CUTOFF_HINT", "CutoffChooser", "describe_selection", "same_cutoff"]
