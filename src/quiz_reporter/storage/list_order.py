"""The order of 홈, 채점 이력 and the trash, kept in ``config.json`` beside the program."""

from __future__ import annotations

import json
from enum import StrEnum


class ListOrder(StrEnum):
    """Both put the newest first."""

    GRADED = "graded"
    QUIZ_DAY = "quiz_day"

    def to_json(self) -> bytes:
        return json.dumps({"schema": 1, "list_order": self.value}, indent=2).encode("utf-8")

    @staticmethod
    def from_json(data: bytes) -> ListOrder:
        """Lenient: a damaged or unknown value falls back to the default."""
        try:
            return ListOrder(json.loads(data.decode("utf-8"))["list_order"])
        except (ValueError, KeyError, TypeError):
            return ListOrder.GRADED


__all__ = ["ListOrder"]
