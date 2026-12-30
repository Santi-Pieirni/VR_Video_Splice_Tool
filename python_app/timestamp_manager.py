from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal


def format_time(seconds, milliseconds=False):
    """Format seconds as HH:MM:SS, optionally with milliseconds."""
    total = round(float(seconds) * 1000) if milliseconds else int(seconds) * 1000
    whole, fraction = divmod(max(0, total), 1000)
    text = f"{whole // 3600:02d}:{whole // 60 % 60:02d}:{whole % 60:02d}"
    return f"{text}.{fraction:03d}" if milliseconds else text


@dataclass(frozen=True)
class Segment:
    """A section to keep, in seconds. The end is exclusive."""

    start: float
    end: float


class TimestampManager(QObject):
    """Records the segments to keep."""

    segments_changed = Signal()
    pending_in_point_set = Signal(float)
    rejected = Signal(str)

    def __init__(self):
        super().__init__()
        self.segments = []
        self.pending_in_point = None

    def set_in_point(self, seconds):
        """Start a segment, replacing any in point that has no out point yet."""
        self.pending_in_point = seconds
        self.pending_in_point_set.emit(seconds)

    def set_out_point(self, seconds):
        """Complete the pending segment."""
        if self.pending_in_point is None:
            self.rejected.emit("Set an in point (I) before the out point")
        elif seconds <= self.pending_in_point:
            self.rejected.emit("The out point must be after the in point")
        else:
            self.segments.append(Segment(self.pending_in_point, seconds))
            self.pending_in_point = None
            self.segments_changed.emit()

    def resize_segment(self, index, start, end):
        """Change a segment's start and end."""
        if 0 <= index < len(self.segments) and self.segments[index] != Segment(
            start, end
        ):
            self.segments[index] = Segment(start, end)
            self.segments_changed.emit()

    def move_segment(self, source, target):
        """Move a segment to another position. Segments are exported in this order."""
        self.segments.insert(target, self.segments.pop(source))
        self.segments_changed.emit()

    def sort_segments(self):
        """Put the segments in the order they appear in the video."""
        self.segments.sort(key=lambda s: (s.start, s.end))
        self.segments_changed.emit()

    def restore(self, ranges):
        """Replace all segments with (start, end) pairs."""
        self.segments = [Segment(start, end) for start, end in ranges]
        self.pending_in_point = None
        self.segments_changed.emit()

    def delete_segment(self, index):
        """Delete one segment and discard any pending in point."""
        if 0 <= index < len(self.segments):
            self.segments.pop(index)
            self.pending_in_point = None
            self.segments_changed.emit()

    def clear(self):
        """Delete all segments and any pending in point."""
        self.restore([])
