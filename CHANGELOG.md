# Changelog

Version numbers follow [Semantic Versioning](https://semver.org/). Before 1.0, minor versions may change behaviour.

## 0.4.1 (2026-12-08)

### Fixed
- Imported and pasted programs are no longer rebuilt on export. The original source is kept, and a visual edit changes only that widget's code
- Exporting to a folder with an older `app.py` left out the imported functions
- A stray comma after `pack`, `grid` or `place` hid the widget

## 0.4.0 (2026-12-08)

### Added
- Pasted programs and widget code appear on the canvas, as one undo step. Import works the same way and keeps your functions
- OptionMenu and SegmentedButton widgets
- `pack`, `grid` and `place` options and grid weights of moved widgets are kept in the design

### Fixed
- Position and size fields had no effect on `pack` and `grid` widgets, and frames with such children could not be resized
- A pasted program opened its own window instead of the design; preview and export now stop and show the line
- Handlers that do not take `self` crashed the app at start, and lambdas or imported functions were never called
- `from __future__` imports in custom code broke the app
- A variable named like a window method, such as `title`, broke that method
- Errors in custom code were cut off in the tab bar; they now have their own line
- A widget with empty text showed CustomTkinter's default text

## 0.3.0 (2026-12-07)

First version prepared for release, under the name **CTk Studio** (previously Visual CustomTkinter Studio).

### Added
- FileUpload component with browsing, drag and drop, validation and callbacks
- Output tab with the preview's prints and clickable tracebacks
- Copy and paste, keyboard nudging, context menu, window title and size properties
- Draggable dividers, hideable panels, editor maximize, fullscreen
- Zoom to fit, zoom at the pointer, snapping to the container
- A warning before unsaved changes are discarded
- `ctkstudio` command, installable package and a Windows app that needs no Python

### Changed
- The canvas runs the generated code, so it matches exported apps
- Only widgets that changed are redrawn

### Security
- Project files can no longer inject code through property names or grid positions

### Fixed
- Custom imports and variables raised `NameError` inside methods
- Single-file export left out custom code and the FileUpload class
- Pickers, tables, navigation and scrollable frames exported at the wrong size
- Backspace in a text field deleted the selected widget
- Opening a project could overwrite its custom code with the previous project's
- Duplicating a frame lost its children

## 0.2.0

- Tabview, ScrollableFrame, Table, Navigation, input widgets, file and folder pickers
- Multi-select, grouping, panning, alignment guides
- Completion, jump to function, snippets
- Reusable components and import of existing code

## 0.1.0

- Canvas, inspector, code generation, preview, project files, undo and redo
