"""Commands and environments a document can use: from its own definitions, the files its
preamble \\input's, and the packages it loads (their .sty files are read from the TeX
installation with kpsewhich, so the user's own packages such as mytheme.sty work too)."""
import os
import re
import subprocess

from . import tex_distribution as td

NAME = r"([A-Za-z]+)(?![A-Za-z@_:])"  # reject expl3/internal names such as \__tblr_x or \foo@bar
CMD_DEF = re.compile(
    r"\\(?:re|provide)?newcommand\*?\s*\{?\s*\\" + NAME
    + r"|\\(?:DeclareRobustCommand|DeclareMathOperator|NewDocumentCommand|RenewDocumentCommand|"
      r"ProvideDocumentCommand|DeclareDocumentCommand|NewExpandableDocumentCommand|DeclareMathSymbol|"
      r"DeclareTextCommand|DeclareTextSymbol|DeclarePairedDelimiter|newrobustcmd|DeclareMathAlphabet|"
      r"DeclareMathDelimiter|DeclareMathAccent|DeclareMathRadical)\*?\s*\{?\s*\\" + NAME
    + r"|\\[gex]?def\s*\\" + NAME)
ENV_DEF = re.compile(
    r"\\(?:re)?newenvironment\*?\s*\{([A-Za-z*]+)\}"
    r"|\\(?:New|Renew|Declare|Provide)DocumentEnvironment\s*\{([A-Za-z*]+)\}"
    r"|\\newtheorem\*?\s*\{([A-Za-z*]+)\}"
    r"|\\(?:newtcolorbox|newtcbtheorem|DeclareTColorBox|NewTColorBox|newlist)\s*(?:\[[^\]]*\])?\s*\{([A-Za-z*]+)\}")
USES = re.compile(r"\\(?:usepackage|RequirePackage)\s*(?:\[[^\]]*\])?\s*\{([^}]+)\}")
INPUTS = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}")

