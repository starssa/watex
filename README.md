# WaTex

A LaTeX editor with a built-in PDF viewer, modelled on Texmaker.
Runs on Windows, Linux and macOS, with either MiKTeX or TeX Live.


![WaTex](docs/screenshot.png)

## Install

Download the file for your system from the [Releases page](https://github.com/starssa/watex/releases/latest).
WaTex uses your own TeX installation, so install **MiKTeX** (miktex.org) or **TeX Live** (tug.org/texlive; MacTeX on a Mac) as well.

| System | File | How to install |
|---|---|---|
| Windows 10/11 | `WaTex-…-windows-x64-setup.exe` | Run it. No admin rights needed. It can add WaTex to "Open with" for `.tex` files |
| Ubuntu, Debian, Mint | `watex_…_amd64.deb` | `sudo apt install ./watex_…_amd64.deb` |
| Any Linux | `WaTex-…-x86_64.AppImage` | `chmod +x WaTex-*.AppImage`, then double-click it |
| Mac with Apple chip (M1 and later), macOS 11 Big Sur or newer | `WaTex-…-macos-arm64.dmg` | Open it and drag WaTex into Applications |
| Mac with Intel chip, macOS 11 Big Sur or newer | `WaTex-…-macos-x64.dmg` | Same |

**First launch warnings.** The app is not signed with a paid certificate, so:
- **Windows** may show "Windows protected your PC". Click *More info* → *Run anyway*.
- **macOS** may say it "cannot be opened". Open *System Settings → Privacy & Security*, scroll down and click *Open Anyway*. Or run `xattr -dr com.apple.quarantine /Applications/WaTex.app` in Terminal.

## Releasing a new version

1. Change `__version__` in `watex/__init__.py`, for example to `0.2.0`.
2. Commit and push to `main`.

When the version on `main` has no release yet, GitHub Actions (`.github/workflows/build.yml`) creates the tag `v0.2.0` and builds all five installers on real Windows, Linux and macOS machines. It checks that each app starts, then publishes them on the Releases page. Pushes that don't change the version only build, and you can download those builds from the *Actions* tab. Pushing a `v…` tag yourself also still works.

To build by hand on your own machine: `pip install -r requirements.txt pyinstaller pillow`, then `pyinstaller --noconfirm watex.spec`, then run `packaging/linux/build.sh <version>`, `packaging/macos/build-dmg.sh <version> <name>` or Inno Setup with `packaging/windows/watex.iss`.

## How Texmaker works (and how WaTex does the same thing)

| Texmaker (C++/Qt) | WaTex (Python/PySide6, same Qt toolkit) |
|---|---|
| Qt text editor with a LaTeX syntax highlighter, line numbers and word completion from `.cwl` lists | `editor.py`: a `QPlainTextEdit` with a gutter, a `QSyntaxHighlighter`, a `QCompleter` filled with commands plus the document's own `\newcommand` names and `\label` keys, automatic `\end{…}` and brace closing |
| Each tool (PdfLaTeX, BibTeX, MakeIndex…) is a command line with `%` standing for the file name. **Quick Build (F1)** chains them, run through `QProcess` so the window never freezes | `builder.py`: a queue of commands run by `QProcess`. After the first pass it reads the `.aux`/`.bcf`/`.idx` files to decide on bibtex, biber or makeindex, then reruns until the log no longer says *Rerun* (at most 4 passes). There is also a latexmk mode |
| Log parser: errors and warnings are listed in a table, click to jump to the line | `logparser.py`: runs the compiler with `-file-line-error` so each error reads `file:line: message`, which works the same in MiKTeX and TeX Live. Warnings and bad boxes are parsed as well. Errors are marked in red in the gutter |
| Built-in viewer based on Poppler: continuous pages, reloads after each build | `pdfviewer.py`: Qt's own PDF engine (QtPdf/PDFium, bundled with PySide6, so nothing extra to install). The PDF is read **into memory**, so Windows never locks it and pdflatex can always overwrite it. The scroll position is kept between reloads |
| SyncTeX, built in from `synctex_parser.c` | `synctex.py`: calls the `synctex` program, which MiKTeX and TeX Live both include. **Forward search**: from the source to the PDF, highlights the line. **Inverse search**: Ctrl+click in the PDF |
| Structure panel built from `\section`, `\label`, `\include` | Same, updated 0.8 s after you stop typing |
| Master document | *Options → Set current document as master*, or a `% !TEX root = main.tex` line at the top of a chapter file |
| Configuration of the TeX folder | `tex_distribution.py` looks at your setting, then `PATH`, then the usual install folders (below). It runs `pdflatex --version` to tell MiKTeX from TeX Live |

Where WaTex looks for TeX:
- **Windows**: `%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64`, `C:\Program Files\MiKTeX\miktex\bin\x64`, `C:\texlive\<year>\bin\windows` (or `win32` before 2023)
- **macOS**: `/Library/TeX/texbin` (MacTeX), `~/bin` (MiKTeX)
- **Linux**: `/usr/local/texlive/<year>/bin/x86_64-linux`, `/usr/bin`, `~/bin`

What is specific to MiKTeX: WaTex adds `--enable-installer` so missing packages download while you compile (you can turn this off in Settings). latexmk needs Perl, which MiKTeX does not include on Windows. Settings warns you about this, and the default "smart" build mode does not use latexmk.

## Features added beyond Texmaker

**Change All Occurrences (Ctrl+F2, as in VS Code).** Select some text, or just put the cursor on a word, then press Ctrl+F2. Every occurrence is highlighted, and whatever you type in one is copied to all of them. A single Ctrl+Z undoes the change everywhere. To stop, press Esc or click outside the highlighted occurrences. Without a selection, only whole words match. Multi-line selections are not supported.

**Compare** menu. The left and right panes are aligned line by line, changed characters are highlighted, the two sides scroll together, and Previous/Next buttons move between changes.
- *Compare with saved version*: the file on disk against your unsaved edits
- *Compare with file…* / *Compare with open tab…* / *Compare with clipboard*
- *Select for Compare*, then *Compare with Selected*: compare two selections, in the same file or in different ones (VS Code's workflow). If nothing is selected, the whole file is used.

**AI assistant** panel (View → AI Assistant, Ctrl+Shift+A). It works **for free, without any key**, out of the box:
- **Free – OVHcloud** (the default): no account and no key. Limited to 2 questions per minute for each model, so when one model is busy WaTex automatically tries the others and remembers the one that answered. You can also pick a model yourself with **Load models** in *Options → Settings → AI assistant*. If your internet provider shares one address between many customers, every model may stay busy; then use *Ask in browser*, a free Groq key, or Ollama.
- **Ask in browser**: choose a free chat website (DeepSeek, ChatGPT, Gemini, Le Chat, Claude, free.ai) at the bottom of the panel and press *Ask in browser*. WaTex copies your question, with the selected text or errors, and opens the site. Paste it there, copy the answer, then press **Paste reply**. *Insert at cursor* and *Replace selection* work on that answer too.
- **Ollama** or **LM Studio**: free and offline, running on your own computer.
- Services with a **free key**: Groq, Google Gemini, OpenRouter (models ending in `:free`). Paid keys: Anthropic (Claude), DeepSeek, OpenAI, or any OpenAI-compatible server.

Tick *Selection*, *Whole file* or *Build errors* to send that context with your question. The buttons are *Explain errors*, *Fix selection*, *Insert at cursor* and *Replace selection*. API keys are stored in the operating system's keychain, never in a plain settings file, or you can set the `WATEX_API_KEY` environment variable.

**Resizable windows.** The main window can be made small (about 570 × 480). Panels can be dragged, resized, detached or hidden (View menu). Settings scrolls when the window is small, and Settings and Compare have maximize buttons and resize grips.

## Run from source

```bash
pip install -r requirements.txt      # PySide6 6.5 or later, keyring
python run_watex.py [file.tex]
```

## Shortcuts (same as Texmaker where it has them)

| Key | Action |
|---|---|
| F1 | Quick Build |
| F7 | View PDF |
| Ctrl+Shift+J | Jump to PDF (forward search) |
| Ctrl+click in the PDF | Jump to the source (inverse search) |
| Ctrl+wheel in the PDF | Zoom |
| Ctrl+Space | Completion |
| Ctrl+F2 | Change All Occurrences (Esc to stop) |
| Ctrl+Shift+A | Ask AI |
| Ctrl+T | Comment / uncomment |
| Ctrl+F / Ctrl+G | Find & replace / Go to line |
| Ctrl+Shift+E | Next error |
| Ctrl+B / Ctrl+I | Bold / italic |
| Ctrl+Shift+M | Inline math `$…$` |

## Not included yet (Texmaker has these)
Spell checking (Hunspell), user-defined tools and macros, the table and tabular wizards, DVI/PS viewing, and text search inside the PDF.
