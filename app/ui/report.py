"""Error reports: log to disk, show to the user, and let them email it.

Nothing is sent automatically. The user sees the text and sends it from their own email.
"""
import datetime
import faulthandler
import os
import platform
import sys
import threading
import traceback
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from ..version import APP_NAME, SUPPORT_EMAIL, VERSION

MAIL_LIMIT = 1500       # longer mailto links are cut off by some mail programs

_crash_file = None


def log_dir() -> Path:
    folder = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "iSayangPDF" / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def scrub(text: str, private_names=()) -> str:
    """Remove the user's file names and home folder from a report."""
    # Longest first, so a short name never breaks up a longer one.
    for name in sorted(set(private_names), key=len, reverse=True):
        path = Path(name)
        text = text.replace(path.name, f"<file>{path.suffix}")
        if len(path.stem) > 3:
            text = text.replace(path.stem, "<file>")
    home = str(Path.home())
    for variant in (home, home.replace("\\", "/"), home.replace("\\", "\\\\")):
        text = text.replace(variant, "~")
    return text


def build_report(details: str, private_names=()) -> str:
    return "\n".join([
        f"{APP_NAME} {VERSION}",
        f"Time: {datetime.datetime.now():%Y-%m-%d %H:%M}",
        f"Windows: {platform.system()} {platform.release()} ({platform.version()})",
        "",
        "What were you doing when this happened?",
        "",
        "",
        "Error details:",
        scrub(details, private_names).strip(),
    ])


def mail_url(report: str) -> str:
    body = report
    if len(body) > MAIL_LIMIT:
        body = (body[:MAIL_LIMIT]
                + "\n\n[Cut short. The full report was copied: press Ctrl+V to paste it here.]")
    return (f"mailto:{SUPPORT_EMAIL}?subject={quote(f'{APP_NAME} {VERSION} problem report')}"
            f"&body={quote(body)}")


class ReportDialog(QDialog):
    def __init__(self, message: str, details: str, private_names=(), parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} - problem")
        self.resize(640, 460)

        heading = QLabel(message)
        heading.setObjectName("heading")
        heading.setWordWrap(True)
        note = QLabel(f"You can send this to the developer ({SUPPORT_EMAIL}). "
                      "Check the text first and remove anything private. "
                      "Nothing is sent until you press Send in your email.")
        note.setObjectName("muted")
        note.setWordWrap(True)
        self.text = QPlainTextEdit(build_report(details, private_names))
        self.status = QLabel("")
        self.status.setObjectName("muted")

        buttons = QHBoxLayout()
        buttons.addWidget(self.status, 1)
        for label, action in (("Copy", self.copy), ("Save…", self.save), ("Close", self.reject)):
            button = QPushButton(label)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            buttons.addWidget(button)
        send = QPushButton("Email report")
        send.setObjectName("primary")
        send.clicked.connect(self.email)
        buttons.addWidget(send)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(heading)
        layout.addWidget(note)
        layout.addWidget(self.text, 1)
        layout.addLayout(buttons)

    def copy(self):
        QGuiApplication.clipboard().setText(self.text.toPlainText())
        self.status.setText("Copied")

    def save(self):
        from PySide6.QtWidgets import QFileDialog

        path, _ = QFileDialog.getSaveFileName(self, "Save report", "problem-report.txt",
                                              "Text files (*.txt)")
        if path:
            try:
                Path(path).write_text(self.text.toPlainText(), encoding="utf-8")
                self.status.setText("Saved")
            except OSError as error:
                self.status.setText(f"Could not save: {error.strerror}")

    def email(self):
        self.copy()
        if QDesktopServices.openUrl(QUrl(mail_url(self.text.toPlainText()))):
            self.status.setText("Opening your email. The report is also copied.")
        else:
            self.status.setText(f"No email program. Paste the copied report to {SUPPORT_EMAIL}")


class _Crashes(QObject):
    """Moves errors from any thread to the window thread."""

    happened = Signal(str)


def install(private_names) -> None:
    """Catch unexpected errors. private_names() lists file names to hide in reports."""
    global _crash_file
    signals = _Crashes(QGuiApplication.instance())
    showing = []

    def show(details, message="Something went wrong."):
        if showing:             # one dialog at a time, even if an error repeats
            return
        showing.append(True)
        try:
            ReportDialog(message, details, private_names()).exec()
        finally:
            showing.clear()

    signals.happened.connect(show)

    def handle(kind, value, trace):
        details = "".join(traceback.format_exception(kind, value, trace))
        try:
            with open(log_dir() / "errors.log", "a", encoding="utf-8") as log:
                log.write(f"\n--- {datetime.datetime.now()} {VERSION}\n{details}")
        except OSError:
            pass
        signals.happened.emit(details)

    sys.excepthook = handle
    threading.excepthook = lambda a: handle(a.exc_type, a.exc_value, a.exc_traceback)

    # Hard crashes cannot show a window, so write them to a file and offer it next time.
    previous = []
    for old in log_dir().glob("crash-*.log"):
        try:
            moved = old.replace(old.with_suffix(".old"))    # fails if that copy is still running
        except OSError:
            continue
        text = moved.read_text(encoding="utf-8", errors="replace")
        if text.strip():
            previous.append(text[-4000:])
        else:
            moved.unlink()
    _crash_file = open(log_dir() / f"crash-{os.getpid()}.log", "w", encoding="utf-8")
    faulthandler.enable(_crash_file)
    if previous:
        show(previous[-1], "The app closed unexpectedly last time.")
        for old in log_dir().glob("crash-*.old"):
            old.unlink(missing_ok=True)


def shutdown() -> None:
    """Call on a normal exit: a crash log only matters if we never get here."""
    global _crash_file
    if _crash_file:
        faulthandler.disable()
        _crash_file.close()
        Path(_crash_file.name).unlink(missing_ok=True)
        _crash_file = None
