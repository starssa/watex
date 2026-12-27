"""SyncTeX: jump between the PDF and the source.

WaTex reads the .synctex.gz file itself, as TeXstudio does, so it works even where the
`synctex` program is missing; that program is only a fallback.
"""
import gzip
import os
import re
import subprocess

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(args, cwd):
    try:
        return subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=10,
                              creationflags=NO_WINDOW).stdout
    except Exception:
        return ""


def _fields(out):
    """Parse 'Key:value' lines of the first result record."""
    rec = {}
    for ln in out.splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            if k in rec:  # second record starts
                break
            rec[k] = v
    return rec


# ------------------------------------------------------------------ built-in reader
REC = re.compile(r"([\[(vhxkg$])(\d+),(\d+):(-?\d+),(-?\d+)(?::(-?\d+)(?:,(-?\d+),(-?\d+))?)?")
_cache = {}  # synctex path -> (mtime, data)


class _Data:
    """Records of a .synctex(.gz) file. Each record: (page, kind, tag, line, h, v, W, H, D, parent)
    in PDF points (bp), v = baseline measured from the top of the page."""

    def __init__(self, text, base_dir):
        self.inputs, self.records = {}, []
        unit, mag, content = 1.0, 1000.0, False
        k = 1.0
        page, stack = 0, [-1]
        for ln in text.splitlines():
            if not content:
                if ln.startswith("Input:"):
                    tag, _sep, path = ln[6:].partition(":")
                    self.inputs[int(tag)] = os.path.normcase(os.path.normpath(os.path.join(base_dir, path)))
                elif ln.startswith("Unit:"):
                    unit = float(ln[5:])
                elif ln.startswith("Magnification:"):
                    mag = float(ln[14:])
                elif ln.startswith("Content:"):
                    content = True
                    k = unit * mag / 1000 / 65536 * 72 / 72.27  # scaled points -> PDF points
                continue
            c = ln[:1]
            if c == "{":
                page, stack = int(ln[1:]), [-1]
            elif c in "])":
                if len(stack) > 1:
                    stack.pop()
            elif c in "[(vhxkg$":
                m = REC.match(ln)
                if not m:
                    continue
                _kind, tag, line, h, v, W, H, D = m.groups()
                rec = (page, c, int(tag), int(line), int(h) * k, int(v) * k,
                       int(W or 0) * k, int(H or 0) * k, int(D or 0) * k, stack[-1])
                self.records.append(rec)
                if c in "[(":
                    stack.append(len(self.records) - 1)
            elif ln.startswith("Postamble:"):
                break


def _load(pdf):
    base = os.path.splitext(pdf)[0]
    for path, opener in ((base + ".synctex.gz", gzip.open), (base + ".synctex", open)):
        if os.path.isfile(path):
            mtime = os.path.getmtime(path)
            hit = _cache.get(path)
            if hit and hit[0] == mtime:
                return hit[1]
            try:
                with opener(path, "rt", encoding="utf-8", errors="replace") as fh:
                    data = _Data(fh.read(), os.path.dirname(pdf))
            except (OSError, EOFError, ValueError):
                return None
            _cache[path] = (mtime, data)
            return data
    return None


def inverse_builtin(pdf, page_index, x, y):
    """PDF point -> (source path, line): the innermost line box under the point, then the
    word-level record just after x in it (each space knows the source line it was read on)."""
    data = _load(pdf)
    if not data:
        return None
    page = page_index + 1
    recs = [(i, r) for i, r in enumerate(data.records) if r[0] == page]
    if not recs:
        return None
    lines = [(i, r) for i, r in recs if r[1] == "(" and r[4] - 1 <= x <= r[4] + r[6] + 1]
    inside = [(r[6] * (r[7] + r[8] + 1), i) for i, r in lines if r[5] - r[7] - 1 <= y <= r[5] + r[8] + 1]
    if inside:
        box = min(inside)[1]  # innermost line box under the point
    elif lines:  # in the gap between two lines: the closest one, the one below on a tie
        box = min(lines, key=lambda ir: (max(ir[1][5] - ir[1][7] - y, y - ir[1][5] - ir[1][8]), ir[1][5] < y))[0]
    else:
        box = None
    # only word-level records: line boxes carry the line where their paragraph *ended*
    words = [r for _i, r in recs if r[1] in "xkg$" and (box is None or r[9] == box)]
    if not words:
        words = [r for _i, r in recs if r[1] in "xkg$"] or [r for _i, r in recs]
        best = min(words, key=lambda r: 4 * abs(r[5] - y) + abs(r[4] - x))
    else:
        # the space *after* a word was read on the word's own source line; the space before
        # the first word of a source line belongs to the previous line
        # spaces, kerns and maths first: an 'x' marker can carry the paragraph's end line
        pool = [r for r in words if r[1] != "x"] or words
        right = [r for r in pool if r[4] >= x]
        left = [r for r in pool if r[4] < x]
        best = min(right, key=lambda r: r[4]) if right else max(pool, key=lambda r: r[4])
        if right and left and best is max(pool, key=lambda r: r[4]):
            best = max(left, key=lambda r: r[4])  # last record = end-of-paragraph filler, read on the next line
    path = data.inputs.get(best[2])
    return (path, best[3]) if path else None


