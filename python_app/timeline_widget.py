"""Zoomable timeline with keyframe marks and segments that can be resized."""

from bisect import bisect_left, bisect_right

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QLabel, QWidget
from theme import (
    ACCENT,
    BORDER,
    EXPORTED,
    IN_POINT,
    MUTED,
    PANEL,
    PLAYHEAD,
    SEGMENT_EDGE,
    TRACK,
)
from timestamp_manager import format_time

MARGIN = 10
TRACK_TOP, TRACK_HEIGHT = 28, 34
EXPORT_TOP, EXPORT_HEIGHT = TRACK_TOP + TRACK_HEIGHT + 4, 6
EDGE_REACH = 6  # Pixels either side of an edge that grab it.
MIN_GRAB_WIDTH = 16  # Narrower segments must be zoomed in before resizing.
MIN_KEYFRAME_GAP = 6
MIN_LABEL_GAP = 80
MIN_SPAN = 20.0  # Seconds shown at full zoom.
MIN_SEGMENT = 0.1
TICK_INTERVALS = [1, 2, 5, 10, 30, 60, 120, 300, 600, 1800, 3600, 7200]


def translucent(colour, alpha):
    colour = QColor(colour)
    colour.setAlpha(alpha)
    return colour


class TimelineWidget(QWidget):
    """Draws the timeline. All times are in seconds."""

    seek_requested = Signal(float)
    drag_started = Signal()
    drag_ended = Signal()
    segment_selected = Signal(int)
    segment_resized = Signal(int, float, float)  # index, start, end
    view_changed = Signal()

    def __init__(self):
        super().__init__()
        self.duration = 0.0
        self.position = 0.0
        self.pending_in_point = None
        self.segments = []
        self.export_ranges = []
        self.keyframes = []
        self.selected = -1
        self.view_start = 0.0
        self.view_span = 0.0

        self._dragging = False
        self._edge = None  # (segment index, 0 for start or 1 for end)
        self._edge_offset = 0.0
        self._pending_seek = None

        self.setFixedHeight(EXPORT_TOP + EXPORT_HEIGHT + 8)
        self.setMouseTracking(True)

        self.drag_label = QLabel(self)
        self.drag_label.setObjectName("dragLabel")
        self.drag_label.hide()

        # Limits how often dragging seeks, so the decoder can keep up.
        self._seek_timer = QTimer(self)
        self._seek_timer.setSingleShot(True)
        self._seek_timer.setInterval(50)
        self._seek_timer.timeout.connect(self._send_seek)

    # State

    def set_duration(self, duration):
        self.duration = duration
        self.set_view(0.0, duration)

    def set_segments(self, segments, export_ranges, pending_in_point):
        self.segments = list(segments)
        self.export_ranges = list(export_ranges)
        self.pending_in_point = pending_in_point
        if self.selected >= len(self.segments):
            self.selected = -1
        self.update()

    def set_pending_in_point(self, seconds):
        self.pending_in_point = seconds
        self.update()

    def set_keyframes(self, keyframes):
        self.keyframes = list(keyframes)
        self.update()

    def set_position(self, seconds):
        was_visible = self._is_visible(self.position)
        self.position = seconds
        # Follow the playhead, unless the user scrolled away from it.
        if was_visible and not self._dragging and not self._is_visible(seconds):
            self.set_view(seconds - self.view_span * 0.1, self.view_span)
        self.update()

    def set_selected(self, index):
        """Highlight a segment and scroll to it if it is out of view."""
        self.selected = index
        if 0 <= index < len(self.segments):
            start, end = self.segments[index]
            if end < self.view_start or start > self.view_start + self.view_span:
                self.set_view(start - self.view_span * 0.1, self.view_span)
        self.update()

    # View

    def set_view(self, start, span):
        span = max(min(MIN_SPAN, self.duration), min(self.duration, span))
        self.view_start = max(0.0, min(self.duration - span, start))
        self.view_span = span
        self.view_changed.emit()
        self.update()

    def _is_visible(self, seconds):
        return self.view_start <= seconds <= self.view_start + self.view_span

    def _track_width(self):
        return max(1, self.width() - 2 * MARGIN)

    def x_at(self, seconds):
        if not self.view_span:
            return float(MARGIN)
        offset = (seconds - self.view_start) / self.view_span
        return MARGIN + self._track_width() * offset

    def time_at(self, x):
        offset = (x - MARGIN) / self._track_width()
        return max(0.0, min(self.duration, self.view_start + offset * self.view_span))

    # Mouse

    def edge_at(self, x):
        """Return the segment edge under x as (index, 0 or 1), or None."""
        best = None
        for index, segment in enumerate(self.segments):
            left, right = self.x_at(segment[0]), self.x_at(segment[1])
            if right - left < MIN_GRAB_WIDTH:
                continue
            for side, edge_x in enumerate((left, right)):
                distance = abs(x - edge_x)
                rank = (index != self.selected, distance)
                if distance <= EDGE_REACH and (best is None or rank < best[0]):
                    best = (rank, (index, side))
        return best and best[1]

    def segment_at(self, seconds):
        for index in reversed(range(len(self.segments))):
            start, end = self.segments[index]
            if start <= seconds < end:
                return index
        return -1

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton or not self.duration:
            return
        x = event.position().x()
        seconds = self.time_at(x)
        self._edge = self.edge_at(x)
        self._dragging = True
        self.drag_started.emit()
        if self._edge:
            index, side = self._edge
            seconds = self.segments[index][side]
            self._edge_offset = self.x_at(seconds) - x
        else:
            index = self.segment_at(seconds)
        if index != self.selected:
            self.selected = index
            self.segment_selected.emit(index)
        self._drag_to(seconds)

    def mouseMoveEvent(self, event):
        x = event.position().x()
        if not self._dragging:
            self.setCursor(Qt.SizeHorCursor if self.edge_at(x) else Qt.ArrowCursor)
            return
        if not self._edge:
            self._drag_to(self.time_at(x))
            return
        index, side = self._edge
        seconds = self.time_at(x + self._edge_offset)
        start, end = self.segments[index]
        if side == 0:
            start = seconds = min(seconds, end - MIN_SEGMENT)
        else:
            end = seconds = max(seconds, start + MIN_SEGMENT)
        self.segments[index] = (start, end)
        self._drag_to(seconds)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or not self._dragging:
            return
        self._dragging = False
        self.drag_label.hide()
        self._seek_timer.stop()
        self._send_seek()
        self.drag_ended.emit()
        if self._edge:
            index = self._edge[0]
            self._edge = None
            self.segment_resized.emit(index, *self.segments[index])
        self.update()

    def wheelEvent(self, event):
        if not self.duration:
            return
        delta = event.angleDelta()
        if delta.x() or event.modifiers() & Qt.ShiftModifier:
            steps = (delta.x() or delta.y()) / 120
            self.set_view(
                self.view_start - steps * self.view_span * 0.1, self.view_span
            )
        else:
            x = event.position().x()
            anchor = self.time_at(x)
            span = max(
                MIN_SPAN, min(self.duration, self.view_span * 0.8 ** (delta.y() / 120))
            )
            offset = (x - MARGIN) / self._track_width()
            self.set_view(anchor - offset * span, span)
        event.accept()

    def _drag_to(self, seconds):
        self._pending_seek = seconds
        if not self._seek_timer.isActive():
            self._seek_timer.start()
        self.drag_label.setText(format_time(seconds, milliseconds=True))
        self.drag_label.adjustSize()
        x = int(self.x_at(seconds)) - self.drag_label.width() // 2
        self.drag_label.move(max(0, min(self.width() - self.drag_label.width(), x)), 4)
        self.drag_label.show()
        self.update()

    def _send_seek(self):
        if self._pending_seek is not None:
            seconds, self._pending_seek = self._pending_seek, None
            self.seek_requested.emit(seconds)

    # Drawing

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        outer = QPainterPath()
        outer.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
        painter.fillPath(outer, QColor(PANEL))
        painter.setClipPath(outer)

        track = QRectF(MARGIN, TRACK_TOP, self._track_width(), TRACK_HEIGHT)
        painter.fillRect(track, QColor(TRACK))
        if self.duration:
            self._draw_times(painter)
            self._draw_segments(painter)
            self._draw_keyframes(painter)
            self._draw_markers(painter)

        painter.setClipping(False)
        painter.setPen(QPen(QColor(BORDER), 1))
        painter.drawPath(outer)

    def _draw_times(self, painter):
        pixels_per_second = self._track_width() / self.view_span
        interval = next(
            (i for i in TICK_INTERVALS if i * pixels_per_second >= MIN_LABEL_GAP),
            TICK_INTERVALS[-1],
        )
        painter.setFont(QFont("Arial", 8))
        painter.setPen(QPen(QColor(MUTED), 1))
        tick = int(self.view_start // interval) * interval
        while tick <= self.view_start + self.view_span:
            if tick >= self.view_start:
                x = self.x_at(tick)
                painter.drawLine(QPointF(x, TRACK_TOP - 5), QPointF(x, TRACK_TOP))
                painter.drawText(QPointF(x + 3, TRACK_TOP - 6), format_time(tick))
            tick += interval

    def _draw_segments(self, painter):
        for index, (start, end) in enumerate(self.segments):
            left, right = self.x_at(start), self.x_at(end)
            block = QRectF(left, TRACK_TOP, max(2.0, right - left), TRACK_HEIGHT)
            is_selected = index == self.selected
            painter.fillRect(block, translucent(ACCENT, 220 if is_selected else 130))
            painter.setPen(QPen(QColor("white" if is_selected else SEGMENT_EDGE), 2))
            for x in (block.left(), block.right()):
                painter.drawLine(
                    QPointF(x, TRACK_TOP), QPointF(x, TRACK_TOP + TRACK_HEIGHT)
                )
            if block.width() >= MIN_GRAB_WIDTH:
                painter.setPen(QColor("white"))
                visible = block.intersected(QRectF(self.rect()))
                painter.drawText(visible, Qt.AlignCenter, str(index + 1))
        for start, end in self.export_ranges:
            left, right = self.x_at(start), self.x_at(end)
            painter.fillRect(
                QRectF(left, EXPORT_TOP, max(2.0, right - left), EXPORT_HEIGHT),
                QColor(EXPORTED),
            )

    def _draw_keyframes(self, painter):
        first = bisect_left(self.keyframes, self.view_start)
        last = bisect_right(self.keyframes, self.view_start + self.view_span)
        if (last - first) * MIN_KEYFRAME_GAP > self._track_width():
            return
        painter.setPen(QPen(QColor(255, 255, 255, 110), 1))
        bottom = TRACK_TOP + TRACK_HEIGHT
        for seconds in self.keyframes[first:last]:
            x = self.x_at(seconds)
            painter.drawLine(QPointF(x, bottom - 9), QPointF(x, bottom))

    def _draw_markers(self, painter):
        if self.pending_in_point is not None:
            x = self.x_at(self.pending_in_point)
            painter.setPen(QPen(QColor(IN_POINT), 2))
            painter.setBrush(translucent(IN_POINT, 100))
            painter.drawPolygon(
                QPolygonF(
                    [
                        QPointF(x, TRACK_TOP),
                        QPointF(x - 7, TRACK_TOP - 10),
                        QPointF(x + 7, TRACK_TOP - 10),
                    ]
                )
            )
            painter.setBrush(Qt.NoBrush)
        x = self.x_at(self.position)
        painter.setPen(QPen(QColor(PLAYHEAD), 2))
        painter.drawLine(
            QPointF(x, TRACK_TOP - 5), QPointF(x, EXPORT_TOP + EXPORT_HEIGHT)
        )
