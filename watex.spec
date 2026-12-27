# PyInstaller build description, shared by Windows, Linux and macOS:
#   pyinstaller --noconfirm watex.spec      ->  dist/WaTex/  (and dist/WaTex.app on macOS)
import os
import re
import sys

version = re.search(r'"(.+)"', open("watex/__init__.py").read()).group(1)
icon = "watex/icon.png"  # PyInstaller turns it into .ico / .icns (needs Pillow)

a = Analysis(
    ["run_watex.py"],
    datas=[(icon, "watex"), ("watex/extensions/*.json", "watex/extensions"), ("watex/i18n/*.json", "watex/i18n")],
    # Qt modules WaTex never uses: leaving them out saves ~100 MB
    excludes=["tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtMultimedia", "PySide6.QtCharts", "PySide6.QtDataVisualization",
              "PySide6.QtGraphs", "PySide6.QtSql", "PySide6.QtTest", "PySide6.QtDesigner"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="WaTex", console=False, icon=icon)
coll = COLLECT(exe, a.binaries, a.datas, name="WaTex")

if sys.platform == "darwin":
    app = BUNDLE(
        coll, name="WaTex.app", icon=icon, bundle_identifier="io.github.starssa.watex", version=version,
        info_plist={
            "CFBundleShortVersionString": version,
            # Finder then says "requires macOS X" instead of the app silently failing to start
            "LSMinimumSystemVersion": os.environ.get("WATEX_MACOS_MIN") or "11.0",
            "NSHighResolutionCapable": True,
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "LaTeX document",
                "CFBundleTypeExtensions": ["tex", "ltx", "sty", "cls", "bib"],
                "CFBundleTypeRole": "Editor",
                "LSHandlerRank": "Alternate",
            }],
        },
    )
