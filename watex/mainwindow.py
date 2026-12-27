"""WaTex main window: editor tabs | structure | log | embedded PDF viewer."""
import os
import re
import sys

from PySide6.QtCore import QProcess, QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QTextCursor, QTextDocument
from PySide6.QtWidgets import (QApplication, QCheckBox, QScrollArea, QToolBar, QComboBox, QMenu, QDialog, QDialogButtonBox, QDockWidget,
                               QFileDialog, QFormLayout, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QSplitter, QTabWidget, QTreeWidget,
                               QTreeWidgetItem, QVBoxLayout, QWidget)

from . import completions, i18n, synctex
from .aichat import PROVIDERS, AiChatPanel, AiClient, get_key, provider_name, set_key
from .diffview import DiffView, resizable
from .i18n import _
from .newdoc import NewDocumentDialog
from .ribbon import Ribbon
from .theme import ACCENT, glyph_icon
from . import tex_distribution as td
from .builder import ENGINES, MODES, Builder
from .editor import LatexEditor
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
        self.setWindowTitle(_("WaTex settings"))
        self.s = s
        self.language = QComboBox()
        for code, name in i18n.LANGUAGES.items():
            self.language.addItem(name, code)
        self.language.setCurrentIndex(max(0, self.language.findData(s.value("language", i18n.language()))))
        resizable(self)
        # the form scrolls, so the window can be made smaller than its content (small screens)
        body = QWidget()
        f = QFormLayout(body)
        scroll = QScrollArea(widgetResizable=True)
        scroll.setWidget(body)
        outer = QVBoxLayout(self)
        outer.addWidget(scroll)
        self.bin = QLineEdit(s.value("bin_dir", ""))
        self.bin.setPlaceholderText(_("empty = detect automatically"))
        browse = QPushButton("…")
        browse.clicked.connect(lambda: self.bin.setText(
            QFileDialog.getExistingDirectory(self, _("Folder containing pdflatex")) or self.bin.text()))
        detect = QPushButton(_("Detect"))
        detect.clicked.connect(self.detect)
        row = QHBoxLayout()
        for w in (self.bin, browse, detect):
            row.addWidget(w)
        f.addRow(_("Interface language"), self.language)
        f.addRow(_("TeX bin folder"), row)
        self.info = QLabel()
        self.info.setWordWrap(True)
        f.addRow("", self.info)
        self.engine = QComboBox()
        self.engine.addItems(ENGINES)
        self.engine.setCurrentText(s.value("engine", "pdflatex"))
        f.addRow(_("Engine"), self.engine)
        self.mode = QComboBox()
        self.mode.addItems(MODES)
        self.mode.setCurrentText(s.value("mode", MODES[0]))
        f.addRow(_("Quick Build"), self.mode)
        self.miktex = QCheckBox(_("Install missing packages on the fly (MiKTeX only)"))
        self.miktex.setChecked(s.value("miktex_installer", True, bool))
        f.addRow("", self.miktex)
        self.font = QSpinBox(minimum=7, maximum=32, value=int(s.value("font_size", 11)))
        f.addRow(_("Editor font size"), self.font)
        self.shell = QCheckBox(_("Allow shell escape (tkz-fct curves with gnuplot, minted…)"))
        self.shell.setChecked(s.value("shell_escape", False, bool))
        self.shell.setToolTip(_("Lets documents run programs while compiling. Turn it on only for documents you trust."))
        f.addRow("", self.shell)
        self.auto_fwd = QCheckBox(_("Jump to cursor position in PDF after building"))
        self.auto_fwd.setChecked(s.value("auto_forward", True, bool))
        f.addRow("", self.auto_fwd)

        f.addRow(QLabel("<b>" + _("AI assistant") + "</b>"))
        self.ai_provider = QComboBox()
        self.ai_provider.addItems(PROVIDERS)
        self.ai_provider.setCurrentText(provider_name(s))
        self.ai_url = QLineEdit(s.value("ai_base_url", ""))
        self.ai_model = QComboBox(editable=True)
        self.ai_model.setEditText(s.value("ai_model", ""))
        self.ai_model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        load = QPushButton(_("Load models"))
        load.setToolTip(_("Ask the server which models it offers"))
        load.clicked.connect(self.load_models)
        self.models_client = AiClient(self)
        self.models_client.models.connect(self._models_loaded)
        mrow = QHBoxLayout()
        mrow.addWidget(self.ai_model, 1)
        mrow.addWidget(load)
        self.ai_key = QLineEdit(echoMode=QLineEdit.Password)
        self.ai_note = QLabel(wordWrap=True)
        f.addRow(_("Provider"), self.ai_provider)
        f.addRow("", self.ai_note)
        f.addRow(_("Server address"), self.ai_url)
        f.addRow(_("Model"), mrow)
        f.addRow(_("API key"), self.ai_key)
        self._ai_placeholders()
        self.ai_provider.currentTextChanged.connect(self._ai_provider_changed)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        outer.addWidget(bb)
        self.detect()
        self.resize(640, 620)

    def _ai_placeholders(self):
        _kind, url, model, _env = PROVIDERS[self.ai_provider.currentText()]
        self.ai_url.setPlaceholderText(url or _("e.g. http://localhost:8080/v1"))
        self.ai_model.lineEdit().setPlaceholderText(model or _("model name (required) — try Load models"))
        name = self.ai_provider.currentText()
        self.ai_key.setPlaceholderText(_("saved in the system keychain — type to replace") if get_key(name)
                                       else _("not needed") if not PROVIDERS[name][3] else _("API key"))
        notes = {
            "Ollama": "Free and offline: install Ollama (ollama.com), run <i>ollama pull qwen3</i>, then Load models.",
            "LM Studio": "Free and offline: start LM Studio's local server, then Load models.",
            "Groq": "Free key, no credit card: console.groq.com/keys",
            "Google": "Free key: aistudio.google.com/apikey",
            "DeepSeek": "Needs a key with prepaid credit (platform.deepseek.com).",
        }
        self.ai_note.setText(_(next((v for k, v in notes.items() if name.startswith(k)), "")))

    def _ai_provider_changed(self):
        self.ai_url.clear()   # the old provider's address and model would be wrong for the new one
        self.ai_model.clear()
        self.ai_model.clearEditText()
        self._ai_placeholders()

    def load_models(self):
        name = self.ai_provider.currentText()
        self.ai_note.setText(_("Loading models…"))
        self.models_client.list_models(name, self.ai_url.text().strip(), self.ai_key.text().strip() or get_key(name))

    def _models_loaded(self, ids, err):
        current = self.ai_model.currentText()
        if ids:
            self.ai_model.clear()
            self.ai_model.addItems(ids)
            self.ai_model.setEditText(current if current in ids else ids[0])
            self.ai_note.setText(_("{n} model(s) available — pick one in the list.").format(n=len(ids)))
        else:
            self.ai_note.setText(_("Could not load models:") + f" {err}")

    def detect(self):
        d = td.find_bin_dir(self.bin.text().strip())
        kind, ver = td.identify(d)
        msg = f"<b>{kind}</b> — {ver}<br>{d or _('pdflatex not found: install MiKTeX or TeX Live, or choose its bin folder.')}"
        if kind == "MiKTeX" and not td.has_perl(d):
            msg += "<br>" + _("Note: latexmk needs Perl (e.g. Strawberry Perl) with MiKTeX.")
        self.info.setText(msg)

    def accept(self):
        for k, v in (("bin_dir", self.bin.text().strip()), ("engine", self.engine.currentText()),
                     ("mode", self.mode.currentText()), ("miktex_installer", self.miktex.isChecked()),
                     ("font_size", self.font.value()), ("auto_forward", self.auto_fwd.isChecked()),
                     ("shell_escape", self.shell.isChecked()),
                     ("ai_provider", self.ai_provider.currentText()), ("ai_base_url", self.ai_url.text().strip()),
                     ("ai_model", self.ai_model.currentText().strip())):
            self.s.setValue(k, v)
        self.new_language = self.language.currentData()  # applied by the main window (needs a restart)
        key = self.ai_key.text().strip()
        if key and not set_key(self.ai_provider.currentText(), key):
            QMessageBox.warning(self, "WaTex", _("No system keychain is available, so the API key was not saved.") + "\n" +
                                _("Set the WATEX_API_KEY environment variable instead."))
        super().accept()


