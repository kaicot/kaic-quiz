"""The selected row of 채점 이력 and the help contents stay readable: white on the accent color."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from quiz_reporter.palette import TOKENS

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "platform",
    [
        "offscreen",
        pytest.param(
            "windows", marks=pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
        ),
    ],
)
def test_selected_entries_are_white_on_the_accent_color(platform: str) -> None:
    run = subprocess.run(
        [sys.executable, "-m", "tests.helpers.selected_row_probe"],
        cwd=ROOT,
        env={**os.environ, "QT_QPA_PLATFORM": platform},
        capture_output=True,
        encoding="utf-8",
        timeout=60,
    )
    assert run.returncode == 0, run.stderr
    result = json.loads(run.stdout.splitlines()[-1])

    assert result["platform"] == platform
    assert set(result["colors"]) == {"table", "list"}
    for view, colors in result["colors"].items():
        assert TOKENS.primary.lower() in colors, (view, colors)
        assert TOKENS.on_accent.lower() in colors, (view, colors)
        assert TOKENS.text.lower() not in colors, (view, colors)
