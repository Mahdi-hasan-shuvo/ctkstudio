# Architecture

One model is the source of truth. Panels change it through commands, and redraw when it notifies them.

```mermaid
flowchart LR
    UI["Canvas, inspector, library"] -- "commands" --> H["HistoryManager"]
    H --> M["ProjectModel"]
    M -- "notify" --> A["App window"]
    A --> UI
    M --> G["code_generator.node_lines()"]
    G -- "executed" --> C["Design canvas"]
    G -- "written to disk" --> E["Exported app"]
    E --> P["Preview process"]
    M <--> S[".vcts.json"]
```

## Ideas to know before changing things

**One description per widget.** `code_generator.node_lines()` returns the lines that create a widget. Exports write them
and `designer/widget_renderer.py` executes them, so a widget has no separate preview code to keep in sync. Only `command`
is left out on the canvas, and FileUpload skips OS drag and drop there.

**Every change is a command.** `HistoryManager.do()` runs a command inside `model.batch()`, so observers hear about it
once, when the undo stack is already up to date.

**The canvas updates by difference.** `DesignCanvas.sync()` compares the model with what is on screen and re-creates only
the widgets that changed.

**Canvas widgets receive no input.** Their own mouse and keyboard bindings are removed and replaced by the designer's, so
a click selects a button instead of pressing it.

**An imported program keeps its source.** `core/source_sync.py` writes design changes into the original text, reads the result again, and refuses the change if it does not match the design.

**User code never runs in the studio.** Previews are separate processes, and the importer and `core/code_sync.py` (pasted code) only use `ast`.

## Where things are

| Path | Contents |
|---|---|
| `core/` | Model, history, code generator, project files, components, importer, preview process |
| `designer/` | Canvas, renderer, snapping maths, grouping |
| `panels/` | Toolbar, library, inspector, code editor |
| `widgets/` | What each widget type is: CTk class, default size, editable properties |
| `app_window.py` | Layout, shortcuts and project commands |

The Python package is called `visual_customtkinter_studio`, the project's original name.

## Adding a widget

1. Register it in `widgets/` with its CTk class, default size, defaults and properties.
2. If it is more than one constructor call, add it to `widgets/composite.py` and return its lines from `generate()`.
3. Run the tests. `test_gui.py` goes through every registered type: it compares the canvas with an exported app and
   checks that CustomTkinter accepts each property.
