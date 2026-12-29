from PyQt5.QtCore import QObject, pyqtSignal, pyqtSlot
from splice_engine import SpliceCancelled, SpliceEngine


class ExportWorker(QObject):
    """Runs an export in a background thread."""

    progress = pyqtSignal(int, str)
    succeeded = pyqtSignal(str)
    failed = pyqtSignal(str)
    cancelled = pyqtSignal()
    finished = pyqtSignal()

    def __init__(self, media_index, clips, output):
        super().__init__()
        self.engine = SpliceEngine(media_index)
        self.clips = clips
        self.output = output

    @pyqtSlot()
    def run(self):
        try:
            self.engine.export(
                self.clips,
                self.output,
                lambda fraction, message: self.progress.emit(
                    int(fraction * 100), message
                ),
                overwrite=True,
            )
            self.succeeded.emit(self.output)
        except SpliceCancelled:
            self.cancelled.emit()
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))
        finally:
            self.finished.emit()

    def cancel(self):
        """Stop the export. Safe to call from another thread."""
        self.engine.cancel()
