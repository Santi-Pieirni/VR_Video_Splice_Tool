from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)


class ResizeHandle(QFrame):
    """Custom resize handle for vertical resizing"""

    def __init__(self, parent_widget):
        super().__init__()
        self.parent_widget = parent_widget
        self.setFrameShape(QFrame.HLine)
        self.setStyleSheet("background-color: #555; min-height: 8px; max-height: 8px;")
        self.setCursor(Qt.SizeVerCursor)  # Set the resize cursor properly
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        self.resizing = False
        self.resize_start_y = 0
        self.resize_start_height = 0

    def mousePressEvent(self, event):
        """Handle mouse press on resize handle"""
        if event.button() == Qt.LeftButton:
            self.resizing = True
            self.resize_start_y = event.globalPosition().toPoint().y()
            self.resize_start_height = self.parent_widget.height()
            event.accept()
        else:
            event.ignore()

    def mouseMoveEvent(self, event):
        """Handle mouse move during resizing"""
        if self.resizing:
            delta = event.globalPosition().toPoint().y() - self.resize_start_y
            new_height = self.resize_start_height + delta
            # Set minimum height to 200px
            new_height = max(200, new_height)
            self.parent_widget.setFixedHeight(new_height)
            event.accept()
        else:
            event.ignore()

    def mouseReleaseEvent(self, event):
        """Handle mouse release to stop resizing"""
        if event.button() == Qt.LeftButton:
            self.resizing = False
            event.accept()
        else:
            event.ignore()


from preview_widget import PreviewWidget
from timestamp_manager import TimestampManager, format_time


