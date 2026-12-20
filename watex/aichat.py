"""AI chat panel: Anthropic (Claude) or any OpenAI-compatible API (OpenAI, Ollama,
LM Studio, OpenRouter…), streamed with Qt's own network stack."""
import json
import os
import re

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QPlainTextEdit, QPushButton, QTextBrowser,
                               QVBoxLayout, QWidget)

# name -> (API kind, default base URL, default model, environment variable for the key)
PROVIDERS = {
    "Anthropic (Claude)": ("anthropic", "https://api.anthropic.com", "claude-sonnet-5-5", "ANTHROPIC_API_KEY"),
    "OpenAI": ("openai", "https://api.openai.com/v1", "", "OPENAI_API_KEY"),
    "Ollama (local)": ("openai", "http://localhost:11434/v1", "", ""),
    "LM Studio (local)": ("openai", "http://localhost:1234/v1", "", ""),
    "OpenRouter": ("openai", "https://openrouter.ai/api/v1", "", "OPENROUTER_API_KEY"),
    "Custom (OpenAI-compatible)": ("openai", "", "", ""),
}
SYSTEM = ("You are a LaTeX expert inside the WaTex editor. Answer in the language the user writes in. "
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


class AiClient(QObject):
    delta = Signal(str)
    done = Signal(str)  # empty string = success, otherwise the error

    def __init__(self, parent=None):
        super().__init__(parent)
        self.nam = QNetworkAccessManager(self)
        self.reply = None

    def busy(self):
        return self.reply is not None

    def send(self, provider, base_url, model, key, messages):
        kind, default_url, _, _ = PROVIDERS[provider]
        base = (base_url or default_url).rstrip("/")
        if not base or not model:
            self.done.emit("Set the server address and model name in Options → Settings → AI.")
            return
        if kind == "anthropic":
            req = QNetworkRequest(QUrl(base + "/v1/messages"))
            req.setRawHeader(b"x-api-key", key.encode())
            req.setRawHeader(b"anthropic-version", b"2023-06-01")
            body = {"model": model, "max_tokens": 4096, "system": SYSTEM, "messages": messages, "stream": True}
        else:
            req = QNetworkRequest(QUrl(base + "/chat/completions"))
            if key:
                req.setRawHeader(b"Authorization", b"Bearer " + key.encode())
            body = {"model": model, "stream": True,
                    "messages": [{"role": "system", "content": SYSTEM}] + messages}
        req.setHeader(QNetworkRequest.ContentTypeHeader, "application/json")
        self.kind, self.buf, self.err, self.other = kind, b"", "", []
        self.reply = self.nam.post(req, json.dumps(body).encode())
        self.reply.readyRead.connect(self._read)
        self.reply.finished.connect(self._finished)

    def stop(self):
        if self.reply:
            self.reply.abort()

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

        ctx = QHBoxLayout()
        self.use_sel = QCheckBox("Selection", checked=True)
        self.use_doc = QCheckBox("Whole file")
        self.use_err = QCheckBox("Build errors")
        for w in (self.use_sel, self.use_doc, self.use_err):
            ctx.addWidget(w)
        ctx.addStretch()

        quick = QHBoxLayout()
        for text, fn in (("Explain errors", self.explain_errors), ("Fix selection", self.fix_selection),
                         ("Insert at cursor", lambda: self._apply(False)),
                         ("Replace selection", lambda: self._apply(True)), ("New chat", self.clear)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            quick.addWidget(b)

        self.input = QPlainTextEdit(placeholderText="Ask about your document…  (Ctrl+Enter to send)")
        self.input.setMaximumHeight(90)
        QShortcut(QKeySequence("Ctrl+Return"), self.input, self.send)
        self.send_btn = QPushButton("Send")
        self.send_btn.clicked.connect(lambda: self.client.stop() if self.client.busy() else self.send())
        row = QHBoxLayout()
        row.addWidget(self.input)
        row.addWidget(self.send_btn)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.addWidget(self.view)
        lay.addLayout(ctx)
        lay.addLayout(quick)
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
        provider = s.value("ai_provider", "Anthropic (Claude)")
        self.history.append({"role": "user", "content": f"{text}\n\n{ctx}" if ctx else text})
        self.shown += [("You", text + ("\n\n*(with editor context)*" if ctx else "")), ("AI", "")]
        self._render()
        self.send_btn.setText("Stop")
        self.client.send(provider, s.value("ai_base_url", ""), s.value("ai_model", "") or PROVIDERS[provider][2],
                         get_key(provider), self.history)

    def explain_errors(self):
        self.use_err.setChecked(True)
        self.send("Explain these LaTeX errors simply and tell me how to fix them.")

    def fix_selection(self):
        self.use_sel.setChecked(True)
        self.send("Fix and improve the selected LaTeX. Reply with the corrected code only.")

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
        self.send_btn.setText("Send")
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
        md = "\n\n---\n\n".join(f"**{who}:**\n\n{text or '…'}" for who, text in self.shown)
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
