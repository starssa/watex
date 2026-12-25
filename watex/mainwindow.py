"""WaTex main window: editor tabs | structure | log | embedded PDF viewer."""
import os
import re

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence, QTextCursor, QTextDocument
from PySide6.QtWidgets import (QApplication, QCheckBox, QScrollArea, QToolBar, QComboBox, QDialog, QDialogButtonBox, QDockWidget,
                               QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QSplitter, QTabWidget, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from . import synctex
from .aichat import PROVIDERS, AiChatPanel, AiClient, get_key, provider_name, set_key
from .diffview import DiffView, resizable
from .ribbon import Ribbon
from . import tex_distribution as td
from .builder import ENGINES, MODES, Builder
from .editor import ENVIRONMENTS, LatexEditor
from .logparser import parse_log
from .pdfviewer import PdfViewer

APP = "WaTex"
TEMPLATE = r"""\documentclass[11pt,a4paper]{article}
\usepackage[utf8]{inputenc}
\usepackage[T1]{fontenc}
\usepackage[french]{babel}
\usepackage{amsmath,amssymb}
\usepackage{graphicx}

\title{}
\author{}
\date{\today}

\begin{document}
\maketitle

\section{Introduction}


\end{document}
"""
SECTIONS = ["part", "chapter", "section", "subsection", "subsubsection"]
AUX_EXT = [".aux", ".log", ".out", ".toc", ".lof", ".lot", ".bbl", ".blg", ".bcf", ".run.xml",
           ".idx", ".ind", ".ilg", ".fls", ".fdb_latexmk", ".synctex.gz", ".nav", ".snm", ".vrb", ".xdv"]


class SettingsDialog(QDialog):
    def __init__(self, s, parent):
        super().__init__(parent)
        self.setWindowTitle("WaTex settings")
        self.s = s
        resizable(self)
        # the form scrolls, so the window can be made smaller than its content (small screens)
        body = QWidget()
        f = QFormLayout(body)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(body)
        outer = QVBoxLayout(self)
        outer.addWidget(scroll)
        self.bin = QLineEdit(s.value("bin_dir", ""))
        self.bin.setPlaceholderText("empty = detect automatically")
        browse = QPushButton("…")
        browse.clicked.connect(lambda: self.bin.setText(
            QFileDialog.getExistingDirectory(self, "Folder containing pdflatex") or self.bin.text()))
        detect = QPushButton("Detect")
        detect.clicked.connect(self.detect)
        row = QHBoxLayout()
        for w in (self.bin, browse, detect):
            row.addWidget(w)
        f.addRow("TeX bin folder", row)
        self.info = QLabel()
        self.info.setWordWrap(True)
        f.addRow("", self.info)
        self.engine = QComboBox()
        self.engine.addItems(ENGINES)
        self.engine.setCurrentText(s.value("engine", "pdflatex"))
        f.addRow("Engine", self.engine)
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mode.setCurrentText(s.value("mode", MODES[0]))
        f.addRow("Quick Build", self.mode)
        self.miktex = QCheckBox("Install missing packages on the fly (MiKTeX only)")
        self.miktex.setChecked(s.value("miktex_installer", True, bool))
        f.addRow("", self.miktex)
        self.font = QSpinBox(minimum=7, maximum=32, value=int(s.value("font_size", 11)))
        f.addRow("Editor font size", self.font)
        self.auto_fwd = QCheckBox("Jump to cursor position in PDF after building")
        self.auto_fwd.setChecked(s.value("auto_forward", True, bool))
        f.addRow("", self.auto_fwd)

        f.addRow(QLabel("<b>AI assistant</b>"))
        self.ai_provider = QComboBox()
        self.ai_provider.addItems(PROVIDERS)
        self.ai_provider.setCurrentText(provider_name(s))
        self.ai_url = QLineEdit(s.value("ai_base_url", ""))
        self.ai_model = QComboBox(editable=True)
        self.ai_model.setEditText(s.value("ai_model", ""))
        self.ai_model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        load = QPushButton("Load models")
        load.setToolTip("Ask the server which models it offers")
        load.clicked.connect(self.load_models)
        self.models_client = AiClient(self)
        self.models_client.models.connect(self._models_loaded)
        mrow = QHBoxLayout()
        mrow.addWidget(self.ai_model, 1)
        mrow.addWidget(load)
        self.ai_key = QLineEdit(echoMode=QLineEdit.Password)
        self.ai_note = QLabel(wordWrap=True)
        f.addRow("Provider", self.ai_provider)
        f.addRow("", self.ai_note)
        f.addRow("Server address", self.ai_url)
        f.addRow("Model", mrow)
        f.addRow("API key", self.ai_key)
        self._ai_placeholders()
        self.ai_provider.currentTextChanged.connect(self._ai_provider_changed)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)
        self.detect()
        self.resize(640, 620)

    def _ai_placeholders(self):
        _, url, model, _ = PROVIDERS[self.ai_provider.currentText()]
        self.ai_url.setPlaceholderText(url or "e.g. http://localhost:8080/v1")
        self.ai_model.lineEdit().setPlaceholderText(model or "model name (required) — try Load models")
        name = self.ai_provider.currentText()
        self.ai_key.setPlaceholderText("saved in the system keychain — type to replace" if get_key(name)
                                       else "not needed" if not PROVIDERS[name][3] else "API key")
        notes = {
            "Ollama": "Free and offline: install Ollama (ollama.com), run <i>ollama pull qwen3</i>, then Load models.",
            "LM Studio": "Free and offline: start LM Studio's local server, then Load models.",
            "Groq": "Free key, no credit card: console.groq.com/keys",
            "Google": "Free key: aistudio.google.com/apikey",
            "DeepSeek": "Needs a key with prepaid credit (platform.deepseek.com).",
        }
        self.ai_note.setText(next((v for k, v in notes.items() if name.startswith(k)), ""))

    def _ai_provider_changed(self):
        self.ai_url.clear()   # the old provider's address and model would be wrong for the new one
        self.ai_model.clear()
        self.ai_model.clearEditText()
        self._ai_placeholders()

    def load_models(self):
        name = self.ai_provider.currentText()
        self.ai_note.setText("Loading models…")
        self.models_client.list_models(name, self.ai_url.text().strip(), self.ai_key.text().strip() or get_key(name))

    def _models_loaded(self, ids, err):
        current = self.ai_model.currentText()
        if ids:
            self.ai_model.clear()
            self.ai_model.addItems(ids)
            self.ai_model.setEditText(current if current in ids else ids[0])
            self.ai_note.setText(f"{len(ids)} model(s) available — pick one in the list.")
        else:
            self.ai_note.setText(f"Could not load models: {err}")

    def detect(self):
        d = td.find_bin_dir(self.bin.text().strip())
        kind, ver = td.identify(d)
        msg = f"<b>{kind}</b> — {ver}<br>{d or 'pdflatex not found: install MiKTeX or TeX Live, or choose its bin folder.'}"
        if kind == "MiKTeX" and not td.has_perl(d):
            msg += "<br>Note: latexmk needs Perl (e.g. Strawberry Perl) with MiKTeX."
        self.info.setText(msg)

    def accept(self):
        for k, v in (("bin_dir", self.bin.text().strip()), ("engine", self.engine.currentText()),
                     ("mode", self.mode.currentText()), ("miktex_installer", self.miktex.isChecked()),
                     ("font_size", self.font.value()), ("auto_forward", self.auto_fwd.isChecked()),
                     ("ai_provider", self.ai_provider.currentText()), ("ai_base_url", self.ai_url.text().strip()),
                     ("ai_model", self.ai_model.currentText().strip())):
            self.s.setValue(k, v)
        key = self.ai_key.text().strip()
        if key and not set_key(self.ai_provider.currentText(), key):
            QMessageBox.warning(self, "WaTex", "No system keychain is available, so the API key was not saved.\n"
                                "Set the WATEX_API_KEY environment variable instead.")
        super().accept()


