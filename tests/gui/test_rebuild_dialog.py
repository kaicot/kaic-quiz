"""고쳐서 다시 만들기: correct 학번 and 이름, choose the answers again, change the 문항표."""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLineEdit

from quiz_reporter.errors import Ok
from quiz_reporter.infrastructure.paths import ManagedPaths
from quiz_reporter.quiz.bank import QuizBank
from quiz_reporter.quiz.grading import suggest_cutoff
from quiz_reporter.quiz.prompts import bank_text
from quiz_reporter.quiz.responses import read_form_responses
from quiz_reporter.storage.quiz_store import QuizStore
from quiz_reporter.ui.rebuild_dialog import RebuildDialog
from tests.helpers.quiz_forms import form_csv, full_bank


@pytest.fixture
def quiz(tmp_path):
    csv = tmp_path / "생리 퀴즈(응답).csv"
    csv.write_bytes(form_csv())
    root = tmp_path / "Quiz-Reporter"
    root.mkdir()
    store = QuizStore(ManagedPaths.from_root(root), lambda quiz, folder: Ok(None))
    cutoff = suggest_cutoff(read_form_responses(str(csv)).value)
    created = store.create("생리 퀴즈", csv, cutoff, full_bank())
    assert isinstance(created, Ok)
    return store, created.value.folder


@pytest.fixture
def dialog(qtbot, quiz) -> RebuildDialog:
    store, folder = quiz
    window = RebuildDialog(store.open(folder).value)
    qtbot.addWidget(window)
    window.show()
    return window


def _rows(dialog: RebuildDialog) -> list[tuple[str, ...]]:
    table = dialog.students.table
    return [tuple(table.item(r, c).text() for c in range(4)) for r in range(table.rowCount())]


def _row(dialog: RebuildDialog, name: str) -> int:
    return next(index for index, row in enumerate(_rows(dialog)) if row[2] == name)


def test_it_opens_with_the_students_to_check_first_and_nothing_to_do(dialog):
    assert [dialog.tabs.tabText(i) for i in range(3)] == ["학번·이름", "채점할 응답", "문항표"]
    assert _rows(dialog) == [
        ("2026004", "2026004", "사아", "확인 필요 (8자리 숫자가 아님)"),
        ("20260002", "20260002", "다라", "두 번째 응답이라 채점하지 않음"),
        ("20260001", "20260001", "가나", ""),
        ("20260002", "20260002", "다라", ""),
        ("20260003", "20260003", "마바", ""),
    ]
    assert dialog.summary_label.text() == "아직 바꾼 것이 없습니다."
    assert not dialog.rebuild_button.isEnabled()
    assert not dialog.students.reset_button.isEnabled()


def test_typing_an_id_and_pressing_enter_corrects_it_without_closing(qtbot, dialog):
    table = dialog.students.table
    table.setCurrentCell(0, 1)
    table.editItem(table.item(0, 1))
    editor = table.findChild(QLineEdit)
    editor.selectAll()
    QTest.keyClicks(editor, "20260004")
    assert dialog.rebuild_button.isEnabled()
    QTest.keyClick(editor, Qt.Key.Key_Return)
    # Qt takes the text over on the next turn of its event loop.
    qtbot.waitUntil(lambda: _rows(dialog)[0][1] == "20260004", timeout=2000)

    assert dialog.isVisible()
    assert _rows(dialog)[0] == ("2026004", "20260004", "사아", "고침")
    assert dialog.summary_label.text() == "바꿀 것: 학번·이름 1명"
    assert dialog.rebuild_button.isEnabled()

    table.selectRow(0)
    dialog.students.reset_button.click()
    assert _rows(dialog)[0][1] == "2026004"
    assert dialog.changes.corrections == ()
    assert not dialog.rebuild_button.isEnabled()


def test_the_button_takes_over_a_cell_still_being_typed_in(dialog):
    table = dialog.students.table
    table.setCurrentCell(0, 1)
    table.editItem(table.item(0, 1))
    editor = table.findChild(QLineEdit)
    editor.selectAll()
    QTest.keyClicks(editor, "20260004")

    dialog.rebuild_button.click()

    assert dialog.result() == RebuildDialog.DialogCode.Accepted
    assert [item.student_id for item in dialog.changes.corrections] == ["20260004"]


