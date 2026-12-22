"""Corrected 학번·이름 and a new cutoff on a saved quiz; the response file is never changed."""

from __future__ import annotations

import json

import pytest

from quiz_reporter.errors import Err, Ok
from quiz_reporter.infrastructure.paths import ManagedPaths
from quiz_reporter.quiz.corrections import CORRECTIONS_FILENAME, Correction
from quiz_reporter.quiz.grading import bank_from_sheet, sheet_from_scores, suggest_cutoff
from quiz_reporter.quiz.responses import read_form_responses
from quiz_reporter.storage.data_import import import_previous_install
from quiz_reporter.storage.quiz_info import INFO_FILENAME
from quiz_reporter.storage.quiz_store import Changes, QuizStore
from tests.helpers.quiz_forms import form_csv, form_xlsx, full_bank


def _writer(quiz, folder):
    (folder / "개별").mkdir(parents=True)
    for student in quiz.students:
        (folder / "개별" / f"{student.name}_{student.student_id}.pdf").write_bytes(b"%PDF")
    return Ok(None)


def _install(root):
    root.mkdir()
    paths = ManagedPaths.from_root(root)
    return paths, QuizStore(paths, _writer, app_version="1.2.0")


@pytest.fixture(params=["csv", "xlsx"])
def saved(request, tmp_path):
    source = tmp_path / f"생리 퀴즈(응답).{request.param}"
    source.write_bytes(form_csv() if request.param == "csv" else form_xlsx())
    paths, store = _install(tmp_path / "Quiz-Reporter")
    responses = read_form_responses(str(source)).value
    created = store.create("생리 퀴즈", source, suggest_cutoff(responses), full_bank())
    assert isinstance(created, Ok), created
    return store, created.value, source, paths


def _fix(store, folder, name="사아", student_id="20260004", new_name=None) -> Correction:
    row = next(r for r in store.open(folder).value.responses.rows if r.name == name)
    return Correction(row.row, row.student_id, row.name, student_id, new_name or name)


def _ids(store, folder) -> dict[str, str]:
    return {s.name: s.student_id for s in store.open(folder).value.graded.students}


def test_a_corrected_id_reaches_the_reports_and_the_response_file_stays(saved):
    store, entry, source, _ = saved
    cutoff = entry.info.cutoff
    fix = _fix(store, entry.folder, new_name="사야")
    scores = [r.score for r in store.open(entry.folder).value.graded.reports]

    rebuilt = store.rebuild(entry.folder, Changes(cutoff, (fix,)))

    assert isinstance(rebuilt, Ok), rebuilt
    assert rebuilt.value.info.summary.flagged == 0
    assert _ids(store, entry.folder)["사야"] == "20260004"
    names = [path.name for path in (entry.path / "리포트" / "개별").iterdir()]
    assert "사야_20260004.pdf" in names and len(names) == 4
    assert (entry.path / entry.info.responses_file).read_bytes() == source.read_bytes()
    opened = store.open(entry.folder).value
    assert opened.corrections == (fix,)
    assert [r.score for r in opened.graded.reports] == scores
    assert opened.graded.bank == full_bank()  # no new 문항표: the saved one stays

    # A new 문항표 later keeps the correction; taking it back removes the file.
    assert isinstance(store.replace_bank(entry.folder, full_bank()), Ok)
    assert _ids(store, entry.folder)["사야"] == "20260004"
    assert isinstance(store.rebuild(entry.folder, Changes(cutoff)), Ok)
    assert not (entry.path / CORRECTIONS_FILENAME).exists()
    assert _ids(store, entry.folder)["사아"] == ""


def test_a_new_cutoff_is_saved_and_brings_answers_back(saved):
    store, entry, _, _ = saved
    assert entry.info.summary.students == 4

    rebuilt = store.rebuild(entry.folder, Changes(None))

    assert isinstance(rebuilt, Ok)
    assert rebuilt.value.info.cutoff is None
    assert rebuilt.value.info.summary.students == 5
    assert rebuilt.value.info.summary.late == 0
    assert store.open(entry.folder).value.info.cutoff is None
    # Format 1 as before: older versions still read the quiz.
    info = json.loads((entry.path / INFO_FILENAME).read_text(encoding="utf-8"))
    assert info["format"] == 1 and "corrections" not in info