class FindBar(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        self.find = QLineEdit(placeholderText="Find", minimumWidth=50)
        self.repl = QLineEdit(placeholderText="Replace with", minimumWidth=50)
        self.find.returnPressed.connect(self.next)
        lay.addWidget(self.find)
        lay.addWidget(self.repl)
        bar = QToolBar()  # folds into a » menu when the editor is narrow
        self.case = bar.addAction("Case")
        self.case.setCheckable(True)
        for text, fn in (("Next", self.next), ("Prev", lambda: self.next(True)),
                         ("Replace", self.replace), ("All", self.replace_all), ("✕", self.hide)):
            bar.addAction(text, fn)
        lay.addWidget(bar)
        self.hide()

    def flags(self, back=False):
        f = QTextDocument.FindFlag(0)
        if back:
            f |= QTextDocument.FindBackward
        if self.case.isChecked():
            f |= QTextDocument.FindCaseSensitively
        return f

    def next(self, back=False):
        ed = self.win.editor()
        if ed and self.find.text() and not ed.find(self.find.text(), self.flags(back)):
            ed.moveCursor(QTextCursor.End if back else QTextCursor.Start)
            ed.find(self.find.text(), self.flags(back))

    def replace(self):
        ed = self.win.editor()
        if ed and ed.textCursor().hasSelection():
            ed.textCursor().insertText(self.repl.text())
        self.next()

    def replace_all(self):
        ed = self.win.editor()
        if not ed or not self.find.text():
            return
        ed.moveCursor(QTextCursor.Start)
        c = ed.textCursor()
        c.beginEditBlock()
        n = 0
        while ed.find(self.find.text(), self.flags()):
            ed.textCursor().insertText(self.repl.text())
            n += 1
        c.endEditBlock()
        self.win.statusBar().showMessage(f"{n} replacement(s)", 3000)

    def open(self):
        self.show()
        ed = self.win.editor()
        if ed and ed.textCursor().hasSelection():
            self.find.setText(ed.textCursor().selectedText())
        self.find.setFocus()
        self.find.selectAll()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings(APP, APP)
        self.master = ""
        self.builder = Builder(self)
        self.builder.output.connect(self._append_output)
        self.builder.finished.connect(self._build_finished)

        self.tabs = QTabWidget(tabsClosable=True, movable=True, documentMode=True)
        self.tabs.tabCloseRequested.connect(self.close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        self.find_bar = FindBar(self)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.tabs)
        ll.addWidget(self.find_bar)
        self.viewer = PdfViewer()
        self.viewer.inverseSearch.connect(self.inverse_search)
        self.split = QSplitter()
        self.split.addWidget(left)
        self.split.addWidget(self.viewer)
        self.split.setSizes([600, 600])
        self.setCentralWidget(self.split)

        self.structure = QTreeWidget(headerHidden=True)
        self.structure.itemActivated.connect(self._structure_jump)
        self.structure.itemClicked.connect(self._structure_jump)
        self._dock("Structure", self.structure, Qt.LeftDockWidgetArea)
        self.messages = QTreeWidget()
        self.messages.setHeaderLabels(["Type", "File", "Line", "Message"])
        self.messages.setRootIsDecorated(False)
        self.messages.itemActivated.connect(self._message_jump)
        self.messages.itemClicked.connect(self._message_jump)
        self.raw = QPlainTextEdit(readOnly=True)
        self.raw.setMaximumBlockCount(20000)
        self.bottom = QTabWidget()
        self.bottom.addTab(self.messages, "Messages")
        self.bottom.addTab(self.raw, "Log / output")
        self.log_dock = self._dock("Messages / Log", self.bottom, Qt.BottomDockWidgetArea)

        self.ai = AiChatPanel(self)
        self.ai_dock = self._dock("AI Assistant", self.ai, Qt.RightDockWidgetArea)
        self.compare_left = None

        self.struct_timer = QTimer(self, singleShot=True, interval=800)
        self.struct_timer.timeout.connect(self.update_structure)
        self._make_actions()
        self.ribbon = Ribbon(self)
        bar = QToolBar("Ribbon", objectName="ribbonBar", movable=False, floatable=False)
        bar.addWidget(self.ribbon)
        self.addToolBar(Qt.TopToolBarArea, bar)
        ribbon_toggle = bar.toggleViewAction()
        ribbon_toggle.setText("Ribbon")
        self.view_menu.insertAction(self.view_menu.actions()[0], ribbon_toggle)
        self.setWindowTitle(APP)
        self.resize(1400, 850)
        if self.settings.value("geometry"):
            self.restoreGeometry(self.settings.value("geometry"))
            self.restoreState(self.settings.value("state"))
        else:  # first start: room for the editor and the PDF; the AI panel opens with Ask AI
            self.ai_dock.hide()
            self.resizeDocks([self.log_dock], [150], Qt.Vertical)
            self.resizeDocks([self.findChild(QDockWidget, "Structure")], [190], Qt.Horizontal)
        self.statusBar().showMessage(self._distribution_text())

    # ------------------------------------------------------------ setup
    def _dock(self, title, widget, area):
        d = QDockWidget(title, self)
        d.setObjectName(title)
        d.setWidget(widget)
        self.addDockWidget(area, d)
        return d

    def _make_actions(self):
        mb = self.menuBar()
        tb = QToolBar()  # the ribbon replaced the old toolbar; actions still live in the menus

        def act(menu, text, fn, key=None, toolbar=False):
            a = QAction(text, self)
            a.triggered.connect(fn)
            if key:
                a.setShortcut(QKeySequence(key))
            menu.addAction(a)
            if toolbar:
                tb.addAction(a)
            return a

        m = mb.addMenu("&File")
        act(m, "New", self.new_file, QKeySequence.New, True)
        act(m, "Open…", self.open_dialog, QKeySequence.Open, True)
        self.recent_menu = m.addMenu("Open recent")
        self._fill_recent()
        act(m, "Save", self.save, QKeySequence.Save, True)
        act(m, "Save as…", self.save_as, QKeySequence.SaveAs)
        act(m, "Close", lambda: self.close_tab(self.tabs.currentIndex()), QKeySequence.Close)
        m.addSeparator()
        act(m, "Quit", self.close, QKeySequence.Quit)

        m = mb.addMenu("&Edit")
        act(m, "Undo", lambda: self.editor() and self.editor().undo(), QKeySequence.Undo)
        act(m, "Redo", lambda: self.editor() and self.editor().redo(), QKeySequence.Redo)
        m.addSeparator()
        act(m, "Find / Replace", self.find_bar.open, QKeySequence.Find)
        act(m, "Go to line…", self.goto_line_dialog, "Ctrl+G")
        act(m, "Comment / uncomment", lambda: self.editor() and self.editor().toggle_comment(), "Ctrl+T")
        act(m, "Change All Occurrences", self.change_occurrences, "Ctrl+F2")

        m = mb.addMenu("&Compare")
        act(m, "Compare with saved version", self.compare_saved)
        act(m, "Compare with file…", self.compare_file)
        act(m, "Compare with open tab…", self.compare_tab)
        act(m, "Compare with clipboard", self.compare_clipboard)
        m.addSeparator()
        act(m, "Select for Compare", self.select_for_compare)
        act(m, "Compare with Selected", self.compare_with_selected)

        m = mb.addMenu("&LaTeX")
        for name in SECTIONS:
            act(m, "\\" + name, lambda _=False, n=name: self._wrap(f"\\{n}{{", "}"))
        m.addSeparator()
        env = m.addMenu("Environment")
        for e in ENVIRONMENTS:
            act(env, e, lambda _=False, e=e: self.editor() and self.editor().insert_environment(e))
        act(m, "Bold", lambda: self._wrap("\\textbf{", "}"), "Ctrl+B")
        act(m, "Italic", lambda: self._wrap("\\textit{", "}"), "Ctrl+I")
        act(m, "\\item", lambda: self._wrap("\\item ", ""), "Ctrl+Shift+I")
        act(m, "\\label{}", lambda: self._wrap("\\label{", "}"))
        act(m, "\\ref{}", lambda: self._wrap("\\ref{", "}"))

        m = mb.addMenu("&Math")
        act(m, "Inline math  $…$", lambda: self._wrap("$", "$"), "Ctrl+Shift+M")
        act(m, "Display math  \\[…\\]", lambda: self._wrap("\\[ ", " \\]"), "Alt+Shift+M")
        act(m, "Fraction", lambda: self._wrap("\\frac{", "}{}"), "Alt+Shift+F")
        act(m, "Square root", lambda: self._wrap("\\sqrt{", "}"))
        act(m, "ℝ  \\mathbb{R}", lambda: self._wrap("\\mathbb{R}", ""))

        m = mb.addMenu("&Tools")
        tb.addSeparator()
        act(m, "Quick Build", self.quick_build, "F1", True)
        self.engine_box = QComboBox()
        self.engine_box.addItems(ENGINES)
        self.engine_box.setCurrentText(self.settings.value("engine", "pdflatex"))
        self.engine_box.currentTextChanged.connect(lambda t: self.settings.setValue("engine", t))

        act(m, "Stop", self.builder.stop, "Ctrl+Break", True)
        act(m, "View PDF", self.view_pdf, "F7", True)
        act(m, "Jump to PDF (forward search)", self.forward_search, "Ctrl+Shift+J", True)
        m.addSeparator()
        act(m, "Clean auxiliary files", self.clean_aux)
        act(m, "Next error", self.next_error, "Ctrl+Shift+E")

        m = mb.addMenu("&Options")
        act(m, "Set current document as master", self.toggle_master)
        act(m, "Settings…", self.open_settings)
        m = mb.addMenu("&View")
        self.view_menu = m
        m.addAction(self.log_dock.toggleViewAction())
        m.addAction(self.ai_dock.toggleViewAction())
        act(m, "Ask AI", self.ask_ai, "Ctrl+Shift+A")
        m.addAction(self.findChild(QDockWidget, "Structure").toggleViewAction())
        act(m, "Show / hide PDF panel", lambda: self.viewer.setVisible(not self.viewer.isVisible()), "Ctrl+Shift+P")
        m = mb.addMenu("&Help")
        act(m, "About WaTex", lambda: QMessageBox.about(
            self, APP, "<b>WaTex</b><br>A LaTeX editor with a built-in PDF viewer.<br>"
            "Ctrl+click in the PDF jumps to the source; Ctrl+Shift+J jumps from the source to the PDF.<br><br>"
            + self._distribution_text()))

    def _distribution_text(self):
        d = td.find_bin_dir(self.settings.value("bin_dir", ""))
        kind, ver = td.identify(d)
        return f"TeX: {kind} {('— ' + ver) if ver else ''}"

    # ------------------------------------------------------------ documents
    def editor(self):
        return self.tabs.currentWidget()

    def editors(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def _add_editor(self, ed, title):
        ed.setFont(self._font(ed))
        ed.bin_dir = td.find_bin_dir(self.settings.value("bin_dir", ""))
        ed.textChanged.connect(self.struct_timer.start)
        ed.modifiedChanged.connect(lambda _: self._update_tab_title(ed))
        i = self.tabs.addTab(ed, title)
        self.tabs.setCurrentIndex(i)
        self.update_structure()
        return ed

    def _font(self, ed):
        f = ed.font()
        f.setPointSize(int(self.settings.value("font_size", 11)))
        return f

    def new_file(self):
        ed = LatexEditor()
        ed.setPlainText(TEMPLATE)
        ed.document().setModified(False)
        self._add_editor(ed, "untitled.tex")

    def open_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Open", self.settings.value("last_dir", ""),
                                                "TeX files (*.tex *.sty *.cls *.bib *.ltx);;All files (*)")
        for p in paths:
            self.open_file(p)

    def open_file(self, path, line=None):
        path = os.path.normcase(os.path.abspath(path))
        for i, ed in enumerate(self.editors()):
            if ed.path and os.path.normcase(os.path.abspath(ed.path)) == path:
                self.tabs.setCurrentIndex(i)
                break
        else:
            if not os.path.isfile(path):
                return None
            ed = LatexEditor()
            ed.load(path)
            self._add_editor(ed, os.path.basename(path))
            self._remember(path)
            pdf = os.path.splitext(path)[0] + ".pdf"
            if os.path.isfile(pdf) and not self.viewer.path:
                self.viewer.load(pdf)
        if line:
            ed.goto_line(line)
        return ed

    def save(self, ed=None):
        ed = ed or self.editor()
        if not ed:
            return False
        if not ed.path:
            return self.save_as(ed)
        try:
            ed.save()
        except OSError as e:
            QMessageBox.critical(self, APP, f"Could not save:\n{e}")
            return False
        self._update_tab_title(ed)
        return True

    def save_as(self, ed=None):
        ed = ed or self.editor()
        if not ed:
            return False
        p, _ = QFileDialog.getSaveFileName(self, "Save as", ed.path or self.settings.value("last_dir", ""),
                                           "TeX files (*.tex);;All files (*)")
        if not p:
            return False
        if not os.path.splitext(p)[1]:
            p += ".tex"
        ed.path = p
        ok = self.save(ed)
        if ok:
            self._remember(p)
        return ok

    def _update_tab_title(self, ed):
        i = self.tabs.indexOf(ed)
        if i >= 0:
            name = os.path.basename(ed.path) if ed.path else "untitled.tex"
            self.tabs.setTabText(i, name + (" *" if ed.document().isModified() else ""))
            self.tabs.setTabToolTip(i, ed.path)

    def _maybe_save(self, ed):
        if not ed.document().isModified():
            return True
        r = QMessageBox.question(self, APP, f"Save changes to {os.path.basename(ed.path) or 'untitled.tex'}?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        return r == QMessageBox.Discard or (r == QMessageBox.Save and self.save(ed))

    def close_tab(self, i):
        ed = self.tabs.widget(i)
        if ed and self._maybe_save(ed):
            self.tabs.removeTab(i)
            ed.deleteLater()

    def closeEvent(self, e):
        if not all(self._maybe_save(ed) for ed in self.editors()):
            e.ignore()
            return
        self.builder.stop()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState())
        self.settings.setValue("open_files", [ed.path for ed in self.editors() if ed.path])
        e.accept()

    def _remember(self, path):
        rec = [p for p in (self.settings.value("recent") or []) if p != path]
        self.settings.setValue("recent", [path] + rec[:9])
        self.settings.setValue("last_dir", os.path.dirname(path))
        self._fill_recent()

    def _fill_recent(self):
        self.recent_menu.clear()
        for p in self.settings.value("recent") or []:
            self.recent_menu.addAction(p, lambda p=p: self.open_file(p))

    def _tab_changed(self, _):
        self.update_structure()
        ed = self.editor()
        self.setWindowTitle(f"{os.path.basename(ed.path) if ed and ed.path else 'untitled'} — {APP}"
                            + (f"  [master: {os.path.basename(self.master)}]" if self.master else ""))

    # ------------------------------------------------------------ editing helpers
    def _wrap(self, a, b):
        if self.editor():
            self.editor().wrap_selection(a, b)

    def goto_line_dialog(self):
        ed = self.editor()
        if ed:
            n, ok = QInputDialog.getInt(self, "Go to line", "Line:", ed.current_line(), 1, ed.blockCount())
            if ok:
                ed.goto_line(n)

    # ------------------------------------------------------------ structure
    def update_structure(self):
        self.structure.clear()
        ed = self.editor()
        if not ed:
            return
        stack = [(-1, self.structure.invisibleRootItem())]
        rx = re.compile(r"\\(part|chapter|section|subsection|subsubsection)\*?\{([^}]*)\}|"
                        r"\\(label|input|include)\{([^}]*)\}")
        for n, line in enumerate(ed.toPlainText().split("\n"), 1):
            line = re.split(r"(?<!\\)%", line, 1)[0]
            for m in rx.finditer(line):
                if m.group(1):
                    lvl = SECTIONS.index(m.group(1))
                    while stack[-1][0] >= lvl:
                        stack.pop()
                    it = QTreeWidgetItem(stack[-1][1], [m.group(2)])
                    stack.append((lvl, it))
                else:
                    it = QTreeWidgetItem(stack[-1][1], [f"{m.group(3)}: {m.group(4)}"])
                    it.setForeground(0, Qt.darkGray)
                it.setData(0, Qt.UserRole, (n, m.group(4) if m.group(3) in ("input", "include") else ""))
        self.structure.expandAll()
        ed.refresh_completions()

    def _structure_jump(self, item):
        line, include = item.data(0, Qt.UserRole)
        ed = self.editor()
        if include and ed and ed.path:
            p = os.path.join(os.path.dirname(ed.path), include)
            self.open_file(p if os.path.splitext(p)[1] else p + ".tex")
        elif ed:
            ed.goto_line(line)

    # ------------------------------------------------------------ build
    def root_file(self):
        """Master document, else a '% !TEX root = …' magic comment, else the current file."""
        if self.master:
            return self.master
        ed = self.editor()
        if not ed or not ed.path:
            return ""
        m = re.search(r"^%\s*!T[eE]X\s+root\s*=\s*(.+?)\s*$", ed.toPlainText()[:2000], re.M)
        return os.path.normpath(os.path.join(os.path.dirname(ed.path), m.group(1))) if m else ed.path

    def toggle_master(self):
        ed = self.editor()
        if self.master:
            self.master = ""
        elif ed and (ed.path or self.save_as(ed)):
            self.master = ed.path
        self._tab_changed(0)

    def quick_build(self):
        if self.builder.running():
            return
        ed = self.editor()
        if not ed:
            return
        for e in self.editors():  # Texmaker behaviour: save everything before compiling
            if e.document().isModified() or not e.path:
                if not self.save(e):
                    return
        root = self.root_file()
        if not root:
            return
        bin_dir = td.find_bin_dir(self.settings.value("bin_dir", ""))
        kind, _ = td.identify(bin_dir)
        self.raw.clear()
        self.messages.clear()
        self.bottom.setCurrentWidget(self.raw)
        self.statusBar().showMessage(f"Building {os.path.basename(root)} with {self.engine_box.currentText()}…")
        self.builder.build(root, bin_dir, self.engine_box.currentText(), self.settings.value("mode", MODES[0]),
                           kind == "MiKTeX" and self.settings.value("miktex_installer", True, bool))

    def _append_output(self, text):
        self.raw.moveCursor(QTextCursor.End)
        self.raw.insertPlainText(text)
        self.raw.ensureCursorVisible()

    def _build_finished(self, ok):
        root = self.root_file()
        base = os.path.splitext(root)[0]
        try:
            with open(base + ".log", encoding="utf-8", errors="replace") as fh:
                items = parse_log(fh.read())
        except OSError:
            items = []
        self.messages.clear()
        errors = {}
        for kind, f, line, msg in items:
            full = os.path.normpath(os.path.join(os.path.dirname(root), f)) if f else root
            it = QTreeWidgetItem(self.messages, [kind, os.path.basename(full), str(line or ""), msg])
            it.setData(0, Qt.UserRole, (full, line))
            it.setForeground(0, {"error": Qt.red, "warning": Qt.darkYellow}.get(kind, Qt.darkGray))
            if kind == "error":
                errors.setdefault(os.path.normcase(full), set()).add(line)
        for ed in self.editors():
            ed.set_error_lines(errors.get(os.path.normcase(os.path.abspath(ed.path or "")), set()))
        n_err = sum(1 for i in items if i[0] == "error")
        n_warn = len(items) - n_err
        self.statusBar().showMessage(f"{'Done' if ok and not n_err else 'Failed'} — {n_err} error(s), {n_warn} warning(s)")
        if items:
            self.bottom.setCurrentWidget(self.messages)
        if n_err:
            self.next_error()
        if os.path.isfile(base + ".pdf"):
            self.viewer.load(base + ".pdf")
            self.viewer.show()
            if ok and self.settings.value("auto_forward", True, bool):
                self.forward_search()

    def _message_jump(self, item):
        path, line = item.data(0, Qt.UserRole)
        self.open_file(path, line or None)

    def next_error(self):
        n = self.messages.topLevelItemCount()
        start = self.messages.indexOfTopLevelItem(self.messages.currentItem()) + 1 if self.messages.currentItem() else 0
        for k in range(n):
            it = self.messages.topLevelItem((start + k) % n)
            if it.text(0) == "error":
                self.messages.setCurrentItem(it)
                self._message_jump(it)
                return

    def clean_aux(self):
        root = self.root_file()
        if not root:
            return
        base = os.path.splitext(root)[0]
        gone = [base + e for e in AUX_EXT if os.path.isfile(base + e)]
        for p in gone:
            os.remove(p)
        self.statusBar().showMessage(f"Removed {len(gone)} auxiliary file(s)", 4000)

    # ------------------------------------------------------------ viewer / synctex
    def view_pdf(self):
        pdf = os.path.splitext(self.root_file())[0] + ".pdf"
        if os.path.isfile(pdf):
            self.viewer.load(pdf)
            self.viewer.show()
        else:
            self.statusBar().showMessage("No PDF yet — run Quick Build (F1)", 4000)

    def _synctex_bin(self):
        return td.tool(td.find_bin_dir(self.settings.value("bin_dir", "")), "synctex")

    def forward_search(self):
        ed = self.editor()
        if not ed or not ed.path or not self.viewer.path:
            return
        r = synctex.forward(self._synctex_bin(), self.viewer.path, os.path.abspath(ed.path),
                            ed.current_line(), ed.textCursor().positionInBlock() + 1)
        if r:
            self.viewer.show_position(*r)

    def inverse_search(self, page, x, y):
        r = synctex.inverse(self._synctex_bin(), self.viewer.path, page, x, y)
        if r:
            self.open_file(*r)
        else:
            self.statusBar().showMessage("SyncTeX: no source position found here", 3000)

    # ------------------------------------------------------------ occurrences / compare / AI
    def change_occurrences(self):
        ed = self.editor()
        if ed:
            n = ed.change_all_occurrences()
            self.statusBar().showMessage(f"{n} occurrence(s) — type to change them all, Esc to stop"
                                         if n else "Nothing to change", 5000)

    def _current_text(self):
        """Selection if there is one, else the whole file, plus a title for it."""
        ed = self.editor()
        if not ed:
            return None, ""
        name = os.path.basename(ed.path) if ed.path else "untitled.tex"
        sel = ed.textCursor().selectedText().replace("\u2029", "\n")
        return (sel, f"{name} (selection)") if sel else (ed.toPlainText(), name)

    def show_diff(self, left, right, left_title, right_title):
        d = DiffView(left, right, left_title, right_title, self)
        d.setAttribute(Qt.WA_DeleteOnClose)
        d.show()

    @staticmethod
    def _read_text(path):
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()

    def compare_saved(self):
        ed = self.editor()
        if not ed or not ed.path:
            self.statusBar().showMessage("This file has not been saved yet", 4000)
            return
        name = os.path.basename(ed.path)
        try:
            self.show_diff(self._read_text(ed.path), ed.toPlainText(), f"{name} (on disk)", f"{name} (editor)")
        except OSError as e:
            QMessageBox.warning(self, APP, str(e))

    def compare_file(self):
        text, title = self._current_text()
        if text is None:
            return
        p, _ = QFileDialog.getOpenFileName(self, "Compare with", self.settings.value("last_dir", ""))
        if p:
            try:
                self.show_diff(self._read_text(p), text, os.path.basename(p), title)
            except OSError as e:
                QMessageBox.warning(self, APP, str(e))

    def compare_tab(self):
        others = [e for e in self.editors() if e is not self.editor()]
        if not others:
            self.statusBar().showMessage("Open another file first", 4000)
            return
        names = [self.tabs.tabText(self.tabs.indexOf(e)) for e in others]
        name, ok = QInputDialog.getItem(self, "Compare with", "Open file:", names, 0, False)
        if ok:
            text, title = self._current_text()
            self.show_diff(others[names.index(name)].toPlainText(), text, name, title)

    def compare_clipboard(self):
        text, title = self._current_text()
        if text is not None:
            self.show_diff(QApplication.clipboard().text(), text, "Clipboard", title)

    def select_for_compare(self):
        text, title = self._current_text()
        if text is not None:
            self.compare_left = (text, title)
            self.statusBar().showMessage(f"'{title}' kept for comparing — now select other text "
                                         "(any tab) and choose Compare → Compare with Selected", 6000)

    def compare_with_selected(self):
        if not self.compare_left:
            self.statusBar().showMessage("Use Compare → Select for Compare first", 4000)
            return
        text, title = self._current_text()
        if text is not None:
            self.show_diff(self.compare_left[0], text, self.compare_left[1], title)

    def ask_ai(self):
        self.ai_dock.show()
        self.ai_dock.raise_()
        self.ai.input.setFocus()

    def error_report(self):
        """Errors of the last build with the source lines around each, for the AI."""
        out = []
        for i in range(self.messages.topLevelItemCount()):
            it = self.messages.topLevelItem(i)
            if it.text(0) != "error":
                continue
            path, line = it.data(0, Qt.UserRole)
            try:
                src = self._read_text(path).split("\n")
                snippet = "\n".join(src[max(0, line - 3):line + 2])
            except OSError:
                snippet = ""
            out.append(f"{os.path.basename(path)} line {line}: {it.text(3)}\n```latex\n{snippet}\n```")
        if not out and "!" in self.raw.toPlainText():  # fatal errors the parser can't place
            out.append("End of the compiler output:\n```\n" + self.raw.toPlainText()[-3000:] + "\n```")
        return "\n\n".join(out[:10])

    # ------------------------------------------------------------ settings
    def open_settings(self):
        if SettingsDialog(self.settings, self).exec():
            self.engine_box.setCurrentText(self.settings.value("engine", "pdflatex"))
            for ed in self.editors():
                ed.setFont(self._font(ed))
            self.statusBar().showMessage(self._distribution_text())

    def restore_session(self, files):
        for p in files or self.settings.value("open_files") or []:
            self.open_file(p)
        if not self.editors():
            self.new_file()
