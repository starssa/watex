"""Word-style ribbon: Home, Insert, Math, Layout, References, Build.

Every button inserts LaTeX at the cursor (around the selection when there is one) and adds
the \\usepackage it needs to the preamble when the document doesn't load it yet. The insertion
and the added package are one step for Ctrl+Z.
"""
import os

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPixmap, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMenu, QScrollArea, QSpinBox,
                               QTabWidget, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from .diffview import resizable

ACCENT = "#2f6fd6"

# (glyph shown, LaTeX inserted, package or None, math only)
SYMBOLS = {
    "Greek": [(g, "\\" + n, None, True) for g, n in zip(
        "αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ",
        "alpha beta gamma delta varepsilon zeta eta theta iota kappa lambda mu nu xi pi rho sigma tau "
        "upsilon varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Phi Psi Omega".split())],
    "Relations": [("≤", "\\leq", None, True), ("≥", "\\geq", None, True), ("⩽", "\\leqslant", "amssymb", True),
                  ("⩾", "\\geqslant", "amssymb", True), ("≠", "\\neq", None, True), ("≈", "\\approx", None, True),
                  ("≡", "\\equiv", None, True), ("∼", "\\sim", None, True), ("≃", "\\simeq", None, True),
                  ("∝", "\\propto", None, True), ("≪", "\\ll", None, True), ("≫", "\\gg", None, True),
                  ("∥", "\\parallel", None, True), ("⊥", "\\perp", None, True), ("∣", "\\mid", None, True)],
    "Operators": [("±", "\\pm", None, True), ("∓", "\\mp", None, True), ("×", "\\times", None, True),
                  ("÷", "\\div", None, True), ("·", "\\cdot", None, True), ("∘", "\\circ", None, True),
                  ("∞", "\\infty", None, True), ("∂", "\\partial", None, True), ("∇", "\\nabla", None, True),
                  ("∑", "\\sum", None, True), ("∏", "\\prod", None, True), ("∫", "\\int", None, True),
                  ("∬", "\\iint", "amsmath", True), ("∮", "\\oint", None, True), ("⊕", "\\oplus", None, True)],
    "Sets and logic": [("ℕ", "\\mathbb{N}", "amssymb", True), ("ℤ", "\\mathbb{Z}", "amssymb", True),
                       ("ℚ", "\\mathbb{Q}", "amssymb", True), ("ℝ", "\\mathbb{R}", "amssymb", True),
                       ("ℂ", "\\mathbb{C}", "amssymb", True), ("∈", "\\in", None, True), ("∉", "\\notin", None, True),
                       ("⊂", "\\subset", None, True), ("⊆", "\\subseteq", None, True), ("⊄", "\\not\\subset", None, True),
                       ("∪", "\\cup", None, True), ("∩", "\\cap", None, True), ("∖", "\\setminus", None, True),
                       ("∅", "\\varnothing", "amssymb", True), ("∀", "\\forall", None, True),
                       ("∃", "\\exists", None, True), ("∄", "\\nexists", "amssymb", True), ("¬", "\\neg", None, True),
                       ("∧", "\\wedge", None, True), ("∨", "\\vee", None, True), ("∴", "\\therefore", "amssymb", True)],
    "Arrows": [("→", "\\to", None, True), ("←", "\\leftarrow", None, True), ("↔", "\\leftrightarrow", None, True),
               ("⇒", "\\Rightarrow", None, True), ("⇐", "\\Leftarrow", None, True), ("⇔", "\\Leftrightarrow", None, True),
               ("⟹", "\\Longrightarrow", None, True), ("⟸", "\\Longleftarrow", None, True), ("⟺", "\\iff", None, True),
               ("↦", "\\mapsto", None, True), ("↑", "\\uparrow", None, True), ("↓", "\\downarrow", None, True),
               ("↗", "\\nearrow", None, True), ("↘", "\\searrow", None, True)],
    "Text characters": [("« »", "\\og  \\fg{}", None, False), ("€", "\\texteuro{}", None, False),
                        ("°", "\\textdegree{}", None, False), ("©", "\\copyright{}", None, False),
                        ("…", "\\ldots{}", None, False), ("–", "--", None, False), ("—", "---", None, False),
                        ("§", "\\S{}", None, False), ("¶", "\\P{}", None, False), ("œ", "\\oe{}", None, False),
                        ("æ", "\\ae{}", None, False), ("␣", "~", None, False), ("‰", "\\textperthousand{}", None, False)],
}
SIZES = ["tiny", "scriptsize", "footnotesize", "small", "normalsize", "large", "Large", "LARGE", "huge", "Huge"]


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


