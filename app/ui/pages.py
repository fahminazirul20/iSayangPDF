"""One page per tool. Each builds a task that runs in a background Job."""
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QSpinBox, QVBoxLayout, QWidget)

from ..core import pdfops
from ..core.files import IMAGE_EXT, OFFICE_EXT, PDF_EXT, kind_of, output_path, unique_path
from ..core.office import Office
from .filelist import FileList


class ToolPage(QFrame):
    start_requested = Signal(object)      # task(job)

    title = subtitle = action_text = ""
    extensions = PDF_EXT
    file_label = "PDF files"

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        heading = QLabel(self.title)
        heading.setObjectName("title")
        note = QLabel(self.subtitle)
        note.setObjectName("muted")
        note.setWordWrap(True)

        self.files = FileList(self.extensions, self.file_label)

        self.options = QGridLayout()
        self.options.setColumnStretch(1, 1)
        self.options.setHorizontalSpacing(12)

        self.out_dir = QLineEdit()
        self.out_dir.setReadOnly(True)
        self.out_dir.setPlaceholderText("Same folder as the original file")
        choose = QPushButton("Choose…")
        choose.clicked.connect(self._choose_folder)
        reset = QPushButton("Reset")
        reset.clicked.connect(self.out_dir.clear)
        folder = QHBoxLayout()
        folder.addWidget(self.out_dir, 1)
        folder.addWidget(choose)
        folder.addWidget(reset)

        self.action = QPushButton(self.action_text)
        self.action.setObjectName("primary")
        self.action.setCursor(Qt.PointingHandCursor)
        self.action.clicked.connect(self._start)
        self.hint = QLabel("")
        self.hint.setObjectName("muted")
        footer = QHBoxLayout()
        footer.addWidget(self.hint, 1)
        footer.addWidget(self.action)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 20)
        layout.setSpacing(10)
        layout.addWidget(heading)
        layout.addWidget(note)
        layout.addWidget(self.files, 1)
        layout.addLayout(self.options)
        layout.addWidget(QLabel("Save to"))
        layout.addLayout(folder)
        layout.addLayout(footer)

        self.busy = False
        self.build_options()
        self.files.changed.connect(self.refresh)
        self.refresh()

    def add_option(self, label, widget):
        row = self.options.rowCount()
        caption = QLabel(label)
        self.options.addWidget(caption, row, 0)
        self.options.addWidget(widget, row, 1)
        return caption

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Save converted files to")
        if folder:
            self.out_dir.setText(folder)

    def set_busy(self, busy):
        self.busy = busy
        self.refresh()

    def refresh(self):
        count = len(self.files.checked())
        self.hint.setText(f"{count} of {self.files.list.count()} files selected")
        self.action.setEnabled(count > 0 and not self.busy)

    def _start(self):
        paths = self.files.checked()
        if paths:
            self.start_requested.emit(self.make_task(paths, self.out_dir.text() or None))

    def build_options(self):
        pass

    def make_task(self, paths, out_dir):
        raise NotImplementedError


class ConvertPage(ToolPage):
    title = "Convert to PDF"
    subtitle = "Word, PowerPoint, Excel, text and image files. Tick the files you want to convert."
    action_text = "Convert to PDF"
    extensions = OFFICE_EXT | IMAGE_EXT
    file_label = "Documents and images"

    def build_options(self):
        self.combine = QCheckBox("Combine all selected files into one PDF (in list order)")
        self.options.addWidget(self.combine, 0, 0, 1, 2)

    def make_task(self, paths, out_dir):
        combine = self.combine.isChecked() and len(paths) > 1
        adjustments = {p: dict(a) for p, a in self.files.adjustments.items()}

        def task(job):
            import tempfile

            with tempfile.TemporaryDirectory() as temp, Office() as office:
                parts = []

                def convert(path):
                    if combine:
                        target = Path(temp) / f"{len(parts):04d}.pdf"
                    else:
                        target = output_path(path, ".pdf", out_dir)
                    own = adjustments.get(path)
                    if kind_of(path) == "image":
                        pdfops.image_to_pdf(path, target, own)
                    elif own:
                        full = office.to_pdf(path, Path(temp) / f"full{len(parts):04d}.pdf")
                        pdfops.adjust_pdf(full, target, own)
                    else:
                        office.to_pdf(path, target)
                    parts.append(target)
                    return None if combine else target

                job.each(paths, convert)
                # Never produce a combined file with something silently missing.
                if combine and not job.errors and not job.cancelled():
                    folder = Path(out_dir) if out_dir else Path(paths[0]).parent
                    merged = pdfops.merge(parts, folder / f"{Path(paths[0]).stem}_combined.pdf")
                    job.outputs.append(str(merged))

        return task


