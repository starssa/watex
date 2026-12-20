"""Find the TeX distribution (MiKTeX or TeX Live) on Windows, Linux and macOS."""
import glob
import os
import shutil
import subprocess
import sys

EXE = ".exe" if sys.platform == "win32" else ""


def candidate_dirs():
    """Usual install locations, newest TeX Live year first."""
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA", "")
        pf = os.environ.get("ProgramFiles", r"C:\Program Files")
        dirs = [
            os.path.join(local, "Programs", "MiKTeX", "miktex", "bin", "x64"),
            os.path.join(pf, "MiKTeX", "miktex", "bin", "x64"),
        ]
        # TeX Live 2023+ uses bin\windows, older ones bin\win32
        dirs += sorted(glob.glob(r"C:\texlive\*\bin\windows"), reverse=True)
        dirs += sorted(glob.glob(r"C:\texlive\*\bin\win32"), reverse=True)
    elif sys.platform == "darwin":
        dirs = ["/Library/TeX/texbin", "/usr/local/bin", "/opt/homebrew/bin",
                os.path.join(home, "bin")]  # MiKTeX for mac installs into ~/bin
        dirs += sorted(glob.glob("/usr/local/texlive/*/bin/universal-darwin"), reverse=True)
    else:
        dirs = sorted(glob.glob("/usr/local/texlive/*/bin/*-linux*"), reverse=True)
        dirs += ["/usr/bin", "/usr/local/bin", os.path.join(home, "bin"),
                 os.path.join(home, ".local", "bin")]
    return [d for d in dirs if d and os.path.isdir(d)]


def find_bin_dir(user_dir=""):
    """Directory holding pdflatex: user setting, then PATH, then known locations."""
    if user_dir and os.path.isfile(os.path.join(user_dir, "pdflatex" + EXE)):
        return user_dir
    found = shutil.which("pdflatex")
    if found:
        return os.path.dirname(os.path.realpath(found)) if sys.platform != "darwin" else os.path.dirname(found)
    for d in candidate_dirs():
        if os.path.isfile(os.path.join(d, "pdflatex" + EXE)):
            return d
    return ""


def tool(bin_dir, name):
    """Full path of a TeX tool, or just its name (left to PATH) if not found."""
    p = os.path.join(bin_dir, name + EXE) if bin_dir else ""
    return p if p and os.path.isfile(p) else (shutil.which(name) or name)


def identify(bin_dir):
    """Return ('MiKTeX'|'TeX Live'|'Unknown'|'Not found', version line)."""
    if not bin_dir:
        return "Not found", ""
    try:
        out = subprocess.run([tool(bin_dir, "pdflatex"), "--version"], capture_output=True,
                             text=True, timeout=15,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
    except Exception as e:
        return "Not found", str(e)
    first = out.splitlines()[0] if out else ""
    if "MiKTeX" in out:
        return "MiKTeX", first
    if "TeX Live" in out:
        return "TeX Live", first
    return "Unknown", first


def has_perl(bin_dir):
    """latexmk is a Perl script: MiKTeX on Windows needs a separate Perl."""
    return bool(shutil.which("perl")) or os.path.isfile(os.path.join(bin_dir, "perl" + EXE))
