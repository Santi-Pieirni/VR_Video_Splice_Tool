import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python_app"))

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QDrag, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from timeline import SegmentRow, TimelinePanel
from timestamp_manager import TimestampManager

SEGMENTS = [(10.0, 20.0), (30.0, 40.0), (50.0, 60.0), (5.0, 8.0)]


class SegmentListTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.manager = TimestampManager()
        self.panel = TimelinePanel()
        self.panel.timeline.set_duration(100.0)
        self.manager.segments_changed.connect(self.refresh)
        self.panel.segment_moved.connect(self.manager.move_segment)
        self.manager.restore(SEGMENTS)
        self.list = self.panel.segment_list.list_widget
        self.panel.segment_list.resize(340, 500)
        self.panel.segment_list.show()
        self.app.processEvents()
        self.addCleanup(self.panel.segment_list.close)

    def refresh(self):
        times = self.times()
        rows = [SegmentRow.of(*pair) for pair in times]
        self.panel.set_segments(times, rows, [], None)

    def times(self):
        return [(s.start, s.end) for s in self.manager.segments]

    def point(self, row, offset=0):
        """A point in the list, offset pixels below the middle of a row."""
        rect = self.list.visualItemRect(self.list.item(row))
        return rect.center() + QPoint(0, offset)

    def drag(self, source, end):
        """Drag a row to a point. Off screen, Qt does not deliver the drop itself."""
        target = self.list

        class FakeDrag(QDrag):
            def exec(self, _actions):
                target.dropEvent(
                    QDropEvent(
                        QPointF(end),
                        Qt.MoveAction,
                        self.mimeData(),
                        Qt.LeftButton,
                        Qt.NoModifier,
                    )
                )
                return Qt.MoveAction

        self.list.setCurrentRow(source)
        with mock.patch("timeline.QDrag", FakeDrag):
            self.list.startDrag(Qt.MoveAction)

    def test_dragging_changes_the_order(self):
        a, b, c, d = SEGMENTS
        for source, target, offset, expected in (
            (3, 2, -15, [a, b, d, c]),
            (0, 3, 15, [b, c, d, a]),
            (3, 0, -15, [d, a, b, c]),
            (1, 1, 15, [a, b, c, d]),
        ):
            with self.subTest(source=source, target=target):
                self.manager.restore(SEGMENTS)
                self.drag(source, self.point(target, offset))
                self.assertEqual(self.times(), expected)
                moved = expected.index(SEGMENTS[source])
                self.assertEqual(self.list.currentRow(), moved)
                self.assertEqual(self.panel.timeline.selected, moved)

    def test_sort_restores_time_order_and_keeps_the_selection(self):
        self.panel.sort_requested.connect(self.manager.sort_segments)
        button = self.panel.segment_list.sort_button
        self.assertTrue(button.isEnabled())
        self.list.itemClicked.emit(self.list.item(3))
        button.click()
        self.assertEqual(self.times(), sorted(SEGMENTS))
        self.assertEqual((self.list.currentRow(), self.panel.timeline.selected), (0, 0))
        self.assertFalse(button.isEnabled())

    def test_double_click_seeks_to_the_start(self):
        seeks = []
        self.panel.seek_requested.connect(seeks.append)
        position = self.list.visualItemRect(self.list.item(2)).center()
        viewport = self.list.viewport()
        QTest.mouseClick(viewport, Qt.LeftButton, Qt.NoModifier, position)
        self.assertEqual(seeks, [])
        QTest.mouseDClick(viewport, Qt.LeftButton, Qt.NoModifier, position)
        self.assertEqual(seeks, [50.0])


if __name__ == "__main__":
    unittest.main()
