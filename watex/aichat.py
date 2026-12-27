"""AI chat panel: Anthropic (Claude) or any OpenAI-compatible API (OpenAI, Ollama,
LM Studio, OpenRouter…), streamed with Qt's own network stack."""
import json
import os
import re

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QTextBrowser, QToolBar,
                               QVBoxLayout, QWidget)

from . import i18n
from .i18n import _

# name -> (API kind, default base URL, default model, environment variable for the key)
# Names are stored in settings and keychain entries: rename one and users lose their choice/key.
DEFAULT_PROVIDER = "Anthropic (Claude)"
PROVIDERS = {
    "Ollama (local)": ("openai", "http://localhost:11434/v1", "", ""),
    "LM Studio (local)": ("openai", "http://localhost:1234/v1", "", ""),
    "Anthropic (Claude)": ("anthropic", "https://api.anthropic.com", "claude-sonnet-5-5", "ANTHROPIC_API_KEY"),
    "DeepSeek": ("openai", "https://api.deepseek.com", "deepseek-chat", "DEEPSEEK_API_KEY"),
    "Groq (free key)": ("openai", "https://api.groq.com/openai/v1", "", "GROQ_API_KEY"),
    "Google Gemini (free key)": ("openai", "https://generativelanguage.googleapis.com/v1beta/openai", "", "GEMINI_API_KEY"),
    "OpenRouter": ("openai", "https://openrouter.ai/api/v1", "", "OPENROUTER_API_KEY"),
    "OpenAI": ("openai", "https://api.openai.com/v1", "", "OPENAI_API_KEY"),
    "Custom (OpenAI-compatible)": ("openai", "", "", ""),
}


def provider_name(s):
    """Provider from settings; unknown names (older versions) fall back to the default."""
    p = s.value("ai_provider", DEFAULT_PROVIDER)
    return p if p in PROVIDERS else DEFAULT_PROVIDER
def system_prompt():
    """The AI answers in WaTex's interface language, whatever the language of the document."""
    return ("You are a LaTeX expert inside the WaTex editor. "
            f"Always answer in {i18n.ai_language()}, even when the document or the question is in another language. "
            "When you give LaTeX the user can paste, put it in one ```latex code block. Keep answers short.")


def get_key(provider):
    """API keys live in the OS keychain (Windows Credential Manager, macOS Keychain,
    Linux Secret Service), never in WaTex's plain-text settings."""
    try:
        import keyring
        k = keyring.get_password("WaTex", provider)
    except Exception:
        k = None
    env = PROVIDERS.get(provider, ("", "", "", ""))[3]
    return k or os.environ.get("WATEX_API_KEY") or (os.environ.get(env) if env else None) or ""


def set_key(provider, key):
    try:
        import keyring
        if key:
            keyring.set_password("WaTex", provider, key)
        else:
            keyring.delete_password("WaTex", provider)
        return True
    except Exception:
        return False


def parse_sse_line(kind, line):
    """One 'data: …' line of a streamed reply -> (text, error)."""
    if not line.startswith("data:"):
        return "", ""
    data = line[5:].strip()
    if not data or data == "[DONE]":
        return "", ""
    obj = json.loads(data)
    if "error" in obj:
        e = obj["error"]
        return "", e.get("message", str(e)) if isinstance(e, dict) else str(e)
    if kind == "anthropic":
        if obj.get("type") == "content_block_delta":
            return obj["delta"].get("text", ""), ""
        return "", ""
    ch = obj.get("choices") or [{}]
    return (ch[0].get("delta") or {}).get("content") or "", ""


def _request(kind, base, path, key):
    req = QNetworkRequest(QUrl(base + path))
    if kind == "anthropic":
        req.setRawHeader(b"x-api-key", key.encode())
        req.setRawHeader(b"anthropic-version", b"2023-06-01")
    elif key:
        req.setRawHeader(b"Authorization", b"Bearer " + key.encode())
    return req


