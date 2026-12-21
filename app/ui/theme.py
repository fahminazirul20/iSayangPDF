"""Colours, stylesheet and icons."""
import tempfile
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

LIGHT = dict(bg="#f4f5fa", card="#ffffff", side="#161a2e", border="#e4e6ef", text="#1c2033",
             muted="#7a8099", accent="#5b5bd6", hover="#4a4ac4", soft="#eeeefc", field="#fafbfe")
DARK = dict(bg="#10121c", card="#1a1d2b", side="#0b0d15", border="#2b2f42", text="#e8eaf4",
            muted="#8d93ad", accent="#7c7cf0", hover="#9090f5", soft="#282a48", field="#151826")

_symbols = None

STYLE = """
QWidget {{ font-family: "Segoe UI"; font-size: 10pt; color: {text}; }}
QMainWindow, QDialog, #root {{ background: {bg}; }}
QToolTip {{ background: {card}; color: {text}; border: 1px solid {border}; padding: 4px; }}

#sidebar {{ background: {side}; }}
#brand {{ color: white; font-size: 14pt; font-weight: 600; }}
#sideMuted {{ color: #8b91ae; font-size: 9pt; }}
#nav, #sideButton {{ background: transparent; color: #c3c7da; border: none; border-radius: 10px;
    padding: 11px 14px; text-align: left; }}
#nav:hover, #sideButton:hover {{ background: #252a45; color: white; }}
#nav:checked {{ background: {accent}; color: white; font-weight: 600; }}

#card {{ background: {card}; border: 1px solid {border}; border-radius: 14px; }}
#title {{ font-size: 18pt; font-weight: 600; }}
#heading {{ font-size: 11pt; font-weight: 600; }}
#muted {{ color: {muted}; }}

QPushButton {{ background: {card}; border: 1px solid {border}; border-radius: 8px; padding: 7px 14px; }}
QPushButton:hover {{ border-color: {accent}; background: {soft}; }}
QPushButton:disabled {{ color: {muted}; background: {bg}; border-color: {border}; }}
QPushButton#primary {{ background: {accent}; border: none; color: white; font-weight: 600; padding: 10px 26px; }}
QPushButton#primary:hover {{ background: {hover}; }}
QPushButton#primary:disabled {{ background: {border}; color: {muted}; }}

QListWidget {{ background: {field}; border: 1px dashed {border}; border-radius: 10px; padding: 6px; outline: 0; }}
QListWidget::item {{ padding: 9px 6px; border-radius: 7px; }}
QListWidget::item:hover {{ background: {soft}; }}
QListWidget::item:selected {{ background: {soft}; color: {text}; }}

QLineEdit, QComboBox, QSpinBox {{ background: {field}; border: 1px solid {border}; border-radius: 8px;
    padding: 6px 10px; selection-background-color: {accent}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{ border-color: {accent}; }}
QComboBox QAbstractItemView {{ background: {card}; border: 1px solid {border};
    selection-background-color: {soft}; selection-color: {text}; }}

QCheckBox::indicator, QListWidget::indicator {{ width: 15px; height: 15px; border: 1px solid {muted};
    border-radius: 4px; background: {card}; }}
QCheckBox::indicator:checked, QListWidget::indicator:checked {{ background: {accent};
    border-color: {accent}; image: url("{check}"); }}
QComboBox::drop-down {{ border: none; width: 28px; }}
QComboBox::down-arrow {{ image: url("{arrow}"); width: 12px; height: 12px; }}

QProgressBar {{ background: {border}; border: none; border-radius: 4px; max-height: 8px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 4px; }}

QScrollArea, #canvas {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {border}; border-radius: 5px; min-height: 30px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {border}; border-radius: 5px; min-width: 30px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QSplitter::handle {{ background: transparent; width: 12px; }}
"""


def _symbol(name: str, char: str, color: str) -> str:
    """Save an icon-font symbol as a PNG, because stylesheets can only load image files."""
    global _symbols
    if _symbols is None:
        _symbols = tempfile.TemporaryDirectory(prefix="fileconverter_ui_")
    path = Path(_symbols.name) / f"{name}_{color.lstrip('#')}.png"
    if not path.exists():
        glyph_icon(char, color, 48).pixmap(48, 48).save(str(path))
    return path.as_posix()


def stylesheet(dark: bool) -> str:
    colors = DARK if dark else LIGHT
    return STYLE.format(**colors, check=_symbol("check", "\uE73E", "#ffffff"),
                        arrow=_symbol("arrow", "\uE70D", colors["muted"]))


def glyph_icon(char: str, color: str = "#c3c7da", size: int = 40) -> QIcon:
    """Icon drawn from the Windows icon font."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    font = QFont("Segoe MDL2 Assets")
    font.setPixelSize(int(size * 0.8))
    painter.setFont(font)
    painter.setPen(QColor(color))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, char)
    painter.end()
    return QIcon(pixmap)


def logo_pixmap(size: int = 64) -> QPixmap:
    """The iSayangPDF app icon at the requested size."""
    import base64
    from .logo import LOGO_PNG_BASE64
    pixmap = QPixmap()
    pixmap.loadFromData(base64.b64decode(LOGO_PNG_BASE64), "PNG")
    return pixmap.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)


def badge(text: str, color: str, size: int = 64) -> QPixmap:
    """Rounded coloured square with a short label (file types and app logo)."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawRoundedRect(QRectF(0, 0, size, size), size * 0.24, size * 0.24)
    font = QFont("Segoe UI")
    font.setPixelSize(int(size * (0.34 if len(text) > 2 else 0.46)))
    font.setBold(True)
    painter.setFont(font)
    painter.setPen(QColor("white"))
    painter.drawText(pixmap.rect(), Qt.AlignCenter, text)
    painter.end()
    return pixmap


KIND_BADGES = {"word": ("DOC", "#2b6cd4"), "slides": ("PPT", "#d9622b"), "sheet": ("XLS", "#1f8f5f"),
               "image": ("IMG", "#8a4fd0"), "pdf": ("PDF", "#d64550")}
