"""Composite / data-driven widgets (V2).

These widgets are not a single CTk constructor call — they are built from props
(a file picker = entry + Browse button + a generated browse handler; a table =
a label grid; a navigation sidebar = a column of buttons). Only code is produced
here: exports write it to disk and the design canvas executes the same lines.
"""
from __future__ import annotations

COMPOSITE_TYPES = {"FilePicker", "FolderPicker", "Table", "Navigation", "FileUpload"}


def is_composite(type_key: str) -> bool:
    return type_key in COMPOSITE_TYPES


def tab_names(node) -> list:
    """Unique tab labels for a Tabview node (shared by canvas and code generator).

    Duplicates are dropped (CTkTabview raises on a repeated tab name).
    """
    raw = node.props.get("tabs", "Tab 1, Tab 2")
    names = []
    for t in str(raw).split(","):
        t = t.strip()
        if t and t not in names:
            names.append(t)
    return names or ["Tab 1"]


# --------------------------------------------------------------------------
# filetypes parsing  ("Images:*.png;*.jpg | All:*.*" -> [("Images","*.png *.jpg"),...])
# --------------------------------------------------------------------------
def parse_filetypes(spec: str):
    out = []
    for group in str(spec or "All files:*.*").split("|"):
        group = group.strip()
        if not group:
            continue
        if ":" in group:
            label, pats = group.split(":", 1)
        else:
            label, pats = "Files", group
        patterns = " ".join(p.strip() for p in pats.replace(";", " ").split())
        out.append((label.strip(), patterns or "*.*"))
    return out or [("All files", "*.*")]


def _sample_table(node):
    cols = [c.strip() for c in str(node.props.get("columns", "Name, Value")).split(",")]
    raw = node.props.get("rows", "Alice:30 | Bob:25")
    rows = []
    for r in str(raw).split("|"):
        rows.append([c.strip() for c in r.replace(":", ",").split(",")])
    return cols, rows


def _nav_items(node):
    return [i.strip() for i in str(node.props.get("items", "Home, Profile, Settings")).split(",") if i.strip()]


def _frame_style(node) -> str:
    """Frame styling props as extra constructor kwargs."""
    keys = ("fg_color", "corner_radius", "border_width", "border_color")
    return "".join(f", {k}={node.props[k]!r}" for k in keys if node.props.get(k) not in (None, ""))


# --------------------------------------------------------------------------
# code generation (lines for build_ui)
# --------------------------------------------------------------------------
def generate(node, ident, parent_ref, indent, registry):
    g = node.geometry
    w, h = int(g["width"]), int(g["height"])
    x, y = int(g["x"]), int(g["y"])
    t = node.type
    lines = []

    if t == "FileUpload":
        from visual_customtkinter_studio.widgets import fileupload
        return fileupload.instance_line(node, ident, parent_ref, indent)

    if t in ("FilePicker", "FolderPicker"):
        return _gen_picker(node, ident, parent_ref, indent, w, h, x, y)

    if t == "Table":
        lines.append(f"{indent}app.{ident} = ctk.CTkFrame({parent_ref}, width={w}, height={h}{_frame_style(node)})")
        lines.append(f"{indent}app.{ident}.grid_propagate(False)")   # keep intended size
        lines.append(f"{indent}app.{ident}.place(x={x}, y={y})")
        cols, rows = _sample_table(node)
        lines.append(f"{indent}_cols = {cols!r}")
        lines.append(f"{indent}_rows = {rows!r}")
        lines.append(f"{indent}for _c, _t in enumerate(_cols):")
        lines.append(f"{indent}    app.{ident}.grid_columnconfigure(_c, weight=1)")
        lines.append(f"{indent}    ctk.CTkLabel(app.{ident}, text=_t, font=ctk.CTkFont(weight='bold')).grid(row=0, column=_c, padx=8, pady=4, sticky='w')")
        lines.append(f"{indent}for _r, _row in enumerate(_rows, start=1):")
        lines.append(f"{indent}    for _c, _v in enumerate(_row):")
        lines.append(f"{indent}        ctk.CTkLabel(app.{ident}, text=str(_v)).grid(row=_r, column=_c, padx=8, pady=2, sticky='w')")
        return lines

    if t == "Navigation":
        lines.append(f"{indent}app.{ident} = ctk.CTkFrame({parent_ref}, width={w}, height={h}{_frame_style(node)})")
        lines.append(f"{indent}app.{ident}.pack_propagate(False)")   # keep intended size
        lines.append(f"{indent}app.{ident}.place(x={x}, y={y})")
        title = node.props.get("title", "Menu")
        lines.append(f"{indent}ctk.CTkLabel(app.{ident}, text={title!r}, font=ctk.CTkFont(size=15, weight='bold')).pack(pady=(12, 8), padx=10)")
        lines.append(f"{indent}for _item in {_nav_items(node)!r}:")
        lines.append(f"{indent}    ctk.CTkButton(app.{ident}, text=_item).pack(fill='x', padx=10, pady=4)")
        return lines

    return lines


def _gen_picker(node, ident, parent_ref, indent, w, h, x, y):
    p = node.props
    ph = p.get("placeholder_text", "")
    bt = p.get("button_text", "Browse")
    i2 = indent + "    "
    lines = [
        f"{indent}app.{ident} = ctk.CTkFrame({parent_ref}, width={w}, height={h}, fg_color='transparent')",
        f"{indent}app.{ident}.pack_propagate(False)",   # keep intended size
        f"{indent}app.{ident}.place(x={x}, y={y})",
        f"{indent}app.{ident}_entry = ctk.CTkEntry(app.{ident}, placeholder_text={ph!r})",
        f"{indent}app.{ident}_entry.pack(side='left', fill='x', expand=True, padx=(0, 6))",
        f"{indent}app.{ident}_button = ctk.CTkButton(app.{ident}, text={bt!r}, width=80)",
        f"{indent}app.{ident}_button.pack(side='right')",
        f"{indent}def _browse_{ident}():",
        f"{i2}from tkinter import filedialog",
    ]
    if node.type == "FolderPicker":
        lines += [
            f"{i2}path = filedialog.askdirectory()",
            f"{i2}if path:",
            f"{i2}    app.{ident}_entry.delete(0, 'end')",
            f"{i2}    app.{ident}_entry.insert(0, path)",
        ]
    else:
        ftypes = parse_filetypes(p.get("file_types", "All files:*.*"))
        if p.get("multiple"):
            lines += [
                f"{i2}paths = filedialog.askopenfilenames(filetypes={ftypes!r})",
                f"{i2}if paths:",
                f"{i2}    app.{ident}_files = list(paths)",
                f"{i2}    app.{ident}_entry.delete(0, 'end')",
                f"{i2}    app.{ident}_entry.insert(0, ', '.join(paths))",
            ]
        else:
            lines += [
                f"{i2}path = filedialog.askopenfilename(filetypes={ftypes!r})",
                f"{i2}if path:",
                f"{i2}    app.{ident}_entry.delete(0, 'end')",
                f"{i2}    app.{ident}_entry.insert(0, path)",
            ]
    lines += [
        f"{indent}app.browse_{ident} = _browse_{ident}",
        f"{indent}app.{ident}_button.configure(command=app.browse_{ident})",
    ]
    return lines
