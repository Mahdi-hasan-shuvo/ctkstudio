# Visual CustomTkinter Studio

A Figma-like **visual GUI builder for Python [CustomTkinter](https://github.com/TomSchimansky/CustomTkinter) apps.**
Drag widgets onto a WYSIWYG canvas, arrange and style them live, write your own
Python, wire it to widgets, preview the real app in a subprocess, and export a
clean, standalone `.py` you can run anywhere — with **complete ownership of the
generated code.**

![studio](docs/screenshot.png)

## Why

The visual designer *accelerates* development; it never *restricts* what you can
program. Your custom Python is a first-class citizen: it is stored with the
project, injected into the exported app, and **never overwritten** when the UI
is regenerated.

## Features

- **Five-pane dark IDE** — toolbar, widget library, design canvas, properties inspector, code editor.
- **WYSIWYG canvas** — real `CTk*` widgets (not mockups), with select, drag-move, 8-handle resize, snap-to-grid, duplicate, delete, and nesting inside frames.
- **Live properties inspector** — edit name, position, size, colors, fonts, text, command, and widget-specific props; changes hit the canvas instantly and are undoable.
- **Code generation** — clean, readable Python with automatic imports, stable identifiers (unique even on name collisions), and per-container geometry.
- **Custom Python** — a dedicated editor tab for your own methods, loops, and handlers; access any widget as `self.<name>`.
- **Live preview** — runs your actual app in an isolated subprocess; runtime errors are surfaced with line numbers.
- **Projects** — save/load `.vcts.json` (tree, properties, layout, custom code, settings); export a single `.py` or a project folder.
- **Undo/redo** for add, delete, move, resize, property, rename, group, and layout changes.

### Version 2 additions

- **Advanced widgets** — Tabview (named tabs; drop widgets into the visible tab), ScrollableFrame, Table/data-grid, Navigation sidebar, plus input widgets (ComboBox, Search, Password, Number, Date) and functional **File / Folder pickers** that generate a real `filedialog` browse handler (extension filters, multiple-file selection).
- **Canvas power tools** — multi-select (shift-click or marquee), move many at once, **group / ungroup** (Ctrl+G / Ctrl+Shift+G), middle-mouse **pan**, and **alignment guides** that snap to neighbour edges.
- **Smarter editor** — `self.<widget>`-aware **autocomplete**, **jump-to-def**, syntax-error indicator, **code snippets**, and **error navigation** (a preview traceback jumps you to the line).
- **Custom components** — save any widget (and its children) as a reusable component (`★ Save selection` / Ctrl+K); it appears under **Custom** in the library and drops into any project with fresh ids.
- **Import existing Python** — the **Import** button reads a `.py` (parsed with `ast`, **never executed**) and rebuilds the design: recovers widgets, nesting, literal properties, `command`, and geometry, and reports anything it had to skip.

Existing version-1 `.vcts.json` projects load unchanged.

### FileUpload component

A professional, reusable **FileUpload** widget (library → Input → *FileUpload*): a
drop zone, Browse Files / Browse Folder / Clear buttons, file-name and full-path
display, and manual path entry. It generates a self-contained `_FileUpload` class
in the exported code with working `browse_file()`, `browse_multiple_files()`,
`browse_folder()`, `on_file_drop()`, `clear_file()`, `validate_file()`, and
`process_files()`, plus `get_path()` / `get_paths()`. Validation covers file
existence, extension filtering, and max size. Configure it entirely in the
inspector (title, placeholder, browse label, extensions, allow multiple/folders,
external drag-drop, max size MB, and which displays/controls to show).

**External drag-and-drop** (dragging files from Windows Explorer onto the
component) uses `tkinterdnd2`: the adapter loads the `tkdnd` package onto the
existing `CTk` root (the root is **not** replaced), so it coexists with
CustomTkinter. If `tkinterdnd2` isn't installed at runtime, the component
degrades gracefully to Browse + manual path entry. Wire your own processing with
`self.<name>.on_change = self.handle_files` (or call `process_files(fn)`) in
`app.py`.

> Verified here (automated, in a subprocess): validation, single/multiple/folder
> browse, `on_file_drop` with Windows backslash and braced spaced paths, clear,
> `process_files`, and tkdnd registration on the CTk root. The **physical
> Explorer drag gesture** can only be confirmed by you on a desktop — run the
> exported app and drag a file onto the drop zone.

## Install

```bash
pip install -r requirements.txt   # customtkinter, pygments
```

Python 3.11+ recommended.

## Run

```bash
# from the repository root (the folder that contains visual_customtkinter_studio/)
python -m visual_customtkinter_studio.main
```

## How you own the code

Export produces **two files** so your code and the generated code never collide:

| File | Who owns it | Regenerated? |
|------|-------------|--------------|
| `generated_ui.py` | the designer | **Yes** — rewritten freely from the design. Never hand-edit. |
| `app.py` | **you** | **No** — your `ctk.CTk` subclass; the `# region: user-code` block is never machine-touched. |

`generated_ui.py` exposes `build_ui(app)` which creates every widget as
`app.<name>`, so your handlers in `app.py` reach every widget and a widget's
`command` wires straight to `app.<your_method>`. A **single-file** export is
also available, using `# region: generated … # endregion` guards so
regeneration rewrites only between the markers and your code outside them
survives.

> Any widget `command` you reference but haven't written yet is auto-stubbed in
> `app.py`, so the exported app always runs. Fill the stub in with your logic.

Example exported `generated_ui.py`:

```python
import customtkinter as ctk

def build_ui(app):
    app.name_entry = ctk.CTkEntry(app, width=160, height=32, placeholder_text="Enter name")
    app.name_entry.place(x=40, y=40)
    app.submit = ctk.CTkButton(app, width=140, height=32, text="Submit", command=app.on_submit)
    app.submit.place(x=40, y=90)
```

## Architecture

```
visual_customtkinter_studio/
├── main.py                 entry point
├── app_window.py           the IDE shell; owns model, history, preview, panels
├── theme.py                dark-IDE palette
├── core/                   headless, fully unit-tested
│   ├── widget_node.py        WidgetNode (uuid identity) + tree ops
│   ├── widget_registry.py    widget catalog: CTk class, defaults, prop schema
│   ├── project_model.py      single source of truth; observable mutations
│   ├── history_manager.py    command-pattern undo/redo
│   ├── code_generator.py     tree -> generated_ui.py + app.py (+ single-file)
│   ├── project_serializer.py .vcts.json save/load with validation
│   └── preview_engine.py     subprocess runner + error capture
├── designer/
│   ├── canvas.py             WYSIWYG canvas (real widgets + interaction overlay)
│   ├── widget_renderer.py    WidgetNode -> live CTk widget
│   └── alignment.py          snap-to-grid
├── panels/
│   ├── toolbar.py  widget_library.py  properties_panel.py  code_editor.py
└── tests/                    pytest suite for the core layer
```

One **source-of-truth widget tree** (`ProjectModel`, UUID-keyed nodes) drives
the canvas, the inspector, and the code generator; they observe the model and
refresh on every change. The canvas embeds real CTk widgets in a `tk.Canvas`
(true WYSIWYG) while the canvas owns all selection/drag/resize interaction.

## Keyboard shortcuts

| Key | Action |
|-----|--------|
| `Delete` / `Backspace` | delete selected widget |
| `Ctrl+Z` / `Ctrl+Y` | undo / redo |
| `Ctrl+D` | duplicate selected |
| `Ctrl+S` | save project |
| `Ctrl+G` / `Ctrl+Shift+G` | group / ungroup selection |
| `Ctrl+K` | save selection as a custom component |
| middle-mouse drag | pan the canvas |
| shift-click / drag on empty canvas | multi-select |
| drag any divider | resize the panels; double-click to reset |
| `Ctrl+M` / `Ctrl+J` | maximize / hide the code editor |
| `Ctrl+B` / `Ctrl+I` | hide the widget library / properties |
| `F11` | fullscreen (`Esc` leaves) |
| `Ctrl+0` / `Ctrl+1` / `Ctrl+wheel` | fit / 100% / zoom at the pointer |
| space-drag or wheel | pan the canvas |
| arrows / `Ctrl`+arrows | nudge 10px / 1px |
| hold `Alt` while dragging | no snapping |
| `Ctrl+F` | focus the code-editor Find bar |
| double-click a palette item | add it to the canvas |
| drag a palette item | drop it where you release |

## Testing

```bash
pytest visual_customtkinter_studio/tests -q
```

The headless core (model, registry, history, generator, serializer, preview) is
covered by the pytest suite; the GUI layer is verified by running the app.

## Notes

- Preview runs your code in a **separate process** — the builder never executes
  user code in-process.
- The in-tool Custom Code editor is the canonical store for your methods (saved
  in the project and injected on export). If you also edit the exported `app.py`
  directly in your own editor, keep edits in one place to avoid divergence;
  `export_project` never overwrites an existing on-disk `app.py`.