def forward_builtin(pdf, tex, line, frac=0.0):
    """Source line -> (page_index, x, y_top, w, h) of the PDF line box holding it, in PDF points.
    frac: where the cursor is within the source line (0 = start, 1 = end), for lines that wrap."""
    data = _load(pdf)
    if not data:
        return None
    want = os.path.normcase(os.path.normpath(os.path.abspath(tex)))
    tags = {t for t, p in data.inputs.items() if p == want}
    if not tags:
        return None
    for delta in (0, 1, -1, 2, -2, 3, -3, 4, 5, 6):  # a line holding only a command has no records
        hits = [r for r in data.records if r[2] in tags and r[3] == line + delta]
        if hits:
            hits = sorted([r for r in hits if r[1] in "gk$"] or hits, key=lambda r: (r[0], r[5], r[4]))
            r = hits[min(len(hits) - 1, int(frac * len(hits)))] if delta == 0 else hits[0]
            box = data.records[r[9]] if r[1] in "xkg$" and r[9] >= 0 else r
            return r[0] - 1, box[4], box[5] - box[7], box[6], box[7] + box[8]
    return None


# ------------------------------------------------------------------ public functions
def forward(synctex_bin, pdf, tex, line, col=0, frac=0.0):
    return forward_builtin(pdf, tex, line, frac) or forward_cli(synctex_bin, pdf, tex, line, col)


def inverse(synctex_bin, pdf, page_index, x, y):
    return inverse_builtin(pdf, page_index, x, y) or inverse_cli(synctex_bin, pdf, page_index, x, y)


# ------------------------------------------------------------------ the synctex program (fallback)
def forward_cli(synctex_bin, pdf, tex, line, col=0):
    """Source position -> (page_index, x, y, w, h) in PDF points from top-left, or None."""
    cwd = os.path.dirname(pdf)
    for name in (tex, os.path.relpath(tex, cwd), os.path.basename(tex)):
        out = _run([synctex_bin, "view", "-i", f"{line}:{col}:{name}", "-o", pdf], cwd)
        r = _fields(out.split("SyncTeX result begin", 1)[-1])
        if "Page" in r:
            h, v, W, H = (float(r.get(k, 0)) for k in ("h", "v", "W", "H"))
            return int(r["Page"]) - 1, h, v - H, W, H
    return None


def inverse_cli(synctex_bin, pdf, page_index, x, y):
    """PDF position -> (absolute source path, line), or None."""
    cwd = os.path.dirname(pdf)
    out = _run([synctex_bin, "edit", "-o", f"{page_index + 1}:{x:.2f}:{y:.2f}:{pdf}"], cwd)
    r = _fields(out.split("SyncTeX result begin", 1)[-1])
    if "Input" not in r:
        return None
    return os.path.normpath(os.path.join(cwd, r["Input"])), int(r.get("Line", 1))


if __name__ == "__main__":
    import tempfile
    # one PDF line with words from source lines 5 and 6, closed by a paragraph ending on line 7
    sample = """SyncTeX Version:1
Input:1:./doc.tex
Unit:1
Magnification:1000
Content:
{1
(1,7:8275230,10860201:23592960,498346,59802
x1,7:9889876,10860201
g1,5:10129082,10860201
x1,5:11743728,10860201
g1,5:11982934,10860201
g1,6:20062467,10860201
x1,6:21677113,10860201
g1,7:23000000,10860201
)
}1
"""
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "doc.synctex"), "w") as fh:
        fh.write(sample)
    pdf = os.path.join(d, "doc.pdf")
    bp = 72 / 72.27 / 65536
    y = 10860201 * bp - 3
    first_word = inverse_builtin(pdf, 0, 9000000 * bp, y)  # before the 'x' marker that says line 7
    assert first_word and first_word[1] == 5, first_word
    assert inverse_builtin(pdf, 0, 21000000 * bp, y)[1] == 6
    assert inverse_builtin(pdf, 0, 22500000 * bp, y)[1] == 6  # last word: not the paragraph end (7)
    assert forward_builtin(pdf, os.path.join(d, "doc.tex"), 6)[0] == 0
    print("ok")