@pytest.mark.parametrize(
    ("typed", "problem"),
    [("20260001", "가나의 학번과 같습니다"), ("202600", "학번은 8자리 숫자입니다")],
)
def test_an_id_that_cannot_be_right_is_refused(dialog, typed, problem):
    dialog.students.table.item(0, 1).setText(typed)

    assert _rows(dialog)[0][3] == problem
    assert f"사아 - {problem}" in dialog.summary_label.text()
    assert not dialog.rebuild_button.isEnabled()


def test_a_name_can_be_corrected_but_not_emptied(dialog):
    row = _row(dialog, "가나")
    dialog.students.table.item(row, 2).setText("")
    assert not dialog.rebuild_button.isEnabled()

    dialog.students.table.item(row, 2).setText(" 가노 ")

    (correction,) = dialog.changes.corrections
    assert (correction.typed_name, correction.name) == ("가나", "가노")
    assert correction.student_id == correction.typed_id == "20260001"


def test_choosing_all_answers_shows_who_comes_in(dialog):
    before = dialog.changes.cutoff
    assert before is not None
    combo = dialog.chooser.combo
    assert combo.currentText().endswith("추천")

    combo.setCurrentIndex(combo.findText("모든 응답 (5명)"))

    assert dialog.changes.cutoff is None
    assert dialog.summary_label.text() == "바꿀 것: 채점할 응답 4명 → 5명"
    assert "복습" in [row[2] for row in _rows(dialog)]
    combo.setCurrentIndex(0)
    assert dialog.changes.cutoff == before
    assert not dialog.rebuild_button.isEnabled()


def test_a_correction_survives_a_change_of_cutoff(dialog):
    dialog.students.table.item(0, 1).setText("20260004")
    combo = dialog.chooser.combo
    combo.setCurrentIndex(combo.findText("모든 응답 (5명)"))

    assert _rows(dialog)[_row(dialog, "사아")][1] == "20260004"
    assert dialog.summary_label.text() == "바꿀 것: 학번·이름 1명 · 채점할 응답 4명 → 5명"


def test_missing_files_do_not_let_a_wrong_id_through(qtbot, quiz):
    store, folder = quiz
    window = RebuildDialog(store.open(folder).value, files_missing=True)
    qtbot.addWidget(window)
    assert window.rebuild_button.isEnabled()

    window.students.table.item(_row(window, "사아"), 1).setText("20260001")
    assert "가나의 학번과 같습니다" in window.summary_label.text()
    assert not window.rebuild_button.isEnabled()


def test_a_new_bank_is_taken_only_when_it_fits(dialog):
    dialog.bank_panel.paste(bank_text(QuizBank(full_bank().items[:2])))
    assert dialog.changes.bank is None
    assert "폼과 맞지 않아 쓰지 않습니다" in dialog.summary_label.text()
    assert not dialog.rebuild_button.isEnabled()

    dialog.bank_panel.paste(bank_text(full_bank()))

    assert dialog.changes.bank is not None
    assert dialog.summary_label.text() == "바꿀 것: 새 문항표"
    assert dialog.rebuild_button.isEnabled()


def test_a_saved_typed_time_and_corrections_are_shown_again(qtbot, quiz):
    from dataclasses import replace
    from datetime import timedelta

    store, folder = quiz
    window = RebuildDialog(store.open(folder).value)
    qtbot.addWidget(window)
    window.students.table.item(0, 1).setText("20260004")
    changes = window.changes
    typed = changes.cutoff - timedelta(seconds=30)
    assert isinstance(store.rebuild(folder, replace(changes, cutoff=typed)), Ok)

    again = RebuildDialog(store.open(folder).value)
    qtbot.addWidget(again)

    assert again.chooser.combo.currentText() == "직접 시각 입력…"
    assert again.changes.cutoff == typed
    assert _rows(again)[0] == ("2026004", "20260004", "사아", "고침")
    assert not again.rebuild_button.isEnabled()
