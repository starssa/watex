"""Interface languages: English (the strings in the code), French and Arabic.

_("English text") returns the translation from watex/i18n/<code>.json, or the English text when a
string has no translation yet. Arabic switches the interface to right-to-left; the LaTeX editor,
the log and the PDF stay left-to-right.
"""
import json
import os

LANGUAGES = {"en": "English", "fr": "Français", "ar": "العربية"}
AI_NAMES = {"en": "English", "fr": "French", "ar": "Arabic"}
FOLDER = os.path.join(os.path.dirname(__file__), "i18n")

_lang = "en"
_table = {}
_record = set() if os.environ.get("WATEX_I18N_RECORD") else None  # developers: collect strings to translate


def setup(code):
    """Load a language ('en', 'fr', 'ar'); unknown codes fall back to English."""
    global _lang, _table
    _lang = code if code in LANGUAGES else "en"
    _table = {}
    if _lang != "en":
        try:
            with open(os.path.join(FOLDER, _lang + ".json"), encoding="utf-8") as fh:
                _table = json.load(fh)
        except (OSError, ValueError):
            _table = {}


def _(text):
    if _record is not None and text:
        _record.add(text)
    return _table.get(text, text)


def language():
    return _lang


def ai_language():
    """Language name for the AI's instructions."""
    return AI_NAMES[_lang]


def right_to_left():
    return _lang == "ar"


def default_language():
    """The system's language when it's one of ours, else English."""
    from PySide6.QtCore import QLocale
    code = QLocale.system().name()[:2]
    return code if code in LANGUAGES else "en"


def recorded():
    return sorted(_record or ())


if __name__ == "__main__":
    for code in ("fr", "ar"):
        with open(os.path.join(FOLDER, code + ".json"), encoding="utf-8") as fh:
            table = json.load(fh)
        bad = [k for k, v in table.items() if not isinstance(v, str) or not v.strip()]
        assert not bad, (code, bad[:5])
        # placeholders such as {n} must survive translation
        import re
        for k, v in table.items():
            assert sorted(re.findall(r"\{\w*\}", k)) == sorted(re.findall(r"\{\w*\}", v)), (code, k, v)
    setup("fr")
    assert _("Save") != "Save" and _("not a known string") == "not a known string"
    setup("xx")
    assert language() == "en" and _("Save") == "Save"
    print("ok")
