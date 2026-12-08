# User guide

- [The window](#the-window)
- [Designing](#designing)
- [Custom code](#custom-code)
- [Preview](#preview)
- [Exporting](#exporting)
- [FileUpload](#fileupload)
- [Components](#components)
- [Importing existing code](#importing-existing-code)
- [Keyboard shortcuts](#keyboard-shortcuts)
- [Files and settings](#files-and-settings)

## The window

Widgets are on the left, the design canvas is in the middle with the code editor below it, and properties are on the
right. Drag any divider to resize the panels and double-click it to reset. Sidebars and the editor can be hidden.

## Designing

**Add** a widget by dragging it from the library, or double-click it. Dropping onto a Frame, ScrollableFrame or the
visible tab of a Tabview puts it inside.

**Move** by dragging. Widgets snap to each other and to a 10px grid; hold `Alt` to move freely (Windows). Dragging a
widget into or out of a container changes its parent.

**Select several** with `Shift`+click, or by dragging a box on an empty area.

**Edit** anything in the properties panel. Invalid values, such as an unknown colour, are rejected with an explanation in
the status bar. Clear a field to go back to the CustomTkinter default.

**Window title and size** appear in the properties panel when nothing is selected. **App theme** in the toolbar sets the
appearance of the app you are designing; the studio itself is always dark.

A widget's **Name** becomes its Python name, so it must be a valid, unused identifier.

## Custom code

The Custom Code tab holds your own Python:

```python
import json                       # imports and variables are available everywhere

LIMIT = 10

def helper(text):                 # a plain function
    return text.strip()

def setup(self):                  # runs once, after the window is built
    self.entry_1.insert(0, "hello")

def on_save(self):                # takes self: a method of your app
    print(helper(self.entry_1.get())[:LIMIT])
```

Functions whose first argument is `self` become methods of the app. Everything else stays at module level.

Problems appear under the code with their line number; click one to go there. Preview and a first export wait until they
are fixed. Lines that use the widgets belong in a function or in `setup(self)`, because the window does not exist yet when
the rest of the file runs.

### Pasting a program

Paste a CustomTkinter program, or only some widget code, and its widgets appear on the canvas. For code you type, use the
**Move widgets to the design** button under the editor. The code is read, never run:

- Widgets created with plain values move to the canvas with their layout, along with the window's title, size and theme.
- Your functions are kept as they are, and the other start-up code goes into `setup(self)`.
- Loops over plain values become separate widgets. What the studio cannot read, such as other loops, stays in your code and still runs. A list gives the lines.

Comments directly above a moved widget are removed with its line. `Ctrl+Z` on the canvas undoes the whole move.

Widgets keep their `pack` or `grid` layout until you drag them or change a position (or a stretched size) in Properties.
Then they get a fixed position, and widgets packed after them move up.

Put a function's name in a button's **Command** property to connect it. A command without a matching function gets an empty
placeholder, so the app still starts.

A FilePicker named `source` gives you `self.source_entry`, `self.source_button` and `self.browse_source()`. With
**Multiple files** on, the chosen paths are in `self.source_files` after the first selection. A FolderPicker works the
same way, without the list.

## Preview

**▶ Preview** exports to a temporary folder and runs the result as a separate Python process, so a crash in your app
cannot take the studio down. Output and tracebacks appear in the **Output** tab. Lines that point into your own code are
links.

## Exporting

**Export Project** writes two files:

| File | Purpose | On re-export |
|---|---|---|
| `generated_ui.py` | `build_ui(app)`, which creates every widget | Rewritten |
| `app.py` | Your app class and custom code | **Kept as it is** |

Because `app.py` is kept, later changes in the Custom Code tab do not reach a folder you already exported to. Continue in
`app.py`, or export to a new folder. If the design uses a handler your `app.py` lacks, CTk Studio tells you which one.

**Export .py** writes everything to one file. Exporting over it again replaces only the part between `# region: generated`
and `# endregion`. If those markers are missing, the export stops without touching the file.

Exported apps need `customtkinter`. They also use `tkinterdnd2`, if it is installed, for FileUpload drag and drop.

## FileUpload

A drop zone with browse and clear buttons, a path field and validation. For a component named `upload`:

```python
def setup(self):
    self.upload.on_change = self.files_chosen

def files_chosen(self, paths):
    for path in paths:
        print(path)
```

| Member | What it does |
|---|---|
| `get_path()` / `get_paths()` | The first selected path (or `""`) / all of them |
| `on_change` | Called with the list of valid paths after each selection |
| `process_files(func)` | Calls `func(path)` for every selected file |
| `validate_file(path)` | Returns `(ok, message)`; checks existence, extension and size |
| `browse_file()`, `browse_multiple_files()`, `browse_folder()` | Open the system dialogs |
| `clear_file()` | Empties the selection (does not call `on_change`) |
| `last_error` | Why files were rejected, or `""` |

**Extensions** uses `Label:patterns`, separated by `|`, for example `Images:*.png;*.jpg | All files:*.*`. Including `*.*`
allows every type. A **Max size** of 0 means no limit.

## Components

Select a widget, usually a Frame with children, and press `Ctrl+K` or **★ Save selection**. It appears under **Custom** in
the library for every project.

## Importing existing code

**Import** opens a `.py` file as a new project, in the same way as [pasting a program](#pasting-a-program). Your functions
go into the Custom Code tab.

## Keyboard shortcuts

| Keys | Action |
|---|---|
| `Ctrl+N` / `O` / `S` / `Shift+S` | New / open / save / save as |
| `F5` / `Shift+F5` | Preview / stop |
| `Ctrl+Z` / `Ctrl+Y` | Undo / redo |
| `Ctrl+C` / `X` / `V` / `D` | Copy / cut / paste / duplicate |
| `Ctrl+A`, `Esc`, `Delete` | Select all, clear selection, delete |
| `Ctrl+G` / `Ctrl+Shift+G` | Group / ungroup |
| Arrows / `Ctrl`+arrows | Nudge by 10px / 1px |
| `Ctrl+0` / `Ctrl+1` / `Ctrl`+wheel | Fit / 100% / zoom at the pointer |
| Wheel, `Shift`+wheel, `Space`+drag | Pan |
| `Ctrl+M` / `Ctrl+J` | Maximize / hide the editor |
| `Ctrl+B` / `Ctrl+I` | Hide the library / properties |
| `F11` | Fullscreen |
| In the editor: `Ctrl+F`, `Ctrl+/`, `Ctrl`+wheel | Find, toggle comment, font size |

## Files and settings

| What | Where |
|---|---|
| Projects | `*.vcts.json`, plain JSON that works well with version control |
| Saved components | `.vcts_studio/components` in your home folder |
| Preview files | A temporary folder, removed when the studio closes |

There is no settings file, and CTk Studio makes no network requests.
