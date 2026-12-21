"""Background threads so the window never freezes."""
import threading
from pathlib import Path

from PySide6.QtCore import QThread, Signal


class Job(QThread):
    """Runs task(job). The task reports through job.step() and checks job.cancelled()."""

    progress = Signal(int, int, str)      # done, total, message
    completed = Signal(list, list)        # outputs, error messages

    def __init__(self, task, parent=None):
        super().__init__(parent)
        self.task = task
        self.outputs, self.errors = [], []
        self._cancel = threading.Event()

    def cancel(self):
        self._cancel.set()

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def step(self, done, total, message):
        self.progress.emit(done, total, message)

    def each(self, items, action):
        """Run action(item) for every item; one failure does not stop the rest."""
        for number, item in enumerate(items):
            if self.cancelled():
                break
            self.step(number, len(items), f"Working on {Path(item).name}…")
            try:
                result = action(item)
                if result:
                    self.outputs.append(str(result))
            except Exception as error:
                self.errors.append(f"{Path(item).name}: {error}")
        else:
            self.step(len(items), len(items), "Finished")

    def run(self):
        try:
            self.task(self)
        except Exception as error:
            self.errors.append(str(error))
        self.completed.emit(self.outputs, self.errors)


class OfficePreview(QThread):
    """Converts an Office file to a temporary PDF for previewing."""

    ready = Signal(str, str, str)         # source, pdf path, error

    def __init__(self, source, target, is_wanted, parent=None):
        super().__init__(parent)
        self.source, self.target, self.is_wanted = source, target, is_wanted

    def run(self):
        from ..core.office import Office

        try:
            with Office() as office:
                if not self.is_wanted(self.source):  # user already clicked another file
                    return
                office.to_pdf(self.source, self.target)
            self.ready.emit(self.source, str(self.target), "")
        except Exception as error:
            self.ready.emit(self.source, "", str(error))
