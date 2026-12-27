"""LaTeX source editor: line numbers, syntax highlighting, completion, error marks."""
import os
import re

from PySide6.QtCore import QRect, QSize, Qt, QStringListModel, QTimer, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QPainter, QSyntaxHighlighter,
                           QTextCharFormat, QTextCursor, QTextFormat)
from PySide6.QtWidgets import QCompleter, QPlainTextEdit, QTextEdit, QWidget

from . import completions

COMMANDS = sorted(set("""
documentclass usepackage begin end section subsection subsubsection chapter part paragraph
label ref eqref pageref cite citep citet footnote textbf textit emph underline texttt textsc
item includegraphics caption centering frac dfrac tfrac sqrt sum prod int iint lim infty
alpha beta gamma delta epsilon varepsilon theta lambda mu pi sigma phi varphi omega Delta Omega
left right mathbb mathcal mathrm mathbf vec overline hat cdot cdots ldots times leq geq neq
approx in notin subset subseteq cup cap forall exists Rightarrow Leftrightarrow mapsto to
newcommand renewcommand input include title author date maketitle tableofcontents
hline cline multicolumn vspace hspace newline newpage noindent bigskip medskip smallskip
bibliography bibliographystyle printbibliography addbibresource displaystyle text quad qquad
""".split()))
ENVIRONMENTS = "document itemize enumerate description figure table tabular center equation equation* align align* gather array matrix pmatrix bmatrix cases theorem proof minipage verbatim frame".split()


class LatexHighlighter(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)

        def fmt(color, bold=False, italic=False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(QFont.Bold)
            f.setFontItalic(italic)
            return f
        self.rules = [
            (re.compile(r"\\[A-Za-z@]+\*?|\\."), fmt("#1f5fbf")),
            (re.compile(r"(?<=\\begin\{)[^}]*|(?<=\\end\{)[^}]*"), fmt("#a0522d", bold=True)),
            (re.compile(r"\\(?:part|chapter|(?:sub){0,2}section)\*?\{[^}]*\}"), fmt("#8b008b", bold=True)),
            (re.compile(r"[{}\[\]]"), fmt("#b8860b")),
            (re.compile(r"\$\$.*?\$\$|(?<!\\)\$.*?(?<!\\)\$|\\\(.*?\\\)|\\\[.*?\\\]"), fmt("#007a33")),
        ]
        self.comment = fmt("#808080", italic=True)

    def highlightBlock(self, text):
        for rx, f in self.rules:
            for m in rx.finditer(text):
                self.setFormat(m.start(), m.end() - m.start(), f)
        m = re.search(r"(?<!\\)%", text)
        if m:
            self.setFormat(m.start(), len(text) - m.start(), self.comment)


class _Gutter(QWidget):
    def __init__(self, editor):
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self):
        return QSize(self.editor.gutter_width(), 0)

    def paintEvent(self, e):
        self.editor.paint_gutter(e)


