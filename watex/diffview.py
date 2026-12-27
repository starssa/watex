"""Side-by-side compare window (like VS Code's diff editor), built on difflib."""
import difflib

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QTextCursor, QTextFormat
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QSplitter, QTextEdit,
                               QVBoxLayout, QWidget)

from .editor import LatexEditor
from .i18n import _

DEL, INS, MOD, PAD = "#ffd7d5", "#d4f7d8", "#fff3c4", "#f2f2f2"
DEL_CH, INS_CH = "#ff9e99", "#86e397"


def resizable(dialog):
    """Pop-ups open as normal windows that can be stretched, maximized and minimized.
    On GNOME (Ubuntu) a dialog that blocks its main window is otherwise attached to it as a sheet
    that can't be resized; exec() still makes the window block until it's closed."""
    dialog.setWindowFlags(Qt.Window | Qt.WindowTitleHint | Qt.WindowSystemMenuHint |
                          Qt.WindowMinMaxButtonsHint | Qt.WindowCloseButtonHint)
    dialog.setSizeGripEnabled(True)


def align(a, b):
    """Return (left_rows, right_rows, hunk_starts). A row is (text, original line no. or '',
    background colour or None, [(start, end) of changed characters])."""
    L, R, hunks = [], [], []
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == "equal":
            for k in range(i2 - i1):
                L.append((a[i1 + k], str(i1 + k + 1), None, []))
                R.append((b[j1 + k], str(j1 + k + 1), None, []))
            continue
        hunks.append(len(L))
        n = max(i2 - i1, j2 - j1)
        for k in range(n):
            la = a[i1 + k] if i1 + k < i2 else None
            rb = b[j1 + k] if j1 + k < j2 else None
            lch, rch = [], []
            if la is not None and rb is not None:  # changed line pair: mark the changed characters
                for o, x1, x2, y1, y2 in difflib.SequenceMatcher(None, la, rb, autojunk=False).get_opcodes():
                    if o != "equal":
                        lch.append((x1, x2))
                        rch.append((y1, y2))
            pair = la is not None and rb is not None
            L.append((la, str(i1 + k + 1), MOD if pair else DEL, lch) if la is not None else ("", "", PAD, []))
            R.append((rb, str(j1 + k + 1), MOD if pair else INS, rch) if rb is not None else ("", "", PAD, []))
    return L, R, hunks


class DiffView(QDialog):
    def __init__(self, left, right, left_title, right_title, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{left_title} ↔ {right_title}")
        resizable(self)
        self.resize(1200, 750)
        rows_l, rows_r, self.hunks = align(left.split("\n"), right.split("\n"))
        self.panes = []
        split = QSplitter()
        for title, rows, ch in ((left_title, rows_l, DEL_CH), (right_title, rows_r, INS_CH)):
            w = QWidget()
            v = QVBoxLayout(w)
            v.setContentsMargins(0, 0, 0, 0)
            v.addWidget(QLabel(f"<b>{title}</b>"))
            ed = LatexEditor()
            ed.setReadOnly(True)
            ed.setLineWrapMode(LatexEditor.NoWrap)  # wrapping would break the row alignment
            ed.setPlainText("\n".join(r[0] for r in rows))
            ed.line_labels = [r[1] for r in rows]
            ed.static_marks = self._marks(ed, rows, ch)
            ed._highlight_line()
            v.addWidget(ed)
            split.addWidget(w)
            self.panes.append(ed)
        a, b = self.panes
        a.verticalScrollBar().valueChanged.connect(b.verticalScrollBar().setValue)
        b.verticalScrollBar().valueChanged.connect(a.verticalScrollBar().setValue)
        a.horizontalScrollBar().valueChanged.connect(b.horizontalScrollBar().setValue)
        b.horizontalScrollBar().valueChanged.connect(a.horizontalScrollBar().setValue)

        bar = QHBoxLayout()
        self.info = QLabel()
        bar.addWidget(self.info)
        bar.addStretch()
        for text, step in (("▲ " + _("Previous change"), -1), ("▼ " + _("Next change"), 1)):
            btn = QPushButton(text)
            btn.clicked.connect(lambda _checked=False, s=step: self.jump(s))
            bar.addWidget(btn)
        lay = QVBoxLayout(self)
        lay.addLayout(bar)
        lay.addWidget(split)
        self.current = -1
        self.info.setText(_("Identical") if not self.hunks else _("{n} change(s)").format(n=len(self.hunks)))
        if self.hunks:
            self.jump(1)

    @staticmethod
    def _marks(ed, rows, char_colour):
        marks, doc = [], ed.document()
        for i, (_text, _num, bg, chars) in enumerate(rows):
            if not bg:
                continue
            block = doc.findBlockByNumber(i)
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(QColor(bg))
            s.format.setProperty(QTextFormat.FullWidthSelection, True)
            s.cursor = QTextCursor(block)
            marks.append(s)
            for a, b in chars:
                c = QTextEdit.ExtraSelection()
                c.format.setBackground(QColor(char_colour))
                c.cursor = QTextCursor(block)
                c.cursor.setPosition(block.position() + a)
                c.cursor.setPosition(block.position() + b, QTextCursor.KeepAnchor)
                marks.append(c)
        return marks

    def jump(self, step):
        if not self.hunks:
            return
        self.current = (self.current + step) % len(self.hunks)
        for ed in self.panes:
            ed.goto_line(self.hunks[self.current] + 1)
        self.info.setText(_("Change {i} of {n}").format(i=self.current + 1, n=len(self.hunks)))


if __name__ == "__main__":
    L, R, h = align(["a", "b", "c", "d"], ["a", "B", "c", "x", "d", "e"])
    assert len(L) == len(R) == 6 and h == [1, 3, 5], (L, R, h)
    assert L[1][2] and L[1][3] == [(0, 1)] and R[3][2] == INS and L[3][2] == PAD
    print("ok")
