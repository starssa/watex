"""New-document wizard: class, paper, languages (babel), engine, packages, title. Live preview."""
import json
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QGridLayout, QGroupBox, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QScrollArea,
                               QSplitter, QVBoxLayout, QWidget)

from .diffview import resizable
from .i18n import _

LANGS = [("french", "French"), ("english", "English"), ("arabic", "Arabic")]
CLASSES = ["article", "report", "book", "beamer"]
PACKAGES = [  # (key, label, preamble lines)
    ("maths", "Maths (amsmath, amssymb)", ["\\usepackage{amsmath,amssymb}"]),
    ("graphicx", "Images (graphicx)", ["\\usepackage{graphicx}"]),
    ("xcolor", "Colours (xcolor)", ["\\usepackage{xcolor}"]),
    ("tikz", "Drawings (tikz)", ["\\usepackage{tikz}"]),
    ("tkz-euclide", "Geometry figures (tkz-euclide)", ["\\usepackage{tkz-euclide}"]),
    ("tkz-tab", "Variation tables (tkz-tab)", ["\\usepackage{tkz-tab}"]),
    ("enumitem", "Lists (enumitem)", ["\\usepackage{enumitem}"]),
    ("tabularray", "Tables (tabularray)", ["\\usepackage{tabularray}"]),
    ("siunitx", "Units (siunitx)", ["\\usepackage{siunitx}"]),
    ("fancyhdr", "Header and footer (fancyhdr)", ["\\usepackage{fancyhdr}", "\\pagestyle{fancy}"]),
    ("hyperref", "Links (hyperref)", ["\\usepackage{hyperref}"]),
]
DEFAULTS = {"class": "article", "size": "12pt", "paper": "a4paper", "margin": 2.0, "landscape": False,
            "langs": ["french"], "main": "french", "engine": "pdflatex", "arabic_font": "Amiri",
            "packages": ["maths", "graphicx"], "own": "", "title": "", "author": "", "maketitle": True}


def make_preamble(o):
    """The new document's text from the options dict o (see DEFAULTS)."""
    langs = [code for code, _name in LANGS if code in o["langs"]] or ["english"]
    main = o["main"] if o["main"] in langs else langs[0]
    arabic = "arabic" in langs
    engine = o["engine"] if not arabic or o["engine"] != "pdflatex" else "lualatex"  # Arabic needs Unicode fonts
    opts = [o["size"], o["paper"]] + (["landscape"] if o["landscape"] and o["class"] != "beamer" else [])
    lines = [f"% !TEX program = {engine}"] if engine != "pdflatex" else []
    lines.append(f"\\documentclass[{', '.join(opts)}]{{{o['class']}}}")
    if engine == "pdflatex":
        lines += ["\\usepackage[utf8]{inputenc}", "\\usepackage[T1]{fontenc}", "\\usepackage{lmodern}"]
        lines.append(f"\\usepackage[{', '.join([l for l in langs if l != main] + [main])}]{{babel}}")  # last = main
    else:
        # LuaLaTeX/XeLaTeX: every language from babel's locale files, right-to-left text supported
        lines.append(f"\\usepackage[bidi={'basic' if engine == 'lualatex' else 'default'}]{{babel}}")
        lines += [f"\\babelprovide[import{', main' if l == main else ''}]{{{l}}}" for l in langs if l != main]
        lines.append(f"\\babelprovide[import, main]{{{main}}}")
        lines += [f"\\babelfont[arabic]{{rm}}{{{o['arabic_font']}}}"] if arabic else []
    if o["margin"] and o["class"] != "beamer":
        lines.append(f"\\usepackage[margin={o['margin']:g}cm]{{geometry}}")
    chosen = [p for p in PACKAGES if p[0] in o["packages"]]
    for key, _label, pkg_lines in chosen:
        if key != "hyperref":
            lines += pkg_lines
    if o["own"].strip():
        lines += [f"\\usepackage{{{p.strip()}}}" for p in o["own"].split(",") if p.strip()]
    tikz_based = {"tikz", "tkz-euclide", "tkz-tab"} & set(o["packages"])
    if tikz_based and any(l in langs for l in ("french", "arabic")):
        lines.append("\\usetikzlibrary{babel}")  # French : ; ! ? would break TikZ syntax
    if "hyperref" in o["packages"]:
        lines.append("\\usepackage{hyperref}")  # loaded last, as hyperref asks
    lines.append("")
    if o["maketitle"] or o["title"] or o["author"]:
        lines += [f"\\title{{{o['title']}}}", f"\\author{{{o['author']}}}", "\\date{\\today}", ""]
    lines.append("\\begin{document}")
    if o["class"] == "beamer":
        lines += ["\\begin{frame}", "  \\titlepage", "\\end{frame}", "", "\\begin{frame}{}", "  ", "\\end{frame}"]
    else:
        lines += ["\\maketitle", ""] * bool(o["maketitle"]) + ["\\section{}", "", ""]
    lines.append("\\end{document}")
    return "\n".join(lines) + "\n"