class FindBar(QWidget):
    """Find / replace, optionally limited to lines X to Y (also used by Change All Occurrences)."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        lay = QHBoxLayout(self)
        lay.setContentsMargins(4, 0, 4, 0)
        self.find = QLineEdit(placeholderText=_("Find"), minimumWidth=50)
        self.repl = QLineEdit(placeholderText=_("Replace with"), minimumWidth=50)
        self.find.returnPressed.connect(self.next)
        for box in (self.find, self.repl):
            box.setLayoutDirection(Qt.LeftToRight)  # searching LaTeX source
        lay.addWidget(self.find)
        lay.addWidget(self.repl)
        self.lines = QCheckBox(_("Lines"))
        self.lines.setToolTip(_("Search, replace and change all only from line … to line …"))
        self.first = QSpinBox(minimum=1, maximum=1, prefix=_("from "), toolTip=_("First line"))
        self.last = QSpinBox(minimum=1, maximum=1, prefix=_("to "), toolTip=_("Last line"))
        self.lines.toggled.connect(self._lines_toggled)
        for w in (self.lines, self.first, self.last):
            lay.addWidget(w)
        self.first.setEnabled(False)
        self.last.setEnabled(False)
        bar = QToolBar()  # folds into a » menu when the editor is narrow
        self.case = bar.addAction(_("Case"))
        self.case.setCheckable(True)
        for text, fn in (("Next", self.next), ("Prev", lambda: self.next(True)),
                         ("Replace", self.replace), ("All", self.replace_all), ("✕", self.hide)):
            bar.addAction(text, fn)
        lay.addWidget(bar)
        self.hide()

    def _lines_toggled(self, on):
        self.first.setEnabled(on)
        self.last.setEnabled(on)
        ed = self.win.editor()
        if on and ed:
            n = ed.blockCount()
            for box in (self.first, self.last):
                box.setMaximum(n)
            c = ed.textCursor()
            a, b = ed.document().findBlock(c.selectionStart()), ed.document().findBlock(c.selectionEnd())
            # start from the selected lines, else from the cursor's line to the end
            self.first.setValue(a.blockNumber() + 1)
            self.last.setValue(b.blockNumber() + 1 if c.hasSelection() else n)

    def span(self, ed=None):
        """(start, end) positions of the chosen lines, or None for the whole document."""
        ed = ed or self.win.editor()
        if not ed or not self.lines.isChecked():
            return None
        doc = ed.document()
        a, b = sorted((self.first.value(), self.last.value()))
        first, last = doc.findBlockByNumber(a - 1), doc.findBlockByNumber(min(b, doc.blockCount()) - 1)
        return first.position(), last.position() + len(last.text())

    def flags(self, back=False):
        f = QTextDocument.FindFlag(0)
        if back:
            f |= QTextDocument.FindBackward
        if self.case.isChecked():
            f |= QTextDocument.FindCaseSensitively
        return f

    def _find_from(self, ed, pos, back):
        """Next match from pos within the lines (or the document); None if there is none."""
        span = self.span(ed) or (0, ed.document().characterCount() - 1)
        c = QTextCursor(ed.document())
        c.setPosition(min(max(pos, span[0]), span[1]))
        found = ed.document().find(self.find.text(), c, self.flags(back))
        if not found.isNull() and span[0] <= found.selectionStart() and found.selectionEnd() <= span[1]:
            return found
        return None

    def next(self, back=False):
        ed = self.win.editor()
        if not ed or not self.find.text():
            return
        c = ed.textCursor()
        found = self._find_from(ed, c.selectionStart() if back else c.selectionEnd(), back)
        if found is None:  # wrap around inside the lines
            span = self.span(ed) or (0, ed.document().characterCount() - 1)
            found = self._find_from(ed, span[1] if back else span[0], back)
        if found is None:
            self.win.statusBar().showMessage(_("Not found in these lines") if self.span(ed) else _("Not found"), 3000)
            return
        ed.setTextCursor(found)

    def replace(self):
        ed = self.win.editor()
        if not ed:
            return
        sel, want = ed.textCursor().selectedText(), self.find.text()
        if sel and (sel == want or not self.case.isChecked() and sel.lower() == want.lower()):
            ed.textCursor().insertText(self.repl.text())  # replace the match found last, then find the next
        self.next()

    def replace_all(self):
        ed = self.win.editor()
        if not ed or not self.find.text():
            return
        span = self.span(ed)
        end = QTextCursor(ed.document())  # moves with the edits, so the range stays right
        end.setPosition(span[1] if span else ed.document().characterCount() - 1)
        work = QTextCursor(ed.document())
        work.beginEditBlock()  # one Ctrl+Z undoes them all
        pos, n = span[0] if span else 0, 0
        while True:
            c = QTextCursor(ed.document())
            c.setPosition(pos)
            found = ed.document().find(self.find.text(), c, self.flags())
            if found.isNull() or found.selectionEnd() > end.position():
                break
            found.insertText(self.repl.text())
            pos, n = found.position(), n + 1
        work.endEditBlock()
        where = " " + _("in lines {first}–{last}").format(first=self.first.value(), last=self.last.value()) if span else ""
        self.win.statusBar().showMessage(_("{n} replacement(s)").format(n=n) + where, 4000)

    def open(self):
        self.show()
        ed = self.win.editor()
        if ed and ed.textCursor().hasSelection() and "\u2029" not in ed.textCursor().selectedText():
            self.find.setText(ed.textCursor().selectedText())
        if ed:
            for box in (self.first, self.last):
                box.setMaximum(ed.blockCount())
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
        self.structure_dock = self._dock("Structure", self.structure, Qt.LeftDockWidgetArea)
        self.messages = QTreeWidget()
        self.messages.setHeaderLabels([_("Type"), _("File"), _("Line"), _("Message")])
        self.messages.setRootIsDecorated(False)
        self.messages.itemActivated.connect(self._message_jump)
        self.messages.itemClicked.connect(self._message_jump)
        self.raw = QPlainTextEdit(readOnly=True)
        self.raw.setLayoutDirection(Qt.LeftToRight)  # TeX's log is left-to-right
        self.raw.setMaximumBlockCount(20000)
        self.bottom = QTabWidget()
        self.bottom.addTab(self.messages, _("Messages"))
        self.bottom.addTab(self.raw, _("Log / output"))
        self.log_dock = self._dock("Messages / Log", self.bottom, Qt.BottomDockWidgetArea)

        self.ai = AiChatPanel(self)
        self.ai_dock = self._dock("AI Assistant", self.ai, Qt.RightDockWidgetArea)
        self.compare_left = None

        self.struct_timer = QTimer(self, singleShot=True, interval=800)
        self.struct_timer.timeout.connect(self.update_structure)
        self._make_actions()
        self.ribbon = Ribbon(self)
        self.ribbon_bar = QToolBar("Ribbon", objectName="ribbonBar", movable=False, floatable=False)
        self.ribbon_bar.toggleViewAction().setVisible(False)  # switched from View → Interface instead
        self.ribbon_bar.addWidget(self.ribbon)
        self.addToolBar(Qt.TopToolBarArea, self.ribbon_bar)
        self.tabs.setCornerWidget(self._source_bar(), Qt.TopRightCorner)
        if self.ribbon.ext_errors:
            QTimer.singleShot(0, lambda: self.statusBar().showMessage(
                _("Extension not loaded:") + " " + " · ".join(self.ribbon.ext_errors), 15000))
        self.setWindowTitle(APP)
        self.resize(1400, 850)
        if self.settings.value("geometry"):
            self.restoreGeometry(self.settings.value("geometry"))
            self.restoreState(self.settings.value("state"))
        else:  # first start: room for the editor and the PDF; the AI panel opens with Ask AI
            self.ai_dock.hide()
            self.resizeDocks([self.log_dock], [150], Qt.Vertical)
            self.resizeDocks([self.structure_dock], [190], Qt.Horizontal)
        self.set_interface(self.settings.value("interface", "ribbon"))
        self.statusBar().showMessage(self._distribution_text())

    # ------------------------------------------------------------ setup
    def _source_bar(self):
        """Small icons above the source: undo, redo, build, stop, view PDF."""
        bar = QToolBar(objectName="paneBar")
        bar.setIconSize(QSize(18, 18))
        for glyph, color, tip, fn in (
                ("↶", "#374151", "Undo (Ctrl+Z)", lambda: self.editor() and self.editor().undo()),
                ("↷", "#374151", "Redo (Ctrl+Y)", lambda: self.editor() and self.editor().redo()),
                (None, None, None, None),
                ("▶", "#16a34a", "Quick Build (F1)", self.quick_build),
                ("■", "#dc2626", "Stop compiling", self.builder.stop),
                ("▤", ACCENT, "View PDF (F7)", self.view_pdf)):
            if glyph is None:
                bar.addSeparator()
            else:
                bar.addAction(glyph_icon(glyph, color), _(tip), fn)
        return bar
    def _dock(self, title, widget, area):
        d = QDockWidget(_(title), self)
        d.setObjectName(title)  # English name: saved window layouts keep working in every language
        d.setWidget(widget)
        self.addDockWidget(area, d)
        return d

    def _make_actions(self):
        """Things the ribbon uses; its actions also make up the classic menu bar."""
        self.engine_box = QComboBox()
        self.engine_box.addItems(ENGINES)
        self.engine_box.setCurrentText(self.settings.value("engine", "pdflatex"))
        self.engine_box.currentTextChanged.connect(lambda t: self.settings.setValue("engine", t))
        self.recent_menu = QMenu(_("Open recent"), self)
        self._fill_recent()

    def about(self):
        QMessageBox.about(self, APP, "<b>WaTex</b><br>" + _("A LaTeX editor with a built-in PDF viewer.") + "<br>" +
                          _("Ctrl+click in the PDF jumps to the source; Ctrl+Shift+J jumps from the source to the PDF.") +
                          "<br><br>" + self._distribution_text())

    def set_interface(self, mode):
        """'ribbon': tabs of buttons (as in Word); 'classic': a menu bar with the same commands."""
        if mode == "classic":
            mb = self.menuBar()
            if not mb.actions():
                self.menu_actions = {}
                for title, groups in self.ribbon.pages:
                    m = mb.addMenu("&" + _(title))
                    self.menu_actions[title] = m.menuAction()
                    for k, (_group, actions) in enumerate(groups):
                        if k:
                            m.addSeparator()
                        for a in actions:
                            m.addAction(a)
                off = self.ribbon.disabled_extensions()
                for ext_id, (_page, title) in self.ribbon.ext_tabs.items():
                    self.menu_actions[title].setVisible(ext_id not in off)
            mb.show()
            self.ribbon_bar.hide()
        else:
            self.menuBar().hide()  # on macOS the menu stays in the top bar, which is fine
            self.ribbon_bar.show()
        self.settings.setValue("interface", mode)

    def change_font_size(self, step):
        size = max(7, min(32, int(self.settings.value("font_size", 11)) + step))
        self.settings.setValue("font_size", size)
        for ed in self.editors():
            ed.setFont(self._font(ed))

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
        ed.modifiedChanged.connect(lambda _modified: self._update_tab_title(ed))
        i = self.tabs.addTab(ed, title)
        self.tabs.setCurrentIndex(i)
        self.update_structure()
        return ed

    def _font(self, ed):
        f = ed.font()
        f.setPointSize(int(self.settings.value("font_size", 11)))
        return f

    def new_file(self, wizard=False):
        """A new document; with wizard=True (File → New) the options dialog builds its preamble first."""
        text = TEMPLATE
        if wizard:
            d = NewDocumentDialog(self, self.settings)
            if not d.exec():
                return
            text = d.text or "\\documentclass{article}\n\\begin{document}\n\n\\end{document}\n"
        ed = LatexEditor()
        ed.setPlainText(text)
        ed.document().setModified(bool(wizard))  # a wizard document is new work: ask before closing it unsaved
        self._add_editor(ed, "untitled.tex")
        if wizard:
            ed.goto_line(next((i for i, l in enumerate(text.splitlines(), 1) if l.startswith("\\section{")), 1))
            ed.moveCursor(QTextCursor.EndOfLine)
            ed.moveCursor(QTextCursor.Left)  # inside \section{…}

    def open_dialog(self):
        paths, _filter = QFileDialog.getOpenFileNames(self, _("Open"), self.settings.value("last_dir", ""),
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
            QMessageBox.critical(self, APP, _("Could not save:") + f"\n{e}")
            return False
        self._update_tab_title(ed)
        return True

    def save_as(self, ed=None):
        ed = ed or self.editor()
        if not ed:
            return False
        p, _filter = QFileDialog.getSaveFileName(self, _("Save as"), ed.path or self.settings.value("last_dir", ""),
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
        r = QMessageBox.question(self, APP, _("Save changes to {name}?").format(name=os.path.basename(ed.path) or 'untitled.tex'),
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
    def goto_line_dialog(self):
        ed = self.editor()
        if ed:
            d = QInputDialog(self)
            d.setWindowTitle(_("Go to line"))
            d.setInputMode(QInputDialog.IntInput)
            d.setLabelText(f"Line (1 to {ed.blockCount()}):")
            d.setIntRange(1, ed.blockCount())
            d.setIntValue(ed.current_line())
            resizable(d)
            if d.exec():
                ed.goto_line(d.intValue())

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
        kind, _version = td.identify(bin_dir)
        self.raw.clear()
        self.messages.clear()
        self.bottom.setCurrentWidget(self.raw)
        engine = self._document_engine(root) or self.engine_box.currentText()
        self.statusBar().showMessage(_("Building {name} with {engine}…").format(name=os.path.basename(root), engine=engine))
        self.builder.build(root, bin_dir, engine, self.settings.value("mode", MODES[0]),
                           kind == "MiKTeX" and self.settings.value("miktex_installer", True, bool),
                           self.settings.value("shell_escape", False, bool))

    def _document_engine(self, root):
        """Engine named by a '% !TEX program = lualatex' line at the top of the document, if any."""
        ed = next((e for e in self.editors() if e.path and os.path.abspath(e.path) == os.path.abspath(root)), None)
        try:
            head = (ed.toPlainText() if ed else self._read_text(root))[:2000]
        except OSError:
            return None
        m = re.search(r"^%\s*!\s*T[eE]X\s+(?:TS-)?program\s*=\s*(\w+)", head, re.M)
        return m.group(1).lower() if m and m.group(1).lower() in ENGINES else None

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
        self.statusBar().showMessage((_("Done") if ok and not n_err else _("Failed")) + " — " +
                                     _("{errors} error(s), {warnings} warning(s)").format(errors=n_err, warnings=n_warn))
        if items:
            self.bottom.setCurrentWidget(self.messages)
        if n_err:
            self.next_error()
            try:
                root_text = self._read_text(root)
            except OSError:
                root_text = ""
            if any("+ or - expected" in i[3] or "Giving up on this path" in i[3] for i in items) and \
                    completions.needs_tikz_babel(root_text, os.path.dirname(root)):
                self.statusBar().showMessage(
                    _("TikZ error caused by French babel: add \\usetikzlibrary{babel} after loading TikZ/tkz "
                      "(a TKZ button adds it for you)."), 20000)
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
        self.statusBar().showMessage(_("Removed {n} auxiliary file(s)").format(n=len(gone)), 4000)

    # ------------------------------------------------------------ viewer / synctex
    def view_pdf(self):
        pdf = os.path.splitext(self.root_file())[0] + ".pdf"
        if os.path.isfile(pdf):
            self.viewer.load(pdf)
            self.viewer.show()
        else:
            self.statusBar().showMessage(_("No PDF yet — run Quick Build (F1)"), 4000)

    def _synctex_bin(self):
        return td.tool(td.find_bin_dir(self.settings.value("bin_dir", "")), "synctex")

    def forward_search(self):
        ed = self.editor()
        if not ed or not ed.path or not self.viewer.path:
            return
        c = ed.textCursor()
        frac = c.positionInBlock() / max(1, len(c.block().text()))  # where in the line, for lines that wrap
        r = synctex.forward(self._synctex_bin(), self.viewer.path, os.path.abspath(ed.path),
                            ed.current_line(), c.positionInBlock() + 1, frac)
        if r:
            self.viewer.show_position(*r)

    def inverse_search(self, page, x, y):
        """From a point in the PDF to the source: open the file, go to the line, and put the
        cursor on the word that was clicked (as TeXstudio does)."""
        r = synctex.inverse(self._synctex_bin(), self.viewer.path, page, x, y)
        if not r:
            self.statusBar().showMessage(_("SyncTeX: no source position found here (compile once more?)"), 4000)
            return
        ed = self.open_file(*r)
        if not ed:
            return
        if not ed.place_on_word(r[1], *self.viewer.word_at(page, x, y)):
            block = ed.textCursor().block()  # word not found (a command, a symbol): flash the line
            ed.flash(block.position(), block.position() + len(block.text()))
        ed.setFocus()
        self.statusBar().showMessage(_("{file}, line {line}").format(file=os.path.basename(r[0]), line=r[1]), 3000)

    # ------------------------------------------------------------ occurrences / compare / AI
    def change_occurrences(self):
        ed = self.editor()
        if ed:
            span = self.find_bar.span(ed) if self.find_bar.isVisible() else None  # "Lines" in the Find bar
            n = ed.change_all_occurrences(span)
            where = " " + _("in lines {first}–{last}").format(first=self.find_bar.first.value(), last=self.find_bar.last.value()) if span else ""
            self.statusBar().showMessage(_("{n} occurrence(s)").format(n=n) + where + " — " + _("type to change them all, Esc to stop")
                                         if n else _("Nothing to change") + where, 5000)

    def _current_text(self):
        """Selection if there is one, else the whole file, plus a title for it."""
        ed = self.editor()
        if not ed:
            return None, ""
        name = os.path.basename(ed.path) if ed.path else "untitled.tex"
        sel = ed.textCursor().selectedText().replace("\u2029", "\n")
        return (sel, f"{name} ({_('selection')})") if sel else (ed.toPlainText(), name)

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
            self.statusBar().showMessage(_("This file has not been saved yet"), 4000)
            return
        name = os.path.basename(ed.path)
        try:
            self.show_diff(self._read_text(ed.path), ed.toPlainText(), f"{name} ({_('on disk')})", f"{name} ({_('editor')})")
        except OSError as e:
            QMessageBox.warning(self, APP, str(e))

    def compare_file(self):
        text, title = self._current_text()
        if text is None:
            return
        p, _filter = QFileDialog.getOpenFileName(self, _("Compare with"), self.settings.value("last_dir", ""))
        if p:
            try:
                self.show_diff(self._read_text(p), text, os.path.basename(p), title)
            except OSError as e:
                QMessageBox.warning(self, APP, str(e))

    def compare_tab(self):
        others = [e for e in self.editors() if e is not self.editor()]
        if not others:
            self.statusBar().showMessage(_("Open another file first"), 4000)
            return
        names = [self.tabs.tabText(self.tabs.indexOf(e)) for e in others]
        name, ok = QInputDialog.getItem(self, _("Compare with"), _("Open file:"), names, 0, False)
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
            self.statusBar().showMessage(_("'{title}' kept for comparing — now select other text (any tab) and choose Compare with Selected").format(title=title), 6000)

    def compare_with_selected(self):
        if not self.compare_left:
            self.statusBar().showMessage(_("Use Compare → Select for Compare first"), 4000)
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
    def set_language(self, code):
        """Save the interface language and offer to restart WaTex to apply it."""
        if not code or code == i18n.language():
            return
        self.settings.setValue("language", code)
        i18n_new = {"en": "Restart WaTex now to switch to English?", "fr": "Redémarrer WaTex maintenant pour passer au français ?",
                    "ar": "هل تريد إعادة تشغيل WaTex الآن للتبديل إلى العربية؟"}[code]  # in the language being chosen
        if QMessageBox.question(self, APP, i18n_new, QMessageBox.Yes | QMessageBox.No) == QMessageBox.Yes:
            self.restart()

    def restart(self):
        if self.close():  # asks to save unsaved work first; stays open if the user cancels
            args = sys.argv[1:] if getattr(sys, "frozen", False) else ["-m", "watex", *sys.argv[1:]]
            QProcess.startDetached(sys.executable, args)

    def open_settings(self):
        d = SettingsDialog(self.settings, self)
        if d.exec():
            QTimer.singleShot(0, lambda: self.set_language(d.new_language))
            self.engine_box.setCurrentText(self.settings.value("engine", "pdflatex"))
            for ed in self.editors():
                ed.setFont(self._font(ed))
            self.statusBar().showMessage(self._distribution_text())

    def restore_session(self, files):
        for p in files or self.settings.value("open_files") or []:
            self.open_file(p)
        if not self.editors():
            self.new_file()
