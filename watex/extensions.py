"""Extensions: extra ribbon tabs described in JSON files (one file = one tab).

WaTex loads the ones shipped in watex/extensions/ and the user's own from the folder that
user_dir() names; a user file with the same name replaces a shipped one. Format:

{
  "title": "TKZ",                         tab name
  "description": "…",                     shown as a tooltip in View → Extensions
  "packages": ["tikz"],                   optional: added for every button of the tab
  "groups": [
    {"title": "Points", "items": [
      {"text": "Midpoint", "icon": "⊷", "tip": "…", "big": false,
       "insert": "\\tkzDefMidPoint({{cursor}}A,B)\\n\\tkzGetPoint{I}\\n",
       "packages": ["tkz-euclide"],       added to the preamble when missing
       "alternatives": [{"label": "…", "insert": "…", "packages": ["…"]}]}
    ]}
  ]
}

In "insert", {{cursor}} is where the cursor goes and {{selection}} is replaced by the selected text.
"""
import glob
import json
import os

from PySide6.QtCore import QStandardPaths

BUNDLED = os.path.join(os.path.dirname(__file__), "extensions")

EXAMPLE = {
    "title": "My tab",
    "description": "An example: copy this file, rename it, and change the buttons",
    "groups": [{"title": "Examples", "items": [
        {"text": "Boxed", "icon": "▢", "tip": "Put the selection in a box", "insert": "\\fbox{{{selection}}{{cursor}}}"},
        {"text": "Euro", "icon": "€", "tip": "Euro sign (package eurosym)", "insert": "\\euro{}", "packages": ["eurosym"]},
    ]}],
}


def user_dir():
    return os.path.join(QStandardPaths.writableLocation(QStandardPaths.AppDataLocation), "extensions")


def _check(data, name):
    """Raise ValueError with a readable reason when the file isn't a valid extension."""
    if not isinstance(data, dict) or not isinstance(data.get("title"), str) or not data["title"].strip():
        raise ValueError(f"{name}: needs a \"title\"")
    if not isinstance(data.get("groups"), list) or not data["groups"]:
        raise ValueError(f"{name}: needs a list of \"groups\"")
    for g in data["groups"]:
        if not isinstance(g, dict) or not isinstance(g.get("items"), list):
            raise ValueError(f"{name}: each group needs \"title\" and a list of \"items\"")
        for it in g["items"]:
            if not isinstance(it, dict) or not it.get("text") or not isinstance(it.get("insert"), str):
                raise ValueError(f"{name}: each item needs \"text\" and \"insert\" ({it!r:.60})")
            for a in it.get("alternatives", []):
                if not isinstance(a, dict) or not a.get("label") or not isinstance(a.get("insert"), str):
                    raise ValueError(f"{name}: each alternative needs \"label\" and \"insert\"")


def load_all(folders=None):
    """([extension dicts, each with an "id"], [error messages]), sorted by title."""
    found = {}
    for folder in folders or (BUNDLED, user_dir()):
        for path in sorted(glob.glob(os.path.join(folder, "*.json"))):
            found[os.path.splitext(os.path.basename(path))[0]] = path  # the user's copy wins
    exts, errors = [], []
    for ext_id, path in found.items():
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            _check(data, os.path.basename(path))
        except (OSError, ValueError) as e:  # json.JSONDecodeError is a ValueError
            errors.append(str(e) if isinstance(e, ValueError) and os.path.basename(path) in str(e)
                          else f"{os.path.basename(path)}: {e}")
            continue
        data["id"] = ext_id
        exts.append(data)
    return sorted(exts, key=lambda d: d["title"].lower()), errors


def ensure_user_dir():
    """Create the user's folder with an example and a short guide, and return its path."""
    d = user_dir()
    os.makedirs(d, exist_ok=True)
    example = os.path.join(d, "example.json.txt")  # .txt: not loaded until renamed to .json
    if not os.path.exists(example):
        with open(example, "w", encoding="utf-8") as fh:
            json.dump(EXAMPLE, fh, indent=2, ensure_ascii=False)
    guide = os.path.join(d, "README.txt")
    if not os.path.exists(guide):
        with open(guide, "w", encoding="utf-8") as fh:
            fh.write(__doc__.split('"""')[0].strip() + "\n\nRename example.json.txt to example.json, then restart WaTex.\n")
    return d


def fill(template, selection):
    """Text to insert and where the cursor goes in it (an offset from its start)."""
    text = template.replace("{{selection}}", selection)
    before, sep, after = text.partition("{{cursor}}")
    return before + after, len(before) if sep else len(before)


if __name__ == "__main__":
    import tempfile
    exts, errs = load_all([BUNDLED])
    assert [e["id"] for e in exts] == ["tkz"] and not errs, (exts, errs)
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "good.json"), "w") as fh:
        json.dump(EXAMPLE, fh)
    with open(os.path.join(d, "bad.json"), "w") as fh:
        fh.write('{"title": "x", "groups": [{"items": [{"text": "no insert"}]}]}')
    with open(os.path.join(d, "broken.json"), "w") as fh:
        fh.write("{not json")
    exts, errs = load_all([BUNDLED, d])
    assert {e["id"] for e in exts} == {"tkz", "good"} and len(errs) == 2, (exts, errs)
    assert fill("\\fbox{{{selection}}{{cursor}}}", "abc") == ("\\fbox{abc}", 9)
    assert fill("\\tkzFct{{{cursor}}x**2}", "") == ("\\tkzFct{x**2}", 8)
    assert fill("\\today", "") == ("\\today", 6)
    print("ok", errs)