def test_another_students_id_is_refused_and_nothing_changes(saved):
    store, entry, _, _ = saved
    before = {p.name: p.read_bytes() for p in entry.path.iterdir() if p.is_file()}

    result = store.rebuild(
        entry.folder, Changes(entry.info.cutoff, (_fix(store, entry.folder, "사아", "20260001"),))
    )

    assert isinstance(result, Err)
    assert "가나의 학번과 같습니다" in result.errors[0].context["reason"]
    assert {p.name: p.read_bytes() for p in entry.path.iterdir() if p.is_file()} == before


def test_the_same_student_answering_twice_counts_once_after_the_correction(tmp_path):
    rows = ((0, "2026001", "가나", (3, 2, 3)), (2, "20260001", "가나", (1, 1, 1)))
    source = tmp_path / "퀴즈.csv"
    source.write_bytes(form_csv(rows))
    _, store = _install(tmp_path / "Quiz-Reporter")
    entry = store.create("퀴즈", source, None, full_bank()).value
    assert entry.info.summary.students == 2
    first = store.open(entry.folder).value.responses.rows[0]
    fix = Correction(first.row, first.student_id, first.name, "20260001", first.name)

    rebuilt = store.rebuild(entry.folder, Changes(None, (fix,)))

    assert isinstance(rebuilt, Ok), rebuilt
    assert (rebuilt.value.info.summary.students, rebuilt.value.info.summary.repeats) == (1, 1)
    assert store.open(entry.folder).value.graded.reports[0].score == 3


def test_a_score_only_quiz_keeps_its_response_order(tmp_path):
    source = tmp_path / "퀴즈.csv"
    source.write_bytes(form_csv())
    _, store = _install(tmp_path / "Quiz-Reporter")
    responses = read_form_responses(str(source)).value
    sheet = sheet_from_scores(responses).value
    bank = bank_from_sheet(responses, sheet)
    entry = store.create("기본형", source, suggest_cutoff(responses), bank, sheet).value

    rebuilt = store.rebuild(entry.folder, Changes(entry.info.cutoff, (_fix(store, entry.folder),)))

    assert isinstance(rebuilt, Ok), rebuilt
    assert not rebuilt.value.info.numbered
    assert store.open(entry.folder).value.graded.bank.response_order


def test_corrections_come_along_on_import(saved, tmp_path):
    store, entry, _, old_paths = saved
    fix = _fix(store, entry.folder)
    assert isinstance(store.rebuild(entry.folder, Changes(entry.info.cutoff, (fix,))), Ok)
    new_paths, new_store = _install(tmp_path / "New")

    summary = import_previous_install(old_paths.root, new_store, new_paths)

    assert isinstance(summary, Ok) and summary.value.imported == 1
    assert _ids(new_store, entry.folder)["사아"] == "20260004"


@pytest.mark.parametrize("damage", ["broken", "wrong line", "extra key", "twice"])
def test_a_damaged_corrections_file_is_reported_not_ignored(saved, damage):
    store, entry, _, _ = saved
    fix = _fix(store, entry.folder)
    assert isinstance(store.rebuild(entry.folder, Changes(entry.info.cutoff, (fix,))), Ok)
    path = entry.path / CORRECTIONS_FILENAME
    value = json.loads(path.read_text(encoding="utf-8"))
    if damage == "wrong line":
        value["corrections"][0]["row"] += 1
    elif damage == "extra key":
        value["corrections"][0]["memo"] = ""
    elif damage == "twice":
        value["corrections"] *= 2
    text = "{" if damage == "broken" else json.dumps(value, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")

    opened = store.open(entry.folder)

    assert isinstance(opened, Err)
    assert CORRECTIONS_FILENAME in opened.errors[0].context["reason"]
    path.unlink()  # what the message advises
    assert _ids(store, entry.folder)["사아"] == ""
