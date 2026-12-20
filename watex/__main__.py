import os
import sys

from PySide6.QtCore import QEvent, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import __version__
from .mainwindow import APP, MainWindow


class App(QApplication):
    """macOS gives files opened from Finder as a FileOpen event, not in argv."""
    window = None
    pending = []

    def event(self, e):
        if e.type() == QEvent.FileOpen:
            if self.window:
                self.window.open_file(e.file())
            else:
                self.pending.append(e.file())
            return True
        return super().event(e)


def main():
    app = App(sys.argv)
    app.setApplicationName(APP)
    app.setOrganizationName(APP)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("watex")  # Linux: matches watex.desktop so the dock shows the right icon
    app.setWindowIcon(QIcon(os.path.join(os.path.dirname(__file__), "icon.png")))
    w = MainWindow()
    app.window = w
    w.restore_session([a for a in sys.argv[1:] if not a.startswith("-")] + app.pending)
    w.show()
    if "--self-test" in sys.argv:  # used by the build pipeline: start, then quit
        QTimer.singleShot(1500, app.quit)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
