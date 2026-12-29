from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollBar,
    QVBoxLayout,
    QWidget,
)
from timeline_widget import TimelineWidget


class SegmentListWidget(QWidget):
    """Widget to display and manage video segments"""

    segment_selected = Signal(int)  # Segment index
    segment_deleted = Signal(int)  # Segment index
    all_segments_cleared = Signal()  # All segments cleared

    def __init__(self):
        super().__init__()
        self.segments = []  # Display text for each segment
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout()
        self.setLayout(layout)

        # Header
        header = QLabel("Segments")
        header.setStyleSheet("font-weight: bold; font-size: 12px;")
        layout.addWidget(header)

        # Segment list
        self.list_widget = QListWidget()
        self.list_widget.setStyleSheet("""
            QListWidget {
                background-color: #2a2a2a;
                border: 1px solid #444;
                color: white;
            }
            QListWidget::item {
                padding: 5px;
                border-bottom: 1px solid #444;
            }
            QListWidget::item:selected {
                background-color: #3a5870;
                color: white;
            }
        """)
        self.list_widget.itemClicked.connect(self.on_item_clicked)
        self.list_widget.currentRowChanged.connect(self.on_row_changed)
        layout.addWidget(self.list_widget)

        # Control buttons
        controls_layout = QHBoxLayout()

        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("deleteSegmentButton")
        self.delete_button.setMinimumWidth(90)
        self.delete_button.setEnabled(False)
        self.delete_button.clicked.connect(self.delete_selected_segment)
        controls_layout.addWidget(self.delete_button)

        self.clear_button = QPushButton("Clear All")
        self.clear_button.setObjectName("clearSegmentsButton")
        self.clear_button.setMinimumWidth(90)
        self.clear_button.clicked.connect(self.clear_all_segments)
        controls_layout.addWidget(self.clear_button)

        layout.addLayout(controls_layout)

        self.setStyleSheet(
            """
            #deleteSegmentButton {
                background-color: #f39c12;
                color: white;
                border: 1px solid #d68910;
                border-radius: 4px;
                padding: 6px 10px;
                font-size: 14px;
                font-weight: bold;
            }
            #deleteSegmentButton:hover {
                background-color: #d68910;
            }
            #deleteSegmentButton:pressed {
                background-color: #b9770e;
            }
            #deleteSegmentButton:disabled {
                background-color: #7f8c8d;
                border-color: #707b7c;
                color: #cfd4d5;
            }

            #clearSegmentsButton {
                background-color: #e74c3c;
                color: white;
                border: 1px solid #c0392b;
                border-radius: 4px;
                padding: 6px 10px;
                font-size: 14px;
                font-weight: bold;
            }
            #clearSegmentsButton:hover {
                background-color: #c0392b;
            }
            #clearSegmentsButton:pressed {
                background-color: #922b21;
            }
            """
        )

    def _clear_segments_internal(self):
        """Internal clear without emitting signal (for programmatic updates)"""
        self.segments = []
        self.update_list()

    def clear_all_segments(self):
        """Clear all segments (user-initiated, emits signal)"""
        self._clear_segments_internal()
        self.all_segments_cleared.emit()

    def update_list(self):
        """Update the list widget with current segments"""
        selected = self.list_widget.currentRow()
        self.list_widget.clear()

        for i, text in enumerate(self.segments):
            item = QListWidgetItem(text)
            item.setData(Qt.UserRole, i)
            self.list_widget.addItem(item)

        self.select(selected if selected < len(self.segments) else -1)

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

    def delete_selected_segment(self):
        """Delete the currently selected segment"""
        current_row = self.list_widget.currentRow()
        if current_row >= 0:
            self.select(-1)
            self.segment_selected.emit(-1)
            self.segment_deleted.emit(current_row)


class TimelinePanel(QWidget):
    """Combined timeline and segment list panel"""

    segment_deleted = Signal(int)  # Segment index
    segment_selected = Signal(int)  # Segment index, or -1 for none
    segment_resized = Signal(int, float, float)  # Segment index, start, end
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
        self.scroll_bar.setStyleSheet(
            """
            QScrollBar:horizontal {
                background-color: #2a2a2a;
                border: 1px solid #444;
                border-radius: 6px;
                height: 14px;
            }
            QScrollBar::handle:horizontal {
                background-color: #697586;
                border-radius: 4px;
                margin: 2px;
                min-width: 30px;
            }
            QScrollBar::handle:horizontal:hover {
                background-color: #8a97a8;
            }
            QScrollBar::handle:horizontal:disabled {
                background-color: #3c3c3c;
            }
            QScrollBar::add-line:horizontal,
            QScrollBar::sub-line:horizontal {
                width: 0;
            }
            QScrollBar::add-page:horizontal,
            QScrollBar::sub-page:horizontal {
                background: none;
            }
            """
        )
        self.scroll_bar.valueChanged.connect(
            lambda value: self.timeline.set_view(value / 1000, self.timeline.view_span)
        )
        layout.addWidget(self.scroll_bar)
        self.update_scroll_bar()

        # Shortcuts info
        shortcuts_label = QLabel(
            "Space=Play/Pause   I=In Point   O=Out Point   ,/.=Step Frame   "
            "E=Switch Eye   V=Flat/Raw   R=Reset View   Drag video=Look   Wheel=Zoom\n"
            "Timeline: Wheel=Zoom   Shift+Wheel=Scroll   Drag segment edges=Adjust   "
            "Green bar=What will be exported"
        )
        shortcuts_label.setStyleSheet("color: white; font-size: 10px;")
        layout.addWidget(shortcuts_label)

        # Segment list
        self.segment_list = SegmentListWidget()
        self.segment_list.segment_deleted.connect(self.segment_deleted)
        self.segment_list.all_segments_cleared.connect(self.all_segments_cleared)
        layout.addWidget(self.segment_list)

        # Keep the selection the same in the timeline and the list
        self.timeline.segment_selected.connect(self.segment_list.select)
        self.timeline.segment_selected.connect(self.segment_selected)
        self.segment_list.segment_selected.connect(self.timeline.set_selected)
        self.segment_list.segment_selected.connect(self.segment_selected)

        layout.setContentsMargins(10, 0, 10, 10)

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

    def set_segments(self, segments, descriptions, export_ranges, pending_in_point):
        """Show segments as (start, end) seconds, each with a line of text"""
        self.timeline.set_segments(segments, export_ranges, pending_in_point)
        self.segment_list.segments = list(descriptions)
        self.segment_list.update_list()

    def clear_selection(self):
        self.timeline.set_selected(-1)
        self.segment_list.select(-1)