class NewDocumentDialog(QDialog):
    def __init__(self, parent, settings):
        super().__init__(parent)
        self.setWindowTitle(_("New document"))
        resizable(self)
        self.settings = settings
        try:
            saved = json.loads(settings.value("newdoc", "") or "{}")
        except ValueError:
            saved = {}
        o = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}

        left = QWidget()
        col = QVBoxLayout(left)
        doc = QGroupBox(_("Document"))
        f = QFormLayout(doc)
        self.cls = QComboBox()
        self.cls.addItems(CLASSES)
        self.cls.setCurrentText(o["class"])
        self.size = QComboBox()
        self.size.addItems(["10pt", "11pt", "12pt"])
        self.size.setCurrentText(o["size"])
        self.paper = QComboBox()
        self.paper.addItems(["a4paper", "a5paper", "a3paper", "letterpaper"])
        self.paper.setCurrentText(o["paper"])
        self.margin = QDoubleSpinBox(minimum=0, maximum=6, singleStep=0.5, value=float(o["margin"]), suffix=" cm")
        self.margin.setSpecialValueText(_("class default"))
        self.landscape = QCheckBox(_("Landscape"), checked=bool(o["landscape"]))
        for label, w in ((_("Class"), self.cls), (_("Font size"), self.size), (_("Paper"), self.paper),
                         (_("Margins"), self.margin), ("", self.landscape)):
            f.addRow(label, w)
        col.addWidget(doc)

        lang = QGroupBox(_("Languages (babel)"))
        g = QFormLayout(lang)
        row = QHBoxLayout()
        self.lang_boxes = {}
        for code, name in LANGS:
            b = QCheckBox(_(name), checked=code in o["langs"])
            self.lang_boxes[code] = b
            row.addWidget(b)
        g.addRow(_("Languages"), row)
        self.main = QComboBox()
        g.addRow(_("Main language"), self.main)
        self.engine = QComboBox()
        self.engine.addItems(["pdflatex", "lualatex", "xelatex"])
        self.engine.setCurrentText(o["engine"])
        self.engine.setToolTip(_("Arabic needs LuaLaTeX or XeLaTeX"))
        g.addRow(_("Engine"), self.engine)
        self.font = QComboBox(editable=True)
        self.font.addItems(["Amiri", "Noto Naskh Arabic", "Scheherazade New", "DejaVu Sans", "Arial", "Traditional Arabic"])
        self.font.setEditText(o["arabic_font"])
        self.font.setToolTip(_("The font must be installed on your computer (Amiri comes with MiKTeX and TeX Live)"))
        g.addRow(_("Arabic font"), self.font)
        col.addWidget(lang)

        pk = QGroupBox(_("Packages"))
        grid = QGridLayout(pk)
        self.pkg_pick = QComboBox()  # packages not added yet
        add = QPushButton(_("Add"))
        self.chosen = QListWidget()  # packages added, in PACKAGES order
        self.chosen.setMaximumHeight(4 * self.chosen.fontMetrics().height() + 16)
        remove = QPushButton(_("Remove"))
        grid.addWidget(self.pkg_pick, 0, 0)
        grid.addWidget(add, 0, 1)
        grid.addWidget(self.chosen, 1, 0)
        grid.addWidget(remove, 1, 1, Qt.AlignTop)
        add.clicked.connect(lambda: self._set_package(self.pkg_pick.currentData(), True))
        remove.clicked.connect(lambda: [self._set_package(i.data(Qt.UserRole), False) for i in self.chosen.selectedItems()])
        self.chosen.itemDoubleClicked.connect(lambda i: self._set_package(i.data(Qt.UserRole), False))
        self.packages = [k for k, _label, _lines in PACKAGES if k in o["packages"]]
        self._fill_packages()
        self.own = QLineEdit(o["own"], placeholderText=_("my own packages, e.g. mytheme"))
        grid.addWidget(self.own, 2, 0, 1, 2)
        col.addWidget(pk)

        ti = QGroupBox(_("Title"))
        t = QFormLayout(ti)
        self.title = QLineEdit(o["title"])
        self.author = QLineEdit(o["author"])
        self.maketitle = QCheckBox(_("Show the title (\\maketitle)"), checked=bool(o["maketitle"]))
        t.addRow(_("Title"), self.title)
        t.addRow(_("Author"), self.author)
        t.addRow("", self.maketitle)
        col.addWidget(ti)
        self.remember = QCheckBox(_("Use these choices next time"), checked=True)
        col.addWidget(self.remember)
        col.addStretch()

        self.preview = QPlainTextEdit(readOnly=True)
        self.preview.setLayoutDirection(Qt.LeftToRight)  # LaTeX stays left-to-right in Arabic too
        split = QSplitter()
        scroll = QScrollArea(widgetResizable=True, frameShape=QScrollArea.NoFrame)
        scroll.setWidget(left)  # the window can be shorter than the form; it scrolls
        scroll.setMinimumWidth(left.sizeHint().width() + 20)
        split.addWidget(scroll)
        split.addWidget(self.preview)
        split.setSizes([460, 420])

        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText(_("Create"))
        bb.button(QDialogButtonBox.Cancel).setText(_("Cancel"))
        self.empty = QPushButton(_("Empty document"))
        bb.addButton(self.empty, QDialogButtonBox.ActionRole)
        self.empty.clicked.connect(self._empty)
        bb.accepted.connect(self._accept)
        bb.rejected.connect(self.reject)
        lay = QVBoxLayout(self)
        lay.addWidget(split, 1)
        lay.addWidget(bb)
        self.resize(940, 560)

        self._fill_main(o["main"])
        for w in [*self.lang_boxes.values(), self.landscape, self.maketitle]:
            w.toggled.connect(self._changed)
        for w in (self.cls, self.size, self.paper, self.main, self.engine):
            w.currentTextChanged.connect(self._changed)
        for w in (self.own, self.title, self.author):
            w.textChanged.connect(self._changed)
        self.font.editTextChanged.connect(self._changed)
        self.margin.valueChanged.connect(self._changed)
        self.text = ""
        self._changed()

    def _set_package(self, key, on):
        if key is None:
            return
        on_now = set(self.packages) | {key} if on else set(self.packages) - {key}
        self.packages = [k for k, _label, _lines in PACKAGES if k in on_now]
        self._fill_packages()
        self._changed()

    def _fill_packages(self):
        self.pkg_pick.clear()
        self.chosen.clear()
        for key, label, _lines in PACKAGES:
            if key in self.packages:
                it = QListWidgetItem(_(label))
                it.setData(Qt.UserRole, key)
                self.chosen.addItem(it)
            else:
                self.pkg_pick.addItem(_(label), key)
        self.pkg_pick.setEnabled(self.pkg_pick.count() > 0)

    def _fill_main(self, want=None):
        want = want or self.main.currentData()
        self.main.blockSignals(True)
        self.main.clear()
        for code, name in LANGS:
            if self.lang_boxes[code].isChecked():
                self.main.addItem(_(name), code)
        i = self.main.findData(want)
        self.main.setCurrentIndex(i if i >= 0 else 0)
        self.main.blockSignals(False)

    def options(self):
        return {"class": self.cls.currentText(), "size": self.size.currentText(), "paper": self.paper.currentText(),
                "margin": self.margin.value(), "landscape": self.landscape.isChecked(),
                "langs": [c for c, b in self.lang_boxes.items() if b.isChecked()], "main": self.main.currentData() or "",
                "engine": self.engine.currentText(), "arabic_font": self.font.currentText().strip() or "Amiri",
                "packages": list(self.packages),
                "own": re.sub(r"[{}\\]", "", self.own.text()), "title": self.title.text(),
                "author": self.author.text(), "maketitle": self.maketitle.isChecked()}

    def _changed(self, *_args):
        self._fill_main()
        arabic = self.lang_boxes["arabic"].isChecked()
        if arabic and self.engine.currentText() == "pdflatex":
            self.engine.setCurrentText("lualatex")  # re-enters _changed once
            return
        self.font.setEnabled(arabic)
        self.text = make_preamble(self.options())
        self.preview.setPlainText(self.text)

    def engine_choice(self):
        m = re.match(r"% !TEX program = (\w+)", self.text)
        return m.group(1) if m else "pdflatex"

    def _accept(self):
        if self.remember.isChecked():
            o = self.options()
            o["title"] = ""  # the title belongs to one document; the rest are habits
            self.settings.setValue("newdoc", json.dumps(o))
        self.accept()

    def _empty(self):
        self.text = ""
        self.accept()


if __name__ == "__main__":
    t = make_preamble({**DEFAULTS, "langs": ["french", "english"], "main": "french", "packages": ["maths", "tkz-euclide", "hyperref"]})
    assert "\\usepackage[english, french]{babel}" in t and "\\usetikzlibrary{babel}" in t, t
    assert t.index("tkz-euclide") < t.index("hyperref") and "% !TEX" not in t
    t = make_preamble({**DEFAULTS, "langs": ["french", "arabic"], "main": "arabic", "engine": "pdflatex"})
    assert t.startswith("% !TEX program = lualatex") and "\\babelprovide[import, main]{arabic}" in t, t
    assert "\\babelprovide[import]{french}" in t and "\\babelfont[arabic]{rm}{Amiri}" in t and "bidi=basic" in t
    t = make_preamble({**DEFAULTS, "class": "beamer", "margin": 2, "landscape": True})
    assert "geometry" not in t and "landscape" not in t and "\\begin{frame}" in t
    print("ok")
