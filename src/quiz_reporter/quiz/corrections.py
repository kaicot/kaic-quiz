"""학번·이름 the teacher corrected. The response file itself is never changed.

A correction names the response's line in the file and what was typed there, so it can never be
applied to another response.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields, replace
from datetime import datetime

from quiz_reporter.errors import Err, ErrorInfo, Ok, Result
from quiz_reporter.quiz.bank import normalize
from quiz_reporter.quiz.grading import select, valid_student_id
from quiz_reporter.quiz.responses import FormResponses

CORRECTIONS_FILENAME = "학번수정.json"
CORRECTIONS_FORMAT = 1
UNREADABLE = (
    f"{CORRECTIONS_FILENAME}을 읽을 수 없거나 응답 파일과 맞지 않습니다. 퀴즈 폴더에서 그 파일을 지우면"
    " 학생이 처음 적은 학번으로 돌아갑니다."
)


@dataclass(frozen=True, slots=True)
class Correction:
    row: int
    typed_id: str
    typed_name: str
    student_id: str
    name: str


def _unreadable() -> Err:
    return Err(
        (
            ErrorInfo(
                "QUIZ_CORRECTIONS_INVALID",
                "error.quiz_corrections_invalid",
                None,
                context={"reason": UNREADABLE},
            ),
        )
    )


def corrections_json(corrections: tuple[Correction, ...]) -> dict[str, object]:
    return {"format": CORRECTIONS_FORMAT, "corrections": [asdict(item) for item in corrections]}


def parse_corrections(data: bytes) -> Result[tuple[Correction, ...]]:
    """Strict: a damaged file must not quietly bring the wrong 학번 back."""
    names = {field.name for field in fields(Correction)}
    try:
        value = json.loads(data.decode("utf-8"))
        if set(value) != {"format", "corrections"} or value["format"] != CORRECTIONS_FORMAT:
            return _unreadable()
        found = []
        for item in value["corrections"]:
            if set(item) != names or type(item["row"]) is not int:
                return _unreadable()
            if not all(isinstance(item[name], str) for name in names - {"row"}):
                return _unreadable()
            found.append(Correction(**item))
    except (ValueError, TypeError):
        return _unreadable()
    return Ok(tuple(found))


def corrected(
    responses: FormResponses, corrections: tuple[Correction, ...]
) -> Result[FormResponses]:
    """The responses with the corrected 학번 and 이름 in place of the typed ones."""
    if not corrections:
        return Ok(responses)
    by_row = {item.row: item for item in corrections}
    typed = {row.row: (row.student_id, row.name) for row in responses.rows}
    if len(by_row) != len(corrections) or any(
        typed.get(item.row) != (item.typed_id, item.typed_name) for item in corrections
    ):
        return _unreadable()
    rows = tuple(
        replace(row, student_id=by_row[row.row].student_id, name=by_row[row.row].name)
        if row.row in by_row
        else row
        for row in responses.rows
    )
    return Ok(replace(responses, rows=rows))


def correction_problems(
    responses: FormResponses, corrections: tuple[Correction, ...], cutoff: datetime | None
) -> dict[int, str]:
    """Why a correction can't be used, by response line. ``responses`` as typed.

    The same 학번 under the same name is one student who answered twice: the first answer counts.
    """
    fixed = corrected(responses, corrections)
    if isinstance(fixed, Err):
        return {item.row: UNREADABLE for item in corrections}
    late = {row.row for row in select(fixed.value, cutoff).late}
    counted = [row for row in fixed.value.rows if row.row not in late]
    problems: dict[int, str] = {}
    for item in corrections:
        if item.row in late:
            continue
        if item.typed_name and not item.name:
            problems[item.row] = "이름을 비울 수 없습니다"
        elif item.student_id != item.typed_id:
            if not valid_student_id(item.student_id):
                problems[item.row] = "학번은 8자리 숫자입니다"
                continue
            other = next(
                (
                    row
                    for row in counted
                    if row.row != item.row
                    and row.student_id == item.student_id
                    and normalize(row.name) != normalize(item.name)
                ),
                None,
            )
            if other is not None:
                problems[item.row] = f"{other.name or '다른 학생'}의 학번과 같습니다"
    return problems


__all__ = [
    "CORRECTIONS_FILENAME",
    "Correction",
    "corrected",
    "correction_problems",
    "corrections_json",
    "parse_corrections",
]
