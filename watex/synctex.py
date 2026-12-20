"""SyncTeX through the `synctex` command shipped by both MiKTeX and TeX Live."""
import os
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


def forward(synctex_bin, pdf, tex, line, col=0):
    """Source position -> (page_index, x, y, w, h) in PDF points from top-left, or None."""
    cwd = os.path.dirname(pdf)
    for name in (tex, os.path.relpath(tex, cwd), os.path.basename(tex)):
        out = _run([synctex_bin, "view", "-i", f"{line}:{col}:{name}", "-o", pdf], cwd)
        r = _fields(out.split("SyncTeX result begin", 1)[-1])
        if "Page" in r:
            h, v, W, H = (float(r.get(k, 0)) for k in ("h", "v", "W", "H"))
            return int(r["Page"]) - 1, h, v - H, W, H
    return None


def inverse(synctex_bin, pdf, page_index, x, y):
    """PDF position -> (absolute source path, line), or None."""
    cwd = os.path.dirname(pdf)
    out = _run([synctex_bin, "edit", "-o", f"{page_index + 1}:{x:.2f}:{y:.2f}:{pdf}"], cwd)
    r = _fields(out.split("SyncTeX result begin", 1)[-1])
    if "Input" not in r:
        return None
    return os.path.normpath(os.path.join(cwd, r["Input"])), int(r.get("Line", 1))
