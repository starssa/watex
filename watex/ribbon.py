"""Word-style ribbon: Home, Insert, Math, Layout, References, Build.

Every button inserts LaTeX at the cursor (around the selection when there is one) and adds
the \\usepackage it needs to the preamble when the document doesn't load it yet. The insertion
and the added package are one step for Ctrl+Z.
"""
import os
import re

from PySide6.QtCore import QSize, Qt, QUrl
from PySide6.QtGui import QAction, QColor, QDesktopServices, QIcon, QKeySequence, QTextCursor
from PySide6.QtWidgets import (QCheckBox, QColorDialog, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout,
                               QHBoxLayout, QLabel, QLineEdit, QMenu, QScrollArea, QSpinBox,
                               QTabWidget, QToolButton, QVBoxLayout, QWidget, QWidgetAction)

from . import completions, extensions, i18n
from .diffview import resizable
from .editor import ENVIRONMENTS
from .i18n import _
from .theme import ACCENT, glyph_icon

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
    return f"\\begin{{{kind}}}\n" + " \\\\\n".join(row for _row in range(rows)) + f"\n\\end{{{kind}}}"


# ---------------------------------------------------------------- dialogs
class _Form(QDialog):
    def __init__(self, title, parent):
        super().__init__(parent)
        self.setWindowTitle(title)
        resizable(self)
        self.form = QFormLayout(self)

    def finish(self):
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_("OK"))
        bb.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        self.form.addRow(bb)


class TableDialog(_Form):
    STYLES = {"Simple (tabular)": "tabular", "Modern (tabularray)": "tblr", "Book style (booktabs)": "booktabs"}

    def __init__(self, parent):
        super().__init__(_("Insert table"), parent)
        self.rows = QSpinBox(minimum=1, maximum=60, value=3)
        self.cols = QSpinBox(minimum=1, maximum=20, value=3)
        self.style = QComboBox()
        for k in self.STYLES:
            self.style.addItem(_(k), k)
        self.header = QCheckBox(_("First row is a header"), checked=True)
        self.borders = QCheckBox(_("Borders"), checked=True)
        self.floating = QCheckBox(_("Numbered table with a caption"), checked=True)
        self.caption = QLineEdit()
        self.label = QLineEdit(placeholderText=_("e.g. results (for \\ref{tab:results})"))
        for name, w in (("Rows", self.rows), ("Columns", self.cols), ("Style", self.style), ("", self.header),
                        ("", self.borders), ("", self.floating), ("Caption", self.caption), ("Label", self.label)):
            self.form.addRow(_(name) if name else "", w)
        self.finish()

    def latex(self):
        return table_latex(self.rows.value(), self.cols.value(), self.STYLES[self.style.currentData()],
                           self.header.isChecked(), self.borders.isChecked(), self.floating.isChecked(),
                           self.caption.text().strip(), self.label.text().strip())

    def package(self):
        return {"tblr": "tabularray", "booktabs": "booktabs"}.get(self.STYLES[self.style.currentData()])


class FigureDialog(_Form):
    def __init__(self, parent, doc_dir):
        super().__init__(_("Insert figure"), parent)
        self.doc_dir = doc_dir
        self.path = QLineEdit(placeholderText=_("image file (png, jpg, pdf)"))
        browse = QToolButton(text="…")
        browse.clicked.connect(self.browse)
        row = QHBoxLayout()
        row.addWidget(self.path)
        row.addWidget(browse)
        self.width = QSpinBox(minimum=10, maximum=100, value=80, suffix=_(" % of the text width"))
        self.caption = QLineEdit()
        self.label = QLineEdit(placeholderText=_("e.g. graph (for \\ref{fig:graph})"))
        self.form.addRow(_("Image"), row)
        self.form.addRow(_("Width"), self.width)
        self.form.addRow(_("Caption"), self.caption)
        self.form.addRow(_("Label"), self.label)
        self.finish()

    def browse(self):
        p, _filter = QFileDialog.getOpenFileName(self, _("Image"), self.doc_dir, _("Images (*.png *.jpg *.jpeg *.pdf *.eps)"))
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
        super().__init__(_("Insert matrix"), parent)
        self.rows = QSpinBox(minimum=1, maximum=20, value=2)
        self.cols = QSpinBox(minimum=1, maximum=20, value=2)
        self.kind = QComboBox()
        for k in self.KINDS:
            self.kind.addItem(_(k), k)
        for name, w in (("Rows", self.rows), ("Columns", self.cols), ("Brackets", self.kind)):
            self.form.addRow(_(name), w)
        self.finish()

    def latex(self):
        return matrix_latex(self.rows.value(), self.cols.value(), self.KINDS[self.kind.currentData()])


