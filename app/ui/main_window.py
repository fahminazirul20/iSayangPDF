"""Main window: sidebar, tool pages, preview and progress bar."""
import os
from pathlib import Path

from PySide6.QtCore import QSettings, QSize, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import (QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow,
                               QMessageBox, QProgressBar, QPushButton, QSplitter, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..version import APP_NAME, DEVELOPER, VERSION
from .about import AboutPage
from .pages import ConvertPage, ImagesPage, MergePage, OfficePage, SplitPage
from .preview import PreviewPanel
from .report import ReportDialog
from .theme import glyph_icon, logo_pixmap, stylesheet
from .workers import Job


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {VERSION}")
        self.setWindowIcon(QIcon(logo_pixmap(256)))
        self.resize(1240, 780)
        self.setMinimumSize(1040, 680)
        self.settings = QSettings("iSayangPDF", "iSayangPDF")
        self.job = None
        self.last_folder = None

        self.pages = [ConvertPage(), MergePage(), SplitPage(), ImagesPage(), OfficePage()]
        self.about = AboutPage()
        self.about.report_requested.connect(
            lambda: self.report("Report a problem", "(no error message)"))
        self.preview = PreviewPanel()
        self.preview.adjusted.connect(
            lambda path: self.stack.currentWidget().files.mark_adjusted(path))
        self.stack = QStackedWidget()
        for page in self.pages + [self.about]:
            self.stack.addWidget(page)
        for page in self.pages:
            page.start_requested.connect(self.start)
            page.files.current_changed.connect(
                lambda path, p=page: self.stack.currentWidget() is p and self._selected(path))

        self.splitter = QSplitter()
        self.splitter.addWidget(self.stack)
        self.splitter.addWidget(self.preview)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.splitter.setSizes([580, 400])
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(16)

        content = QVBoxLayout()
        content.setContentsMargins(16, 16, 16, 12)
        content.addWidget(self.splitter, 1)
        content.addLayout(self._status_bar())

        root = QWidget()
        root.setObjectName("root")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._sidebar())
        layout.addLayout(content, 1)
        self.setCentralWidget(root)

        self.dark = self.settings.value("dark", False, type=bool)
        self._apply_theme()
        self.show_page(0)

    # ----- layout -----
    def _sidebar(self):
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(220)
        layout = QVBoxLayout(side)
        layout.setContentsMargins(14, 20, 14, 16)
        layout.setSpacing(4)

        brand = QHBoxLayout()
        logo = QLabel()
        logo.setPixmap(logo_pixmap(36))
        name = QLabel(APP_NAME)
        name.setObjectName("brand")
        brand.addWidget(logo)
        brand.addWidget(name, 1)
        layout.addLayout(brand)
        layout.addSpacing(22)

        self.navigation = QButtonGroup(self)
        entries = [("\uE8A5", "Convert to PDF"), ("\uE8B3", "Merge"), ("\uE8C6", "Split PDF"),
                   ("\uEB9F", "PDF to Images"), ("\uE8AB", "PDF to Office"), ("\uE946", "About")]
        for index, (glyph, text) in enumerate(entries):
            button = QPushButton(f"  {text}")
            button.setObjectName("nav")
            button.setIcon(glyph_icon(glyph))
            button.setIconSize(QSize(18, 18))
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _, i=index: self.show_page(i))
            self.navigation.addButton(button, index)
            layout.addWidget(button)

        layout.addStretch()
        self.theme_button = QPushButton()
        self.theme_button.setObjectName("sideButton")
        self.theme_button.clicked.connect(self._toggle_theme)
        layout.addWidget(self.theme_button)
        for text in (f"Version {VERSION}", f"Developed by\n{DEVELOPER}"):
            label = QLabel(text)
            label.setObjectName("sideMuted")
            label.setContentsMargins(14, 4, 0, 0)
            layout.addWidget(label)
        return side

    def _status_bar(self):
        self.status = QLabel("Ready")
        self.status.setObjectName("muted")
        self.status.setMinimumWidth(1)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedWidth(220)
        self.progress.hide()
        self.cancel = QPushButton("Cancel")
        self.cancel.clicked.connect(self._cancel)
        self.cancel.hide()
        self.open_folder = QPushButton("Open folder")
        self.open_folder.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.last_folder)))
        self.open_folder.hide()
        bar = QHBoxLayout()
        bar.addWidget(self.status, 1)
        bar.addWidget(self.progress)
        bar.addWidget(self.cancel)
        bar.addWidget(self.open_folder)
        return bar

    # ----- behaviour -----
    def show_page(self, index):
        self.navigation.button(index).setChecked(True)
        self.stack.setCurrentIndex(index)
        is_tool = index < len(self.pages)
        self.preview.setVisible(is_tool)
        if is_tool:
            page = self.pages[index]
            # Cropping applies where the result is a new PDF: Convert and Merge.
            self.preview.set_store(page.files.adjustments
                                   if isinstance(page, (ConvertPage, MergePage)) else None)
            self._selected(self.pages[index].files.current())

    def _selected(self, path):
        if path:
            self.preview.show_file(path)
        else:
            self.preview.clear()

    def _apply_theme(self):
        QApplication.instance().setStyleSheet(stylesheet(self.dark))
        self.theme_button.setText("☀  Light mode" if self.dark else "☾  Dark mode")

    def _toggle_theme(self):
        self.dark = not self.dark
        self.settings.setValue("dark", self.dark)
        self._apply_theme()

    def start(self, task):
        if self.job:
            return
        self.job = Job(task, self)
        self.job.progress.connect(self._progress)
        self.job.completed.connect(self._completed)
        for page in self.pages:
            page.set_busy(True)
        self.open_folder.hide()
        self.cancel.setEnabled(True)
        self.cancel.show()
        self.progress.setRange(0, 0)
        self.progress.show()
        self.status.setText("Starting…")
        self.job.start()

    def _cancel(self):
        if self.job:
            self.job.cancel()
            self.cancel.setEnabled(False)
            self.status.setText("Cancelling after the current step…")

    def _progress(self, done, total, message):
        self.progress.setRange(0, total)
        self.progress.setValue(done)
        self.status.setText(message)

    def _completed(self, outputs, errors):
        cancelled = self.job.cancelled()
        self.job.wait()
        self.job.deleteLater()
        self.job = None
        for page in self.pages:
            page.set_busy(False)
        self.progress.hide()
        self.cancel.hide()

        parts = ["Cancelled" if cancelled else "Done"]
        if outputs:
            parts.append(f"{len(outputs)} item(s) created")
            last = Path(outputs[-1])
            self.last_folder = str(last if last.is_dir() else last.parent)
            self.open_folder.show()
        if errors:
            parts.append(f"{len(errors)} failed")
        self.status.setText("  ·  ".join(parts))
        if errors:
            box = QMessageBox(QMessageBox.Warning, APP_NAME,
                              "Some files could not be converted.", parent=self)
            box.setInformativeText("\n\n".join(errors[:8]))
            send = box.addButton("Report problem…", QMessageBox.ActionRole)
            box.addButton(QMessageBox.Ok)
            box.exec()
            if box.clickedButton() is send:
                self.report("Some files could not be converted.", "\n".join(errors))

    def file_names(self):
        """Files in any list; their names are hidden in problem reports."""
        return [path for page in self.pages for path in page.files.all_paths()]

    def report(self, message, details):
        ReportDialog(message, details, self.file_names(), self).exec()

    def closeEvent(self, event):
        if self.job:
            QMessageBox.information(self, APP_NAME,
                                    "A conversion is still running. Cancel it or wait for it to finish.")
            event.ignore()
            return
        self.preview.shutdown()
        event.accept()
