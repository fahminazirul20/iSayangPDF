"""Dialog to rotate and crop a page or picture."""
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap, QTransform
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout,
                               QWidget)

from ..core.adjust import FULL, Adjust, rotate_crop

MIN_SIZE = 0.03     # smallest crop box, as a fraction of the page
GRAB = 12           # pixels around an edge that count as touching it


def to_pixmap(image) -> QPixmap:
    """PIL RGB image -> QPixmap."""
    data = image.tobytes()
    qimage = QImage(data, image.width, image.height, image.width * 3, QImage.Format_RGB888)
    return QPixmap.fromImage(qimage.copy())


class CropView(QWidget):
    def __init__(self, pixmap: QPixmap, adjust: Adjust):
        super().__init__()
        self.original = pixmap
        self.rotation = adjust.rotation % 360
        self.crop = list(adjust.crop)
        self._drag = None
        self.setMouseTracking(True)
        self.setMinimumSize(420, 420)
        self._turn()

    def _turn(self):
        self.pixmap = self.original.transformed(QTransform().rotate(self.rotation),
                                                Qt.SmoothTransformation)
        self.update()

    def rotate(self, degrees):
        self.rotation = (self.rotation + degrees) % 360
        self.crop = list(rotate_crop(tuple(self.crop), degrees % 360))
        self._turn()

    def reset(self):
        self.rotation, self.crop = 0, list(FULL)
        self._turn()

    def value(self) -> Adjust:
        crop = tuple(round(v, 4) for v in self.crop)
        if all(abs(a - b) < 0.002 for a, b in zip(crop, FULL)):
            crop = FULL
        return Adjust(self.rotation, crop)

    # ----- geometry -----
    def _page_rect(self) -> QRectF:
        space = QRectF(self.rect()).adjusted(12, 12, -12, -12)
        scale = min(space.width() / self.pixmap.width(), space.height() / self.pixmap.height())
        width, height = self.pixmap.width() * scale, self.pixmap.height() * scale
        return QRectF(space.center().x() - width / 2, space.center().y() - height / 2,
                      width, height)

    def _crop_rect(self) -> QRectF:
        page = self._page_rect()
        left, top, right, bottom = self.crop
        return QRectF(page.x() + left * page.width(), page.y() + top * page.height(),
                      (right - left) * page.width(), (bottom - top) * page.height())

    def _fraction(self, position: QPointF):
        page = self._page_rect()
        return (min(1.0, max(0.0, (position.x() - page.x()) / page.width())),
                min(1.0, max(0.0, (position.y() - page.y()) / page.height())))

    def _hit(self, position: QPointF) -> str:
        """Which edges ('l', 'r', 't', 'b') or 'move' the mouse is over."""
        box = self._crop_rect()
        if not box.adjusted(-GRAB, -GRAB, GRAB, GRAB).contains(position):
            return ""
        edges = ""
        if abs(position.x() - box.left()) <= GRAB:
            edges += "l"
        elif abs(position.x() - box.right()) <= GRAB:
            edges += "r"
        if abs(position.y() - box.top()) <= GRAB:
            edges += "t"
        elif abs(position.y() - box.bottom()) <= GRAB:
            edges += "b"
        if edges:
            return edges
        # A box covering the whole page cannot move, so dragging inside draws a new one.
        return "move" if tuple(self.crop) != FULL else ""

    # ----- mouse -----
    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return
        start = self._fraction(event.position())
        mode = self._hit(event.position())
        self._drag = (mode or "new", start, list(self.crop))

    def mouseMoveEvent(self, event):
        if not self._drag:
            edges = self._hit(event.position())
            shapes = {"l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor, "t": Qt.SizeVerCursor,
                      "b": Qt.SizeVerCursor, "lt": Qt.SizeFDiagCursor, "rb": Qt.SizeFDiagCursor,
                      "rt": Qt.SizeBDiagCursor, "lb": Qt.SizeBDiagCursor,
                      "move": Qt.SizeAllCursor}
            self.setCursor(shapes.get(edges, Qt.CrossCursor))
            return
        mode, (start_x, start_y), (left, top, right, bottom) = self._drag
        x, y = self._fraction(event.position())
        if mode == "new":
            if abs(x - start_x) >= MIN_SIZE and abs(y - start_y) >= MIN_SIZE:
                self.crop = [min(x, start_x), min(y, start_y), max(x, start_x), max(y, start_y)]
        elif mode == "move":
            dx = min(1 - right, max(-left, x - start_x))
            dy = min(1 - bottom, max(-top, y - start_y))
            self.crop = [left + dx, top + dy, right + dx, bottom + dy]
        else:
            if "l" in mode:
                left = min(x, right - MIN_SIZE)
            if "r" in mode:
                right = max(x, left + MIN_SIZE)
            if "t" in mode:
                top = min(y, bottom - MIN_SIZE)
            if "b" in mode:
                bottom = max(y, top + MIN_SIZE)
            self.crop = [left, top, right, bottom]
        self.update()

    def mouseReleaseEvent(self, event):
        self._drag = None

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        page, box = self._page_rect(), self._crop_rect()
        painter.drawPixmap(page, self.pixmap, QRectF(self.pixmap.rect()))
        outside = QPainterPath()
        outside.addRect(page)
        outside.addRect(box)        # odd-even fill leaves the box itself clear
        painter.fillPath(outside, QColor(0, 0, 0, 130))
        painter.setPen(QPen(QColor("#7c7cf0"), 2))
        painter.drawRect(box)
        painter.setBrush(QColor("#7c7cf0"))
        for x in (box.left(), box.center().x(), box.right()):
            for y in (box.top(), box.center().y(), box.bottom()):
                if (x, y) != (box.center().x(), box.center().y()):
                    painter.drawRect(QRectF(x - 4, y - 4, 8, 8))


class CropDialog(QDialog):
    def __init__(self, image, adjust: Adjust, pages: int, apply_all: bool, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Adjust / Crop")
        self.resize(720, 780)
        self.view = CropView(to_pixmap(image), adjust)

        help_text = QLabel("Drag on the page to choose the area to keep. "
                           "Drag the handles to fine tune it.")
        help_text.setObjectName("muted")
        help_text.setWordWrap(True)

        self.apply_all = QCheckBox(f"Apply to all {pages} pages")
        self.apply_all.setChecked(apply_all)
        self.apply_all.setVisible(pages > 1)

        buttons = QHBoxLayout()
        for text, action in (("↺  Rotate left", lambda: self.view.rotate(-90)),
                             ("↻  Rotate right", lambda: self.view.rotate(90)),
                             ("Reset", self.view.reset)):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            buttons.addWidget(button)
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        apply = QPushButton("Apply")
        apply.setObjectName("primary")
        apply.setDefault(True)
        apply.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(apply)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.addWidget(help_text)
        layout.addWidget(self.view, 1)
        layout.addWidget(self.apply_all)
        layout.addLayout(buttons)
