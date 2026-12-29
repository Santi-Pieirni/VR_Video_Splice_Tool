import sys
import threading
from pathlib import Path

from export_worker import ExportWorker
from media_index import MediaIndex
from PySide6.QtCore import QFileInfo, Qt, QThread, Signal
from PySide6.QtGui import QSurfaceFormat
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from segment_store import load_segments, save_segments, set_aside, store_path
from splice_engine import SpliceError, plan_export
from timeline import TimelinePanel
from timestamp_manager import format_time
from video_player import VideoPlayer

WINDOW_WIDTH, WINDOW_HEIGHT = 1760, 1120
MAX_SCREEN_SHARE = 0.9  # Smaller screens get a smaller window.
SIDEBAR_WIDTH = 340

SHORTCUTS = """
<h3>Playback</h3>
<table cellpadding="3">
<tr><td><b>Space</b></td><td>Play / Pause</td></tr>
<tr><td><b>Left / Right</b></td><td>Jump 10 seconds</td></tr>
<tr><td><b>, / .</b></td><td>Previous / next frame</td></tr>
<tr><td><b>I / O</b></td><td>Set in / out point</td></tr>
</table>
<h3>View</h3>
<table cellpadding="3">
<tr><td><b>Drag video</b></td><td>Look around</td></tr>
<tr><td><b>Wheel</b></td><td>Zoom</td></tr>
<tr><td><b>E</b></td><td>Switch eye</td></tr>
<tr><td><b>V</b></td><td>Flat / Raw</td></tr>
<tr><td><b>R</b></td><td>Reset view</td></tr>
</table>
<h3>Timeline</h3>
<table cellpadding="3">
<tr><td><b>Wheel</b></td><td>Zoom</td></tr>
<tr><td><b>Shift + Wheel</b></td><td>Scroll</td></tr>
<tr><td><b>Drag segment edges</b></td><td>Adjust</td></tr>
<tr><td><b>Green bar</b></td><td>What will be exported</td></tr>
</table>
"""


