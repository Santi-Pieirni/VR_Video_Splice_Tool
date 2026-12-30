from typing import NamedTuple

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QDrag, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from theme import SEGMENT_EDGE
from timeline_widget import TimelineWidget
from timestamp_manager import format_time

ROW_HEIGHT = 60


def format_range(start, end, milliseconds=False):
    return f"{format_time(start, milliseconds)} → {format_time(end, milliseconds)}"


def format_length(seconds):
    return f"{seconds:.1f}s" if seconds < 60 else format_time(round(seconds))


def format_size(size):
    return f"{size / 1e9:.1f} GB" if size >= 1e9 else f"{size / 1e6:.0f} MB"


class SegmentRow(NamedTuple):
    """The text shown for one segment. The tooltip has the exact times."""

    times: str
    length: str
    export: str
    tooltip: str

    @classmethod
    def of(cls, start, end):
        return cls(
            format_range(start, end),
            format_length(end - start),
            "",
            f"Selected: {format_range(start, end, True)}",
        )

    def exported_as(self, start, end):
        return self._replace(
            export=f"Exports {format_range(start, end)}",
            tooltip=f"{self.tooltip}\nExports: {format_range(start, end, True)}",
        )

    def exported_with(self, number):
        return self._replace(export=f"Exports as part of segment {number}")


class ReorderableList(QListWidget):
    """A list whose rows can be dragged to a new position.

    It only reports the move. Qt's own row moving would lose the row widgets.
    """

    row_moved = Signal(int, int)  # Old row, new row

    def __init__(self):
        super().__init__()
        self._drop_row = None  # The dragged row would go above this one.
        self.setDragDropMode(QListWidget.InternalMove)
        self.setDropIndicatorShown(False)
        # Keep Space and the arrow keys for the player.
        self.setFocusPolicy(Qt.NoFocus)

    def startDrag(self, _actions):
        # A drag selects the row too, even if it is cancelled.
        self.itemClicked.emit(self.currentItem())
        source = self.currentRow()
        rect = self.visualItemRect(self.currentItem())
        drag = QDrag(self)
        drag.setMimeData(self.mimeData(self.selectedItems()))
        drag.setPixmap(self.viewport().grab(rect))
        drag.setHotSpot(self.viewport().mapFromGlobal(QCursor.pos()) - rect.topLeft())
        dropped = drag.exec(Qt.MoveAction) != Qt.IgnoreAction
        target = self._drop_row
        self._set_drop_row(None)
        if dropped and target is not None:
            target -= target > source
            if target != source:
                self.row_moved.emit(source, target)

    def dragMoveEvent(self, event):
        super().dragMoveEvent(event)
        if event.source() is self:
            self._set_drop_row(self._row_at(event.position().toPoint()))
            event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        super().dragLeaveEvent(event)
        self._set_drop_row(None)

    def dropEvent(self, event):
        self._set_drop_row(self._row_at(event.position().toPoint()))
        event.acceptProposedAction()

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._drop_row is None:
            return
        if self._drop_row < self.count():
            y = self.visualItemRect(self.item(self._drop_row)).top()
        else:
            y = self.visualItemRect(self.item(self.count() - 1)).bottom()
        y = max(1, min(self.viewport().height() - 2, y))
        painter = QPainter(self.viewport())
        painter.fillRect(0, y - 1, self.viewport().width(), 3, QColor(SEGMENT_EDGE))

    def _row_at(self, position):
        index = self.indexAt(position)
        if not index.isValid():
            return self.count()
        return index.row() + (position.y() > self.visualRect(index).center().y())

    def _set_drop_row(self, row):
        self._drop_row = row
        self.viewport().update()