class MergePage(ToolPage):
    title = "Merge"
    subtitle = ("Join PDF files and images into one PDF. "
                "Drag files or use ↑ ↓ to set the order.")
    action_text = "Merge into one PDF"
    extensions = PDF_EXT | IMAGE_EXT
    file_label = "PDF files and images"

    def build_options(self):
        self.name = QLineEdit("merged")
        self.add_option("File name", self.name)

    def make_task(self, paths, out_dir):
        name = "".join(c for c in self.name.text() if c not in '\\/:*?"<>|').strip() or "merged"
        if name.lower().endswith(".pdf"):
            name = name[:-4]
        adjustments = {p: dict(a) for p, a in self.files.adjustments.items()}

        def task(job):
            job.step(0, 0, "Merging…")
            folder = Path(out_dir) if out_dir else Path(paths[0]).parent
            job.outputs.append(str(pdfops.merge(paths, folder / f"{name}.pdf", adjustments)))
            job.step(1, 1, "Finished")

        return task


class SplitPage(ToolPage):
    title = "Split PDF"
    subtitle = "Each ticked PDF is split into a new folder next to it (or in the folder you choose)."
    action_text = "Split PDF"

    def build_options(self):
        self.mode = QComboBox()
        self.mode.addItem("Every page as a separate file", "every")
        self.mode.addItem("Every N pages", "chunk")
        self.mode.addItem("Page ranges", "ranges")
        self.add_option("Split by", self.mode)
        self.size = QSpinBox()
        self.size.setRange(1, 10000)
        self.size.setValue(2)
        self.size_label = self.add_option("Pages per file", self.size)
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("Example: 1-3, 5, 8-")
        self.ranges_label = self.add_option("Ranges", self.ranges)
        self.single = QCheckBox("Put all ranges together in one file")
        self.options.addWidget(self.single, self.options.rowCount(), 1)
        self.mode.currentIndexChanged.connect(self._mode_changed)
        self._mode_changed()

    def _mode_changed(self):
        mode = self.mode.currentData()
        for widget in (self.size, self.size_label):
            widget.setVisible(mode == "chunk")
        for widget in (self.ranges, self.ranges_label, self.single):
            widget.setVisible(mode == "ranges")

    def make_task(self, paths, out_dir):
        settings = dict(mode=self.mode.currentData(), ranges=self.ranges.text(),
                        size=self.size.value(), single_file=self.single.isChecked())

        def task(job):
            def split(path):
                return pdfops.split(path, out_dir, **settings)[0].parent

            job.each(paths, split)

        return task


class ImagesPage(ToolPage):
    title = "PDF to Images"
    subtitle = "Every page becomes an image, saved in a new folder named after the PDF."
    action_text = "Export images"

    def build_options(self):
        self.format = QComboBox()
        self.format.addItems(list(pdfops.IMAGE_FORMATS))
        self.add_option("Image type", self.format)
        self.quality = QComboBox()
        for label, dpi in (("Screen (96 DPI)", 96), ("Good (150 DPI)", 150),
                           ("Print (300 DPI)", 300)):
            self.quality.addItem(label, dpi)
        self.quality.setCurrentIndex(1)
        self.add_option("Quality", self.quality)

    def make_task(self, paths, out_dir):
        fmt, dpi = self.format.currentText(), self.quality.currentData()

        def task(job):
            job.each(paths, lambda path: pdfops.to_images(
                path, out_dir, fmt=fmt, dpi=dpi, cancelled=job.cancelled))

        return task


class OfficePage(ToolPage):
    title = "PDF to Word / PowerPoint"
    action_text = "Convert"
    subtitle = ("Word: editable text; complex layouts may shift and scanned pages stay as pictures. "
                "PowerPoint: each page becomes a picture slide.")

    def build_options(self):
        self.target = QComboBox()
        self.target.addItem("Word document (.docx)", ".docx")
        self.target.addItem("PowerPoint presentation (.pptx)", ".pptx")
        self.add_option("Convert to", self.target)

    def make_task(self, paths, out_dir):
        suffix = self.target.currentData()

        def task(job):
            if suffix == ".docx":
                with Office() as office:
                    job.each(paths, lambda path: office.pdf_to_docx(
                        path, output_path(path, suffix, out_dir)))
            else:
                job.each(paths, lambda path: pdfops.to_pptx(
                    path, output_path(path, suffix, out_dir), cancelled=job.cancelled))

        return task
