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
| SyncTeX, built in from `synctex_parser.c` | `synctex.py` reads the `.synctex.gz` file itself, so it works even without the `synctex` program (used only as a fallback). **PDF → source**: Ctrl+click, or right-click → *Go to source here*, puts the cursor on the very word you clicked and flashes it, as in TeXstudio. **Source → PDF** (Ctrl+Shift+J): highlights the PDF line matching the cursor's place in the source line, even when that line wraps |
| Structure panel built from `\section`, `\label`, `\include` | Same, updated 0.8 s after you stop typing |
| Master document | *Options → Set current document as master*, or a `% !TEX root = main.tex` line at the top of a chapter file |
| Configuration of the TeX folder | `tex_distribution.py` looks at your setting, then `PATH`, then the usual install folders (below). It runs `pdflatex --version` to tell MiKTeX from TeX Live |

Where WaTex looks for TeX:
- **Windows**: `%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64`, `C:\Program Files\MiKTeX\miktex\bin\x64`, `C:\texlive\<year>\bin\windows` (or `win32` before 2023)
- **macOS**: `/Library/TeX/texbin` (MacTeX), `~/bin` (MiKTeX)
- **Linux**: `/usr/local/texlive/<year>/bin/x86_64-linux`, `/usr/bin`, `~/bin`

What is specific to MiKTeX: WaTex adds `--enable-installer` so missing packages download while you compile (you can turn this off in Settings). latexmk needs Perl, which MiKTeX does not include on Windows. Settings warns you about this, and the default "smart" build mode does not use latexmk.

## Features added beyond Texmaker

**English, French or Arabic.** Choose the interface language in *View → Language* or *Options → Settings*; WaTex restarts in that language. In Arabic the interface reads right to left, while the LaTeX source, the log and the PDF stay left to right. The AI assistant answers in the interface language.

**New-document wizard.** *File → New* asks for the class, font size, paper, margins, babel languages (French, English, Arabic and the main one), engine, packages (pick one in the list, then *Add*) and title, and shows the preamble as you choose. Arabic uses babel with LuaLaTeX (or XeLaTeX) and the Amiri font, and the file gets a `% !TEX program = lualatex` line so Quick Build uses the right engine. Tick *Use these choices next time* to keep them.

**Ribbon, as in Word.** Tabs across the top: *Home* (bold, italic, size, colour, lists, alignment, headings), *Insert* (tables, figures, TikZ, symbols, links, footnotes, boxes, code), *Math* (fractions, roots, sums, integrals, matrices, Greek letters, relations, sets ℕ ℝ, arrows, units), *Layout* (margins and paper, columns, line spacing, header and footer, page numbers), *References* (table of contents, captions, labels, citations, bibliography, index) and *Build* (compile, PDF, compare, AI). Each button writes the LaTeX for you, around the selected text when there is some. **It also adds the `\usepackage` it needs to the preamble if your document doesn't load it yet** (packages loaded by your own `mytheme.sty` count). One Ctrl+Z undoes both. Math symbols get `$…$` around them when the cursor isn't already in math. Click the open tab to hide its buttons and make room; click it again, or another tab, to bring them back. Buttons with a small ▾ offer alternatives: for example *Line break* gives `\\`, `\newline` or `\linebreak`, *Inline math* gives `$…$`, `\(…\)` or the math environment, and *Enumerate* gives 1. / a) / i. / (1) numbering.

**Ribbon or classic menu.** In the *View* tab, choose *Classic menu* to replace the ribbon with a menu bar holding exactly the same commands, or *Ribbon* to go back. Keyboard shortcuts work in both. The *File* tab (or menu) holds New, Open, Recent, Save, Settings and Quit.

**Quick icons.** Above the source: undo, redo, build, stop and view PDF. Above the PDF: zoom out, zoom in, fit to width, and go to the source of what is on screen.

**Extension tabs.** Extra ribbon tabs for packages, described in simple JSON files. WaTex ships a **TKZ** tab for tkz-base (frame, grid, axes), tkz-fct (curves, tangents, areas), tkz-euclide (points; a *Get point* menu for midpoint, barycentre, intersections, shift, orthogonal and parallel projection, translation, symmetry, rotation, homothety, triangle centres; segments, vectors, polygons, circles, angles, length marks) and tkz-tab (sign and variation tables). Each button adds the tkz package it needs to the preamble, only if it's missing. *View → Extensions* shows or hides each tab. *My folder* opens the place for your own `.json` extensions; it contains a guide and an example to copy. Restart WaTex after adding one. tkz-fct curves are computed by **gnuplot**: install it and tick *Allow shell escape* in Settings.

**Suggestions from your preamble.** As you type `\` and a few letters, WaTex suggests the commands of the packages your document loads (it reads their `.sty` files from MiKTeX or TeX Live), of your own packages next to the document (such as `mytheme.sty`), of a preamble file you `\input`, and the commands you define yourself (`\newcommand`, `\NewDocumentCommand`, `\DeclareMathOperator`…). After `\begin{` it lists environments, including your own `\newtheorem`, `\newtcolorbox` and `\newenvironment`. After `\ref{` it lists your labels. Ctrl+Space shows the list at any time.

**Find, Replace and Change All in lines X to Y.** Tick *Lines* in the Find bar (Ctrl+F) and choose *from* and *to*: Next, Replace, Replace all and Change All Occurrences (Ctrl+F2) then stay inside those lines.

**Change All Occurrences (Ctrl+F2, as in VS Code).** Select some text, or just put the cursor on a word, then press Ctrl+F2. Every occurrence is highlighted, and whatever you type in one is copied to all of them. A single Ctrl+Z undoes the change everywhere. To stop, press Esc or click outside the highlighted occurrences. Without a selection, only whole words match. Multi-line selections are not supported.

**Compare** menu. The left and right panes are aligned line by line, changed characters are highlighted, the two sides scroll together, and Previous/Next buttons move between changes.
- *Compare with saved version*: the file on disk against your unsaved edits
- *Compare with file…* / *Compare with open tab…* / *Compare with clipboard*
- *Select for Compare*, then *Compare with Selected*: compare two selections, in the same file or in different ones (VS Code's workflow). If nothing is selected, the whole file is used.

**AI assistant** panel (View → AI Assistant, Ctrl+Shift+A). Choose a provider in *Options → Settings → AI assistant*, paste your API key, and press **Load models** to pick a model:
- With an API key: **Anthropic (Claude)**, **DeepSeek**, OpenAI, OpenRouter, or any OpenAI-compatible server. **Groq** and **Google Gemini** give free keys.
- On your own computer, free and offline: **Ollama** or **LM Studio**.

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