class SegmentListWidget(QWidget):
    """Widget to display and manage video segments"""

    segment_selected = Signal(int)  # Segment index
    segment_activated = Signal(int)  # Segment index, when double-clicked
    segment_moved = Signal(int, int)  # Old index, new index
    segment_deleted = Signal(int)  # Segment index
    all_segments_cleared = Signal()  # All segments cleared

    def __init__(self):
        super().__init__()
        self.segments = []  # A SegmentRow for each segment
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)

        # Header and control buttons
        header_layout = QHBoxLayout()
        header = QLabel("Segments")
        header.setObjectName("segmentsHeader")
        header_layout.addWidget(header)
        header_layout.addStretch(1)

        self.sort_button = QPushButton("Sort")
        self.sort_button.setObjectName("sortSegmentsButton")
        self.sort_button.setToolTip("Put the segments back in time order")
        self.sort_button.setEnabled(False)
        header_layout.addWidget(self.sort_button)

        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("deleteSegmentButton")
        self.delete_button.setEnabled(False)
        self.delete_button.clicked.connect(self.delete_selected_segment)
        header_layout.addWidget(self.delete_button)

        self.clear_button = QPushButton("Clear All")
        self.clear_button.setObjectName("clearSegmentsButton")
        self.clear_button.clicked.connect(self.clear_all_segments)
        header_layout.addWidget(self.clear_button)

        layout.addLayout(header_layout)

        # Segment list
        self.list_widget = ReorderableList()
        self.list_widget.setObjectName("segmentList")
        self.list_widget.itemClicked.connect(self.on_item_clicked)
        self.list_widget.itemDoubleClicked.connect(
            lambda item: self.segment_activated.emit(item.data(Qt.UserRole))
        )
        self.list_widget.row_moved.connect(self.on_row_moved)
        self.list_widget.currentRowChanged.connect(self.on_row_changed)

        # Shown instead of the list while there are no segments
        empty_label = QLabel(
            "No segments yet\n\nPress I where a segment starts\nand O where it ends"
        )
        empty_label.setObjectName("segmentsEmpty")
        empty_label.setAlignment(Qt.AlignCenter)

        self.pages = QStackedWidget()
        self.pages.addWidget(empty_label)
        self.pages.addWidget(self.list_widget)
        layout.addWidget(self.pages)

        # Segment count and total length
        footer_layout = QHBoxLayout()
        self.count_label = QLabel()
        self.count_label.setObjectName("segmentCount")
        self.total_label = QLabel()
        self.total_label.setObjectName("segmentTotal")
        footer_layout.addWidget(self.count_label)
        footer_layout.addStretch(1)
        footer_layout.addWidget(self.total_label)
        layout.addLayout(footer_layout)

    def _clear_segments_internal(self):
        """Internal clear without emitting signal (for programmatic updates)"""
        self.segments = []
        self.update_list()

    def clear_all_segments(self):
        """Clear all segments after confirming (user-initiated, emits signal)"""
        if not self.segments:
            return
        answer = QMessageBox.question(
            self.window(),
            "Clear All Segments",
            f"Delete all {len(self.segments)} segment(s)? This cannot be undone.",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        self._clear_segments_internal()
        self.all_segments_cleared.emit()

    def update_list(self):
        """Update the list widget with current segments"""
        selected = self.list_widget.currentRow()
        self.list_widget.clear()

        for i, row in enumerate(self.segments):
            item = QListWidgetItem()
            item.setData(Qt.UserRole, i)
            item.setToolTip(row.tooltip)
            item.setSizeHint(QSize(0, ROW_HEIGHT))
            self.list_widget.addItem(item)
            self.list_widget.setItemWidget(item, self.build_row(i + 1, row))
        self.pages.setCurrentIndex(1 if self.segments else 0)

        self.select(selected if selected < len(self.segments) else -1)

    def set_total(self, seconds, size=None):
        """Show the total length, with the estimated size in bytes as a tooltip"""
        count = len(self.segments)
        self.count_label.setText(f"{count} segment{'s' * (count != 1)}" * bool(count))
        self.total_label.setText(f"Total {format_length(seconds)}" * bool(count))
        self.total_label.setToolTip(
            f"Estimated file size: about {format_size(size)}" if size else ""
        )

    def build_row(self, number, row):
        """Lay out one segment: number, times over export times, and length"""
        widget = QWidget()
        # Let the list handle clicks, hovering and tooltips.
        widget.setAttribute(Qt.WA_TransparentForMouseEvents)
        layout = QHBoxLayout(widget)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(10)

        labels = {}
        for name, text in (
            ("segmentNumber", str(number)),
            ("segmentTimes", row.times),
            ("segmentExport", row.export),
            ("segmentLength", row.length),
        ):
            labels[name] = QLabel(text)
            labels[name].setObjectName(name)
        labels["segmentNumber"].setMinimumWidth(26)
        labels["segmentNumber"].setFixedHeight(26)
        labels["segmentNumber"].setAlignment(Qt.AlignCenter)

        times_layout = QVBoxLayout()
        times_layout.setSpacing(2)
        times_layout.addWidget(labels["segmentTimes"])
        times_layout.addWidget(labels["segmentExport"])

        layout.addWidget(labels["segmentNumber"])
        layout.addLayout(times_layout, 1)
        layout.addWidget(labels["segmentLength"])
        return widget

    def select(self, index):
        """Highlight a segment, or none for -1"""
        self.list_widget.setCurrentRow(index)

    def on_row_changed(self, row):
        self.delete_button.setEnabled(row >= 0)

    def on_item_clicked(self, item):
        """Handle segment selection"""
        index = item.data(Qt.UserRole)
        self.select(index)
        self.segment_selected.emit(index)

    def on_row_moved(self, source, target):
        """Report the new order, then keep the moved segment selected"""
        self.segment_moved.emit(source, target)
        self.select(target)
        self.segment_selected.emit(target)

    def delete_selected_segment(self):
        """Delete the currently selected segment"""
        current_row = self.list_widget.currentRow()
        if current_row >= 0:
            self.select(-1)
            self.segment_selected.emit(-1)
            self.segment_deleted.emit(current_row)


class TimelinePanel(QWidget):
    """Timeline panel, which also keeps the segment list in sync"""

    segment_deleted = Signal(int)  # Segment index
    segment_selected = Signal(int)  # Segment index, or -1 for none
    segment_resized = Signal(int, float, float)  # Segment index, start, end
    segment_moved = Signal(int, int)  # Old index, new index
    sort_requested = Signal()  # Put the segments in time order
    seek_requested = Signal(float)  # Seconds
    all_segments_cleared = Signal()  # All segments cleared
    drag_started = Signal()  # Timeline drag started
    drag_ended = Signal()  # Timeline drag ended

    def __init__(self):
        super().__init__()
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        self.setLayout(layout)

        # Timeline
        self.timeline = TimelineWidget()
        self.timeline.seek_requested.connect(self.seek_requested)
        self.timeline.drag_started.connect(self.drag_started)
        self.timeline.drag_ended.connect(self.drag_ended)
        self.timeline.segment_resized.connect(self.segment_resized)
        self.timeline.view_changed.connect(self.update_scroll_bar)
        layout.addWidget(self.timeline)

        # Scroll bar, in milliseconds
        self.scroll_bar = QScrollBar(Qt.Horizontal)
        self.scroll_bar.setFocusPolicy(Qt.NoFocus)
        self.scroll_bar.valueChanged.connect(
            lambda value: self.timeline.set_view(value / 1000, self.timeline.view_span)
        )
        layout.addWidget(self.scroll_bar)
        self.update_scroll_bar()

        # Segment list, placed beside the video by the main window
        self.segment_list = SegmentListWidget()
        self.segment_list.segment_deleted.connect(self.segment_deleted)
        self.segment_list.all_segments_cleared.connect(self.all_segments_cleared)
        self.segment_list.segment_moved.connect(self.segment_moved)
        self.segment_list.sort_button.clicked.connect(self.sort_segments)
        self.segment_list.segment_activated.connect(
            lambda index: self.seek_requested.emit(self.timeline.segments[index][0])
        )

        # Keep the selection the same in the timeline and the list
        self.timeline.segment_selected.connect(self.segment_list.select)
        self.timeline.segment_selected.connect(self.segment_selected)
        self.segment_list.segment_selected.connect(self.timeline.set_selected)
        self.segment_list.segment_selected.connect(self.segment_selected)

        layout.setContentsMargins(0, 0, 0, 0)

    def update_scroll_bar(self):
        """Match the scroll bar to the visible part of the timeline"""
        start, span = self.timeline.view_start, self.timeline.view_span
        self.scroll_bar.blockSignals(True)
        self.scroll_bar.setRange(0, round((self.timeline.duration - span) * 1000))
        self.scroll_bar.setPageStep(max(1, round(span * 1000)))
        self.scroll_bar.setSingleStep(max(1, round(span * 100)))
        self.scroll_bar.setValue(round(start * 1000))
        self.scroll_bar.blockSignals(False)
        self.scroll_bar.setEnabled(span < self.timeline.duration)

    def set_segments(self, segments, rows, export_ranges, pending_in_point):
        """Show segments as (start, end) seconds, each with a SegmentRow"""
        self.timeline.set_segments(segments, export_ranges, pending_in_point)
        self.segment_list.segments = list(rows)
        self.segment_list.update_list()
        self.segment_list.sort_button.setEnabled(segments != sorted(segments))

    def sort_segments(self):
        """Request time order, then keep the same segment selected"""
        selected = self.timeline.selected
        segment = self.timeline.segments[selected] if selected >= 0 else None
        self.sort_requested.emit()
        if segment:
            index = self.timeline.segments.index(segment)
            self.segment_list.select(index)
            self.timeline.set_selected(index)

    def clear_selection(self):
        self.timeline.set_selected(-1)
        self.segment_list.select(-1)
