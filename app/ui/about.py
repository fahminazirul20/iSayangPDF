"""About page: version, developer and change history."""
import platform

from PySide6.QtCore import Qt, Signal, qVersion
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget

from ..version import APP_NAME, CHANGELOG, DEVELOPER, RELEASE_DATE, VERSION
from .theme import logo_pixmap


class AboutPage(QFrame):
    report_requested = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("card")
        body = QWidget()
        body.setObjectName("canvas")
        layout = QVBoxLayout(body)
        layout.setSpacing(8)

        logo = QLabel()
        logo.setPixmap(logo_pixmap(88))
        logo.setAlignment(Qt.AlignCenter)
        layout.addSpacing(12)
        layout.addWidget(logo)

        for text, name in ((APP_NAME, "title"), (f"Version {VERSION}  ·  {RELEASE_DATE}", "muted"),
                           (f"Developed by {DEVELOPER}", "heading"),
                           ("Works offline. Your files never leave this computer.", "muted")):
            label = QLabel(text)
            label.setObjectName(name)
            label.setAlignment(Qt.AlignCenter)
            label.setWordWrap(True)
            layout.addWidget(label)

        layout.addSpacing(10)
        report = QPushButton("Report a problem")
        report.clicked.connect(self.report_requested)
        layout.addWidget(report, 0, Qt.AlignCenter)
        layout.addSpacing(12)
        for version, changes in CHANGELOG:
            title = QLabel(f"What's in version {version}")
            title.setObjectName("heading")
            layout.addWidget(title)
            text = QLabel("\n".join(f"•  {change}" for change in changes))
            text.setWordWrap(True)
            layout.addWidget(text)

        layout.addSpacing(12)
        system = QLabel(f"Python {platform.python_version()}  ·  Qt {qVersion()}  ·  "
                        f"{platform.system()} {platform.release()}")
        system.setObjectName("muted")
        layout.addWidget(system)
        layout.addStretch()

        scroll = QScrollArea()
        scroll.setWidget(body)
        scroll.setWidgetResizable(True)
        scroll.viewport().setAutoFillBackground(False)
        body.setAutoFillBackground(False)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 20)
        outer.addWidget(scroll)
