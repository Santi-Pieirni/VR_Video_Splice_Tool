import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "python_app"))

from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from timeline_widget import MARGIN, MIN_SEGMENT, MIN_SPAN, TimelineWidget


class TimelineWidgetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.timeline = TimelineWidget()
        self.timeline.resize(1000 + 2 * MARGIN, 80)
        self.timeline.set_duration(1000.0)
        self.timeline.set_segments([(100.0, 200.0), (500.0, 505.0)], [], None)
        self.resized, self.seeks = [], []
        self.timeline.segment_resized.connect(lambda *args: self.resized.append(args))
        self.timeline.seek_requested.connect(self.seeks.append)

    def drag(self, start, end):
        a, b = (QPoint(round(self.timeline.x_at(t)), 40) for t in (start, end))
        QTest.mousePress(self.timeline, Qt.LeftButton, Qt.NoModifier, a)
        QTest.mouseMove(self.timeline, b)
        QTest.mouseRelease(self.timeline, Qt.LeftButton, Qt.NoModifier, b)

    def wheel(self, seconds, steps, modifiers=Qt.NoModifier):
        point = QPointF(self.timeline.x_at(seconds), 40)
        event = QWheelEvent(
            point, point, QPoint(), QPoint(0, 120 * steps), Qt.NoButton, modifiers,
            Qt.NoScrollPhase, False,
        )  # fmt: skip
        self.timeline.wheelEvent(event)

    def test_dragging_edges_resizes(self):
        self.drag(100, 150)
        self.assertEqual(self.resized[-1], (0, 150.0, 200.0))
        self.drag(200, 300)
        self.assertEqual(self.resized[-1], (0, 150.0, 300.0))
        self.assertEqual(self.seeks[-1], 300.0)

    def test_edges_cannot_cross(self):
        self.drag(100, 400)
        self.assertEqual(self.resized[-1], (0, 200.0 - MIN_SEGMENT, 200.0))

    def test_clicking_seeks_and_selects(self):
        self.drag(150, 150)
        self.assertEqual(
            (self.timeline.selected, self.seeks, self.resized), (0, [150.0], [])
        )
        self.drag(700, 700)
        self.assertEqual(self.timeline.selected, -1)

    def test_narrow_segments_need_zoom_to_resize(self):
        self.assertIsNone(self.timeline.edge_at(self.timeline.x_at(500)))
        self.timeline.set_view(490, 40)
        self.assertEqual(self.timeline.edge_at(self.timeline.x_at(500)), (1, 0))
        self.assertEqual(self.timeline.edge_at(self.timeline.x_at(505)), (1, 1))

    def test_zoom_keeps_time_under_cursor(self):
        x = self.timeline.x_at(400)
        self.wheel(400, 3)
        self.assertAlmostEqual(self.timeline.time_at(x), 400)
        self.assertLess(self.timeline.view_span, 1000)
        self.wheel(400, 100)
        self.assertEqual(self.timeline.view_span, MIN_SPAN)
        self.wheel(400, -100)
        self.assertEqual((self.timeline.view_start, self.timeline.view_span), (0, 1000))

    def test_view_follows_playhead_only_when_it_was_visible(self):
        self.timeline.set_view(0, 100)
        self.timeline.set_position(99)
        self.timeline.set_position(101)
        self.assertAlmostEqual(self.timeline.view_start, 91)
        self.timeline.set_view(600, 100)
        self.timeline.set_position(102)
        self.assertEqual(self.timeline.view_start, 600)

    def test_paints_in_every_state(self):
        self.timeline.set_keyframes([i * 4.0 for i in range(250)])
        self.timeline.set_segments([(100.0, 200.0)], [(98.0, 201.0)], 300.0)
        for span in (1000, 100, 20):
            self.timeline.set_view(90, span)
            self.assertFalse(self.timeline.grab().isNull())
        self.timeline.set_duration(0)
        self.assertFalse(self.timeline.grab().isNull())


if __name__ == "__main__":
    unittest.main()