class MarginsDialog(_Form):
    def __init__(self, parent):
        super().__init__(_("Page setup"), parent)
        self.paper = QComboBox()
        self.paper.addItems(["a4paper", "a5paper", "a3paper", "letterpaper", "legalpaper"])
        self.margin = QDoubleSpinBox(minimum=0.5, maximum=6, value=2, singleStep=0.5, suffix=" cm")
        self.landscape = QCheckBox(_("Landscape"))
        for name, w in (("Paper", self.paper), ("Margins", self.margin), ("", self.landscape)):
            self.form.addRow(_(name) if name else "", w)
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
        v.addWidget(QLabel(title, objectName="ribbonGroupTitle", alignment=Qt.AlignCenter))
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
    """Each entry is one QAction, shared by its ribbon button and the classic menu bar
    (View → Classic menu), so both always offer the same commands and shortcuts."""

    def __init__(self, win):
        super().__init__(objectName="ribbon")
        self.win = win
        self.setDocumentMode(True)
        self.pages = []  # (tab title, [(group title, [QAction])])
        self.exts, self.ext_errors = extensions.load_all()
        self.ext_tabs = {}  # extension id -> (page widget, tab title)
        builders = [("File", self._file), ("Home", self._home), ("Insert", self._insert), ("Math", self._math),
                    ("Layout", self._layout), ("References", self._references)]
        builders += [(e["title"], lambda e=e: self._extension(e)) for e in self.exts]  # extension tabs
        builders += [("Build", self._build), ("View", self._view)]
        for title, build in builders:
            groups = build()
            self.pages.append((title, groups))
            page = self._page(groups)
            self.addTab(page, _(title))
            ext = next((e for e in self.exts if e["title"] == title), None)
            if ext:
                self.ext_tabs[ext["id"]] = (page, title)
        for ext_id in self.disabled_extensions():
            if ext_id in self.ext_tabs:
                self.setTabVisible(self.indexOf(self.ext_tabs[ext_id][0]), False)
        self.setCurrentIndex(1)  # Home, as in Word
        self._collapsed = False
        self.tabBar().tabBarClicked.connect(self._tab_clicked)

    # ---- building blocks
    def item(self, text, icon, tip, fn=None, big=False, menu=None, key=None):
        """menu: a QMenu (the button opens it) or a list of (label, function) alternatives:
        the button does the first one, its ▾ arrow lists them all."""
        a = QAction(icon if isinstance(icon, QIcon) else glyph_icon(icon), _(text), self.win)
        tip = _(tip)
        a.alternatives = isinstance(menu, list)
        if a.alternatives:
            fn = fn or menu[0][1]
            menu = self._menu(menu)
        if menu is not None:
            a.setMenu(menu)
        if key:
            a.setShortcut(QKeySequence(key))
            self.win.addAction(a)  # window-wide, so it works whether the ribbon or the menu bar is shown
            tip += f"   ({a.shortcut().toString(QKeySequence.NativeText)})"
        a.setToolTip(tip)
        a.setStatusTip(tip)
        if fn:
            a.triggered.connect(lambda _checked=False, f=fn: f())
        a.big = big
        return a

    def group(self, title, *items):
        actions = []
        for it in items:
            if isinstance(it, QAction):  # an existing action, e.g. a panel's show/hide
                it.big, it.alternatives = False, False
                actions.append(it)
            else:
                actions.append(self.item(*it))
        return title, actions

    def _button(self, a):
        b = QToolButton(autoRaise=True)
        b.setDefaultAction(a)
        b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon if a.big else Qt.ToolButtonTextBesideIcon)
        b.setIconSize(QSize(30, 30) if a.big else QSize(18, 18))
        if a.big:  # wide enough for the whole label (and the ▾ of alternatives), never "Va…ns"
            b.setMinimumWidth(max(56, b.fontMetrics().horizontalAdvance(a.text()) + (34 if a.menu() else 16)))
        if a.menu():
            b.setPopupMode(QToolButton.MenuButtonPopup if a.alternatives else QToolButton.InstantPopup)
        return b

    def _page(self, groups):
        inner = QWidget(objectName="ribbonPage")
        h = QHBoxLayout(inner)
        h.setContentsMargins(4, 2, 4, 2)
        h.setSpacing(0)
        for i, (title, actions) in enumerate(groups):
            if i:
                sep = QFrame(objectName="ribbonSeparator")
                sep.setFrameShape(QFrame.VLine)
                h.addWidget(sep)
            g = _Group(_(title))
            for a in actions:
                g.add(self._button(a), a.big)
            h.addWidget(g)
        h.addStretch()
        scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
        scroll.setWidget(inner)  # scrolls sideways when the window is narrow, so it never blocks resizing
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        scroll.setFixedHeight(inner.sizeHint().height() + 12)
        return scroll

    def _tab_clicked(self, i):
        """Click the open tab to hide its buttons, click again (or another tab) to show them.
        Emitted before the tab bar switches tabs, so currentIndex() is still the open tab."""
        if i == self.currentIndex() or self._collapsed:
            self.toggle()

    def toggle(self):
        self._collapsed = not self._collapsed
        for i in range(self.count()):
            self.widget(i).setVisible(not self._collapsed)
        self.setMaximumHeight(self.tabBar().sizeHint().height() + 2 if self._collapsed else 16777215)

    def _menu(self, items):
        m = QMenu(self)
        for text, fn in items:
            m.addAction(_(text), fn)
        return m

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
        doc_dir = os.path.dirname(ed.path) if ed.path else ""
        names = {p[0] if isinstance(p, tuple) else p for p in pkgs}
        if names and "tikz" in completions.expand(names, doc_dir) and \
                completions.needs_tikz_babel(ed.toPlainText(), doc_dir):
            ed.add_to_preamble("\\usetikzlibrary{babel}")  # French babel's : ; ! ? would break TikZ
            added.append("tikz library babel")
        fn(ed)
        c.endEditBlock()
        ed.setFocus()
        if added:
            self._status(_("Added to the preamble:") + " " + ", ".join(
                "\\usetikzlibrary{babel} " + _("(needed by TikZ with French babel)") if n == "tikz library babel"
                else f"\\usepackage{{{n}}}" for n in added))
        elif missing:
            self._status(_("This file has no preamble: add {packages} to your main file").format(
                packages=", ".join(f"\\usepackage{{{n}}}" for n in missing)))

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
                self._status(_("{line} is already in the preamble").format(line=line.splitlines()[0]))
            elif ed.add_to_preamble(line) is None:
                self._status(_("This file has no preamble: open your main file"))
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
            d = cls(self.win, *[a() if callable(a) else a for a in args])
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
            v.addWidget(QLabel(f"<b>{_(title)}</b>"))
            grid = QGridLayout()
            grid.setSpacing(2)
            for i, (glyph, cmd, pkg, math) in enumerate(SYMBOLS[title]):
                b = QToolButton(text=glyph, autoRaise=True, objectName="symbolButton")
                b.setToolTip(cmd + ("   " + _("(package {pkg}, added automatically)").format(pkg=pkg) if pkg else ""))
                b.setFixedSize(QSize(40 if len(glyph) > 1 else 32, 30))
                b.clicked.connect(lambda _checked=False, c=cmd, p=pkg, m=math: (menu.close(), self.symbol(c, p, m)))
                grid.addWidget(b, i // 12, i % 12)
            v.addLayout(grid)
        a = QWidgetAction(menu)
        a.setDefaultWidget(w)
        menu.addAction(a)
        return menu

    def color(self, command):
        def run():
            c = QColorDialog.getColor(QColor(ACCENT), self.win, _("Colour"))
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

    def _doc_dir(self):
        return os.path.dirname(self.ed().path) if self.ed() and self.ed().path else ""

    # ---- tabs
    def _file(self):
        w = self.win
        return [
            self.group("Document",
                       ("New", "✚", "New document: choose class, languages, packages…", lambda: w.new_file(wizard=True), True, None, QKeySequence.New),
                       ("Open", "⇪", "Open a file", w.open_dialog, True, None, QKeySequence.Open),
                       ("Recent", "◷", "Recently opened files", None, True, w.recent_menu)),
            self.group("Save",
                       ("Save", "⤓", "Save", w.save, True, None, QKeySequence.Save),
                       ("Save as", "⤓…", "Save under another name", w.save_as, False, None, QKeySequence.SaveAs),
                       ("Close", "✕", "Close this file", lambda: w.close_tab(w.tabs.currentIndex()), False, None, QKeySequence.Close)),
            self.group("Application",
                       ("Settings", "⚙", "Settings", w.open_settings, False),
                       ("About", "ⓘ", "About WaTex", w.about, False),
                       ("Quit", "⏻", "Quit WaTex", w.close, False, None, QKeySequence.Quit)),
        ]

    def _home(self):
        sections = [(f"\\{n}{star}", self.wrap(f"\\{n}{star}{{", "}"))
                    for n in ("section", "subsection", "subsubsection", "chapter", "part", "paragraph")
                    for star in ("", "*")]
        return [
            self.group("Clipboard",
                       ("Paste", "⎘", "Paste (Ctrl+V)", lambda: self._ed_call("paste"), True),
                       ("Cut", "✂", "Cut (Ctrl+X)", lambda: self._ed_call("cut"), False),
                       ("Copy", "⧉", "Copy (Ctrl+C)", lambda: self._ed_call("copy"), False)),
            self.group("Font",
                       ("Bold", glyph_icon("B", bold=True), "Bold", None, False,
                        [("\\textbf{…}", self.wrap("\\textbf{", "}")), ("{\\bfseries …}", self.wrap("{\\bfseries ", "}")),
                         ("\\mathbf{…} (math)", self.math("\\mathbf{", "}")),
                         ("\\boldsymbol{…} (math, amsmath)", self.math("\\boldsymbol{", "}", "amsmath"))], "Ctrl+B"),
                       ("Italic", glyph_icon("I", italic=True), "Italic", None, False,
                        [("\\textit{…}", self.wrap("\\textit{", "}")), ("{\\itshape …}", self.wrap("{\\itshape ", "}")),
                         ("\\mathit{…} (math)", self.math("\\mathit{", "}"))], "Ctrl+I"),
                       ("Underline", glyph_icon("U", underline=True), "Underline", None, False,
                        [("\\underline{…}", self.wrap("\\underline{", "}")), ("\\uline{…} (ulem)", self.wrap("\\uline{", "}", ("ulem", "normalem"))),
                         ("\\uuline{…} double (ulem)", self.wrap("\\uuline{", "}", ("ulem", "normalem"))),
                         ("\\uwave{…} wavy (ulem)", self.wrap("\\uwave{", "}", ("ulem", "normalem"))),
                         ("\\sout{…} strike out (ulem)", self.wrap("\\sout{", "}", ("ulem", "normalem")))]),
                       ("Emphasis", glyph_icon("E", italic=True), "Emphasis: \\emph", self.wrap("\\emph{", "}"), False),
                       ("Small caps", "Sc", "Small capitals", None, False,
                        [("\\textsc{…}", self.wrap("\\textsc{", "}")), ("{\\scshape …}", self.wrap("{\\scshape ", "}"))]),
                       ("Typewriter", "T", "Monospace", None, False,
                        [("\\texttt{…}", self.wrap("\\texttt{", "}")), ("{\\ttfamily …}", self.wrap("{\\ttfamily ", "}")),
                         ("\\verb|…|", self.wrap("\\verb|", "|"))]),
                       ("Superscript", "x²", "\\textsuperscript", self.wrap("\\textsuperscript{", "}"), False),
                       ("Subscript", "x₂", "\\textsubscript", self.wrap("\\textsubscript{", "}"), False),
                       ("Size", "Aa", "Font size: {\\large …}", None, False,
                        self._menu([(f"\\{z}", self.wrap(f"{{\\{z} ", "}")) for z in SIZES])),
                       ("Colour", glyph_icon("A", "#dc2626", bold=True), "Text colour (package xcolor)", None, False,
                        [("\\textcolor{…}{…} choose…", self.color("textcolor"))] +
                        [(f"\\textcolor{{{c}}}", self.wrap(f"\\textcolor{{{c}}}{{", "}", "xcolor"))
                         for c in ("red", "blue", "green", "orange", "violet", "gray")]),
                       ("Highlight", glyph_icon("ab", "#ca8a04"), "Highlight (package xcolor)", None, False,
                        [(f"\\colorbox{{{c}}}", self.wrap(f"\\colorbox{{{c}}}{{", "}", "xcolor"))
                         for c in ("yellow", "cyan", "green", "orange", "pink")] +
                        [("\\colorbox{…} choose…", self.color("colorbox"))])),
            self.group("Lists",
                       ("Itemize", "•≡", "Bulleted list: itemize", None, False,
                        [("itemize", self.wrap("\\begin{itemize}\n  \\item ", "\n\\end{itemize}")),
                         ("itemize with – (enumitem)", self.wrap("\\begin{itemize}[label=--]\n  \\item ", "\n\\end{itemize}", "enumitem")),
                         ("itemize with ▸ (enumitem, amssymb)", self.wrap("\\begin{itemize}[label=$\\blacktriangleright$]\n  \\item ", "\n\\end{itemize}", "enumitem", "amssymb")),
                         ("compact itemize (enumitem)", self.wrap("\\begin{itemize}[noitemsep]\n  \\item ", "\n\\end{itemize}", "enumitem"))]),
                       ("Enumerate", "1≡", "Numbered list: enumerate", None, False,
                        [("1. 2. 3.", self.wrap("\\begin{enumerate}\n  \\item ", "\n\\end{enumerate}")),
                         ("a) b) c) (enumitem)", self.wrap("\\begin{enumerate}[label=\\alph*)]\n  \\item ", "\n\\end{enumerate}", "enumitem")),
                         ("i. ii. iii. (enumitem)", self.wrap("\\begin{enumerate}[label=\\roman*.]\n  \\item ", "\n\\end{enumerate}", "enumitem")),
                         ("(1) (2) (3) (enumitem)", self.wrap("\\begin{enumerate}[label=(\\arabic*)]\n  \\item ", "\n\\end{enumerate}", "enumitem")),
                         ("A. B. C. (enumitem)", self.wrap("\\begin{enumerate}[label=\\Alph*.]\n  \\item ", "\n\\end{enumerate}", "enumitem"))]),
                       ("Description", "≔", "Description list", self.wrap("\\begin{description}\n  \\item[] ", "\n\\end{description}"), False),
                       ("Item", "•", "New item: \\item", self.insert("\\item "), False, None, "Ctrl+Shift+I")),
            self.group("Paragraph",
                       ("Left", "⫷", "Align left", None, False,
                        [("flushleft environment", self.env("flushleft")), ("\\raggedright", self.insert("\\raggedright\n"))]),
                       ("Center", "☰", "Center", None, False,
                        [("center environment", self.env("center")), ("\\centering", self.insert("\\centering\n"))]),
                       ("Right", "⫸", "Align right", None, False,
                        [("flushright environment", self.env("flushright")), ("\\raggedleft", self.insert("\\raggedleft\n"))]),
                       ("Line break", "↵", "New line", None, False,
                        [("\\\\", self.insert("\\\\\n")), ("\\newline", self.insert("\\newline\n")),
                         ("\\linebreak", self.insert("\\linebreak\n")), ("\\\\[1em] with extra space", self.insert("\\\\[1em]\n"))]),
                       ("No indent", "⇤", "\\noindent", self.insert("\\noindent "), False),
                       ("New page", "⤓", "New page", None, False,
                        [("\\newpage", self.insert("\\newpage\n")), ("\\clearpage", self.insert("\\clearpage\n")),
                         ("\\pagebreak", self.insert("\\pagebreak\n"))])),
            self.group("Styles",
                       ("Heading", glyph_icon("H1", bold=True), "Section, subsection, chapter… (* = not numbered)", None, True,
                        self._menu(sections))),
            self.group("Editing",
                       ("Find", "⌕", "Find and replace", self.win.find_bar.open, False, None, QKeySequence.Find),
                       ("Change all", "⇶", "Change All Occurrences", self.win.change_occurrences, False, None, "Ctrl+F2"),
                       ("Comment", "%", "Comment or uncomment lines", lambda: self._ed_call("toggle_comment"), False, None, "Ctrl+T"),
                       ("Go to line", "↧", "Go to a line number", self.win.goto_line_dialog, False, None, "Ctrl+G"),
                       ("Undo", "↶", "Undo (Ctrl+Z)", lambda: self._ed_call("undo"), False),
                       ("Redo", "↷", "Redo (Ctrl+Y)", lambda: self._ed_call("redo"), False)),
        ]

    def _insert(self):
        return [
            self.group("Tables",
                       ("Table", "▦", "Insert a table (tabular, tabularray or booktabs)", self.dialog(TableDialog), True)),
            self.group("Illustrations",
                       ("Figure", "▨", "Insert an image (package graphicx)", self.dialog(FigureDialog, self._doc_dir), True),
                       ("TikZ", "✎", "Drawing with TikZ (package tikz)", self.env("tikzpicture", "tikz"), True)),
            self.group("Symbols",
                       ("Symbol", "Ω", "Symbols and special characters", None, True, self.symbol_menu(list(SYMBOLS))),
                       ("« »", "«»", "French quotation marks", None, False,
                        [("\\og … \\fg{} (babel french)", self.wrap("\\og ", " \\fg{}")),
                         ("\\enquote{…} (csquotes)", self.wrap("\\enquote{", "}", "csquotes")),
                         ("« … » typed", self.wrap("«~", "~»"))]),
                       ("Space", "␣", "Spaces", None, False,
                        [("~ non-breaking", self.insert("~")), ("\\, thin", self.insert("\\,")),
                         ("\\quad", self.insert("\\quad ")), ("\\qquad", self.insert("\\qquad ")), ("\\hfill", self.insert("\\hfill "))]),
                       ("Date", "31", "Date", None, False, [("\\today", self.insert("\\today"))])),
            self.group("Links",
                       ("Link", "↗", "Hyperlinks (package hyperref)", None, False,
                        [("\\href{url}{text}", self.wrap("\\href{https://}{", "}", "hyperref")),
                         ("\\url{…}", self.wrap("\\url{", "}", "hyperref"))]),
                       ("Footnote", "¹", "Footnote", None, False,
                        [("\\footnote{…}", self.wrap("\\footnote{", "}")),
                         ("\\footnotemark + \\footnotetext", self.wrap("\\footnotemark", "\n\\footnotetext{}"))]),
                       ("Label", "#", "\\label (to refer to it)", self.wrap("\\label{", "}"), False),
                       ("Reference", "→#", "References", None, False,
                        [("\\ref{…}", self.wrap("\\ref{", "}")), ("\\eqref{…} (amsmath)", self.wrap("\\eqref{", "}", "amsmath")),
                         ("\\pageref{…}", self.wrap("\\pageref{", "}")), ("\\autoref{…} (hyperref)", self.wrap("\\autoref{", "}", "hyperref")),
                         ("\\cref{…} (cleveref)", self.wrap("\\cref{", "}", "cleveref"))]),
                       ("Citation", "❝", "Citations", None, False,
                        [("\\cite{…}", self.wrap("\\cite{", "}")), ("\\citep{…} (natbib)", self.wrap("\\citep{", "}", "natbib")),
                         ("\\citet{…} (natbib)", self.wrap("\\citet{", "}", "natbib")),
                         ("\\parencite{…} (biblatex)", self.wrap("\\parencite{", "}", "biblatex")),
                         ("\\textcite{…} (biblatex)", self.wrap("\\textcite{", "}", "biblatex"))])),
            self.group("Boxes",
                       ("Box", "▢", "Framed boxes", None, False,
                        [("\\fbox{…}", self.wrap("\\fbox{", "}")), ("\\framebox[\\linewidth]{…}", self.wrap("\\framebox[\\linewidth]{", "}")),
                         ("\\boxed{…} (math, amsmath)", self.math("\\boxed{", "}", "amsmath"))]),
                       ("Colour box", "▣", "Coloured box (package tcolorbox)", None, False,
                        [("tcolorbox with title", self.env("tcolorbox", "tcolorbox", arg="[title=]")),
                         ("tcolorbox", self.env("tcolorbox", "tcolorbox")), ("\\colorbox{…}{…} (xcolor)", self.wrap("\\colorbox{yellow}{", "}", "xcolor"))]),
                       ("Mini page", "◫", "Side-by-side block: minipage", self.env("minipage", arg="{0.48\\linewidth}"), False),
                       ("Verbatim", "{}", "Text as typed", None, False,
                        [("verbatim environment", self.env("verbatim")), ("\\verb|…|", self.wrap("\\verb|", "|"))]),
                       ("Code", "</>", "Program code (package listings)", None, False,
                        [("lstlisting", self.env("lstlisting", "listings")),
                         ("lstlisting [language=Python]", self.env("lstlisting", "listings", arg="[language=Python]")),
                         ("\\lstinline|…|", self.wrap("\\lstinline|", "|", "listings"))]),
                       ("Environment", "⟨⟩", "Any environment", None, False,
                        self._menu([(e, self.env(e)) for e in ENVIRONMENTS])),
                       ("Lorem ipsum", "¶", "Dummy text: \\lipsum (package lipsum)", self.insert("\\lipsum[1]\n", "lipsum"), False)),
        ]

    def _math(self):
        functions = [(f"\\{f}", self.math(f"\\{f}\\left(", "\\right)")) for f in
                     ("sin", "cos", "tan", "arctan", "ln", "log", "exp", "sinh", "cosh")]
        functions.append(("\\operatorname{…}", self.math("\\operatorname{", "}", "amsmath")))
        return [
            self.group("Equation",
                       ("Inline", "$x$", "Math in the line", None, True,
                        [("$…$", self.wrap("$", "$")), ("\\(…\\)", self.wrap("\\(", "\\)")),
                         ("math environment", self.env("math"))], "Ctrl+Shift+M"),
                       ("Display", "[x]", "Centred math", None, True,
                        [("\\[…\\]", self.wrap("\\[ ", " \\]")), ("equation* (amsmath)", self.env("equation*", "amsmath")),
                         ("displaymath", self.env("displaymath")), ("$$…$$ (plain TeX)", self.wrap("$$", "$$"))], "Alt+Shift+M"),
                       ("Numbered", "(1)", "Numbered equations", None, False,
                        [("equation", self.env("equation")), ("gather (amsmath)", self.env("gather", "amsmath")),
                         ("multline (amsmath)", self.env("multline", "amsmath"))]),
                       ("Align", "=\n=", "Aligned equations (package amsmath)", None, False,
                        [("align*", self.env("align*", "amsmath")), ("align (numbered)", self.env("align", "amsmath")),
                         ("aligned (inside math)", self.math("\\begin{aligned}\n  ", "\n\\end{aligned}", "amsmath")),
                         ("gather*", self.env("gather*", "amsmath"))]),
                       ("Cases", "{", "Cases (package amsmath)", None, False,
                        [("cases", self.math("\\begin{cases}\n  ", " & \\text{if } \\\\\n   & \\text{otherwise}\n\\end{cases}", "amsmath")),
                         ("dcases (mathtools)", self.math("\\begin{dcases}\n  ", " & \\text{if } \\\\\n   & \\text{otherwise}\n\\end{dcases}", "mathtools"))])),
            self.group("Structures",
                       ("Fraction", "a/b", "Fractions", None, True,
                        [("\\frac{…}{}", self.math("\\frac{", "}{}")), ("\\dfrac{…}{} large (amsmath)", self.math("\\dfrac{", "}{}", "amsmath")),
                         ("\\tfrac{…}{} small (amsmath)", self.math("\\tfrac{", "}{}", "amsmath")),
                         ("\\cfrac{…}{} continued (amsmath)", self.math("\\cfrac{", "}{}", "amsmath")), ("a/b", self.math("", "/"))], "Alt+Shift+F"),
                       ("Root", "√", "Roots", None, False,
                        [("\\sqrt{…}", self.math("\\sqrt{", "}")), ("\\sqrt[n]{…}", self.math("\\sqrt[]{", "}"))]),
                       ("Power", "xⁿ", "x^{…}", self.math("^{", "}"), False),
                       ("Index", "xₙ", "x_{…}", self.math("_{", "}"), False),
                       ("Sum", "∑", "Sums and products", None, False,
                        [("\\sum_{k=0}^{n}", self.math("\\sum_{k=0}^{n} ", "")), ("\\sum\\limits (limits above, inline)", self.math("\\sum\\limits_{k=0}^{n} ", "")),
                         ("\\prod_{k=1}^{n}", self.math("\\prod_{k=1}^{n} ", ""))]),
                       ("Integral", "∫", "Integrals", None, False,
                        [("\\int_a^b … dx", self.math("\\int_{a}^{b} ", " \\,\\mathrm{d}x")),
                         ("\\iint (amsmath)", self.math("\\iint_{D} ", " \\,\\mathrm{d}x\\,\\mathrm{d}y", "amsmath")),
                         ("\\iiint (amsmath)", self.math("\\iiint ", "", "amsmath")), ("\\oint", self.math("\\oint ", ""))]),
                       ("Limit", "lim", "Limits", None, False,
                        [("\\lim_{x \\to a}", self.math("\\lim_{x \\to ", "} ")), ("\\lim_{x \\to +\\infty}", self.math("\\lim_{x \\to +\\infty} ", "")),
                         ("\\lim_{\\substack{x \\to a \\\\ x > a}} (amsmath)", self.math("\\lim_{\\substack{x \\to a \\\\ x > a}} ", "", "amsmath"))]),
                       ("Matrix", "[⋮]", "Insert a matrix (package amsmath)", self.dialog(MatrixDialog, math=True), False),
                       ("Binomial", "(ⁿₖ)", "\\binom (package amsmath)", self.math("\\binom{", "}{}", "amsmath"), False),
                       ("Vector", "u⃗", "Vectors", None, False,
                        [("\\vec{u}", self.math("\\vec{", "}")), ("\\overrightarrow{AB}", self.math("\\overrightarrow{", "}")),
                         ("\\mathbf{u}", self.math("\\mathbf{", "}"))]),
                       ("Brackets", "( )", "Brackets that grow", None, False,
                        [("\\left( … \\right)", self.math("\\left(", "\\right)")), ("\\left[ … \\right]", self.math("\\left[", "\\right]")),
                         ("\\left\\{ … \\right\\}", self.math("\\left\\{", "\\right\\}")), ("\\left| … \\right| absolute value", self.math("\\left|", "\\right|")),
                         ("\\left\\| … \\right\\| norm", self.math("\\left\\|", "\\right\\|")), ("\\langle … \\rangle", self.math("\\langle ", " \\rangle")),
                         ("\\lfloor … \\rfloor", self.math("\\lfloor ", " \\rfloor"))]),
                       ("Accent", "x̄", "Bar, hat, tilde…", None, False,
                        [("\\overline{…}", self.math("\\overline{", "}")), ("\\bar{…}", self.math("\\bar{", "}")),
                         ("\\hat{…}", self.math("\\hat{", "}")), ("\\widehat{…}", self.math("\\widehat{", "}")),
                         ("\\tilde{…}", self.math("\\tilde{", "}")), ("\\dot{…}", self.math("\\dot{", "}"))])),
            self.group("Symbols",
                       ("Greek", "α", "Greek letters", None, True, self.symbol_menu(["Greek"])),
                       ("Relations", "≤", "Relations and operators", None, True, self.symbol_menu(["Relations", "Operators"])),
                       ("Sets", "ℝ", "Sets and logic (ℕ ℝ ∈ ∀ …)", None, True, self.symbol_menu(["Sets and logic"])),
                       ("Arrows", "⇒", "Arrows", None, True, self.symbol_menu(["Arrows"]))),
            self.group("More",
                       ("Functions", "f(x)", "sin, cos, ln…", None, False, self._menu(functions)),
                       ("Text", "abc", "Words inside math", None, False,
                        [("\\text{…} (amsmath)", self.math("\\text{", "}", "amsmath")), ("\\mathrm{…}", self.math("\\mathrm{", "}")),
                         ("\\textrm{…}", self.math("\\textrm{", "}"))]),
                       ("Units", "m/s", "Numbers and units (package siunitx)", None, False,
                        [("\\qty{9.81}{m/s^2}", self.wrap("\\qty{", "}{}", "siunitx")), ("\\num{12345.678}", self.wrap("\\num{", "}", "siunitx")),
                         ("\\unit{km/h}", self.wrap("\\unit{", "}", "siunitx"))])),
        ]

    def _layout(self):
        return [
            self.group("Page setup",
                       ("Margins", "▭", "Paper size, margins, orientation (package geometry)", self.page_setup, True),
                       ("Orientation", "▬", "Portrait or landscape (package geometry)", None, False,
                        [("Landscape", self.geometry("landscape")), ("Portrait", self.geometry("portrait"))]),
                       ("Paper", "A4", "Paper size (package geometry)", None, False,
                        [(f"{p}, 2 cm margins", self.geometry(f"{p}paper, margin=2cm")) for p in ("a4", "a5", "a3", "letter")])),
            self.group("Columns",
                       ("Columns", "◫", "Columns (package multicol)", None, True,
                        [("2 columns", self.env("multicols", "multicol", arg="{2}")),
                         ("3 columns", self.env("multicols", "multicol", arg="{3}")),
                         ("2 columns with a line between", self.do_columns_rule)]),
                       ("Column break", "⤸", "\\columnbreak", self.insert("\\columnbreak\n", "multicol"), False)),
            self.group("Breaks",
                       ("New page", "⤓", "Start a new page", None, False,
                        [("\\newpage", self.insert("\\newpage\n")), ("\\pagebreak", self.insert("\\pagebreak\n"))]),
                       ("Clear page", "⇟", "New page after placing waiting figures and tables", None, False,
                        [("\\clearpage", self.insert("\\clearpage\n")),
                         ("\\cleardoublepage (next odd page)", self.insert("\\cleardoublepage\n"))]),
                       ("Line break", "↵", "New line", None, False,
                        [("\\\\", self.insert("\\\\\n")), ("\\newline", self.insert("\\newline\n")), ("\\linebreak", self.insert("\\linebreak\n"))])),
            self.group("Spacing",
                       ("Line spacing", "↕", "Line spacing for the whole document (package setspace)", None, False,
                        self._menu([("Single", self.preamble("\\singlespacing", "setspace")),
                                    ("1.5 lines", self.preamble("\\onehalfspacing", "setspace")),
                                    ("Double", self.preamble("\\doublespacing", "setspace"))])),
                       ("Vertical space", "⇕", "Space above or below", None, False,
                        [("\\vspace{1em}", self.insert("\\vspace{1em}\n")), ("\\vspace*{1em} (also at page top)", self.insert("\\vspace*{1em}\n")),
                         ("\\smallskip", self.insert("\\smallskip\n")), ("\\medskip", self.insert("\\medskip\n")),
                         ("\\bigskip", self.insert("\\bigskip\n")), ("\\vfill", self.insert("\\vfill\n"))]),
                       ("Horizontal space", "⇔", "Space beside", None, False,
                        [("\\hspace{1em}", self.insert("\\hspace{1em}")), ("\\quad", self.insert("\\quad ")),
                         ("\\qquad", self.insert("\\qquad ")), ("\\hfill", self.insert("\\hfill "))])),
            self.group("Header & footer",
                       ("Header", "▔", "Header and footer for every page (package fancyhdr)",
                        self.preamble("\\pagestyle{fancy}\n\\fancyhf{}\n\\lhead{}\n\\rhead{\\today}\n\\cfoot{\\thepage}",
                                      "fancyhdr"), True),
                       ("Numbering", "#1", "Page number style", None, False,
                        self._menu([("1, 2, 3", self.insert("\\pagenumbering{arabic}\n")),
                                    ("i, ii, iii", self.insert("\\pagenumbering{roman}\n")),
                                    ("I, II, III", self.insert("\\pagenumbering{Roman}\n")),
                                    ("No number on this page", self.insert("\\thispagestyle{empty}\n"))]))),
        ]

    def do_columns_rule(self):
        self.do(lambda ed: (ed.textCursor().insertText("\\setlength{\\columnseprule}{0.4pt}\n"),
                            ed.insert_environment("multicols", "{2}")), ["multicol"])

    def _references(self):
        return [
            self.group("Contents",
                       ("Contents", "≣", "Table of contents", self.insert("\\tableofcontents\n"), True),
                       ("Figures list", "▨≡", "List of figures", self.insert("\\listoffigures\n"), False),
                       ("Tables list", "▦≡", "List of tables", self.insert("\\listoftables\n"), False)),
            self.group("Captions",
                       ("Caption", "Aa", "\\caption", self.wrap("\\caption{", "}"), False),
                       ("Label", "#", "\\label", self.wrap("\\label{", "}"), False),
                       ("Reference", "→#", "References", None, False,
                        [("\\ref{…}", self.wrap("\\ref{", "}")), ("\\eqref{…} (amsmath)", self.wrap("\\eqref{", "}", "amsmath")),
                         ("\\pageref{…}", self.wrap("\\pageref{", "}")), ("\\autoref{…} (hyperref)", self.wrap("\\autoref{", "}", "hyperref"))]),
                       ("Footnote", "¹", "\\footnote", self.wrap("\\footnote{", "}"), False)),
            self.group("Bibliography",
                       ("Cite", "❝", "Citations", None, True,
                        [("\\cite{…}", self.wrap("\\cite{", "}")), ("\\citep{…} (natbib)", self.wrap("\\citep{", "}", "natbib")),
                         ("\\citet{…} (natbib)", self.wrap("\\citet{", "}", "natbib")),
                         ("\\parencite{…} (biblatex)", self.wrap("\\parencite{", "}", "biblatex"))]),
                       ("BibTeX", "Bib", "Bibliography from refs.bib (BibTeX)", None, False,
                        [(f"style {st}", self.insert(f"\\bibliographystyle{{{st}}}\n\\bibliography{{refs}}\n"))
                         for st in ("plain", "alpha", "abbrv", "unsrt")]),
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
                       ("Quick Build", glyph_icon("▶", "#16a34a"), "Compile the document", w.quick_build, True, None, "F1"),
                       ("Stop", glyph_icon("■", "#dc2626"), "Stop compiling", w.builder.stop, False, None, "Ctrl+Break"),
                       ("Clean", "⌫", "Delete auxiliary files", w.clean_aux, False),
                       ("Next error", "⚠", "Go to the next error", w.next_error, False, None, "Ctrl+Shift+E")),
            self.group("PDF",
                       ("View PDF", "▤", "Show the PDF", w.view_pdf, True, None, "F7"),
                       ("Jump to PDF", "⇢", "Show the cursor's place in the PDF", w.forward_search, False, None, "Ctrl+Shift+J")),
            self.group("Compare",
                       ("With saved", "⇆", "Compare with the saved file", w.compare_saved, False),
                       ("With file", "⇆", "Compare with another file", w.compare_file, False),
                       ("With tab", "⇆", "Compare with another open file", w.compare_tab, False),
                       ("Select", "◧", "Select for Compare", w.select_for_compare, False),
                       ("With selected", "◨", "Compare with Selected", w.compare_with_selected, False),
                       ("Clipboard", "⎘", "Compare with the clipboard", w.compare_clipboard, False)),
            self.group("AI",
                       ("Ask AI", "✦", "AI assistant", w.ask_ai, True, None, "Ctrl+Shift+A"),
                       ("Explain errors", "⚠", "Ask the AI to explain the build errors", lambda: (w.ask_ai(), w.ai.explain_errors()), False),
                       ("Fix selection", "✓", "Ask the AI to fix the selected LaTeX", lambda: (w.ask_ai(), w.ai.fix_selection()), False)),
            self.group("Options",
                       ("Engine", "⚙", "pdflatex, xelatex or lualatex", None, False, self._engine_menu()),
                       ("Master", "★", "Use this file as the master document", w.toggle_master, False)),
        ]

    def _view(self):
        w = self.win
        for dock, glyph in ((w.structure_dock, "☷"), (w.log_dock, "⚠"), (w.ai_dock, "✦")):
            dock.toggleViewAction().setIcon(glyph_icon(glyph))
        return [
            self.group("Interface",
                       ("Ribbon", "▤", "Show commands as tabs (this ribbon)", lambda: w.set_interface("ribbon"), True),
                       ("Classic menu", "☰", "Show the same commands as a classic menu bar", lambda: w.set_interface("classic"), True),
                       ("Language", "Aع", "Interface language: English, Français, العربية", None, True, self._language_menu())),
            self.group("Panels",
                       w.structure_dock.toggleViewAction(), w.log_dock.toggleViewAction(), w.ai_dock.toggleViewAction(),
                       ("PDF panel", "▤", "Show or hide the PDF panel", lambda: w.viewer.setVisible(not w.viewer.isVisible()),
                        False, None, "Ctrl+Shift+P")),
            self.group("Extensions",
                       ("Extensions", "⧉", "Extension tabs such as TKZ: show or hide them, or add your own", None, True,
                        self._extensions_menu()),
                       ("My folder", "⌂", "Open the folder for your own extensions (JSON files)", self.open_extensions_folder, False)),
            self.group("Editor",
                       ("Bigger text", "A+", "Larger editor font", lambda: w.change_font_size(1), False, None, QKeySequence.ZoomIn),
                       ("Smaller text", "A−", "Smaller editor font", lambda: w.change_font_size(-1), False, None, QKeySequence.ZoomOut)),
        ]

    # ---- extensions
    def _extension(self, e):
        base = list(e.get("packages", []))
        groups = []
        for g in e["groups"]:
            items = []
            for it in g["items"]:
                pk = base + list(it.get("packages", []))
                alts = [(a["label"], self.snippet(a["insert"], base + list(a.get("packages", it.get("packages", [])))))
                        for a in it.get("alternatives", [])] or None
                items.append((it["text"], it.get("icon") or it["text"][:2], it.get("tip", it["text"]),
                              self.snippet(it["insert"], pk), bool(it.get("big")), alts))
            groups.append(self.group(g.get("title", ""), *items))
        return groups

    def snippet(self, template, pkgs):
        """Insert an extension's text: {{selection}} takes the selected text, {{cursor}} places the cursor."""
        def f(ed):
            c = ed.textCursor()
            indent = re.match(r"[ \t]*", c.block().text()).group(0)
            t = template.replace("\n", "\n" + indent) if indent else template  # keep the line's indentation
            if "{{selection}}" not in template and c.hasSelection():
                c.setPosition(c.selectionEnd())  # keep the selected text, insert after it
            text, at = extensions.fill(t, c.selectedText().replace("\u2029", "\n"))
            start = c.selectionStart()
            c.insertText(text)
            c.setPosition(start + at)
            ed.setTextCursor(c)
        return lambda: self.do(f, pkgs)

    def disabled_extensions(self):
        return set(self.win.settings.value("ext_disabled", [], type=list) or [])

    def set_extension_visible(self, ext_id, on):
        page, title = self.ext_tabs[ext_id]
        self.setTabVisible(self.indexOf(page), on)
        menu = getattr(self.win, "menu_actions", {}).get(title)  # its menu in the classic menu bar
        if menu:
            menu.setVisible(on)
        off = self.disabled_extensions() - {ext_id} | (set() if on else {ext_id})
        self.win.settings.setValue("ext_disabled", sorted(off))

    def open_extensions_folder(self):
        d = extensions.ensure_user_dir()
        QDesktopServices.openUrl(QUrl.fromLocalFile(d))
        self._status(_("Your extensions folder: {folder}  (add .json files, then restart WaTex)").format(folder=d))

    def _extensions_menu(self):
        m = QMenu(self)
        m.setToolTipsVisible(True)
        off = self.disabled_extensions()
        for e in self.exts:
            a = m.addAction(_(e["title"]))
            a.setCheckable(True)
            a.setChecked(e["id"] not in off)
            a.setToolTip(_(e.get("description", "")))
            a.toggled.connect(lambda on, i=e["id"]: self.set_extension_visible(i, on))
        m.addSeparator()
        m.addAction(_("Open my extensions folder…"), self.open_extensions_folder)
        return m

    def _language_menu(self):
        m = QMenu(self)
        for code, name in i18n.LANGUAGES.items():
            a = m.addAction(name, lambda c=code: self.win.set_language(c))
            a.setCheckable(True)
            a.setChecked(code == i18n.language())
        return m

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
