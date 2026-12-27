"""Built-in PDF viewer (continuous pages) on Qt's PDFium-based QtPdf module.

Like Texmaker's internal viewer: reloads after each build keeping the position,
Ctrl+click jumps to the source (inverse search), forward search highlights a box.
"""
import re

from PySide6.QtCore import QBuffer, QByteArray, QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QShortcut
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMenu, QScrollArea, QSpinBox, QToolButton,
                               QVBoxLayout, QWidget)

from .i18n import _
from .theme import glyph_icon

GAP = 12


class _Canvas(QWidget):
    clicked = Signal(int, float, float)  # page, x, y in PDF points

    def __init__(self, viewer):
        super().__init__()
        self.v = viewer
        self.rects = []
        self.cache = {}
        self.mark = None  # (page, QRectF in points)
        self.setMouseTracking(True)

    def layout_pages(self):
        doc, s = self.v.doc, self.v.scale
        sizes = [doc.pagePointSize(i) * s for i in range(doc.pageCount())]
        width = int(max((z.width() for z in sizes), default=0)) + 2 * GAP
        y, self.rects = GAP, []
        for z in sizes:
            self.rects.append(QRectF((width - z.width()) / 2, y, z.width(), z.height()))
            y += z.height() + GAP
        self.cache.clear()
        self.setFixedSize(QSize(width, int(y)))
        self.update()

    def page_at(self, y):
        for i, r in enumerate(self.rects):
            if y <= r.bottom() + GAP:
                return i
        return max(0, len(self.rects) - 1)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(e.rect(), QColor("#808080"))
        dpr = self.devicePixelRatioF()
        for i, r in enumerate(self.rects):
            if not r.intersects(QRectF(e.rect())):
                continue
            key = (i, round(self.v.scale, 3))
            img = self.cache.get(key)
            if img is None:
                img = self.v.doc.render(i, QSize(int(r.width() * dpr), int(r.height() * dpr)))
                img.setDevicePixelRatio(dpr)
                if len(self.cache) > 12:  # shortcut: tiny FIFO cache, fine for normal course notes
                    self.cache.pop(next(iter(self.cache)))
                self.cache[key] = img
            p.fillRect(r, Qt.white)
            p.drawImage(r.topLeft(), img)
        if self.mark:
            page, box = self.mark
            r, s = self.rects[page], self.v.scale
            p.fillRect(QRectF(r.left() + box.left() * s, r.top() + box.top() * s,
                              box.width() * s, box.height() * s), QColor(255, 200, 0, 90))

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and e.modifiers() & Qt.ControlModifier:
            pos = e.position()
            i = self.page_at(pos.y())
            r = self.rects[i]
            self.clicked.emit(i, (pos.x() - r.left()) / self.v.scale, (pos.y() - r.top()) / self.v.scale)

    def contextMenuEvent(self, e):
        pos = e.pos()
        if not self.rects:
            return
        i = self.page_at(pos.y())
        r = self.rects[i]
        m = QMenu(self)
        m.addAction(_("Go to source here"), lambda: self.clicked.emit(
            i, (pos.x() - r.left()) / self.v.scale, (pos.y() - r.top()) / self.v.scale))
        m.addSeparator()
        m.addAction(_("Zoom in"), lambda: self.v.zoom(1.2))
        m.addAction(_("Zoom out"), lambda: self.v.zoom(1 / 1.2))
        m.addAction(_("Fit to width"), self.v.set_fit_width)
        m.exec(e.globalPos())

    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.v.zoom(1.1 if e.angleDelta().y() > 0 else 1 / 1.1)
        else:
            e.ignore()


