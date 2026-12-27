"""Compile chain run with QProcess (non-blocking), like Texmaker's 'Quick Build'."""
import os
import re

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

from . import tex_distribution as td
from .i18n import _

ENGINES = ["pdflatex", "xelatex", "lualatex"]
MODES = ["Engine + Bib + Engine ×2 (smart)", "latexmk", "Engine only"]


class Builder(QObject):
    output = Signal(str)
    finished = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(
            lambda: self.output.emit(bytes(self.proc.readAllStandardOutput()).decode("utf-8", "replace")))
        self.proc.finished.connect(self._step_done)
        self.proc.errorOccurred.connect(self._failed_to_start)
        self.queue, self.runs = [], 0

    def running(self):
        return self.proc.state() != QProcess.NotRunning

    def stop(self):
        self.queue = []
        self.proc.kill()

    def build(self, tex_path, bin_dir, engine="pdflatex", mode=MODES[0], miktex_installer=False, shell_escape=False):
        self.bin_dir, self.engine, self.mode = bin_dir, engine, mode
        self.dir = os.path.dirname(tex_path)
        self.base = os.path.splitext(os.path.basename(tex_path))[0]
        self.file = os.path.basename(tex_path)
        self.extra = ["--enable-installer"] if miktex_installer else []  # MiKTeX-only: install missing packages on the fly
        if shell_escape:  # lets the document run programs (gnuplot for tkz-fct, pygments for minted)
            self.extra.append("-shell-escape")
        env = QProcessEnvironment.systemEnvironment()
        if bin_dir:  # latexmk and friends must find the same distribution
            env.insert("PATH", bin_dir + os.pathsep + env.value("PATH"))
        self.proc.setProcessEnvironment(env)
        self.proc.setWorkingDirectory(self.dir)
        self.runs = 0
        if mode == "latexmk":
            flag = {"pdflatex": "-pdf", "xelatex": "-xelatex", "lualatex": "-lualatex"}[engine]
            self.queue = [["latexmk", flag, "-synctex=1", "-interaction=nonstopmode",
                           "-file-line-error", "-halt-on-error"] + self.extra + [self.file]]
        else:
            self.queue = [self._engine_cmd(), "AFTER_FIRST" if mode == MODES[0] else None]
            self.queue = [q for q in self.queue if q]
        self._next()

    def _engine_cmd(self):
        self.runs += 1
        return [self.engine, "-synctex=1", "-interaction=nonstopmode", "-file-line-error"] + self.extra + [self.file]

    def _plan_after_first(self):
        """Decide bibliography/index/reruns from what the first pass left behind."""
        steps = []
        aux = self._read(".aux")
        if os.path.exists(os.path.join(self.dir, self.base + ".bcf")):
            steps.append(["biber", self.base])
        elif "\\bibdata" in aux:
            steps.append(["bibtex", self.base])
        if os.path.exists(os.path.join(self.dir, self.base + ".idx")):
            steps.append(["makeindex", self.base + ".idx"])
        if steps or self._needs_rerun():
            steps += [self._engine_cmd(), "RERUN_CHECK"]
        return steps

    def _needs_rerun(self):
        return bool(re.search(r"Rerun to get|Label\(s\) may have changed|rerunfilecheck|There were undefined references",
                              self._read(".log")))

    def _read(self, ext):
        try:
            with open(os.path.join(self.dir, self.base + ext), encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return ""

    def _next(self):
        while self.queue and isinstance(self.queue[0], str):
            tag = self.queue.pop(0)
            if tag == "AFTER_FIRST":
                self.queue[:0] = self._plan_after_first()
            elif tag == "RERUN_CHECK" and self._needs_rerun() and self.runs < 4:
                self.queue[:0] = [self._engine_cmd(), "RERUN_CHECK"]
        if not self.queue:
            self.finished.emit(True)
            return
        cmd = self.queue.pop(0)
        prog = td.tool(self.bin_dir, cmd[0])
        self.output.emit(f"\n$ {' '.join(cmd)}\n")
        self.proc.start(prog, cmd[1:])

    def _step_done(self, code, status):
        prog = os.path.basename(self.proc.program())
        # bibtex exits 1 on mere warnings: keep going so the final passes still run
        soft = prog.startswith(("bibtex", "biber", "makeindex")) and status == QProcess.NormalExit
        if (status != QProcess.NormalExit or code != 0) and not soft:
            self.queue = []
            self.finished.emit(False)
            return
        self._next()

    def _failed_to_start(self, err):
        if err == QProcess.FailedToStart:
            self.output.emit("\n" + _("Could not start '{program}'. Check the TeX distribution folder in Settings.").format(
                program=self.proc.program()) + "\n")
            self.queue = []
            self.finished.emit(False)
