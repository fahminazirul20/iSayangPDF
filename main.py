import sys

from PySide6.QtWidgets import QApplication

from app.ui import report
from app.ui.main_window import MainWindow
from app.version import APP_NAME, VERSION


def main() -> int:
    if len(sys.argv) == 3 and sys.argv[1] == "--selftest":
        from app.selftest import run

        return run(sys.argv[2])
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setStyle("Fusion")
    window = MainWindow()
    window.show()
    report.install(window.file_names)
    code = app.exec()
    report.shutdown()
    return code


if __name__ == "__main__":
    sys.exit(main())