class VRSplicerApp(QMainWindow):
    index_loaded = Signal(str, object, str)  # path, MediaIndex or None, error

    def __init__(self):
        super().__init__()
        self.setWindowTitle("VR Video Splicer")
        screen = QApplication.primaryScreen().availableGeometry()
        width = min(WINDOW_WIDTH, int(screen.width() * MAX_SCREEN_SHARE))
        height = min(WINDOW_HEIGHT, int(screen.height() * MAX_SCREEN_SHARE))
        self.resize(width, height)
        self.move(
            screen.x() + (screen.width() - width) // 2,
            screen.y() + (screen.height() - height) // 2,
        )

        self.current_video = None
        self.media_index = None
        self.saved_segments = []
        self.ready_message = "Ready"
        self.export_plan = []
        self.export_thread = None
        self.export_worker = None
        self.was_playing_before_drag = False
        self.is_dragging = False
        self.drag_position = None

        self.init_ui()

    def init_ui(self):
        central_widget = QWidget()
        self.setCentralWidget(central_widget)

        layout = QVBoxLayout()
        central_widget.setLayout(layout)

        # Video player
        self.video_player = VideoPlayer()
        self.timestamp_manager = self.video_player.timestamp_manager

        # Timeline panel
        self.timeline_panel = TimelinePanel()
        self.timeline_panel.segment_selected.connect(self.on_segment_selected)
        self.timeline_panel.segment_deleted.connect(self.on_segment_deleted)
        self.timeline_panel.seek_requested.connect(self.on_timeline_seek)
        self.timeline_panel.segment_resized.connect(
            self.timestamp_manager.resize_segment
        )
        self.timeline_panel.all_segments_cleared.connect(self.on_all_segments_cleared)
        self.timeline_panel.drag_started.connect(self.on_drag_started)
        self.timeline_panel.drag_ended.connect(self.on_drag_ended)

        # Video beside the segment list, with a draggable divider
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.video_player)
        self.splitter.addWidget(self.timeline_panel.segment_list)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(10)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([self.width() - SIDEBAR_WIDTH, SIDEBAR_WIDTH])
        self.splitter.setStyleSheet(
            """
            QSplitter::handle {
                background-color: #466480;
                border-radius: 2px;
                margin: 0 3px;
            }
            QSplitter::handle:hover {
                background-color: #8a97a8;
            }
            """
        )
        layout.addWidget(self.splitter, 1)
        layout.addWidget(self.timeline_panel)

        # FFmpeg controls
        ffmpeg_layout = QVBoxLayout()

        # File selection and processing controls
        bottom_row_widget = QWidget()
        bottom_row_layout = QHBoxLayout()
        bottom_row_layout.setSpacing(8)
        bottom_row_layout.setContentsMargins(0, 4, 0, 0)
        bottom_row_widget.setLayout(bottom_row_layout)

        # Browse button
        self.select_button = QPushButton("Browse...")
        self.select_button.setObjectName("browseButton")
        self.select_button.setFixedWidth(100)
        self.select_button.clicked.connect(self.select_video_file)
        bottom_row_layout.addWidget(self.select_button)

        # Filename display. Ignored: a long name must not widen the window.
        self.file_label = QLabel("No video selected")
        self.file_label.setObjectName("selectedFileLabel")
        self.file_label.setToolTip("No video selected")
        self.file_label.setSizePolicy(
            QSizePolicy.Ignored,
            QSizePolicy.Fixed,
        )
        bottom_row_layout.addWidget(self.file_label, 1)

        # Process button
        self.process_button = QPushButton("Process Video Segments")
        self.process_button.setObjectName("processButton")
        self.process_button.setMinimumSize(300, 34)
        self.process_button.clicked.connect(self.on_process_clicked)
        self.process_button.setEnabled(False)
        bottom_row_layout.addWidget(self.process_button)

        # Shortcuts help
        self.help_button = QPushButton("?")
        self.help_button.setObjectName("helpButton")
        self.help_button.setToolTip("Shortcuts")
        self.help_button.setFixedWidth(34)
        self.help_button.setFocusPolicy(Qt.NoFocus)
        self.help_button.clicked.connect(self.show_shortcuts)
        bottom_row_layout.addWidget(self.help_button)

        ffmpeg_layout.addWidget(bottom_row_widget)

        # Apply styling to file selection elements
        bottom_row_widget.setStyleSheet(
            """
            #sourceVideoLabel {
                color: #dce8ef;
                font-size: 11px;
                font-weight: bold;
            }

            #selectedFileLabel {
                background-color: #1f1f1f;
                color: white;
                border: 1px solid #d6e0e8;
                border-radius: 2px;
                padding: 5px 10px;
                font-size: 13px;
            }

            #browseButton, #helpButton {
                background-color: #1f1f1f;
                color: white;
                border: 1px solid #d6e0e8;
                border-radius: 2px;
                padding: 5px 10px;
                font-size: 13px;
                font-weight: bold;
            }

            #helpButton {
                padding: 5px 0;
            }

            #browseButton:hover, #helpButton:hover {
                background-color: #3a5870;
            }

            #browseButton:pressed, #helpButton:pressed {
                background-color: #506d84;
            }
            """
        )

        self.process_button.setStyleSheet(
            """
            #processButton {
                background-color: #6c5ce7;
                color: white;
                border: 1px solid #5849c7;
                border-radius: 4px;
                padding: 6px 10px;
                font-size: 14px;
                font-weight: bold;
            }
            #processButton:hover {
                background-color: #5849c7;
            }
            #processButton:pressed {
                background-color: #4637a9;
            }
            #processButton:disabled {
                background-color: #697586;
                border-color: #5b6675;
                color: #cfd4d5;
            }
            """
        )

        # Progress display
        self.progress_label = QLabel("Ready")
        self.progress_label.setStyleSheet("color: #dce8ef; font-size: 10px;")
        ffmpeg_layout.addWidget(self.progress_label)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimum(0)
        self.progress_bar.setMaximum(100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                border: 1px solid #555;
                border-radius: 4px;
                text-align: center;
                background-color: #2a2a2a;
                color: white;
                font-size: 10px;
            }
            QProgressBar::chunk {
                background-color: #6c5ce7;
                border-radius: 3px;
            }
        """)
        self.progress_bar.setVisible(False)
        ffmpeg_layout.addWidget(self.progress_bar)

        layout.addLayout(ffmpeg_layout)

        self.index_loaded.connect(self.on_index_loaded)
        self.timestamp_manager.pending_in_point_set.connect(
            self.on_pending_in_point_set
        )
        self.timestamp_manager.segments_changed.connect(self.on_segments_changed)
        self.timestamp_manager.rejected.connect(self.show_status)
        self.video_player.position_changed.connect(self.on_position_changed)
        self.video_player.duration_changed.connect(self.on_duration_changed)
        self.video_player.load_failed.connect(
            lambda message: self.show_status(f"✗ {message}", "error")
        )

    def show_shortcuts(self):
        """Show the keyboard and mouse shortcuts"""
        QMessageBox(
            QMessageBox.NoIcon, "Shortcuts", SHORTCUTS, QMessageBox.Ok, self
        ).exec()

    def select_video_file(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select VR Video File",
            "",
            "Video Files (*.mp4 *.mkv *.avi *.mov);;All Files (*)",
        )

        if file_path:
            file_name = QFileInfo(file_path).fileName()
            self.file_label.setText(file_name)
            self.file_label.setToolTip(file_path)
            self.current_video = file_path
            self.media_index = None

            self.timeline_panel.timeline.set_duration(0)
            self.timeline_panel.timeline.set_keyframes([])
            self.timeline_panel.clear_selection()
            self.restore_segments()
            self.show_status("Reading keyframes...")
            self.video_player.load_video(file_path)
            self.load_media_index(file_path)

    def restore_segments(self):
        """Load the segments saved for the current video, if any"""
        self.ready_message = "Ready"
        try:
            segments = load_segments(self.current_video)
            if segments:
                self.ready_message = f"Restored {len(segments)} saved segment(s)"
        except ValueError as exc:
            segments = []
            self.ready_message = f"✗ {exc}. It was renamed to .bad"
            set_aside(self.current_video)
        self.saved_segments = segments
        self.timestamp_manager.restore(segments)

    def autosave(self):
        """Save the segments next to the video whenever they change"""
        segments = [(s.start, s.end) for s in self.timestamp_manager.segments]
        if not self.current_video or segments == self.saved_segments:
            return
        self.ready_message = "Ready"
        try:
            save_segments(self.current_video, segments)
            self.saved_segments = segments
        except OSError as exc:
            name = store_path(self.current_video).name
            self.show_status(f"✗ Could not save {name}: {exc}", "error")

    def load_media_index(self, file_path):
        """Read the video's keyframes in the background."""

        def load():
            try:
                self.index_loaded.emit(file_path, MediaIndex(file_path), "")
            except Exception as exc:  # noqa: BLE001
                self.index_loaded.emit(file_path, None, str(exc))

        threading.Thread(target=load, daemon=True).start()

    def on_index_loaded(self, file_path, media_index, error):
        """Enable exporting once the video's keyframes are known."""
        if file_path != self.current_video:
            return
        self.media_index = media_index
        if media_index is None:
            self.show_status(f"✗ Cannot export this video: {error}", "error")
            return
        self.timeline_panel.timeline.set_keyframes(media_index.keyframe_times())
        self.show_status(self.ready_message)
        self.on_segments_changed()

    def on_pending_in_point_set(self, seconds):
        """Show the pending in point on the timeline"""
        self.timeline_panel.timeline.set_pending_in_point(seconds)

    def on_segments_changed(self):
        """Refresh the timeline, segment list and export plan"""
        segments = self.timestamp_manager.segments
        self.export_plan = []
        notes = [""] * len(segments)
        if self.media_index and segments:
            try:
                self.export_plan = plan_export(
                    self.media_index, [(s.start, s.end) for s in segments]
                )
                self.show_status(self.ready_message)
            except (SpliceError, ValueError, OSError) as exc:
                self.show_status(f"✗ {exc}", "error")
        export_ranges = []
        for clip, numbers in self.export_plan:
            start, end = (
                float(self.media_index.to_seconds(ticks))
                for ticks in (clip.start_pts, clip.end_pts)
            )
            export_ranges.append((start, end))
            notes[numbers[0]] = (
                f"\nexports as {format_time(start, True)} → {format_time(end, True)}"
            )
            for number in numbers[1:]:
                notes[number] = f"\nexports as part of segment {numbers[0] + 1}"
        self.timeline_panel.set_segments(
            [(s.start, s.end) for s in segments],
            [
                f"Segment {i + 1}: {format_time(s.start, True)} → "
                f"{format_time(s.end, True)}{note}"
                for i, (s, note) in enumerate(zip(segments, notes))
            ],
            export_ranges,
            self.timestamp_manager.pending_in_point,
        )
        self.autosave()
        self.process_button.setEnabled(bool(self.export_plan) or self.is_exporting)
        self.video_player.grab_focus()

    def on_duration_changed(self, duration):
        """Scale the timeline once the player knows the video's length"""
        self.timeline_panel.timeline.set_duration(duration)

    def on_position_changed(self, position):
        """Handle position change from video player"""
        self.timeline_panel.timeline.set_position(position)

    def on_segment_selected(self, _index):
        """Handle segment selection from timeline"""
        self.video_player.grab_focus()

    def on_segment_deleted(self, index):
        """Handle segment deletion from timeline"""
        self.timestamp_manager.delete_segment(index)

    def on_all_segments_cleared(self):
        """Handle when all segments are cleared"""
        self.timestamp_manager.clear()

    def on_timeline_seek(self, seconds):
        """Handle seek from timeline"""
        self.drag_position = seconds
        self.video_player.seek_to_time(seconds, exact=not self.is_dragging)

    def on_drag_started(self):
        """Handle timeline drag start - store playback state"""
        self.was_playing_before_drag = self.video_player.is_playing
        self.is_dragging = True
        self.drag_position = None
        self.video_player.pause_playback()

    def on_drag_ended(self):
        """Handle timeline drag end - restore playback state"""
        self.is_dragging = False
        # Dragging shows keyframes, so finish on the exact frame.
        if self.drag_position is not None:
            self.video_player.seek_to_time(self.drag_position)
        # Remember the previous playback state.
        was_playing_before_drag = self.was_playing_before_drag
        # Clear the saved state so it cannot affect a later drag.
        self.was_playing_before_drag = False
        # Resume playback only if it was playing before the drag.
        if was_playing_before_drag:
            self.video_player.start_playback()

    def show_status(self, message, kind="info"):
        """Show a status message below the export button"""
        style = {
            "info": "color: #dce8ef; font-size: 10px;",
            "success": "color: #2ecc71; font-size: 10px; font-weight: bold;",
            "error": "color: #e74c3c; font-size: 10px; font-weight: bold;",
        }[kind]
        self.progress_label.setText(message)
        self.progress_label.setStyleSheet(style)

    @property
    def is_exporting(self):
        return self.export_worker is not None

    def on_process_clicked(self):
        """Start an export, or cancel the one in progress"""
        if self.is_exporting:
            self.process_button.setEnabled(False)
            self.show_status("Cancelling...")
            self.export_worker.cancel()
        else:
            self.start_export()

    def suggested_output(self):
        """Return an unused output path next to the source video"""
        source = Path(self.current_video)
        output = source.with_name(f"Spliced_{source.stem}.mp4")
        number = 2
        while output.exists():
            output = source.with_name(f"Spliced_{number}_{source.stem}.mp4")
            number += 1
        return str(output)

    def start_export(self):
        """Ask where to save, then export in a background thread"""
        if not self.export_plan:
            return
        self.video_player.pause_playback()
        output, _ = QFileDialog.getSaveFileName(
            self, "Save Spliced Video", self.suggested_output(), "MP4 Video (*.mp4)"
        )
        if not output:
            return

        self.export_thread = QThread()
        self.export_worker = ExportWorker(
            self.media_index, [clip for clip, _ in self.export_plan], output
        )
        self.export_worker.moveToThread(self.export_thread)
        self.export_thread.started.connect(self.export_worker.run)
        self.export_worker.progress.connect(self.on_export_progress)
        self.export_worker.succeeded.connect(self.on_export_succeeded)
        self.export_worker.failed.connect(self.on_export_failed)
        self.export_worker.cancelled.connect(self.on_export_cancelled)
        self.export_worker.finished.connect(self.export_thread.quit)
        self.export_thread.finished.connect(self.on_export_thread_finished)

        self.select_button.setEnabled(False)
        self.process_button.setText("Cancel Export")
        self.progress_bar.setValue(0)
        self.progress_bar.setVisible(True)
        self.show_status("Starting export...")
        self.export_thread.start()

    def on_export_progress(self, percentage, message):
        self.progress_bar.setValue(percentage)
        if self.process_button.isEnabled():
            self.show_status(message)

    def on_export_succeeded(self, output):
        self.show_status(f"✓ Saved {output}", "success")

    def on_export_failed(self, message):
        self.show_status(f"✗ Export failed: {message}", "error")

    def on_export_cancelled(self):
        self.show_status("Export cancelled")

    def on_export_thread_finished(self):
        """Release the worker and restore the controls"""
        self.export_worker.deleteLater()
        self.export_thread.deleteLater()
        self.export_worker = self.export_thread = None
        self.progress_bar.setVisible(False)
        self.select_button.setEnabled(True)
        self.process_button.setText("Process Video Segments")
        self.process_button.setEnabled(bool(self.export_plan))

    def closeEvent(self, event):
        """Stop any export, then release the player"""
        if self.is_exporting:
            answer = QMessageBox.question(
                self, "Export in Progress", "Cancel the export and close?"
            )
            if answer != QMessageBox.Yes:
                event.ignore()
                return
            if self.is_exporting:
                self.export_worker.cancel()
                self.export_thread.quit()
                self.export_thread.wait()
        self.video_player.cleanup()
        event.accept()


if __name__ == "__main__":
    # The preview's shader needs OpenGL 3.3.
    surface_format = QSurfaceFormat()
    surface_format.setVersion(3, 3)
    surface_format.setProfile(QSurfaceFormat.CoreProfile)
    QSurfaceFormat.setDefaultFormat(surface_format)

    app = QApplication(sys.argv)
    app.setStyleSheet(
        """
        QMainWindow,
        QMainWindow > QWidget {
            background-color: #304b61;
            color: #eef4f8;
        }

        QLabel {
            color: #eef4f8;
        }
        """
    )

    window = VRSplicerApp()

    window.show()
    sys.exit(app.exec())