# Commands some packages define in ways a quick scan can't see (other files, loops, expl3)
KNOWN = {
    "amsmath": ("text dfrac tfrac binom dbinom tbinom tag eqref operatorname DeclareMathOperator intertext "
                "boxed overset underset xrightarrow xleftarrow numberwithin substack",
                "align align* gather gather* multline multline* split cases aligned gathered pmatrix bmatrix "
                "Bmatrix vmatrix Vmatrix matrix smallmatrix subequations flalign flalign* alignat alignat*"),
    "amssymb": ("mathbb mathfrak varnothing leqslant geqslant nleq ngeq subsetneq supsetneq therefore because "
                "square blacksquare checkmark complement mho", ""),
    "mathtools": ("coloneqq eqqcolon DeclarePairedDelimiter mathclap mathllap mathrlap shortintertext "
                  "prescript vdotswithin", "dcases dcases* rcases pmatrix* bmatrix* multlined"),
    "graphicx": ("includegraphics graphicspath rotatebox scalebox resizebox reflectbox", ""),
    "xcolor": ("color textcolor colorbox fcolorbox definecolor colorlet pagecolor rowcolors", ""),
    "hyperref": ("href url nolinkurl hyperref hypersetup autoref nameref hyperlink hypertarget phantomsection", ""),
    "geometry": ("geometry newgeometry restoregeometry", ""),
    "babel": ("selectlanguage foreignlanguage", "otherlanguage otherlanguage*"),
    "tikz": ("draw node fill filldraw path coordinate foreach tikzset usetikzlibrary clip shade shadedraw "
             "tikz pgfmathsetmacro", "tikzpicture scope"),
    "pgfplots": ("addplot addplot3 pgfplotsset addlegendentry legend", "axis semilogxaxis semilogyaxis loglogaxis polaraxis"),
    "tabularray": ("SetCell SetCells SetRow SetRows SetColumn SetColumns SetHline SetHlines SetVline SetVlines "
                   "hline vline cline UseTblrLibrary NewTblrTheme NewTblrEnviron SetTblrInner SetTblrOuter "
                   "SetTblrTemplate DefTblrTemplate", "tblr longtblr talltblr"),
    "siunitx": ("num qty unit SI si ang numlist qtylist numrange qtyrange sisetup tablenum", ""),
    "enumitem": ("setlist newlist setlistdepth", ""),
    "multicol": ("columnbreak", "multicols multicols*"),
    "fancyhdr": ("pagestyle fancyhead fancyfoot fancyhf lhead chead rhead lfoot cfoot rfoot fancypagestyle", ""),
    "tcolorbox": ("tcbset newtcolorbox tcbuselibrary newtcbtheorem tcbline tcblower", "tcolorbox"),
    "listings": ("lstset lstinline lstinputlisting lstdefinestyle", "lstlisting"),
    "booktabs": ("toprule midrule bottomrule cmidrule addlinespace", ""),
    "cancel": ("cancel bcancel xcancel cancelto", ""),
    "array": ("newcolumntype", ""),
    "caption": ("captionsetup caption", ""),
    "subcaption": ("subcaption subcaptionbox", "subfigure subtable"),
    "ulem": ("uline uuline uwave sout xout dashuline dotuline", ""),
    "setspace": ("singlespacing onehalfspacing doublespacing setstretch", "spacing singlespace onehalfspace doublespace"),
    "tasks": ("task settasks NewTasksEnvironment", "tasks"),
    "float": ("floatstyle newfloat restylefloat", ""),
    "wrapfig": ("", "wrapfigure wraptable"),
    "framed": ("", "framed shaded leftbar"),
    "lipsum": ("lipsum", ""),
    # tkz packages define most commands in .tex files the .sty scan doesn't open
    "tkz-base": ("tkzInit tkzGrid tkzAxeXY tkzAxeX tkzAxeY tkzClip tkzDrawX tkzDrawY tkzLabelX tkzLabelY tkzRep "
                 "tkzDefPoint tkzDrawPoint tkzDrawPoints tkzLabelPoint tkzLabelPoints tkzGetPoint tkzSetUpPoint", ""),
    "tkz-fct": ("tkzFct tkzFctPar tkzFctPolar tkzDrawArea tkzDrawAreafg tkzDefPointByFct tkzDrawTangentLine "
                "tkzDrawRiemannSum tkzDrawRiemannSumInf tkzDrawRiemannSumSup", ""),
    "tkz-euclide": ("tkzDefPoint tkzDefPoints tkzDrawPoint tkzDrawPoints tkzLabelPoint tkzLabelPoints tkzGetPoint "
                    "tkzGetPoints tkzDrawSegment tkzDrawSegments tkzDrawLine tkzDrawLines tkzDrawPolygon tkzFillPolygon "
                    "tkzDrawCircle tkzDrawCircles tkzFillCircle tkzDrawArc tkzDefMidPoint tkzDefLine tkzDefCircle "
                    "tkzDefTriangle tkzDefSquare tkzDefPointBy tkzDefPointWith tkzInterLL tkzInterLC tkzInterCC "
                    "tkzMarkAngle tkzMarkAngles tkzMarkRightAngle tkzFillAngle tkzLabelAngle tkzMarkSegment "
                    "tkzMarkSegments tkzLabelSegment tkzLabelSegments tkzCompass tkzProtractor tkzDrawBisector "
                    "tkzClipPolygon tkzClipCircle tkzShowBB tkzSetUpLine tkzSetUpCompass", ""),
    "tkz-tab": ("tkzTabInit tkzTabLine tkzTabVar tkzTabVal tkzTabIma tkzTabSlope tkzTabSetup tkzTabColor", ""),
}

_cache = {}  # package name -> (commands, environments); a package's file doesn't change while we run