class VideoPlayer(QWidget):
    position_changed = Signal(float)  # Current position in seconds
    duration_changed = Signal(float)  # Video length in seconds
    load_failed = Signal(str)

    def __init__(self):
        super().__init__()

        # Initialize components
        self.preview = PreviewWidget()
        self.timestamp_manager = TimestampManager()

        self.init_ui()

        self.preview.position_changed.connect(self.on_position_changed)
        self.preview.duration_changed.connect(self.on_duration_changed)
        self.preview.playing_changed.connect(self.on_playing_changed)
        self.preview.load_failed.connect(self.load_failed)
        self.preview.clicked.connect(self.grab_focus)

    def init_ui(self):
        layout = QVBoxLayout()
        layout.setContentsMargins(11, 11, 11, 0)
        self.setLayout(layout)

        # Make this widget focusable to receive keyboard events
        self.setFocusPolicy(Qt.StrongFocus)

        # Video widget container (holds video + resize handle)
        self.video_container = QWidget()
        self.video_container.setStyleSheet("background-color: #000; min-height: 600px;")
        self.video_container.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        video_container_layout = QVBoxLayout()
        video_container_layout.setContentsMargins(0, 0, 0, 0)
        video_container_layout.setSpacing(0)
        self.video_container.setLayout(video_container_layout)

        video_container_layout.addWidget(self.preview, 1)

        # Add vertical resize handle on bottom edge
        self.resize_handle = ResizeHandle(self.video_container)
        video_container_layout.addWidget(self.resize_handle)

        layout.addWidget(self.video_container)

        # Controls
        controls_layout = QHBoxLayout()

        # Jump back 15 seconds (left)
        self.jump_back_15_button = QPushButton("-15s")
        self.jump_back_15_button.setObjectName("jumpButton")
        self.jump_back_15_button.setMinimumWidth(155)
        self.jump_back_15_button.clicked.connect(self.jump_back_15)
        controls_layout.addWidget(self.jump_back_15_button)

        # Jump back 5 seconds
        self.jump_back_5_button = QPushButton("-5s")
        self.jump_back_5_button.setObjectName("jumpButton")
        self.jump_back_5_button.setMinimumWidth(155)
        self.jump_back_5_button.clicked.connect(self.jump_back_5)
        controls_layout.addWidget(self.jump_back_5_button)

        # Play/Pause button (center)
        self.play_button = QPushButton("Play")
        self.play_button.setObjectName("playButton")
        self.play_button.setToolTip("Play / Pause (Space)")
        self.play_button.setMinimumWidth(170)
        self.play_button.clicked.connect(self.toggle_playback)
        controls_layout.addWidget(self.play_button)

        # Stop button (center)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setObjectName("stopButton")
        self.stop_button.setToolTip("Stop playback")
        self.stop_button.setMinimumWidth(170)
        self.stop_button.clicked.connect(self.stop_playback)
        controls_layout.addWidget(self.stop_button)

        # Jump forward 5 seconds
        self.jump_forward_5_button = QPushButton("+5s")
        self.jump_forward_5_button.setObjectName("jumpButton")
        self.jump_forward_5_button.setMinimumWidth(155)
        self.jump_forward_5_button.clicked.connect(self.jump_forward_5)
        controls_layout.addWidget(self.jump_forward_5_button)

        # Jump forward 15 seconds (right)
        self.jump_forward_15_button = QPushButton("+15s")
        self.jump_forward_15_button.setObjectName("jumpButton")
        self.jump_forward_15_button.setMinimumWidth(155)
        self.jump_forward_15_button.clicked.connect(self.jump_forward_15)
        controls_layout.addWidget(self.jump_forward_15_button)

        # Current and total time
        time_container_wrapper = QHBoxLayout()

        self.time_container = QWidget()
        self.time_container.setObjectName("timeContainer")
        time_container_layout = QHBoxLayout()
        time_container_layout.setContentsMargins(10, 6, 10, 6)
        time_container_layout.setSpacing(0)
        self.time_container.setLayout(time_container_layout)

        self.time_label = QLabel("00:00:00 / 00:00:00")
        self.time_label.setObjectName("timeLabel")
        time_container_layout.addWidget(
            self.time_label,
            alignment=Qt.AlignLeft,
        )

        time_container_wrapper.addWidget(self.time_container)
        time_container_wrapper.addStretch()

        # Row 2: time label followed by centered playback buttons
        control_row = QHBoxLayout()
        control_row.addWidget(self.time_container)
        control_row.addStretch(1)
        control_row.addLayout(controls_layout)
        control_row.addStretch(1)

        layout.addLayout(control_row)

        # Frame stepping and view controls
        view_row = QHBoxLayout()
        view_row.addStretch(1)
        for text, tooltip, action in (
            ("◀ Frame", "Previous frame (,)", lambda: self.preview.step(False)),
            ("Frame ▶", "Next frame (.)", lambda: self.preview.step(True)),
            ("Switch Eye", "Show the other eye (E)", self.preview.toggle_eye),
            (
                "Flat / Raw",
                "Flattened view or raw frame (V)",
                self.preview.toggle_flattened,
            ),
            ("Reset View", "Centre the view (R)", self.preview.reset_view),
        ):
            button = QPushButton(text)
            button.setObjectName("viewButton")
            button.setToolTip(tooltip)
            button.clicked.connect(lambda _checked=False, run=action: run())
            view_row.addWidget(button)
        view_row.addStretch(1)
        layout.addLayout(view_row)

        # Keep Space and the arrow keys for the player, not the last clicked button.
        for button in self.findChildren(QPushButton):
            button.setFocusPolicy(Qt.NoFocus)

        # Button color theming: green tinted play, red tinted stop, with hover/pressed states
        # Use object names so only these buttons are affected.
        self.setStyleSheet(
            """
            #playButton {
                background-color: #2ecc71;
                color: white;
                border: 1px solid #27ae60;
                border-radius: 4px;
                padding: 6px 10px;
            }
            #playButton:hover {
                background-color: #27ae60;
            }
            #playButton:pressed {
                background-color: #1e8449;
            }

            #stopButton {
                background-color: #e74c3c;
                color: white;
                border: 1px solid #c0392b;
                border-radius: 4px;
                padding: 6px 10px;
            }
            #stopButton:hover {
                background-color: #c0392b;
            }
            #stopButton:pressed {
                background-color: #922b21;
            }

            #jumpButton {
                background-color: #5dade2;
                color: white;
                border: 1px solid #3498db;
                border-radius: 4px;
                padding: 6px 10px;
            }
            #jumpButton:hover {
                background-color: #3498db;
            }
            #jumpButton:pressed {
                background-color: #2874a6;
            }

            #viewButton {
                background-color: #1f1f1f;
                color: white;
                border: 1px solid #d6e0e8;
                border-radius: 4px;
                padding: 4px 12px;
            }
            #viewButton:hover {
                background-color: #3a5870;
            }
            #viewButton:pressed {
                background-color: #506d84;
            }

            #timeContainer {
                background-color: #3a3a3a;
                border: 1px solid #555;
                border-radius: 6px;
                border-color: #FFD700;
            }
            #timeLabel {
                color: white;
                font-size: 14px;
                font-weight: bold;
                padding-left: 6px;
                padding-right: 6px;
            }

            #jumpButton,
            #playButton,
            #stopButton {
                color: white;
                font-size: 14px;
                font-weight: bold;
            }
            """
        )

    @property
    def duration(self):
        """Video length in seconds, or 0 until it is known"""
        return self.preview.duration

    @property
    def is_playing(self):
        return self.preview.is_playing

    def load_video(self, file_path):
        """Load a video file, paused on its first frame"""
        self.preview.load(file_path)

    def toggle_playback(self):
        """Toggle between play and pause"""
        if self.is_playing:
            self.pause_playback()
        else:
            self.start_playback()

    def start_playback(self):
        """Start video playback"""
        self.preview.play()

    def pause_playback(self):
        """Pause video playback"""
        self.preview.pause()

    def stop_playback(self):
        """Pause and return to the beginning"""
        self.preview.pause()
        self.preview.seek(0)

    def seek_to_time(self, seconds, exact=True):
        """Seek to a time in seconds; inexact seeks are faster"""
        self.preview.seek(seconds, exact)

    def on_playing_changed(self, playing):
        self.play_button.setText("Pause" if playing else "Play")

    def on_position_changed(self, seconds):
        self.update_time_display()
        self.position_changed.emit(seconds)

    def on_duration_changed(self, seconds):
        self.update_time_display()
        self.duration_changed.emit(seconds)

    def update_time_display(self):
        """Update the time display label"""
        self.time_label.setText(
            f"{format_time(self.preview.position, True)} / {format_time(self.duration)}"
        )

    def keyPressEvent(self, event):
        """Handle keyboard shortcuts"""
        if event.key() == Qt.Key_Space:
            self.toggle_playback()
        elif event.key() == Qt.Key_I:
            self.set_in_point()
        elif event.key() == Qt.Key_O:
            self.set_out_point()
        elif event.key() == Qt.Key_Left:
            self.jump_back_15()
        elif event.key() == Qt.Key_Right:
            self.jump_forward_15()
        elif event.key() == Qt.Key_Comma:
            self.preview.step(False)
        elif event.key() == Qt.Key_Period:
            self.preview.step(True)
        elif event.key() == Qt.Key_E:
            self.preview.toggle_eye()
        elif event.key() == Qt.Key_V:
            self.preview.toggle_flattened()
        elif event.key() == Qt.Key_R:
            self.preview.reset_view()
        else:
            super().keyPressEvent(event)

    def jump_by_seconds(self, seconds):
        """Jump relative to the current position"""
        self.preview.seek(self.preview.position + seconds)

    def jump_back_15(self):
        self.jump_by_seconds(-15)

    def jump_forward_15(self):
        self.jump_by_seconds(15)

    def jump_back_5(self):
        self.jump_by_seconds(-5)

    def jump_forward_5(self):
        self.jump_by_seconds(5)

    def set_in_point(self):
        """Set in point at current position"""
        self.timestamp_manager.set_in_point(self.preview.position)

    def set_out_point(self):
        """Set out point at current position"""
        self.timestamp_manager.set_out_point(self.preview.position)

    def cleanup(self):
        """Clean up resources"""
        self.preview.cleanup()

    def grab_focus(self):
        """Grab keyboard focus for I/O key events"""
        self.setFocus()