# ---------------------------------------------------------------- LaTeX generators (pure)
def table_latex(rows, cols, style="tabular", header=True, borders=True, floating=True, caption="", label=""):
    cell_row = " & ".join([" "] * cols) + " \\\\"
    lines = []
    if style == "tblr":
        spec = [f"colspec={{{'c' * cols}}}"] + (["hlines", "vlines"] if borders else [])
        spec += ["row{1}={font=\\bfseries}"] if header else []
        lines += [f"\\begin{{tblr}}{{{', '.join(spec)}}}"] + [cell_row] * rows + ["\\end{tblr}"]
    elif style == "booktabs":
        lines += [f"\\begin{{tabular}}{{{'c' * cols}}}", "\\toprule"]
        lines += [cell_row, "\\midrule"] * bool(header) + [cell_row] * (rows - bool(header))
        lines += ["\\bottomrule", "\\end{tabular}"]
    else:
        spec = "|" + "|".join("c" * cols) + "|" if borders else "c" * cols
        lines += [f"\\begin{{tabular}}{{{spec}}}"] + ["\\hline"] * borders
        for i in range(rows):
            lines.append(cell_row + (" \\hline" if borders or (header and i == 0) else ""))
        lines.append("\\end{tabular}")
    body = "\n".join("  " + ln for ln in lines)
    if floating:
        tail = (f"\n  \\caption{{{caption}}}" if caption or label else "") + (f"\n  \\label{{tab:{label}}}" if label else "")
        return f"\\begin{{table}}[htbp]\n  \\centering\n{body}{tail}\n\\end{{table}}\n"
    return f"\\begin{{center}}\n{body}\n\\end{{center}}\n"


def figure_latex(path, width=0.8, caption="", label=""):
    tail = (f"\n  \\caption{{{caption}}}" if caption or label else "") + (f"\n  \\label{{fig:{label}}}" if label else "")
    return (f"\\begin{{figure}}[htbp]\n  \\centering\n"
            f"  \\includegraphics[width={width:g}\\linewidth]{{{path}}}{tail}\n\\end{{figure}}\n")


def matrix_latex(rows, cols, kind="pmatrix"):
    row = " & ".join([" "] * cols)
    return f"\\begin{{{kind}}}\n" + " \\\\\n".join(row for _ in range(rows)) + f"\n\\end{{{kind}}}"


# ---------------------------------------------------------------- dialogs
class _Form(QDialog):
    def __init__(self, title, parent):
        super().__init__(parent)
        self.setWindowTitle(title)
        resizable(self)
        self.form = QFormLayout(self)

    def finish(self):
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.form.addRow(bb)


class TableDialog(_Form):
    STYLES = {"Simple (tabular)": "tabular", "Modern (tabularray)": "tblr", "Book style (booktabs)": "booktabs"}

    def __init__(self, parent):
        super().__init__("Insert table", parent)
        self.rows = QSpinBox(minimum=1, maximum=60, value=3)
        self.cols = QSpinBox(minimum=1, maximum=20, value=3)
        self.style = QComboBox()
        self.style.addItems(self.STYLES)
        self.header = QCheckBox("First row is a header", checked=True)
        self.borders = QCheckBox("Borders", checked=True)
        self.floating = QCheckBox("Numbered table with a caption", checked=True)
        self.caption = QLineEdit()
        self.label = QLineEdit(placeholderText="e.g. results (for \\ref{tab:results})")
        for name, w in (("Rows", self.rows), ("Columns", self.cols), ("Style", self.style), ("", self.header),
                        ("", self.borders), ("", self.floating), ("Caption", self.caption), ("Label", self.label)):
            self.form.addRow(name, w)
        self.finish()

    def latex(self):
        return table_latex(self.rows.value(), self.cols.value(), self.STYLES[self.style.currentText()],
                           self.header.isChecked(), self.borders.isChecked(), self.floating.isChecked(),
                           self.caption.text().strip(), self.label.text().strip())

    def package(self):
        return {"tblr": "tabularray", "booktabs": "booktabs"}.get(self.STYLES[self.style.currentText()])


class FigureDialog(_Form):
    def __init__(self, parent, doc_dir):
        super().__init__("Insert figure", parent)
        self.doc_dir = doc_dir
        self.path = QLineEdit(placeholderText="image file (png, jpg, pdf)")
        browse = QToolButton(text="…")
        browse.clicked.connect(self.browse)
        row = QHBoxLayout()
        row.addWidget(self.path)
        row.addWidget(browse)
        self.width = QSpinBox(minimum=10, maximum=100, value=80, suffix=" % of the text width")
        self.caption = QLineEdit()
        self.label = QLineEdit(placeholderText="e.g. graph (for \\ref{fig:graph})")
        self.form.addRow("Image", row)
        self.form.addRow("Width", self.width)
        self.form.addRow("Caption", self.caption)
        self.form.addRow("Label", self.label)
        self.finish()

    def browse(self):
        p, _ = QFileDialog.getOpenFileName(self, "Image", self.doc_dir, "Images (*.png *.jpg *.jpeg *.pdf *.eps)")
        if p:
            if self.doc_dir:
                try:
                    p = os.path.relpath(p, self.doc_dir)
                except ValueError:  # another drive on Windows: keep the full path
                    pass
            self.path.setText(p.replace("\\", "/"))  # LaTeX wants forward slashes, also on Windows

    def latex(self):
        return figure_latex(self.path.text().strip() or "image.png", self.width.value() / 100,
                            self.caption.text().strip(), self.label.text().strip())


