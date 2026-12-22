"""The saved list order: what is written is read back, anything else means the default."""

from __future__ import annotations

import pytest

from quiz_reporter.storage.list_order import ListOrder


@pytest.mark.parametrize("order", list(ListOrder))
def test_a_saved_order_is_read_back(order):
    assert ListOrder.from_json(order.to_json()) is order


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\xff\xfe",
        b"[]",
        b"3",
        b"null",
        b"{}",
        b'{"list_order": "name"}',
        b'{"list_order": []}',
    ],
)
def test_anything_else_means_the_latest_grading_first(data):
    assert ListOrder.from_json(data) is ListOrder.GRADED
