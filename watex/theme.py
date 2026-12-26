"""WaTex look: light, flat, blue accent. Used with Qt's Fusion style so it looks the same on every OS."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap

ACCENT = "#2f6fd6"


def glyph_icon(text, color=ACCENT, bold=False, italic=False, underline=False, size=64):
    """Icon drawn from a character, so it looks the same on every OS without image files."""
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    f = QFont()
    f.setPixelSize(int(size * {1: 0.74, 2: 0.6}.get(len(text), 0.46)))
    f.setBold(bold)
    f.setItalic(italic)
    f.setUnderline(underline)
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(pm.rect(), Qt.AlignCenter, text)
    p.end()
    return QIcon(pm)


STYLE = f"""
QMainWindow, QDialog {{ background: #f4f6fa; }}
QToolTip {{ background: #1f2937; color: white; border: none; padding: 5px 8px; border-radius: 4px; }}

/* ---- ribbon */
QToolBar#ribbonBar {{ background: white; border: none; border-bottom: 1px solid #dde3ec; padding: 0; spacing: 0; }}
QTabWidget#ribbon::pane {{ border: none; background: white; }}
QTabWidget#ribbon > QTabBar {{ background: {ACCENT}; }}
QTabWidget#ribbon > QTabBar::tab {{
    background: transparent; color: #e8efff; padding: 7px 16px; border: none; font-weight: 600; }}
QTabWidget#ribbon > QTabBar::tab:hover {{ background: rgba(255, 255, 255, 0.16); color: white; }}
QTabWidget#ribbon > QTabBar::tab:selected {{
    background: white; color: {ACCENT}; border-top-left-radius: 6px; border-top-right-radius: 6px; }}
QWidget#ribbonPage, QScrollArea {{ background: white; }}
QWidget#quickAccess {{ background: {ACCENT}; }}
QWidget#quickAccess QToolButton {{ border: none; border-radius: 5px; padding: 3px; }}
QWidget#quickAccess QToolButton:hover {{ background: rgba(255, 255, 255, 0.2); }}
QFrame#ribbonSeparator {{ color: #e3e8f0; margin: 6px 2px 10px 2px; }}
QLabel#ribbonGroupTitle {{ color: #7b8494; font-size: 8pt; padding-top: 1px; }}
QWidget#ribbonPage QToolButton, QWidget#symbolPanel QToolButton {{
    border: 1px solid transparent; border-radius: 6px; padding: 2px 4px; color: #1f2937; }}
QWidget#ribbonPage QToolButton:hover, QWidget#symbolPanel QToolButton:hover {{
    background: #eaf1fd; border-color: #c9dbf8; }}
QWidget#ribbonPage QToolButton:pressed, QWidget#symbolPanel QToolButton:pressed {{ background: #d6e4fb; }}
QWidget#ribbonPage QToolButton::menu-indicator {{ image: none; width: 0; }}
QWidget#ribbonPage QToolButton[popupMode="1"] {{ padding-right: 14px; }}
QWidget#ribbonPage QToolButton::menu-button {{
    border: none; border-left: 1px solid transparent; border-top-right-radius: 6px; border-bottom-right-radius: 6px;
    width: 13px; background: transparent; }}
QWidget#ribbonPage QToolButton::menu-button:hover {{ background: #d6e4fb; border-left-color: #c9dbf8; }}
QWidget#ribbonPage QToolButton::menu-arrow {{ width: 7px; height: 7px; }}
QToolButton#symbolButton {{ font-size: 13pt; }}
QWidget#symbolPanel {{ background: white; }}

/* ---- small icon bars above the source and the PDF */
QToolBar#paneBar {{ background: transparent; border: none; spacing: 1px; padding: 0 2px; }}
QToolBar#paneBar QToolButton {{ border-radius: 5px; padding: 3px; }}
QToolBar#paneBar QToolButton:hover {{ background: #eaf1fd; }}

/* ---- document tabs, editor, panels */
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{ background: #e9edf3; color: #4b5563; padding: 6px 14px; border: none; margin-right: 1px; }}
QTabBar::tab:selected {{ background: white; color: #111827; border-top: 2px solid {ACCENT}; }}
QTabBar::tab:hover:!selected {{ background: #dfe5ee; }}
QPlainTextEdit, QTextBrowser, QTreeWidget {{ background: white; border: none; selection-background-color: #cfe0fb;
    selection-color: #111827; }}
QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: #eef1f6; color: #374151; padding: 5px 8px; font-weight: 600; }}
QTreeWidget::item {{ padding: 2px 0; }}
QTreeWidget::item:selected {{ background: #e3edfd; color: #111827; }}
QHeaderView::section {{ background: #f4f6fa; border: none; border-bottom: 1px solid #e3e8f0; padding: 4px 6px; color: #4b5563; }}
QSplitter::handle {{ background: #e3e8f0; }}
QSplitter::handle:horizontal {{ width: 3px; }}

/* ---- inputs and buttons */
QLineEdit, QComboBox, QPlainTextEdit#aiInput {{
    background: white; border: 1px solid #cfd6e2; border-radius: 6px; padding: 4px 6px; }}
QLineEdit:focus, QComboBox:focus {{ border-color: {ACCENT}; }}
QPushButton {{ background: white; border: 1px solid #cfd6e2; border-radius: 6px; padding: 5px 14px; color: #1f2937; }}
QPushButton:hover {{ background: #eaf1fd; border-color: #b9cff5; }}
QPushButton:default {{ background: {ACCENT}; color: white; border-color: {ACCENT}; }}
QToolBar {{ background: #f4f6fa; border: none; spacing: 2px; }}
QToolBar QToolButton {{ border-radius: 5px; padding: 3px 6px; }}
QToolBar QToolButton:hover {{ background: #eaf1fd; }}
QToolBar QToolButton:checked {{ background: #d6e4fb; color: {ACCENT}; }}

/* ---- menus and status bar */
QMenuBar {{ background: #f4f6fa; }}
QMenuBar::item:selected {{ background: #e3edfd; border-radius: 4px; }}
QMenu {{ background: white; border: 1px solid #dde3ec; padding: 4px; }}
QMenu::item {{ padding: 5px 22px 5px 14px; border-radius: 4px; }}
QMenu::item:selected {{ background: #e3edfd; color: #111827; }}
QStatusBar {{ background: {ACCENT}; color: white; }}
QStatusBar QLabel {{ color: white; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #c9d1dd; border-radius: 4px; min-height: 24px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #c9d1dd; border-radius: 4px; min-width: 24px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
"""