class MatrixDialog(_Form):
    KINDS = {"( ) pmatrix": "pmatrix", "[ ] bmatrix": "bmatrix", "| | vmatrix (determinant)": "vmatrix",
             "{ } Bmatrix": "Bmatrix", "no brackets": "matrix"}

    def __init__(self, parent):
        super().__init__("Insert matrix", parent)
        self.rows = QSpinBox(minimum=1, maximum=20, value=2)
        self.cols = QSpinBox(minimum=1, maximum=20, value=2)
        self.kind = QComboBox()
        self.kind.addItems(self.KINDS)
        for name, w in (("Rows", self.rows), ("Columns", self.cols), ("Brackets", self.kind)):
            self.form.addRow(name, w)
        self.finish()

    def latex(self):
        return matrix_latex(self.rows.value(), self.cols.value(), self.KINDS[self.kind.currentText()])


class MarginsDialog(_Form):
    def __init__(self, parent):
        super().__init__("Page setup", parent)
        self.paper = QComboBox()
        self.paper.addItems(["a4paper", "a5paper", "a3paper", "letterpaper", "legalpaper"])
        self.margin = QDoubleSpinBox(minimum=0.5, maximum=6, value=2, singleStep=0.5, suffix=" cm")
        self.landscape = QCheckBox("Landscape")
        for name, w in (("Paper", self.paper), ("Margins", self.margin), ("", self.landscape)):
            self.form.addRow(name, w)
        self.finish()

    def options(self):
        return f"{self.paper.currentText()}, margin={self.margin.value():g}cm" + (", landscape" * self.landscape.isChecked())


# ---------------------------------------------------------------- ribbon
class _Group(QFrame):
    """A titled block of buttons: big ones side by side, small ones stacked three high."""

    def __init__(self, title):
        super().__init__(objectName="ribbonGroup")
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 2, 6, 2)
        v.setSpacing(0)
        self.row = QHBoxLayout()
        self.row.setSpacing(2)
        v.addLayout(self.row, 1)
        t = QLabel(title, objectName="ribbonGroupTitle", alignment=Qt.AlignCenter)
        v.addWidget(t)
        self.column = None

    def add(self, button, big):
        if big:
            self.row.addWidget(button)
            self.column = None
            return
        if self.column is None or self.column.count() >= 3:
            self.column = QVBoxLayout()
            self.column.setSpacing(0)
            self.row.addLayout(self.column)
        self.column.addWidget(button)


