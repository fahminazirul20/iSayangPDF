"""Right-hand preview panel."""
import hashlib
import os
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                               QVBoxLayout)

from ..core import pdfops
from ..core.adjust import Adjust, adjust_image, for_page
from ..core.files import kind_of
from .cropdialog import CropDialog, to_pixmap
from .workers import OfficePreview


class PreviewPanel(QFrame):
    adjusted = Signal(str)                # path whose crop / rotation changed

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setMinimumWidth(300)
        self._source = self._pdf = self._base_pdf = None
        self._image = None
        self._store = None                # {path: {page: Adjust}}, None = no adjusting
        self._revision = 0
        self._page = self._pages = 0
        self._zoom = 1.0
        self._threads = []
        self._cache = Path(tempfile.mkdtemp(prefix="fileconverter_"))

        self.name = QLabel("Preview")
        self.name.setObjectName("heading")
        self.name.setMinimumWidth(1)
        self.info = QLabel("")
        self.info.setObjectName("muted")

        self.canvas = QLabel()
        self.canvas.setObjectName("canvas")
        self.canvas.setAlignment(Qt.AlignCenter)
        self.canvas.setWordWrap(True)
        self.scroll = QScrollArea()
        self.scroll.setWidget(self.canvas)
        self.scroll.setWidgetResizable(True)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)

        self.previous = QPushButton("‹")
        self.next = QPushButton("›")
        self.smaller = QPushButton("−")
        self.bigger = QPushButton("+")
        self.counter = QLabel("")
        self.counter.setAlignment(Qt.AlignCenter)
        self.previous.clicked.connect(lambda: self._turn(-1))
        self.next.clicked.connect(lambda: self._turn(1))
        self.smaller.clicked.connect(lambda: self._scale(1 / 1.25))
        self.bigger.clicked.connect(lambda: self._scale(1.25))

        bar = QHBoxLayout()
        bar.addWidget(self.previous)
        bar.addWidget(self.counter, 1)
        bar.addWidget(self.next)
        bar.addSpacing(12)
        bar.addWidget(self.smaller)
        bar.addWidget(self.bigger)

        self.adjust_button = QPushButton("✂  Adjust / Crop")
        self.adjust_button.clicked.connect(self.open_adjust)
        self.adjust_button.hide()
        details = QHBoxLayout()
        details.addWidget(self.info, 1)
        details.addWidget(self.adjust_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.addWidget(self.name)
        layout.addLayout(details)
        layout.addWidget(self.scroll, 1)
        layout.addLayout(bar)

        self._redraw = QTimer(self, singleShot=True, interval=80, timeout=self._draw)
        self.clear()

    # ----- loading -----
    def clear(self, message="Select a file to see it here"):
        self._source = self._pdf = self._base_pdf = None
        self._image = None
        self._pages = 0
        self.adjust_button.hide()
        self.name.setText("Preview")
        self.info.setText("")
        self._message(message)

    def set_store(self, store):
        """Where crop settings are kept for the current tool (None hides the button)."""
        if store is not self._store:
            self._store = store
            self.clear()

    def show_file(self, path):
        if path == self._source:
            return
        self.clear()
        self._source = path
        self._zoom = 1.0
        file = Path(path)
        self.name.setText(file.name)
        self.name.setToolTip(str(file))
        if not file.exists():
            return self._message("This file no longer exists")
        self.info.setText(_size_text(file.stat().st_size))
        kind = kind_of(path)
        if kind == "image":
            try:
                self._show_image()
            except Exception:
                self._message("This image cannot be previewed")
        elif kind == "pdf":
            self._load_pdf(path)
        elif kind in ("word", "slides", "sheet"):
            key = hashlib.sha1(f"{path}|{file.stat().st_mtime_ns}".encode()).hexdigest()
            target = self._cache / f"{key}.pdf"
            if target.exists():
                return self._load_pdf(str(target))
            self._message("Preparing preview with Microsoft Office…")
            thread = OfficePreview(path, target, lambda source: source == self._source, self)
            thread.ready.connect(self._office_ready)
            thread.finished.connect(lambda t=thread: self._threads.remove(t))
            self._threads.append(thread)
            thread.start()
        else:
            self._message("No preview for this file type")

    def _office_ready(self, source, pdf, error):
        if source != self._source:
            return
        if error:
            self._message(error)
        else:
            self._load_pdf(pdf)

    def _adjustments(self):
        return None if self._store is None else self._store.get(self._source)

    def _show_image(self):
        image = pdfops.load_image(self._source)
        image = adjust_image(image, for_page(self._adjustments(), 0))
        self._image = to_pixmap(image)
        self.info.setText(f"{_size_text(Path(self._source).stat().st_size)}  ·  "
                          f"{image.width} × {image.height} px")
        self.adjust_button.setVisible(self._store is not None)
        self._draw()

    def _load_pdf(self, path, page=0):
        self._base_pdf = path
        try:
            own = self._adjustments()
            if own:
                self._revision += 1
                path = str(pdfops.adjust_pdf(path, self._cache / f"view{self._revision}.pdf", own))
            self._pages = pdfops.page_count(path)
        except Exception:
            return self._message("This PDF cannot be previewed (damaged or password protected)")
        self._pdf, self._page = path, min(page, self._pages - 1)
        self.adjust_button.setVisible(self._store is not None)
        self._draw()

    # ----- crop and rotate -----
    def open_adjust(self):
        is_pdf = self._base_pdf is not None
        page = self._page if is_pdf else 0
        try:
            if is_pdf:
                with pdfops.open_pdf(self._base_pdf) as doc:
                    with pdfops.PDFIUM_LOCK:
                        longest = max(doc[page].get_size())
                    original = pdfops.render_page(doc, page, 1400 / longest)
            else:
                original = pdfops.load_image(self._source)
                original.thumbnail((1400, 1400))
        except Exception:
            return self._message("This page cannot be adjusted")
        own = self._adjustments() or {}
        pages = self._pages if is_pdf else 1
        dialog = CropDialog(original, for_page(own, page), pages,
                            apply_all=all(key is None for key in own), parent=self.window())
        if dialog.exec() == QDialog.Accepted:
            self.apply_adjust(dialog.view.value(), page,
                              pages == 1 or dialog.apply_all.isChecked())
        dialog.deleteLater()

    def apply_adjust(self, value: Adjust, page: int, every_page: bool):
        own = {} if every_page else dict(self._adjustments() or {})
        own[None if every_page else page] = value
        if all(item.is_identity for item in own.values()):
            self._store.pop(self._source, None)
        else:
            self._store[self._source] = own
        if self._base_pdf:
            self._load_pdf(self._base_pdf, page)
        else:
            self._show_image()
        self.adjusted.emit(self._source)

    # ----- drawing -----
    def _message(self, text):
        self.canvas.setPixmap(QPixmap())
        self.canvas.setText(text)
        self.counter.setText("")
        for button in (self.previous, self.next, self.smaller, self.bigger):
            button.setEnabled(False)

    def _turn(self, step):
        self._page = max(0, min(self._pages - 1, self._page + step))
        self._draw()

    def _scale(self, factor):
        self._zoom = max(0.4, min(4.0, self._zoom * factor))
        self._draw()

    def _draw(self):
        width = max(120, self.scroll.width() - self.scroll.verticalScrollBar().sizeHint().width() - 8)
        ratio = self.devicePixelRatioF()
        target = int(width * self._zoom * ratio)
        if self._pdf:
            try:
                with pdfops.open_pdf(self._pdf) as doc:
                    with pdfops.PDFIUM_LOCK:
                        page_width = doc[self._page].get_size()[0]
                    image = pdfops.render_page(doc, self._page, target / page_width)
            except Exception:
                return self._message("This page cannot be shown")
            pixmap = to_pixmap(image)
            self.counter.setText(f"Page {self._page + 1} of {self._pages}")
        elif self._image:
            height = max(120, self.scroll.viewport().height() - 8)
            box = QSize(target, int(height * self._zoom * ratio))
            pixmap = self._image
            if pixmap.width() > box.width() or pixmap.height() > box.height() or self._zoom > 1:
                pixmap = pixmap.scaled(box, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.counter.setText(f"{int(self._zoom * 100)}%")
        else:
            return
        pixmap.setDevicePixelRatio(ratio)
        self.canvas.setText("")
        self.canvas.setPixmap(pixmap)
        self.previous.setEnabled(bool(self._pdf) and self._page > 0)
        self.next.setEnabled(bool(self._pdf) and self._page < self._pages - 1)
        self.smaller.setEnabled(True)
        self.bigger.setEnabled(True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._redraw.start()

    def shutdown(self):
        self._source = None
        for thread in list(self._threads):
            thread.wait()
        shutil.rmtree(self._cache, ignore_errors=True)


def _size_text(size: int) -> str:
    return f"{size / 1048576:.1f} MB" if size >= 1048576 else f"{max(1, size // 1024)} KB"