class AiClient(QObject):
    delta = Signal(str)
    done = Signal(str)  # empty string = success, otherwise the error
    models = Signal(list, str)  # model ids, error

    def __init__(self, parent=None):
        super().__init__(parent)
        self.nam = QNetworkAccessManager(self)
        self.reply = None

    def busy(self):
        return self.reply is not None

    def send(self, provider, base_url, model, key, messages):
        kind, default_url, _model, _env = PROVIDERS[provider]
        base = (base_url or default_url).rstrip("/")
        if not base or not model:
            self.done.emit(_("Set the server address and model name in Options → Settings → AI."))
            return
        if kind == "anthropic":
            req = _request(kind, base, "/v1/messages", key)
            body = {"model": model, "max_tokens": 4096, "system": system_prompt(), "messages": messages, "stream": True}
        else:
            req = _request(kind, base, "/chat/completions", key)
            body = {"model": model, "stream": True,
                    "messages": [{"role": "system", "content": system_prompt()}] + messages}
        req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        self.kind, self.buf, self.err, self.other = kind, b"", "", []
        self.reply = self.nam.post(req, json.dumps(body).encode())
        self.reply.readyRead.connect(self._read)
        self.reply.finished.connect(self._finished)

    def stop(self):
        if self.reply:
            self.reply.abort()

    def list_models(self, provider, base_url, key):
        """Ask the server which models it offers (emits `models`)."""
        kind, default_url, _model, _env = PROVIDERS[provider]
        base = (base_url or default_url).rstrip("/")
        if not base:
            self.models.emit([], _("Enter the server address first."))
            return
        r = self.nam.get(_request(kind, base, "/v1/models" if kind == "anthropic" else "/models", key))

        def done():
            r.deleteLater()
            try:
                data = json.loads(bytes(r.readAll()).decode("utf-8", "replace"))
                ids = sorted(m["id"] for m in data.get("data", []) if "id" in m)
            except (ValueError, AttributeError, TypeError):
                ids = []
            err = "" if ids else (r.errorString() if r.error() != QNetworkReply.NoError else _("No models found."))
            self.models.emit(ids, err)
        r.finished.connect(done)

    def _read(self):
        self.buf += bytes(self.reply.readAll())
        *lines, self.buf = self.buf.split(b"\n")
        for raw in lines:
            line = raw.decode("utf-8", "replace").strip()
            try:
                text, err = parse_sse_line(self.kind, line)
            except ValueError:
                text, err = "", ""
            if text:
                self.delta.emit(text)
            if err:
                self.err = err
            if line and not line.startswith(("data:", "event:", ":")):
                self.other.append(line)  # a plain JSON error body (bad key, unknown model…)

    def _finished(self):
        r, self.reply = self.reply, None
        self.other.append(self.buf.decode("utf-8", "replace"))
        err = self.err
        if not err and r.error() not in (QNetworkReply.NoError, QNetworkReply.OperationCanceledError):
            body = " ".join(x for x in self.other if x.strip())
            try:
                e = json.loads(body).get("error", body)
                body = e.get("message", body) if isinstance(e, dict) else str(e)
            except (ValueError, AttributeError):
                pass
            err = f"{r.errorString()}\n{body}".strip()
            status = r.attribute(QNetworkRequest.HttpStatusCodeAttribute)
            if status == 429:
                err = _("Too many questions for now: the server's limit for your key was reached. "
                        "Wait a minute, or choose another model or provider in Settings.") + "\n\n" + err
            elif status == 404:
                err += "\n\n" + _("The model name may be wrong: use 'Load models' in Settings → AI assistant.")
        r.deleteLater()
        self.done.emit(err)


