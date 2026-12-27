import os
import sys

from PySide6.QtCore import QEvent, QSettings, Qt, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from . import __version__, i18n, theme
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


def restore_system_library_path():
    """The packaged app (PyInstaller) points LD_LIBRARY_PATH at its own bundled libraries, and
    every program we start inherits it: pdflatex then loads our older libstdc++ and fails.
    The loader read the variable when WaTex started, so resetting it only affects children."""
    if not getattr(sys, "frozen", False):
        return
    for var in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        orig = os.environ.pop(var + "_ORIG", None)  # PyInstaller saves the user's own value here
        if orig is not None:
            os.environ[var] = orig
        else:
            os.environ.pop(var, None)


def main():
    restore_system_library_path()
    app = App(sys.argv)
    app.setApplicationName(APP)
    app.setOrganizationName(APP)
    app.setApplicationVersion(__version__)
    i18n.setup(QSettings(APP, APP).value("language", i18n.default_language()))
    if i18n.right_to_left():
        app.setLayoutDirection(Qt.RightToLeft)  # Arabic: the interface reads from the right
    app.setStyle("Fusion")  # same look on Windows, macOS and Linux
    app.setStyleSheet(theme.STYLE)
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
