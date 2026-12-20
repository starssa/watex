"""Parse a LaTeX .log produced with -file-line-error into (kind, file, line, message)."""
import re

# with -file-line-error, errors look like "./chap1.tex:12: Undefined control sequence."
ERR = re.compile(r"^(.*?\.(?:tex|sty|cls|bib|ltx|dtx)):(\d+): (.*)$")
WARN = re.compile(r"^(?:LaTeX|Package [\w-]+|Class [\w-]+) Warning: (.*)$")
ON_LINE = re.compile(r"on input line (\d+)")
BOX = re.compile(r"^((?:Over|Under)full \\[hv]box .*?) (?:in paragraph |detected )?at lines? (\d+)")
FILE_OPEN = re.compile(r"\((\.{0,2}[/\\]?[^()\s]+\.(?:tex|ltx))")


def parse_log(text):
    items = []
    lines = text.splitlines()
    current = ""
    i = 0
    while i < len(lines):
        ln = lines[i]
        for m in FILE_OPEN.finditer(ln):  # shortcut: approximate file stack, good enough for warnings
            current = m.group(1)
        m = ERR.match(ln)
        if m:
            items.append(("error", m.group(1), int(m.group(2)), m.group(3).strip()))
            i += 1
            continue
        m = WARN.match(ln)
        if m:
            msg = m.group(1)
            # messages are wrapped at 79 columns; join continuation lines until a blank one
            while i + 1 < len(lines) and lines[i + 1].strip() and not lines[i + 1].startswith(("(", "!", "LaTeX", "Package")):
                i += 1
                msg += " " + lines[i].strip()
            n = ON_LINE.search(msg)
            items.append(("warning", current, int(n.group(1)) if n else 0, msg))
            i += 1
            continue
        m = BOX.match(ln)
        if m:
            items.append(("badbox", current, int(m.group(2)), m.group(1)))
        i += 1
    return items


if __name__ == "__main__":
    sample = """(./main.tex
LaTeX2e <2024-11-01>
./main.tex:7: Undefined control sequence.
l.7 \\foo
LaTeX Warning: Reference `x' on page 1 undefined on input line 9.

Overfull \\hbox (12.0pt too wide) in paragraph at lines 11--12
"""
    r = parse_log(sample)
    assert r[0] == ("error", "./main.tex", 7, "Undefined control sequence."), r
    assert r[1][0] == "warning" and r[1][2] == 9, r
    assert r[2][0] == "badbox" and r[2][2] == 11, r
    print("ok", r)
