"""고쳐서 다시 만들기: correct 학번·이름, the answers to grade or the 문항표 of a saved quiz."""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from quiz_reporter.errors import Ok
from quiz_reporter.quiz.corrections import corrected
from quiz_reporter.quiz.grading import Selection, select
from quiz_reporter.storage.quiz_store import Changes, OpenedQuiz
from quiz_reporter.ui.bank_panel import BankPanel
from quiz_reporter.ui.cutoff_chooser import (
    CUTOFF_HINT,
    CutoffChooser,
    describe_selection,
    same_cutoff,
)
from quiz_reporter.ui.student_panel import StudentPanel
from quiz_reporter.ui.theme import set_role

TITLE = "고쳐서 다시 만들기"


class RebuildDialog(QDialog):
    """Collects the changes; the controller grades again and replaces the reports.

    With ``files_missing`` the quiz can be made again without any change, to get its files back.
    """

    def __init__(
        self, quiz: OpenedQuiz, parent: QWidget | None = None, *, files_missing: bool = False
    ) -> None:
        super().__init__(parent)
        self._quiz = quiz
        self._files_missing = files_missing
        self.setObjectName("rebuildDialog")
        self.setWindowTitle(TITLE)
        self.setModal(True)
        self.resize(760, 640)
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 16)
        root.setSpacing(12)
        heading = QLabel(quiz.info.name, self)
        heading.setObjectName("sectionTitle")
        root.addWidget(heading)

        self.tabs = QTabWidget(self)
        self.students = StudentPanel(quiz.responses, quiz.corrections, quiz.info.cutoff, self)
        self.tabs.addTab(self.students, "학번·이름")
        self.tabs.addTab(self._answers_tab(), "채점할 응답")
        self.bank_panel = BankPanel(quiz.responses, self)
        self.tabs.addTab(self.bank_panel, "문항표")
        root.addWidget(self.tabs, 1)

        self.summary_label = QLabel(self)
        self.summary_label.setWordWrap(True)
        root.addWidget(self.summary_label)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("닫기", self)
        self.rebuild_button = QPushButton("다시 만들기", self)
        self.rebuild_button.setObjectName("primaryActionButton")
        for button in (self.cancel_button, self.rebuild_button):
            # Enter ends the typing in a cell; it must not press a button as well.
            button.setAutoDefault(False)
            buttons.addWidget(button)
        root.addLayout(buttons)

        self.students.changed.connect(self._refresh)
        # So the button can be clicked straight from the cell being typed in.
        self.students.typing.connect(lambda: self.rebuild_button.setEnabled(True))
        self.chooser.changed.connect(self._cutoff_changed)
        self.bank_panel.changed.connect(self._refresh)
        self.cancel_button.clicked.connect(self.reject)
        self.rebuild_button.clicked.connect(self._confirm)
        self._refresh()

    def _answers_tab(self) -> QWidget:
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 12)
        layout.setSpacing(10)
        hint = QLabel(f"어느 시각까지 낸 응답을 채점할지 다시 고릅니다. {CUTOFF_HINT}", page)
        hint.setProperty("role", "hint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.chooser = CutoffChooser(page)
        self.chooser.set_responses(self._quiz.responses)
        self.chooser.set_cutoff(self._quiz.info.cutoff)
        layout.addWidget(self.chooser)
        self.selection_label = QLabel(page)
        self.selection_label.setWordWrap(True)
        layout.addWidget(self.selection_label)
        layout.addStretch(1)
        return page

    @property
    def changes(self) -> Changes:
        cutoff = self.chooser.cutoff()
        if same_cutoff(cutoff, self._quiz.info.cutoff):
            cutoff = self._quiz.info.cutoff
        return Changes(cutoff, self.students.corrections(), self.bank_panel.bank)

    def _selection(self, changes: Changes) -> Selection:
        fixed = corrected(self._quiz.responses, changes.corrections)
        assert isinstance(fixed, Ok)
        self.chooser.recount(fixed.value)
        return select(fixed.value, changes.cutoff)

    def _cutoff_changed(self) -> None:
        self.students.set_cutoff(self.chooser.cutoff())
        self._refresh()

    def _confirm(self) -> None:
        self.students.finish_editing()
        self._refresh()
        if self.rebuild_button.isEnabled():
            self.accept()

    def _refresh(self) -> None:
        changes = self.changes
        selection = self._selection(changes)
        self.selection_label.setText(describe_selection(selection))
        parts = []
        before = {item.row: item for item in self._quiz.corrections}
        after = {item.row: item for item in changes.corrections}
        edited = sum(before.get(row) != after.get(row) for row in before.keys() | after.keys())
        if edited:
            parts.append(f"학번·이름 {edited}명")
        if not same_cutoff(changes.cutoff, self._quiz.info.cutoff):
            parts.append(
                f"채점할 응답 {len(self._quiz.graded.students)}명 → {len(selection.kept)}명"
            )
        if changes.bank is not None:
            parts.append("새 문항표")
        problem = self.students.problem()
        if not problem and not selection.kept:
            problem = "채점할 응답이 없습니다. 시각을 확인하세요"
        if problem:
            text, role = f"아직 다시 만들 수 없습니다: {problem}.", "error"
        elif parts:
            text, role = f"바꿀 것: {' · '.join(parts)}", "success"
        elif self._files_missing:
            text, role = (
                "없어진 리포트나 엑셀 파일이 있습니다. 바꾸지 않아도 다시 만들 수 있습니다.",
                "warning",
            )
        else:
            text, role = "아직 바꾼 것이 없습니다.", "hint"
        if self.bank_panel.rejected:
            text += " 넣은 문항표는 폼과 맞지 않아 쓰지 않습니다."
        self.summary_label.setText(text)
        set_role(self.summary_label, role)
        self.rebuild_button.setEnabled(bool(parts or self._files_missing) and not problem)


__all__ = ["TITLE", "RebuildDialog"]
