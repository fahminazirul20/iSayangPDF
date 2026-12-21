"""File list with tick boxes, drag and drop, and reordering."""
import os
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHBoxLayout, QListWidget,
                               QListWidgetItem, QPushButton, QVBoxLayout, QWidget)

from ..core.files import kind_of
from .theme import KIND_BADGES, badge

PATH = Qt.UserRole


class _List(QListWidget):
    dropped = Signal(list)
    delete_pressed = Signal()

    def __init__(self):
        super().__init__()
        self.setDragDropMode(QAbstractItemView.InternalMove)
        self.setDefaultDropAction(Qt.MoveAction)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setAcceptDrops(True)
        self.setIconSize(QSize(28, 28))
        self.setTextElideMode(Qt.ElideMiddle)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            super().dragMoveEvent(event)

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            self.dropped.emit([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])
            event.acceptProposedAction()
        else:
            super().dropEvent(event)

    def keyPressEvent(self, event):
        if event.matches(QKeySequence.Delete):
            self.delete_pressed.emit()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.count():
            from PySide6.QtGui import QPainter

            painter = QPainter(self.viewport())
            painter.setPen(self.palette().placeholderText().color())
            painter.drawText(self.viewport().rect(), Qt.AlignCenter,
                             "Drag and drop files here\nor click “Add files”")


class FileList(QWidget):
    current_changed = Signal(str)         # "" when nothing is selected
    changed = Signal()

    def __init__(self, extensions, label):
        super().__init__()
        self.extensions = {e.lower() for e in extensions}
        self.filter = f"{label} ({' '.join('*' + e for e in sorted(self.extensions))})"
        self.adjustments = {}             # path -> {page: Adjust}

        self.list = _List()
        self.list.dropped.connect(self.add)
        self.list.delete_pressed.connect(self.remove_selected)
        self.list.currentItemChanged.connect(
            lambda item, _: self.current_changed.emit(item.data(PATH) if item else ""))
        self.list.itemChanged.connect(lambda _: self.changed.emit())
        self.list.itemDoubleClicked.connect(
            lambda item: QDesktopServices.openUrl(QUrl.fromLocalFile(item.data(PATH))))

        top = QHBoxLayout()
        for text, action in (("＋  Add files", self.browse), ("Add folder", self.browse_folder)):
            button = QPushButton(text)
            button.clicked.connect(action)
            top.addWidget(button)
        top.addStretch()
        for text, tip, action in (("↑", "Move up", lambda: self.move(-1)),
                                  ("↓", "Move down", lambda: self.move(1))):
            button = QPushButton(text)
            button.setToolTip(tip)
            button.clicked.connect(action)
            top.addWidget(button)

        bottom = QHBoxLayout()
        for text, action in (("Select all", lambda: self.tick(True)),
                             ("Select none", lambda: self.tick(False)),
                             ("Remove", self.remove_selected), ("Clear", self.clear)):
            button = QPushButton(text)
            button.clicked.connect(action)
            bottom.addWidget(button)
        bottom.addStretch()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addLayout(top)
        layout.addWidget(self.list, 1)
        layout.addLayout(bottom)

    def browse(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add files", "", self.filter)
        self.add(paths)

    def browse_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "Add all supported files in a folder")
        if folder:
            self.add([folder])

    def add(self, paths):
        known = {os.path.normcase(p) for p in self.all_paths()}
        first_new = None
        for path in paths:
            path = Path(path)
            found = sorted(path.iterdir()) if path.is_dir() else [path]
            for file in found:
                full = os.path.abspath(file)
                if (not file.is_file() or file.suffix.lower() not in self.extensions
                        or file.name.startswith("~$") or os.path.normcase(full) in known):
                    continue
                known.add(os.path.normcase(full))
                text, color = KIND_BADGES[kind_of(full)]
                item = QListWidgetItem(QIcon(badge(text, color)), file.name)
                item.setData(PATH, full)
                item.setToolTip(full)
                item.setFlags((item.flags() | Qt.ItemIsUserCheckable) & ~Qt.ItemIsDropEnabled)
                item.setCheckState(Qt.Checked)
                self.list.addItem(item)
                first_new = first_new or item
        if first_new:
            self.list.setCurrentItem(first_new)
        self.changed.emit()

    def items(self):
        return [self.list.item(i) for i in range(self.list.count())]

    def all_paths(self):
        return [item.data(PATH) for item in self.items()]

    def checked(self):
        return [item.data(PATH) for item in self.items() if item.checkState() == Qt.Checked]

    def current(self) -> str:
        item = self.list.currentItem()
        return item.data(PATH) if item else ""

    def tick(self, on: bool):
        for item in self.items():
            item.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def remove_selected(self):
        for item in self.list.selectedItems():
            self.adjustments.pop(item.data(PATH), None)
            self.list.takeItem(self.list.row(item))
        self.changed.emit()
        self.current_changed.emit(self.current())

    def clear(self):
        self.adjustments.clear()
        self.list.clear()
        self.changed.emit()
        self.current_changed.emit("")

    def mark_adjusted(self, path):
        """Show in the list which files will be cropped or rotated."""
        for item in self.items():
            if item.data(PATH) == path:
                note = "   ✂ adjusted" if path in self.adjustments else ""
                item.setText(Path(path).name + note)

    def move(self, step):
        row = self.list.currentRow()
        target = row + step
        if row < 0 or not 0 <= target < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentItem(item)