class Ribbon(QTabWidget):
    def __init__(self, win):
        super().__init__(objectName="ribbon")
        self.win = win
        self.setDocumentMode(True)
        for title, build in (("Home", self._home), ("Insert", self._insert), ("Math", self._math),
                             ("Layout", self._layout), ("References", self._references), ("Build", self._build)):
            self.addTab(self._page(build()), title)
        self._collapsed = False
        self.tabBarDoubleClicked.connect(self.toggle)  # as in Word: double-click a tab to fold the ribbon
        self.setCornerWidget(self._quick_access(), Qt.TopRightCorner)

    # ---- layout helpers
    def _page(self, groups):
        inner = QWidget(objectName="ribbonPage")
        h = QHBoxLayout(inner)
        h.setContentsMargins(4, 2, 4, 2)
        h.setSpacing(0)
        for i, g in enumerate(groups):
            if i:
                sep = QFrame(objectName="ribbonSeparator")
                sep.setFrameShape(QFrame.VLine)
                h.addWidget(sep)
            h.addWidget(g)
        h.addStretch()
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(inner)  # scrolls sideways when the window is narrow, so it never blocks resizing
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFixedHeight(inner.sizeHint().height() + 12)
        return scroll

    def _button(self, text, icon, tip, fn=None, big=False, menu=None):
        b = QToolButton(text=text, toolTip=tip, autoRaise=True)
        b.setIcon(icon if isinstance(icon, QIcon) else glyph_icon(icon))
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon if big else Qt.ToolButtonTextBesideIcon)
        b.setIconSize(QSize(30, 30) if big else QSize(18, 18))
        if big:
            b.setMinimumWidth(56)
        if menu is not None:
            b.setMenu(menu)
            b.setPopupMode(QToolButton.InstantPopup)
        if fn:
            b.clicked.connect(fn)
        return b

    def group(self, title, *items):
        """items: (text, glyph or icon, tooltip, function, big?[, menu])"""
        g = _Group(title)
        for it in items:
            text, icon, tip, fn, big = it[:5]
            g.add(self._button(text, icon, tip, fn, big, it[5] if len(it) > 5 else None), big)
        return g

    def toggle(self):
        self._collapsed = not self._collapsed
        for i in range(self.count()):
            self.widget(i).setVisible(not self._collapsed)
        self.setMaximumHeight(self.tabBar().sizeHint().height() + 2 if self._collapsed else 16777215)

    def _quick_access(self):
        w = QWidget(objectName="quickAccess")
        h = QHBoxLayout(w)
        h.setContentsMargins(0, 0, 6, 0)
        h.setSpacing(2)
        for glyph, tip, fn in (("⤓", "Save (Ctrl+S)", self.win.save), ("↶", "Undo (Ctrl+Z)", lambda: self._ed_call("undo")),
                               ("↷", "Redo", lambda: self._ed_call("redo")),
                               ("▶", "Quick Build (F1)", self.win.quick_build)):
            b = QToolButton(toolTip=tip, autoRaise=True)
            b.setIcon(glyph_icon(glyph, "white" if glyph != "▶" else "#86efac"))
            b.setIconSize(QSize(18, 18))
            b.clicked.connect(fn)
            h.addWidget(b)
        return w

    # ---- editing actions
    def ed(self):
        return self.win.editor()

    def _ed_call(self, name):
        if self.ed():
            getattr(self.ed(), name)()

    def _status(self, text):
        self.win.statusBar().showMessage(text, 5000)

    def do(self, fn, pkgs=()):
        """Run an insertion and add its packages, as one undo step."""
        ed = self.ed()
        if not ed:
            return
        c = ed.textCursor()
        c.beginEditBlock()
        added, missing = [], []
        for p in pkgs:
            name, opts = p if isinstance(p, tuple) else (p, "")
            r = ed.ensure_package(name, opts)
            (added if r else missing if r is None else []).append(name)
        fn(ed)
        c.endEditBlock()
        ed.setFocus()
        if added:
            self._status("Added to the preamble: " + ", ".join(f"\\usepackage{{{n}}}" for n in added))
        elif missing:
            self._status("This file has no preamble: add " + ", ".join(f"\\usepackage{{{n}}}" for n in missing)
                         + " to your main file")

    def wrap(self, before, after="", *pkgs):
        return lambda: self.do(lambda ed: ed.wrap_selection(before, after), pkgs)

    def math(self, before, after="", *pkgs):
        """Like wrap, but adds $…$ around it when the cursor isn't already in math."""
        def f(ed):
            m = not ed.in_math()
            ed.wrap_selection(("$" if m else "") + before, after + ("$" if m else ""))
        return lambda: self.do(f, pkgs)

    def insert(self, text, *pkgs):
        return lambda: self.do(lambda ed: ed.textCursor().insertText(text), pkgs)

    def env(self, name, *pkgs, arg=""):
        return lambda: self.do(lambda ed: ed.insert_environment(name, arg), pkgs)

    def preamble(self, line, *pkgs):
        """Add a line to the preamble (applies to the whole document, as in Word)."""
        def f(ed):
            if line in ed.toPlainText():
                self._status(f"{line.splitlines()[0]} is already in the preamble")
            elif ed.add_to_preamble(line) is None:
                self._status("This file has no preamble: open your main file")
        return lambda: self.do(f, pkgs)

    def symbol(self, cmd, pkg, math):
        def f(ed):
            c = ed.textCursor()
            just_after_math = c.position() > 0 and ed.toPlainText()[c.position() - 1] == "$"
            if math and not ed.in_math() and just_after_math:
                c.movePosition(QTextCursor.Left)  # right after $…$: add to that formula, not a new one
                c.insertText(" " + cmd + " ")
                ed.setTextCursor(c)
            elif math and not ed.in_math():
                ed.textCursor().insertText(f"${cmd}$")
            elif cmd == "\\og  \\fg{}":
                ed.wrap_selection("\\og ", " \\fg{}")
            else:
                ed.textCursor().insertText(cmd + (" " if math and cmd[-1].isalpha() else ""))
        self.do(f, [pkg] if pkg else [])

    def dialog(self, cls, *args, math=False):
        def run():
            if not self.ed():
                return
            d = cls(self.win, *args)
            if not d.exec():
                return
            text = d.latex()
            pkgs = [p for p in (getattr(d, "package", lambda: None)(),) if p]
            if cls is FigureDialog:
                pkgs.append("graphicx")
            if cls is MatrixDialog:
                pkgs.append("amsmath")
            if math:
                self.do(lambda ed: ed.textCursor().insertText(text if ed.in_math() else f"\\[\n{text}\n\\]"), pkgs)
            else:
                self.do(lambda ed: ed.textCursor().insertText(text), pkgs)
        return run

    def symbol_menu(self, categories):
        menu = QMenu(self)
        w = QWidget(objectName="symbolPanel")
        v = QVBoxLayout(w)
        for title in categories:
            v.addWidget(QLabel(f"<b>{title}</b>"))
            grid = QGridLayout()
            grid.setSpacing(2)
            for i, (glyph, cmd, pkg, math) in enumerate(SYMBOLS[title]):
                b = QToolButton(text=glyph, autoRaise=True, objectName="symbolButton")
                b.setToolTip(cmd + (f"   (package {pkg}, added automatically)" if pkg else ""))
                b.setFixedSize(QSize(40 if len(glyph) > 1 else 32, 30))
                b.clicked.connect(lambda _=False, c=cmd, p=pkg, m=math: (menu.close(), self.symbol(c, p, m)))
                grid.addWidget(b, i // 12, i % 12)
            v.addLayout(grid)
        a = QWidgetAction(menu)
        a.setDefaultWidget(w)
        menu.addAction(a)
        return menu

    def _menu(self, items):
        m = QMenu(self)
        for text, fn in items:
            m.addAction(text, fn)
        return m

    def color(self, command, *extra):
        def run():
            c = QColorDialog.getColor(QColor(ACCENT), self.win, "Text colour")
            if c.isValid():
                self.wrap(f"\\{command}[HTML]{{{c.name()[1:].upper()}}}{{", "}", "xcolor")()
        return run

    def geometry(self, options):
        def f(ed):
            if not ed.ensure_package("geometry", options):  # already loaded: change it with \geometry
                ed.add_to_preamble(f"\\geometry{{{options}}}")
        return lambda: self.do(f)

    def page_setup(self):
        d = MarginsDialog(self.win)
        if d.exec():
            self.geometry(d.options())()

    # ---- tabs
    def _home(self):
        sections = [(f"\\{n}{star}", self.wrap(f"\\{n}{star}{{", "}"))
                    for n in ("part", "chapter", "section", "subsection", "subsubsection", "paragraph")
                    for star in ("", "*")]
        return [
            self.group("Clipboard",
                       ("Paste", "⎘", "Paste (Ctrl+V)", lambda: self._ed_call("paste"), True),
                       ("Cut", "✂", "Cut (Ctrl+X)", lambda: self._ed_call("cut"), False),
                       ("Copy", "⧉", "Copy (Ctrl+C)", lambda: self._ed_call("copy"), False)),
            self.group("Font",
                       ("Bold", glyph_icon("B", bold=True), "Bold: \\textbf (Ctrl+B)", self.wrap("\\textbf{", "}"), False),
                       ("Italic", glyph_icon("I", italic=True), "Italic: \\textit (Ctrl+I)", self.wrap("\\textit{", "}"), False),
                       ("Underline", glyph_icon("U", underline=True), "Underline: \\underline", self.wrap("\\underline{", "}"), False),
                       ("Emphasis", glyph_icon("E", italic=True), "Emphasis: \\emph", self.wrap("\\emph{", "}"), False),
                       ("Small caps", "Sc", "Small capitals: \\textsc", self.wrap("\\textsc{", "}"), False),
                       ("Typewriter", "T", "Monospace: \\texttt", self.wrap("\\texttt{", "}"), False),
                       ("Superscript", "x²", "\\textsuperscript", self.wrap("\\textsuperscript{", "}"), False),
                       ("Subscript", "x₂", "\\textsubscript", self.wrap("\\textsubscript{", "}"), False),
                       ("Size", "Aa", "Font size: {\\large …}", None, False,
                        self._menu([(f"\\{s}", self.wrap(f"{{\\{s} ", "}")) for s in SIZES])),
                       ("Colour", glyph_icon("A", "#dc2626", bold=True), "Text colour: \\textcolor (package xcolor)",
                        self.color("textcolor"), False),
                       ("Highlight", glyph_icon("ab", "#ca8a04"), "Highlight: \\colorbox (package xcolor)",
                        self.wrap("\\colorbox{yellow}{", "}", "xcolor"), False)),
            self.group("Paragraph",
                       ("Bullets", "•≡", "Bulleted list: itemize", self.wrap("\\begin{itemize}\n  \\item ", "\n\\end{itemize}"), False),
                       ("Numbering", "1≡", "Numbered list: enumerate", self.wrap("\\begin{enumerate}\n  \\item ", "\n\\end{enumerate}"), False),
                       ("Description", "≔", "Description list", self.wrap("\\begin{description}\n  \\item[] ", "\n\\end{description}"), False),
                       ("Left", "⫷", "Align left: flushleft", self.env("flushleft"), False),
                       ("Center", "☰", "Center", self.env("center"), False),
                       ("Right", "⫸", "Align right: flushright", self.env("flushright"), False),
                       ("Line break", "↵", "New line: \\\\", self.insert("\\\\\n"), False),
                       ("No indent", "⇤", "\\noindent", self.insert("\\noindent "), False),
                       ("New page", "⤓", "\\newpage", self.insert("\\newpage\n"), False)),
            self.group("Styles",
                       ("Heading", glyph_icon("H1", bold=True), "Part, chapter, section… (* = not numbered)", None, True,
                        self._menu(sections))),
            self.group("Editing",
                       ("Find", "⌕", "Find and replace (Ctrl+F)", self.win.find_bar.open, False),
                       ("Change all", "⇶", "Change All Occurrences (Ctrl+F2)", self.win.change_occurrences, False),
                       ("Comment", "%", "Comment or uncomment lines (Ctrl+T)", lambda: self._ed_call("toggle_comment"), False)),
        ]

    def _insert(self):
        return [
            self.group("Tables",
                       ("Table", "▦", "Insert a table (tabular, tabularray or booktabs)", self.dialog(TableDialog), True)),
            self.group("Illustrations",
                       ("Figure", "▨", "Insert an image (package graphicx)", lambda: self.dialog(
                           FigureDialog, os.path.dirname(self.ed().path) if self.ed() and self.ed().path else "")(), True),
                       ("TikZ", "✎", "Drawing with TikZ (package tikz)", self.env("tikzpicture", "tikz"), True)),
            self.group("Symbols",
                       ("Symbol", "Ω", "Symbols and special characters", None, True,
                        self.symbol_menu(list(SYMBOLS))),
                       ("« »", "«»", "French quotation marks: \\og … \\fg{} (babel french)", self.wrap("\\og ", " \\fg{}"), False),
                       ("Space", "␣", "Non-breaking space: ~", self.insert("~"), False),
                       ("Date", "31", "Today's date: \\today", self.insert("\\today"), False)),
            self.group("Links",
                       ("Link", "↗", "Hyperlink: \\href (package hyperref)", self.wrap("\\href{https://}{", "}", "hyperref"), False),
                       ("Footnote", "¹", "\\footnote", self.wrap("\\footnote{", "}"), False),
                       ("Label", "#", "\\label (to refer to it)", self.wrap("\\label{", "}"), False),
                       ("Reference", "→#", "\\ref", self.wrap("\\ref{", "}"), False),
                       ("Citation", "❝", "\\cite", self.wrap("\\cite{", "}"), False)),
            self.group("Boxes",
                       ("Box", "▢", "Framed text: \\fbox", self.wrap("\\fbox{", "}"), False),
                       ("Colour box", "▣", "Coloured box: tcolorbox", self.env("tcolorbox", "tcolorbox", arg="[title=]"), False),
                       ("Mini page", "◫", "Side-by-side block: minipage", self.env("minipage", arg="{0.48\\linewidth}"), False),
                       ("Verbatim", "{}", "Text as typed: verbatim", self.env("verbatim"), False),
                       ("Code", "</>", "Program code: lstlisting (package listings)", self.env("lstlisting", "listings"), False),
                       ("Lorem ipsum", "¶", "Dummy text: \\lipsum (package lipsum)", self.insert("\\lipsum[1]\n", "lipsum"), False)),
        ]

    def _math(self):
        functions = [(f"\\{f}", self.math(f"\\{f}\\left(", "\\right)")) for f in
                     ("sin", "cos", "tan", "arctan", "ln", "log", "exp", "sinh", "cosh")]
        functions.append(("\\operatorname{…}", self.math("\\operatorname{", "}", "amsmath")))
        return [
            self.group("Equation",
                       ("Inline", "$x$", "Math in the line: $…$", self.wrap("$", "$"), True),
                       ("Display", "[x]", "Centred math: \\[…\\]", self.wrap("\\[ ", " \\]"), True),
                       ("Numbered", "(1)", "Numbered equation", self.env("equation"), False),
                       ("Align", "=\n=", "Aligned equations: align* (package amsmath)", self.env("align*", "amsmath"), False),
                       ("Cases", "{", "Cases (package amsmath)", self.math("\\begin{cases}\n  ", " & \\text{if } \\\\\n   & \\text{otherwise}\n\\end{cases}", "amsmath"), False)),
            self.group("Structures",
                       ("Fraction", "a/b", "\\frac", self.math("\\frac{", "}{}"), True),
                       ("Root", "√", "\\sqrt", self.math("\\sqrt{", "}"), False),
                       ("n-th root", "ⁿ√", "\\sqrt[n]", self.math("\\sqrt[]{", "}"), False),
                       ("Power", "xⁿ", "x^{…}", self.math("^{", "}"), False),
                       ("Index", "xₙ", "x_{…}", self.math("_{", "}"), False),
                       ("Sum", "∑", "\\sum", self.math("\\sum_{k=0}^{n} ", ""), False),
                       ("Integral", "∫", "\\int", self.math("\\int_{a}^{b} ", " \\,\\mathrm{d}x"), False),
                       ("Limit", "lim", "\\lim", self.math("\\lim_{x \\to ", "} "), False),
                       ("Matrix", "[⋮]", "Insert a matrix (package amsmath)", self.dialog(MatrixDialog, math=True), False),
                       ("Binomial", "(ⁿₖ)", "\\binom (package amsmath)", self.math("\\binom{", "}{}", "amsmath"), False),
                       ("Vector", "u⃗", "\\vec", self.math("\\vec{", "}"), False),
                       ("Arrow vector", "AB⃗", "\\overrightarrow", self.math("\\overrightarrow{", "}"), False),
                       ("Absolute", "|x|", "|…| that grows: \\left| \\right|", self.math("\\left|", "\\right|"), False),
                       ("Brackets", "( )", "(…) that grow: \\left( \\right)", self.math("\\left(", "\\right)"), False),
                       ("Bar", "x̄", "\\overline", self.math("\\overline{", "}"), False)),
            self.group("Symbols",
                       ("Greek", "α", "Greek letters", None, True, self.symbol_menu(["Greek"])),
                       ("Relations", "≤", "Relations and operators", None, True, self.symbol_menu(["Relations", "Operators"])),
                       ("Sets", "ℝ", "Sets and logic (ℕ ℝ ∈ ∀ …)", None, True, self.symbol_menu(["Sets and logic"])),
                       ("Arrows", "⇒", "Arrows", None, True, self.symbol_menu(["Arrows"]))),
            self.group("More",
                       ("Functions", "f(x)", "sin, cos, ln…", None, False, self._menu(functions)),
                       ("Text", "abc", "Words inside math: \\text (package amsmath)", self.math("\\text{", "}", "amsmath"), False),
                       ("Units", "m/s", "Number with unit: \\qty{9.81}{m/s^2} (package siunitx)",
                        self.wrap("\\qty{", "}{}", "siunitx"), False)),
        ]

    def _layout(self):
        return [
            self.group("Page setup",
                       ("Margins", "▭", "Paper size, margins, orientation (package geometry)", self.page_setup, True),
                       ("Landscape", "▬", "Turn pages sideways (package geometry)", self.geometry("landscape"), False),
                       ("A4", "A4", "A4 paper, 2 cm margins (package geometry)", self.geometry("a4paper, margin=2cm"), False)),
            self.group("Columns",
                       ("2 columns", "◫", "Two columns: multicols (package multicol)", self.env("multicols", "multicol", arg="{2}"), False),
                       ("3 columns", "▥", "Three columns (package multicol)", self.env("multicols", "multicol", arg="{3}"), False),
                       ("Column break", "⤸", "\\columnbreak", self.insert("\\columnbreak\n", "multicol"), False)),
            self.group("Spacing",
                       ("Line spacing", "↕", "Line spacing for the whole document (package setspace)", None, False,
                        self._menu([("Single", self.preamble("\\singlespacing", "setspace")),
                                    ("1.5 lines", self.preamble("\\onehalfspacing", "setspace")),
                                    ("Double", self.preamble("\\doublespacing", "setspace"))])),
                       ("Space above", "⇕", "\\vspace", self.insert("\\vspace{1em}\n"), False),
                       ("Space beside", "⇔", "\\hspace", self.insert("\\hspace{1em}"), False),
                       ("Small skip", "▁", "\\smallskip", self.insert("\\smallskip\n"), False),
                       ("Medium skip", "▂", "\\medskip", self.insert("\\medskip\n"), False),
                       ("Big skip", "▃", "\\bigskip", self.insert("\\bigskip\n"), False)),
            self.group("Header & footer",
                       ("Header", "▔", "Header and footer for every page (package fancyhdr)",
                        self.preamble("\\pagestyle{fancy}\n\\fancyhf{}\n\\lhead{}\n\\rhead{\\today}\n\\cfoot{\\thepage}",
                                      "fancyhdr"), True),
                       ("Numbering", "#1", "Page number style", None, False,
                        self._menu([("1, 2, 3", self.insert("\\pagenumbering{arabic}\n")),
                                    ("i, ii, iii", self.insert("\\pagenumbering{roman}\n")),
                                    ("I, II, III", self.insert("\\pagenumbering{Roman}\n")),
                                    ("No number on this page", self.insert("\\thispagestyle{empty}\n"))])),
                       ("Clear page", "⤓", "\\clearpage (also places pending figures)", self.insert("\\clearpage\n"), False)),
        ]

    def _references(self):
        return [
            self.group("Contents",
                       ("Contents", "≣", "Table of contents", self.insert("\\tableofcontents\n"), True),
                       ("Figures list", "▨≡", "List of figures", self.insert("\\listoffigures\n"), False),
                       ("Tables list", "▦≡", "List of tables", self.insert("\\listoftables\n"), False)),
            self.group("Captions",
                       ("Caption", "Aa", "\\caption", self.wrap("\\caption{", "}"), False),
                       ("Label", "#", "\\label", self.wrap("\\label{", "}"), False),
                       ("Reference", "→#", "\\ref", self.wrap("\\ref{", "}"), False),
                       ("Equation ref", "(→)", "\\eqref (package amsmath)", self.wrap("\\eqref{", "}", "amsmath"), False),
                       ("Page ref", "p.#", "\\pageref", self.wrap("\\pageref{", "}"), False),
                       ("Footnote", "¹", "\\footnote", self.wrap("\\footnote{", "}"), False)),
            self.group("Bibliography",
                       ("Cite", "❝", "\\cite", self.wrap("\\cite{", "}"), True),
                       ("BibTeX", "Bib", "Bibliography from refs.bib (BibTeX)",
                        self.insert("\\bibliographystyle{plain}\n\\bibliography{refs}\n"), False),
                       ("biblatex", "bib", "Bibliography with biblatex (refs.bib)", lambda: self.do(lambda ed: (
                           ed.add_to_preamble("\\addbibresource{refs.bib}"),
                           ed.textCursor().insertText("\\printbibliography\n")), ["biblatex"]), False)),
            self.group("Index",
                       ("Mark entry", "ⓘ", "\\index (package makeidx)", lambda: self.do(lambda ed: (
                           ed.add_to_preamble("\\makeindex") if "\\makeindex" not in ed.toPlainText() else None,
                           ed.wrap_selection("\\index{", "}")), ["makeidx"]), False),
                       ("Print index", "≣ⓘ", "\\printindex", self.insert("\\printindex\n", "makeidx"), False)),
        ]

    def _build(self):
        w = self.win
        return [
            self.group("Compile",
                       ("Quick Build", glyph_icon("▶", "#16a34a"), "Compile the document (F1)", w.quick_build, True),
                       ("Stop", glyph_icon("■", "#dc2626"), "Stop compiling", w.builder.stop, False),
                       ("Clean", "⌫", "Delete auxiliary files", w.clean_aux, False),
                       ("Next error", "⚠", "Go to the next error (Ctrl+Shift+E)", w.next_error, False)),
            self.group("PDF",
                       ("View PDF", "▤", "Show the PDF (F7)", w.view_pdf, True),
                       ("Jump to PDF", "⇢", "Show the cursor's place in the PDF (Ctrl+Shift+J)", w.forward_search, False)),
            self.group("Compare",
                       ("With saved", "⇆", "Compare with the saved file", w.compare_saved, False),
                       ("With file", "⇆", "Compare with another file", w.compare_file, False),
                       ("With tab", "⇆", "Compare with another open file", w.compare_tab, False),
                       ("Select", "◧", "Select for Compare", w.select_for_compare, False),
                       ("With selected", "◨", "Compare with Selected", w.compare_with_selected, False),
                       ("Clipboard", "⎘", "Compare with the clipboard", w.compare_clipboard, False)),
            self.group("AI",
                       ("Ask AI", "✦", "AI assistant (Ctrl+Shift+A)", w.ask_ai, True),
                       ("Explain errors", "⚠", "Ask the AI to explain the build errors", lambda: (w.ask_ai(), w.ai.explain_errors()), False),
                       ("Fix selection", "✓", "Ask the AI to fix the selected LaTeX", lambda: (w.ask_ai(), w.ai.fix_selection()), False)),
            self.group("Options",
                       ("Engine", "⚙", "pdflatex, xelatex or lualatex", None, False, self._engine_menu()),
                       ("Master", "★", "Use this file as the master document", w.toggle_master, False),
                       ("Settings", "⚙", "Settings", w.open_settings, False)),
        ]

    def _engine_menu(self):
        m = QMenu(self)
        for e in [self.win.engine_box.itemText(i) for i in range(self.win.engine_box.count())]:
            a = m.addAction(e, lambda e=e: self.win.engine_box.setCurrentText(e))
            a.setCheckable(True)
        m.aboutToShow.connect(lambda: [a.setChecked(a.text() == self.win.engine_box.currentText()) for a in m.actions()])
        return m


if __name__ == "__main__":
    t = table_latex(2, 3, "tabular", True, True, True, "Résultats", "res")
    assert t.count("&") == 4 and "\\caption{Résultats}" in t and "\\label{tab:res}" in t and "{|c|c|c|}" in t, t
    t = table_latex(3, 2, "booktabs", True, False, False)
    assert "\\toprule" in t and t.count("\\midrule") == 1 and t.count("\\\\") == 3 and "center" in t, t
    t = table_latex(2, 2, "tblr", True, True, True)
    assert "colspec={cc}, hlines, vlines, row{1}={font=\\bfseries}" in t, t
    assert "width=0.5\\linewidth]{img/a.png}" in figure_latex("img/a.png", 0.5)
    assert matrix_latex(2, 3, "bmatrix").count("&") == 4
    print("ok")
