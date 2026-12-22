"""Print the colors inside the selected entry of the program's lists, as JSON.

Run as its own process: Windows 11's native style only shows itself on Qt's real ``windows``
platform, while the test run uses ``offscreen``. Nothing appears on the screen.
"""

from __future__ import annotations

import json

from PySide6.QtCore import QRect, Qt
from PySide6.QtWidgets import QAbstractItemView, QApplication, QTableWidget, QTableWidgetItem

from quiz_reporter.ui.help_dialog import HelpDialog
from quiz_reporter.ui.quiz_list_page import QuizListPage
from quiz_reporter.ui.theme import apply_theme

GLYPHS = "■■■"  # solid blocks, so the text color itself is in the picture


def _colors(view: QAbstractItemView, area: QRect) -> list[str]:
    image = view.viewport().grab().toImage()
    ratio = image.devicePixelRatio()
    area = area.adjusted(6, 6, -6, -6)
    return sorted(
        {
            image.pixelColor(x, y).name()
            for x in range(round(area.left() * ratio), round(area.right() * ratio))
            for y in range(round(area.top() * ratio), round(area.bottom() * ratio))
        }
    )


def _fill(table: QTableWidget) -> None:
    table.setRowCount(2)
    for row in range(2):
        for column in range(table.columnCount()):
            table.setItem(row, column, QTableWidgetItem(GLYPHS))


def main() -> None:
    app = QApplication([])
    apply_theme(app)
    found = {}

    page = QuizListPage()
    page.table.blockSignals(True)  # the page would look up real quizzes for these rows
    _fill(page.table)
    page.table.setVisible(True)
    page.resize(800, 500)
    page.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    page.show()
    page.table.selectRow(0)
    app.processEvents()
    found["table"] = _colors(page.table, page.table.visualItemRect(page.table.item(0, 1)))

    dialog = HelpDialog()
    dialog.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    dialog.show()
    dialog.toc.blockSignals(True)
    entry = dialog.toc.item(0)
    entry.setText(GLYPHS)
    dialog.toc.setCurrentRow(0)
    app.processEvents()
    found["list"] = _colors(dialog.toc, dialog.toc.visualItemRect(entry))

    print(json.dumps({"platform": app.platformName(), "colors": found}))


if __name__ == "__main__":
    main()
