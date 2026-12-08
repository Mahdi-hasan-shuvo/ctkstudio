<p align="center">
  <img src="docs/assets/logo.svg" width="88" alt="CTk Studio logo">
</p>

<h1 align="center">CTk Studio: Drag-and-Drop GUI Builder for CustomTkinter</h1>

<p align="center">
  <b>A free, open-source visual GUI designer for Python and <a href="https://github.com/TomSchimansky/CustomTkinter">CustomTkinter</a>.</b><br>
  Drag widgets onto the window, or paste code you already have. Write the logic next to it and export plain Python you own.
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#build-a-python-gui-in-two-minutes">Tutorial</a> ·
  <a href="#turn-customtkinter-code-into-a-visual-design">Paste your code</a> ·
  <a href="#features">Features</a> ·
  <a href="#faq">FAQ</a> ·
  <a href="docs/user-guide.md">User guide</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/python-3.11%2B-3b82f6" alt="Python 3.11 or newer">
  <img src="https://img.shields.io/badge/license-MIT-3b82f6" alt="MIT licence">
  <img src="https://img.shields.io/badge/tested%20on-Windows%2011-3b82f6" alt="Tested on Windows 11">
  <img src="https://img.shields.io/badge/status-beta-f59e0b" alt="Beta">
</p>

<p align="center">
  <img src="docs/assets/demo.gif" width="860" alt="Building a CustomTkinter GUI by drag and drop in CTk Studio while the Python code updates below">
</p>

## Why CTk Studio

- **What you design is what runs.** The canvas executes the same generated lines that get exported, so the
  designer, the preview and the finished app cannot drift apart. Tests compare them pixel by pixel.
- **Your code lives with the design.** Write imports, functions and handlers in the Custom Code tab and reach every
  widget as `self.<name>`. Regenerating the UI never touches them.
- **Start from existing code.** Paste a CustomTkinter program and edit its widgets on the canvas.
- **No lock-in.** You get ordinary CustomTkinter code. The exported app does not need CTk Studio.

## Install

**Windows, no Python needed:** download `CTkStudio-…-windows-x64.zip` from the
[latest release](https://github.com/Mahdi-hasan-shuvo/ctkstudio/releases/latest), extract it and run `CTkStudio.exe`.
The file is not code-signed, so Windows may ask you to confirm the first start.

**With pip,** on Python 3.11 or newer:

```bash
pip install "ctkstudio[dnd] @ git+https://github.com/Mahdi-hasan-shuvo/ctkstudio"
ctkstudio
```

`[dnd]` is optional. It adds [tkinterdnd2](https://pypi.org/project/tkinterdnd2/), which lets the FileUpload component
accept files dragged in from your file manager.

<details>
<summary>Run from source</summary>

```bash
git clone https://github.com/Mahdi-hasan-shuvo/ctkstudio
cd ctkstudio
pip install -e ".[dev]"
ctkstudio
```
</details>

## Build a Python GUI in two minutes

Open [`examples/word_counter.vcts.json`](examples/word_counter.vcts.json) to see the finished version.

1. Drag a **FilePicker**, a **Button** and a **Textbox** from the left onto the window.
2. Select the button and set **Command** to `count_words`.
3. Open the **Custom Code** tab and write the handler:

   ```python
   from pathlib import Path

   def count_words(self):
       text = Path(self.filepicker_1_entry.get()).read_text(encoding="utf-8")
       self.textbox_1.insert("end", f"{len(text.split())} words\n")
   ```
4. Press **▶ Preview** (`F5`). Prints and errors appear in the **Output** tab.
5. Press **Export Project** and run `python app.py`.

| In the designer | Exported and running on its own |
|---|---|
| ![Word Counter app open in the CTk Studio GUI designer](docs/assets/screenshot.png) | ![The exported CustomTkinter Word Counter app running](docs/assets/exported-app.png) |

## Turn CustomTkinter code into a visual design

Paste a program into the **Custom Code** tab, or open a `.py` file with **Import**. Its widgets appear on the canvas with
their `pack`, `grid` or `place` layout, ready to select, move and restyle. Your functions are kept, and the code is only
read, never run.

![A CustomTkinter dashboard pasted as Python code and shown as editable widgets in CTk Studio](docs/assets/paste-customtkinter-code.png)

> Newer than release 0.3.0: install with pip to use it. The 0.3.0 Windows download has only a basic Import.

## Features

| | |
|---|---|
| **Canvas** | Real widgets, snapping and alignment guides, multi-select, grouping, nesting by drag, zoom, pan, full undo/redo |
| **24 widgets** | Button, Label, Entry, Textbox, Checkbox, Switch, Slider, ComboBox, OptionMenu and more, plus Tabview, ScrollableFrame, Table, Navigation, file and folder pickers, and a FileUpload drop zone with validation |
| **Code editor** | Highlighting, completion for your widget names, jump to function, snippets, errors with line numbers as you type |
| **Preview** | Runs your app in a separate process; click a traceback line to jump to your code |
| **Export** | A two-file project or a single `.py`. Re-exporting keeps the code you wrote |
| **Reuse** | Save any widget group as a component and use it in other projects |
| **Import** | Turns existing CustomTkinter code into an editable design. The file is parsed, never executed, and anything that stays code is listed |

## FAQ

**Is CTk Studio free?** Yes. It is open source under the MIT licence, also for commercial apps.

**Do I need to know Python?** Not to design a window. To make buttons do something, you write short Python functions.

**Can I edit an existing CustomTkinter app visually?** Yes, [paste or import its code](#turn-customtkinter-code-into-a-visual-design).
Widgets created with plain values become editable; the rest stays in your code and still runs.

**Does it work with plain Tkinter, PyQt or Kivy?** No. It designs CustomTkinter apps. See
[other tools](#other-tools-to-consider) for standard Tkinter.

**Does the exported app need CTk Studio?** No, only `customtkinter`. FileUpload can also use `tkinterdnd2` for drag and drop.

More answers are in the [FAQ and troubleshooting guide](docs/faq.md).

## Documentation

- [User guide](docs/user-guide.md): the interface, custom code, exporting, the FileUpload API, shortcuts
- [FAQ and troubleshooting](docs/faq.md)
- [Architecture](docs/architecture.md)
- [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Current limits

Worth knowing before you start:

- Widgets you place in the designer have fixed coordinates, so exported layouts do not stretch when the window is resized.
- Imported and pasted widgets need plain values to appear on the canvas. Others, such as widgets made from a file's
  contents, stay in your code, still run, and are listed.
- There is no autosave. You are asked before unsaved work is discarded.
- Developed and tested on Windows 11. macOS and Linux are untested; reports are welcome.

## Other tools to consider

[ctk_maker](https://github.com/kandelucky/ctk_maker) is another free visual designer for CustomTkinter.
[PyUIBuilder](https://github.com/PaulleDemon/PyUIBuilder) runs in the browser and also targets Tkinter.
[Tkinter Designer](https://github.com/ParthJadhav/Tkinter-Designer) turns Figma files into Tkinter code, and
[pygubu-designer](https://github.com/alejandroautalan/pygubu-designer) is a designer for standard Tkinter.

## Licence

[MIT](LICENSE). Apps you build are yours, including any FileUpload component code that is exported into them.
CTk Studio is an independent project and is not affiliated with CustomTkinter.

Made by [Mahdi Hasan Shuvo](https://github.com/Mahdi-hasan-shuvo) ([portfolio](https://mahdi-hasan-shuvo.github.io/)).
Also built with CustomTkinter: [virtualcam-studio](https://github.com/Mahdi-hasan-shuvo/virtualcam-studio).