class LatexEditor(QPlainTextEdit):
    modifiedChanged = Signal(bool)

    def __init__(self, path="", parent=None):
        super().__init__(parent)
        self.path = path
        self.setLayoutDirection(Qt.LeftToRight)  # LaTeX source stays left-to-right, also in the Arabic interface
        f = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        # nicer coding fonts when installed; Qt falls back down the list
        f.setFamilies(["Cascadia Code", "JetBrains Mono", "Fira Code", "Consolas", "Menlo", "DejaVu Sans Mono", f.family()])
        f.setPointSize(11)
        self.setFont(f)
        self.setLineWrapMode(QPlainTextEdit.WidgetWidth)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)
        self.highlighter = LatexHighlighter(self.document())
        self.error_lines = set()
        self.occ = []            # (start, end) cursor pairs for "Change All Occurrences"
        self.static_marks = []   # extra selections that stay (used by the diff view)
        self.line_labels = None  # gutter text override (diff view shows original line numbers)
        self._occ_pending = False
        self.document().contentsChange.connect(self._occ_changed)
        self.gutter = _Gutter(self)
        self.blockCountChanged.connect(lambda _n: self.setViewportMargins(self.gutter_width(), 0, 0, 0))
        self.updateRequest.connect(self._update_gutter)
        self.cursorPositionChanged.connect(self._highlight_line)
        self.document().modificationChanged.connect(self.modifiedChanged)
        self.setViewportMargins(self.gutter_width(), 0, 0, 0)
        self._highlight_line()

        self.completer = QCompleter(self)
        self.completer.setWidget(self)
        self.completer.setCaseSensitivity(Qt.CaseSensitive)
        self.completer.setCompletionMode(QCompleter.PopupCompletion)
        self.completer.activated.connect(self._insert_completion)
        self.completer.setModel(QStringListModel(self.completer))
        self.bin_dir = ""  # TeX folder, set by the main window; used to find package files
        self.refresh_completions()

    # ---- files
    def load(self, path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            self.setPlainText(fh.read())
        self.path = path
        self.document().setModified(False)
        self.refresh_completions()

    def save(self, path=None):
        path = path or self.path
        tmp = path + ".watex-tmp"  # write then rename so a crash never truncates the user's file
        with open(tmp, "w", encoding="utf-8", newline="") as fh:
            fh.write(self.toPlainText())
        os.replace(tmp, path)
        self.path = path
        self.document().setModified(False)

    # ---- gutter
    def gutter_width(self):
        return 14 + self.fontMetrics().horizontalAdvance("9") * max(3, len(str(self.blockCount())))

    def _update_gutter(self, rect, dy):
        if dy:
            self.gutter.scroll(0, dy)
        else:
            self.gutter.update(0, rect.y(), self.gutter.width(), rect.height())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        cr = self.contentsRect()
        self.gutter.setGeometry(QRect(cr.left(), cr.top(), self.gutter_width(), cr.height()))

    def paint_gutter(self, e):
        p = QPainter(self.gutter)
        p.fillRect(e.rect(), QColor("#f0f0f0"))
        block = self.firstVisibleBlock()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        h = self.fontMetrics().height()
        while block.isValid() and top <= e.rect().bottom():
            bottom = top + round(self.blockBoundingRect(block).height())
            if block.isVisible() and bottom >= e.rect().top():
                n = block.blockNumber() + 1
                if n in self.error_lines:
                    p.fillRect(0, top, self.gutter.width(), h, QColor("#ffb0b0"))
                p.setPen(QColor("#888"))
                label = str(n) if self.line_labels is None else self.line_labels[n - 1]
                p.drawText(0, top, self.gutter.width() - 6, h, Qt.AlignRight, label)
            block = block.next()
            top = bottom

    def _highlight_line(self):
        sel = QTextEdit.ExtraSelection()
        sel.format.setBackground(QColor("#eef4ff"))
        sel.format.setProperty(QTextFormat.FullWidthSelection, True)
        sel.cursor = self.textCursor()
        sel.cursor.clearSelection()
        sels = [sel] + self.static_marks
        if self.occ and not self._cursor_occ():
            self.exit_occurrences()  # cursor left the occurrences: VS Code ends the mode too
        for s, e in self.occ:
            o = QTextEdit.ExtraSelection()
            o.format.setBackground(QColor("#ffe28a"))
            o.cursor = QTextCursor(self.document())
            o.cursor.setPosition(s.position())
            o.cursor.setPosition(e.position(), QTextCursor.KeepAnchor)
            sels.append(o)
        self.setExtraSelections(sels)

    # ---- Change All Occurrences (VS Code Ctrl+F2)
    def change_all_occurrences(self, span=None):
        """Select every occurrence of the selection (or of the word under the cursor), only between
        positions span=(start, end) when given; typing in one then edits them all. Returns how many."""
        self.exit_occurrences()
        c = self.textCursor()
        whole = not c.hasSelection()
        if whole:
            c.select(QTextCursor.WordUnderCursor)
        text = c.selectedText()
        if not text or "\u2029" in text:  # multi-line selections are not supported
            return 0
        pattern = re.escape(text)
        if whole:
            pattern = rf"(?<!\w){pattern}(?!\w)"
        doc = self.document()
        for m in re.finditer(pattern, doc.toPlainText()):
            if span and not (span[0] <= m.start() and m.end() <= span[1]):
                continue
            s = QTextCursor(doc)
            s.setPosition(m.start())
            s.setKeepPositionOnInsert(True)  # text typed at the start belongs to the occurrence
            e = QTextCursor(doc)
            e.setPosition(m.end())
            self.occ.append((s, e))
        if not self.occ:
            return 0
        if not self._cursor_occ():  # cursor outside the lines: work from the first occurrence there
            c = QTextCursor(doc)
            c.setPosition(self.occ[0][0].position())
        start = c.selectionStart()
        c.setPosition(start)
        c.setPosition(start + len(text), QTextCursor.KeepAnchor)
        self.setTextCursor(c)
        self._highlight_line()
        return len(self.occ)

    def exit_occurrences(self):
        if self.occ:
            self.occ = []
            self._highlight_line()

    def _cursor_occ(self):
        p = self.textCursor().position()
        return next((o for o in self.occ if o[0].position() <= p <= o[1].position()), None)

    def _occ_text(self, o):
        c = QTextCursor(self.document())
        c.setPosition(o[0].position())
        c.setPosition(o[1].position(), QTextCursor.KeepAnchor)
        return c.selectedText()

    def _occ_changed(self, *_):
        # copy after Qt finishes its own edit; editing the document inside this signal is unsafe
        if self.occ and not self._occ_pending:
            self._occ_pending = True
            QTimer.singleShot(0, self._occ_propagate)

    def _occ_propagate(self):
        self._occ_pending = False
        prim = self._cursor_occ()
        if not prim:
            self.exit_occurrences()
            return
        text = self._occ_text(prim)
        c = QTextCursor(self.document())
        c.joinPreviousEditBlock()  # one Ctrl+Z undoes the change everywhere
        for o in self.occ:
            if o is not prim and self._occ_text(o) != text:
                c.setPosition(o[0].position())
                c.setPosition(o[1].position(), QTextCursor.KeepAnchor)
                c.insertText(text)
        c.endEditBlock()
        self._highlight_line()

    def set_error_lines(self, lines):
        self.error_lines = set(lines)
        self.gutter.update()

    # ---- navigation
    def goto_line(self, line):
        block = self.document().findBlockByNumber(max(0, line - 1))
        c = QTextCursor(block)
        self.setTextCursor(c)
        self.centerCursor()
        self.setFocus()

    def place_on_word(self, line, word, before="", after=""):
        """Put the cursor on `word` in `line` (or a neighbouring line) and flash it, as after a
        click in the PDF. When it appears several times, the PDF's neighbouring words decide."""
        if not word:
            return False
        rx = re.compile(r"(?<!\w)" + re.escape(word) + r"(?!\w)")
        for ln in (line, line + 1, line - 1):
            block = self.document().findBlockByNumber(ln - 1)
            if not block.isValid():
                continue
            text = block.text()
            spots = list(rx.finditer(text))
            if not spots:
                continue

            def score(m):  # neighbours printed next to it in the PDF also sit next to it here
                return (bool(before) and before in text[max(0, m.start() - 40):m.start()]) + \
                       (bool(after) and after in text[m.end():m.end() + 40])
            m = max(spots, key=score)
            c = QTextCursor(block)
            c.setPosition(block.position() + m.start())
            self.setTextCursor(c)
            self.centerCursor()
            self.flash(block.position() + m.start(), block.position() + m.end())
            return True
        return False

    def flash(self, start, end, ms=1500):
        """Highlight a span for a moment."""
        mark = QTextEdit.ExtraSelection()
        mark.format.setBackground(QColor("#ffe28a"))
        mark.cursor = QTextCursor(self.document())
        mark.cursor.setPosition(start)
        mark.cursor.setPosition(end, QTextCursor.KeepAnchor)
        self.static_marks.append(mark)
        self._highlight_line()

        def clear():
            if mark in self.static_marks:
                self.static_marks.remove(mark)
                self._highlight_line()
        QTimer.singleShot(ms, clear)

    def current_line(self):
        return self.textCursor().blockNumber() + 1

    # ---- editing helpers
    def toggle_comment(self):
        c = self.textCursor()
        start = self.document().findBlock(c.selectionStart())
        end = self.document().findBlock(c.selectionEnd())
        c.beginEditBlock()
        uncomment = all(x.text().lstrip().startswith("%") for x in self._blocks(start, end))
        for b in self._blocks(start, end):
            bc = QTextCursor(b)
            if uncomment:
                i = b.text().index("%")
                bc.setPosition(b.position() + i)
                bc.setPosition(b.position() + i + 1, QTextCursor.KeepAnchor)
                bc.removeSelectedText()
            else:
                bc.insertText("% ")
        c.endEditBlock()

    @staticmethod
    def _blocks(start, end):
        b = start
        while b.isValid():
            yield b
            if b == end:
                break
            b = b.next()

    def wrap_selection(self, before, after):
        c = self.textCursor()
        text = c.selectedText()
        c.insertText(before + text + after)
        if not text:
            c.movePosition(QTextCursor.Left, n=len(after))
            self.setTextCursor(c)

    def ensure_package(self, name, options=""):
        """Add \\usepackage{name} to the preamble if the document doesn't load it yet.
        Returns True if added, False if already there, None if this file has no preamble."""
        text = self.toPlainText()
        start = text.find("\\documentclass")
        if start < 0:
            return None
        if name in completions.loaded_packages(text, os.path.dirname(self.path) if self.path else ""):
            return False
        return self.add_to_preamble(f"\\usepackage[{options}]{{{name}}}" if options else f"\\usepackage{{{name}}}",
                                    completions.LOAD_BEFORE.get(name, set()))

    def add_to_preamble(self, line, before=()):
        """Insert a line after the last \\usepackage (else after \\documentclass), or above the first
        \\usepackage that loads one of the packages in `before`. None: this file has no preamble."""
        text = self.toPlainText()
        start = text.find("\\documentclass")
        if start < 0:
            return None
        end = text.find("\\begin{document}")
        preamble = text[:end if end > 0 else len(text)]
        doc_dir = os.path.dirname(self.path) if self.path else ""
        uses = [m for m in completions.USES.finditer(preamble)  # skip commented-out lines
                if not re.search(r"(?<!\\)%", text[text.rfind("\n", 0, m.start()) + 1:m.start()])]
        for m in uses:
            names = {n.strip() for n in m.group(1).split(",")}
            if before and completions.expand(names, doc_dir) & set(before):  # e.g. tkz-base above tkz-euclide
                pos = text.rfind("\n", 0, m.start()) + 1
                break
        else:
            anchor = uses[-1].end() if uses else start  # after the last \usepackage, else after \documentclass
            pos = text.find("\n", anchor)
            pos = len(text) if pos < 0 else pos + 1
        c = QTextCursor(self.document())
        c.setPosition(pos)
        c.insertText(line + "\n")
        return True

    def in_math(self):
        """Rough check: is the cursor inside math? (so a symbol needs no $…$ around it)"""
        # shortcut: counts delimiters in the last 3000 characters; nested or odd cases can fool it
        before = self.toPlainText()[max(0, self.textCursor().position() - 3000):self.textCursor().position()]
        before = re.sub(r"(?<!\\)%.*", "", before).replace("\\$", "")
        if before.count("\\[") > before.count("\\]") or before.count("\\(") > before.count("\\)"):
            return True
        envs = r"equation|align|gather|multline|flalign|eqnarray|displaymath|math"
        opened = len(re.findall(r"\\begin\{(?:%s)\*?\}" % envs, before))
        closed = len(re.findall(r"\\end\{(?:%s)\*?\}" % envs, before))
        return opened > closed or before.replace("$$", "").count("$") % 2 == 1

    def insert_environment(self, name, arg=""):
        indent = re.match(r"\s*", self.textCursor().block().text()).group(0)
        self.wrap_selection(f"\\begin{{{name}}}{arg}\n{indent}  ", f"\n{indent}\\end{{{name}}}")

    # ---- completion
    def refresh_completions(self):
        """Suggestions: built-in commands, the packages in the preamble, the document's own definitions."""
        doc_dir = os.path.dirname(self.path) if self.path else ""
        cmds, envs, labels = completions.document_words(self.toPlainText(), doc_dir, self.bin_dir)
        self.words = {
            "cmd": ["\\" + w for w in sorted(set(COMMANDS) | cmds, key=str.lower)],
            "env": sorted(set(ENVIRONMENTS) | envs, key=str.lower),
            "label": sorted(labels),
        }
        self._kind = None  # lists changed: reload the one shown next

    def _context(self):
        """(kind of suggestion, word typed so far) at the cursor."""
        c = self.textCursor()
        line = c.block().text()[:c.positionInBlock()]
        m = re.search(r"\\(?:begin|end)\{([^}]*)$", line)
        if m:
            return "env", m.group(1)
        m = re.search(r"\\(?:eq|page|auto|c|C|name)?ref\{([^}]*)$", line)
        if m:
            return "label", m.group(1)
        m = re.search(r"\\[A-Za-z]*$", line)
        return ("cmd", m.group(0)) if m else ("cmd", "")

    def _insert_completion(self, word):
        prefix = self.completer.completionPrefix()
        self.textCursor().insertText(word[len(prefix):])
        if word in ("\\begin", "\\end"):
            self.textCursor().insertText("{}")
            self.moveCursor(QTextCursor.Left)
            QTimer.singleShot(0, lambda: self._show_completion(force=True))

    def keyPressEvent(self, e):
        popup = self.completer.popup()
        if popup.isVisible() and e.key() in (Qt.Key_Enter, Qt.Key_Return, Qt.Key_Tab, Qt.Key_Escape):
            e.ignore()
            return
        if e.key() == Qt.Key_Escape and self.occ:
            self.exit_occurrences()
            return
        pairs = {"{": "}", "[": "]"}
        if e.text() in pairs and not self.textCursor().hasSelection():
            self.textCursor().insertText(e.text() + pairs[e.text()])
            self.moveCursor(QTextCursor.Left)
            if self._context()[0] != "cmd":  # just typed \begin{ or \ref{: list environments or labels
                self._show_completion(force=True)
            return
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            line = self.textCursor().block().text()
            m = re.match(r"(\s*)\\begin\{([^}]+)\}\s*$", line)
            indent = re.match(r"\s*", line).group(0)
            if m and f"\\end{{{m.group(2)}}}" not in self.toPlainText()[self.textCursor().position():][:400]:
                self.textCursor().insertText(f"\n{indent}  \n{indent}\\end{{{m.group(2)}}}")
                self.moveCursor(QTextCursor.Up)
                self.moveCursor(QTextCursor.EndOfLine)
                return
            super().keyPressEvent(e)
            self.textCursor().insertText(indent)
            return
        if e.key() == Qt.Key_Space and e.modifiers() & Qt.ControlModifier:
            self._show_completion(force=True)
            return
        super().keyPressEvent(e)
        if e.text() and (e.text().isalnum() or e.text() in "\\*:-_"):
            self._show_completion()
        elif popup.isVisible():
            popup.hide()

    def _show_completion(self, force=False):
        kind, word = self._context()
        if not force and kind == "cmd" and len(word) < 3:
            self.completer.popup().hide()
            return
        model = self.completer.model()
        if getattr(self, "_kind", None) != kind:  # switch list only when the context changes
            model.setStringList(self.words[kind])
            self._kind = kind
        self.completer.setCompletionPrefix(word)
        if self.completer.completionCount() == 0:
            self.completer.popup().hide()
            return
        r = self.cursorRect()
        r.setWidth(self.completer.popup().sizeHintForColumn(0) + 30)
        self.completer.complete(r)
        self.completer.popup().setCurrentIndex(self.completer.completionModel().index(0, 0))