def _definitions(text, min_len=1):
    text = re.sub(r"(?<!\\)%.*", "", text)
    cmds = {g for m in CMD_DEF.finditer(text) for g in m.groups() if g and len(g) >= min_len}
    envs = {next(g for g in m.groups() if g) for m in ENV_DEF.finditer(text)}
    return cmds, envs


def _locate(names, doc_dir, bin_dir):
    """name -> .sty path: next to the document first, then the TeX installation (one kpsewhich call)."""
    found, missing = {}, []
    for n in names:
        local = os.path.join(doc_dir, n + ".sty") if doc_dir else ""
        if local and os.path.isfile(local):
            found[n] = local
        else:
            missing.append(n)
    if missing:
        try:
            out = subprocess.run([td.tool(bin_dir, "kpsewhich")] + [n + ".sty" for n in missing],
                                 capture_output=True, text=True, timeout=10, cwd=doc_dir or None,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (OSError, subprocess.SubprocessError):
            out = ""
        for path in out.splitlines():
            found.setdefault(os.path.splitext(os.path.basename(path.strip()))[0], path.strip())
    return found


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def package_words(names, doc_dir="", bin_dir="", depth=2):
    """Commands and environments of the packages. For the user's own packages (next to the
    document) also those of the packages they load; installed packages load low-level helpers
    (bitset, intcalc…) whose commands would only clutter the suggestions."""
    cmds, envs = set(), set()
    todo = [n for n in names if n not in _cache]
    if todo:
        paths = _locate(todo, doc_dir, bin_dir)
        for n in todo:
            text = _read(paths[n]) if n in paths else ""
            local = n in paths and os.path.dirname(paths[n]) == doc_dir
            c, e = _definitions(text, 1 if local else 2)  # installed packages: skip one-letter helpers
            known = KNOWN.get(n, ("", ""))
            _cache[n] = (c | set(known[0].split()), e | set(known[1].split()), USES.findall(text) if local else [])
    for n in names:
        c, e, uses = _cache[n]
        cmds |= c
        envs |= e
        if depth > 0 and uses:
            subs = [x.strip() for u in uses for x in u.split(",") if x.strip()]
            sc, se = package_words(subs, doc_dir, bin_dir, depth - 1)
            cmds |= sc
            envs |= se
    return cmds, envs


# packages that load others: no need to add those again
IMPLIES = {"mathtools": {"amsmath"}, "amssymb": {"amsfonts"}, "tikz": {"pgf", "xcolor", "graphicx"},
           "pgfplots": {"tikz", "pgf", "xcolor", "graphicx"}, "tcolorbox": {"pgf", "tikz", "xcolor"},
           "hyperref": {"url"}, "subcaption": {"caption"}, "tasks": {"xcolor"},
           "tkz-fct": {"tkz-base", "tikz", "fp"}, "tkz-base": {"tikz"}, "tkz-euclide": {"tikz"}, "tkz-tab": {"tikz"}}


def _preamble(text, doc_dir):
    preamble = text.split("\\begin{document}", 1)[0]
    for name in INPUTS.findall(preamble):  # a preamble kept in its own file
        path = os.path.join(doc_dir, name if os.path.splitext(name)[1] else name + ".tex")
        if doc_dir and os.path.isfile(path):
            preamble += "\n" + _read(path)
    return preamble


def _names(text):
    return [p.strip() for group in USES.findall(re.sub(r"(?<!\\)%.*", "", text)) for p in group.split(",") if p.strip()]


# babel languages that make : ; ! ? active, which breaks TikZ syntax unless \usetikzlibrary{babel}
ACTIVE_BABEL = re.compile(r"\\(?:usepackage|documentclass)\s*\[[^\]]*\b(?:french|francais|frenchb|acadian|canadien|"
                          r"spanish|turkish)\b")


def needs_tikz_babel(text, doc_dir=""):
    """True when TikZ is loaded with a babel language whose shorthands break it, and the fix is missing."""
    pre = re.sub(r"(?<!\\)%.*", "", _preamble(text, doc_dir))
    pkgs = loaded_packages(text, doc_dir)
    return ("tikz" in pkgs and "babel" in pkgs and bool(ACTIVE_BABEL.search(pre))
            and not re.search(r"\\usetikzlibrary\s*\{[^}]*\bbabel\b", pre))


# packages that must be loaded before others: WaTex inserts them above those \usepackage lines
LOAD_BEFORE = {"tkz-base": {"tkz-euclide"}, "tkz-fct": {"tkz-euclide"}}  # tkz-fct loads tkz-base


def loaded_packages(text, doc_dir=""):
    """Every package the document loads: directly, through the user's own .sty files, or implied."""
    return expand(set(_names(_preamble(text, doc_dir))), doc_dir)


def expand(pkgs, doc_dir=""):
    """The packages plus those they load that WaTex can see (the user's own .sty files, IMPLIES)."""
    pkgs = set(pkgs)
    todo = list(pkgs)
    while todo:
        n = todo.pop()
        local = os.path.join(doc_dir, n + ".sty") if doc_dir else ""
        new = set(IMPLIES.get(n, ())) | (set(_names(_read(local))) if local and os.path.isfile(local) else set())
        todo += list(new - pkgs)
        pkgs |= new
    return pkgs


def document_words(text, doc_dir="", bin_dir=""):
    """(commands, environments, labels) available in a document."""
    preamble = _preamble(text, doc_dir)
    pkgs = _names(preamble)
    cmds, envs = package_words(pkgs, doc_dir, bin_dir)
    c, e = _definitions(text + "\n" + preamble)
    labels = set(re.findall(r"\\label\{([^}]+)\}", text))
    return cmds | c, envs | e, labels


if __name__ == "__main__":
    import tempfile
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "mytheme.sty"), "w") as fh:
        fh.write("\\RequirePackage{tabularray}\n\\newcommand{\\R}{\\mathbb{R}}\n\\NewDocumentCommand\\exo{m}{#1}\n"
                 "\\def\\my@internal{}\n\\newtcolorbox{definition}{}\n\\newtheorem{theoreme}{Théorème}\n")
    with open(os.path.join(d, "preambule.tex"), "w") as fh:
        fh.write("\\usepackage{siunitx}\n\\newcommand\\vect[1]{\\overrightarrow{#1}}\n")
    doc = ("\\documentclass{article}\n\\usepackage[french]{babel}\n\\usepackage{amsmath, mytheme}\n"
           "\\input{preambule}\n\\newenvironment{reponse}{}{}\n% \\newcommand{\\commented}{}\n"
           "\\begin{document}\\label{eq:1}\\end{document}")
    c, e, l = document_words(doc, d, td.find_bin_dir())
    for x in ("R", "exo", "vect", "dfrac", "SetCell", "num", "selectlanguage"):
        assert x in c, x
    assert "commented" not in c and not any("@" in x for x in c)
    for x in ("definition", "theoreme", "reponse", "align*", "tblr"):
        assert x in e, x
    assert l == {"eq:1"}
    fr = "\\documentclass{article}\n\\usepackage[english, french]{babel}\n\\usepackage{tkz-euclide}\n\\begin{document}\\end{document}"
    assert needs_tikz_babel(fr) and not needs_tikz_babel(fr.replace("french", "german"))
    assert not needs_tikz_babel(fr.replace("{tkz-euclide}", "{tkz-euclide}\n\\usetikzlibrary{calc, babel}"))
    assert "tabularray" in expand({"mytheme"}, d) and expand({"tkz-fct"}) >= {"tkz-base", "tikz"}
    lp = loaded_packages(doc.replace("\\begin{document}", "% \\usepackage{commented}\n\\usepackage{pgfplots}\n\\begin{document}"), d)
    assert {"amsmath", "mytheme", "tabularray", "siunitx", "babel", "tikz", "xcolor"} <= lp and "commented" not in lp, lp
    print("ok", len(c), "commands,", len(e), "environments")