class AiChatPanel(QWidget):
    """Chat with optional context from the editor. `host` is the main window."""

    def __init__(self, host):
        super().__init__()
        self.host = host
        self.client = AiClient(self)
        self.client.delta.connect(self._delta)
        self.client.done.connect(self._done)
        self.history = []   # API messages
        self.shown = []     # (who, text) for display
        self.view = QTextBrowser(openExternalLinks=True)
        self.render_timer = QTimer(self, singleShot=True, interval=80)
        self.render_timer.timeout.connect(self._render)

        # toolbars rather than rows of buttons: when the panel is narrow they fold into a » menu,
        # so the panel never forces the window to stay wide
        ctx = QToolBar()
        ctx.addWidget(QLabel(_("Send: ")))
        self.use_sel = QAction(_("Selection"), self, checkable=True, checked=True)
        self.use_doc = QAction(_("Whole file"), self, checkable=True)
        self.use_err = QAction(_("Build errors"), self, checkable=True)
        for a in (self.use_sel, self.use_doc, self.use_err):
            ctx.addAction(a)

        quick = QToolBar()
        for text, fn in (("Explain errors", self.explain_errors), ("Fix selection", self.fix_selection),
                         ("Insert at cursor", lambda: self._apply(False)),
                         ("Replace selection", lambda: self._apply(True)), ("New chat", self.clear)):
            quick.addAction(_(text), fn)

        self.input = QPlainTextEdit(placeholderText=_("Ask about your document…  (Ctrl+Enter to send)"))
        self.input.setMaximumHeight(90)
        self.input.setMinimumWidth(80)
        QShortcut(QKeySequence("Ctrl+Return"), self.input, self.send)
        self.send_btn = QPushButton(_("Send"))
        self.send_btn.clicked.connect(lambda: self.client.stop() if self.client.busy() else self.send())
        row = QHBoxLayout()
        row.addWidget(self.input)
        row.addWidget(self.send_btn)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.view)
        lay.addWidget(ctx)
        lay.addWidget(quick)
        lay.addLayout(row)

    # ---- context from the editor
    def _context(self):
        ed = self.host.editor()
        parts = []
        if ed:
            sel = ed.textCursor().selectedText().replace("\u2029", "\n")
            if self.use_sel.isChecked() and sel:
                parts.append(f"Selected text:\n```latex\n{sel}\n```")
            if self.use_doc.isChecked():
                # shortcut: crude size cap, big documents are cut; send only the selection for those
                parts.append(f"Current file ({os.path.basename(ed.path or 'untitled.tex')}):\n"
                             f"```latex\n{ed.toPlainText()[:60000]}\n```")
        if self.use_err.isChecked():
            errs = self.host.error_report()
            if errs:
                parts.append("Build errors:\n" + errs)
        return "\n\n".join(parts)

    def send(self, text=None):
        text = (text or self.input.toPlainText()).strip()
        if not text or self.client.busy():
            return
        self.input.clear()
        ctx = self._context()
        s = self.host.settings
        provider = provider_name(s)
        self.history.append({"role": "user", "content": f"{text}\n\n{ctx}" if ctx else text})
        self.shown += [("You", text + ("\n\n*(" + _("with editor context") + ")*" if ctx else "")), ("AI", "")]
        self._render()
        self.send_btn.setText(_("Stop"))
        self.client.send(provider, s.value("ai_base_url", ""), s.value("ai_model", "") or PROVIDERS[provider][2],
                         get_key(provider), self.history)

    def explain_errors(self):
        self.use_err.setChecked(True)
        self.send(_("Explain these LaTeX errors simply and tell me how to fix them."))

    def fix_selection(self):
        self.use_sel.setChecked(True)
        self.send(_("Fix and improve the selected LaTeX. Reply with the corrected code only."))

    def clear(self):
        self.client.stop()
        self.history, self.shown = [], []
        self._render()

    # ---- streaming
    def _delta(self, t):
        who, old = self.shown[-1]
        self.shown[-1] = (who, old + t)
        self.render_timer.start()

    def _done(self, err):
        self.send_btn.setText(_("Send"))
        if not self.shown:  # "New chat" pressed while a reply was streaming
            return
        reply = self.shown[-1][1]
        if err:
            self.shown[-1] = ("Error", err)
            self.history.pop()  # let the user retry without a dangling question
        elif reply:
            self.history.append({"role": "assistant", "content": reply})
        else:
            self.shown.pop()
            self.history.pop()
        self._render()

    def _render(self):
        md = "\n\n---\n\n".join(f"**{_(who)}:**\n\n{text or '…'}" for who, text in self.shown)
        self.view.setMarkdown(md)
        self.view.verticalScrollBar().setValue(self.view.verticalScrollBar().maximum())

    # ---- put the answer into the editor
    def last_code(self):
        reply = next((t for who, t in reversed(self.shown) if who == "AI" and t), "")
        blocks = re.findall(r"```(?:latex|tex)?[ \t]*\n(.*?)```", reply, re.S)
        return blocks[-1].rstrip("\n") if blocks else reply

    def _apply(self, replace):
        ed, code = self.host.editor(), self.last_code()
        if not ed or not code:
            return
        c = ed.textCursor()
        if not replace:
            c.clearSelection()
        c.insertText(code)
        ed.setFocus()


if __name__ == "__main__":
    assert parse_sse_line("openai", 'data: {"choices":[{"delta":{"content":"Hi"}}]}') == ("Hi", "")
    assert parse_sse_line("openai", "data: [DONE]") == ("", "")
    assert parse_sse_line("anthropic", 'data: {"type":"content_block_delta","delta":{"type":"text_delta","text":"Yo"}}') == ("Yo", "")
    assert parse_sse_line("anthropic", 'data: {"type":"error","error":{"message":"overloaded"}}') == ("", "overloaded")
    print("ok")