class PdfViewer(QWidget):
    inverseSearch = Signal(int, float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.doc = QPdfDocument(self)
        self.buffer = None
        self.path = ""
        self._lines = {}
        self.scale = 1.0
        self.fit_width = True

        self.canvas = _Canvas(self)
        self.canvas.clicked.connect(self.inverseSearch)
        self.area = QScrollArea()
        self.area.setLayoutDirection(Qt.LeftToRight)  # pages keep their own direction
        self.area.setWidget(self.canvas)
        self.area.setAlignment(Qt.AlignHCenter)
        self.area.verticalScrollBar().valueChanged.connect(self._update_page_box)

        bar = QHBoxLayout()
        bar.setContentsMargins(4, 2, 4, 2)
        def btn(glyph, tip, fn):
            b = QToolButton(toolTip=_(tip), autoRaise=True)
            b.setIcon(glyph_icon(glyph, "#374151"))
            b.setIconSize(QSize(18, 18))
            b.clicked.connect(fn)
            bar.addWidget(b)
        btn("−", "Zoom out (Ctrl+wheel)", lambda: self.zoom(1 / 1.2))
        btn("+", "Zoom in (Ctrl+wheel)", lambda: self.zoom(1.2))
        btn("↔", "Fit to window width", self.set_fit_width)
        btn("✎", "Show this place in the source (or Ctrl+click in the PDF)", self.source_here)
        bar.addStretch()
        self.page_box = QSpinBox(minimum=1, maximum=1)
        self.page_box.editingFinished.connect(lambda: self.goto_page(self.page_box.value() - 1))
        self.count = QLabel("/ 0")
        bar.addWidget(QLabel(_("Page")))
        bar.addWidget(self.page_box)
        bar.addWidget(self.count)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addLayout(bar)
        lay.addWidget(self.area)
        QShortcut(QKeySequence(Qt.Key_PageDown), self.area, lambda: self.goto_page(self.current_page() + 1))
        QShortcut(QKeySequence(Qt.Key_PageUp), self.area, lambda: self.goto_page(self.current_page() - 1))
        self.mark_timer = QTimer(self, singleShot=True, interval=2500)
        self.mark_timer.timeout.connect(self._clear_mark)

    def load(self, path):
        """(Re)load from memory so the file is never locked (pdflatex on Windows can't
        overwrite a PDF another program holds open)."""
        try:
            with open(path, "rb") as fh:
                data = fh.read()
        except OSError:
            return False
        sb = self.area.verticalScrollBar()
        frac = sb.value() / max(1, sb.maximum()) if path == self.path else 0
        old = self.buffer
        self.buffer = QBuffer()
        self.buffer.setData(QByteArray(data))
        self.buffer.open(QBuffer.ReadOnly)
        self.doc.load(self.buffer)
        self._lines = {}  # page -> text lines with their boxes, for word_at
        if old:
            old.close()
        if self.doc.status() != QPdfDocument.Status.Ready:
            return False
        self.path = path
        self.page_box.setMaximum(max(1, self.doc.pageCount()))
        self.count.setText(f"/ {self.doc.pageCount()}")
        self._relayout()
        sb.setValue(int(frac * sb.maximum()))
        return True

    def _relayout(self):
        if self.fit_width and self.doc.pageCount():
            w = self.doc.pagePointSize(0).width()
            self.scale = max(0.2, (self.area.viewport().width() - 2 * GAP) / w)
        self.canvas.layout_pages()
        self._update_page_box()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fit_width and self.doc.pageCount():
            self._relayout()

    def zoom(self, factor):
        sb = self.area.verticalScrollBar()
        frac = sb.value() / max(1, sb.maximum())
        self.fit_width = False
        self.scale = min(6.0, max(0.2, self.scale * factor))
        self._relayout()
        sb.setValue(int(frac * sb.maximum()))

    def set_fit_width(self):
        self.fit_width = True
        self._relayout()

    def current_page(self):
        return self.canvas.page_at(self.area.verticalScrollBar().value() + self.area.viewport().height() / 3)

    def _update_page_box(self):
        if self.canvas.rects:
            self.page_box.setValue(self.current_page() + 1)

    def goto_page(self, i):
        if 0 <= i < len(self.canvas.rects):
            self.area.verticalScrollBar().setValue(int(self.canvas.rects[i].top() - GAP))

    def word_at(self, page, x, y):
        """(word, word before, word after) printed at a PDF point, '' when none. Qt finds a
        word's box from its index in the page text, so first find the text line, then its words."""
        if not 0 <= page < self.doc.pageCount():
            return "", "", ""
        lines = self._lines.get(page)
        if lines is None:
            text, lines, pos = self.doc.getAllText(page).text(), [], 0
            for part in re.split(r"(\r\n|\n|\r)", text):
                if part and part not in "\r\n":
                    lines.append((pos, part, self.doc.getSelectionAtIndex(page, pos, len(part)).boundingRectangle()))
                pos += len(part)
            self._lines[page] = lines
        hit = [ln for ln in lines if ln[2].adjusted(-1, -2, 1, 2).contains(QPointF(x, y))]
        if not hit:
            return "", "", ""
        start, part, _box = min(hit, key=lambda ln: ln[2].height())
        words = list(re.finditer(r"\w[\w'’-]*", part))
        for k, m in enumerate(words):
            box = self.doc.getSelectionAtIndex(page, start + m.start(), len(m.group())).boundingRectangle()
            if box.left() - 2 <= x <= box.right() + 2:
                return (m.group(), words[k - 1].group() if k else "", words[k + 1].group() if k + 1 < len(words) else "")
        return "", "", ""

    def source_here(self):
        """Inverse search for the middle of what is on screen."""
        if not self.canvas.rects:
            return
        vp = self.area.viewport()
        y = self.area.verticalScrollBar().value() + vp.height() / 3
        x = self.area.horizontalScrollBar().value() + vp.width() / 2
        i = self.canvas.page_at(y)
        r = self.canvas.rects[i]
        self.inverseSearch.emit(i, max(0.0, (x - r.left()) / self.scale), max(0.0, (y - r.top()) / self.scale))

    def show_position(self, page, x, y, w, h):
        """Forward search: scroll to and briefly highlight a box (PDF points)."""
        if not 0 <= page < len(self.canvas.rects):
            return
        box = QRectF(x, y, w if w > 0 else 200, h if h > 0 else 12).adjusted(-3, -3, 3, 3)
        self.canvas.mark = (page, box)
        r = self.canvas.rects[page]
        target = r.top() + y * self.scale - self.area.viewport().height() / 3
        self.area.verticalScrollBar().setValue(int(target))
        self.area.horizontalScrollBar().setValue(int(r.left() + x * self.scale - 40))
        self.canvas.update()
        self.mark_timer.start()

    def _clear_mark(self):
        self.canvas.mark = None
        self.canvas.update()
