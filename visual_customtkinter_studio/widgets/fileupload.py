"""The FileUpload component (V3): a professional, reusable file-upload widget.

Three concerns live here, kept separate:

* ``register(reg)`` — the registry spec (type ``FileUpload``) and its editable props.
* ``render_preview(node, parent)`` — a *visual* preview for the design canvas
  (no dialogs, no handlers — the canvas never runs user actions).
* ``COMPONENT_SOURCE`` + ``instance_line(...)`` — the self-contained, fully
  functional ``_FileUpload`` class emitted into exported code, plus the line that
  instantiates it. The exported component does the real work: browse (single/
  multiple/folder), external drag-and-drop (tkinterdnd2, graceful fallback),
  validation (extension/existence/size), clear, and ``process_files``.

The two renderings are deliberately separate: the preview only has to *look*
right; the exported class has to *work* standalone with no dependency on this
package.
"""
from __future__ import annotations

import customtkinter as ctk

from visual_customtkinter_studio.core.widget_registry import prop_field
from visual_customtkinter_studio import theme as T

TYPE = "FileUpload"
DEFAULTS = {
    "title": "File Upload",
    "placeholder": "Drag files here or click Browse",
    "button_text": "Browse Files",
    "extensions": "All files:*.*",
    "allow_multiple": False,
    "allow_folders": False,
    "allow_dnd": True,
    "max_size_mb": 0,
    "show_name": True,
    "show_path": True,
    "editable_path": True,
    "show_clear": True,
}


def register(reg):
    reg.register(
        TYPE, "CTkFrame", (320, 240),
        defaults=dict(DEFAULTS),
        prop_schema=[
            prop_field("title", "Title", "text", widget_specific=True),
            prop_field("placeholder", "Placeholder", "text", widget_specific=True),
            prop_field("button_text", "Browse label", "text", widget_specific=True),
            prop_field("extensions", "Extensions", "text", widget_specific=True),
            prop_field("allow_multiple", "Allow multiple", "bool", widget_specific=True),
            prop_field("allow_folders", "Allow folders", "bool", widget_specific=True),
            prop_field("allow_dnd", "External drag-drop", "bool", widget_specific=True),
            prop_field("max_size_mb", "Max size (MB)", "int", widget_specific=True),
            prop_field("show_name", "Show file name", "bool", widget_specific=True),
            prop_field("show_path", "Show full path", "bool", widget_specific=True),
            prop_field("editable_path", "Editable path", "bool", widget_specific=True),
            prop_field("show_clear", "Show clear button", "bool", widget_specific=True),
        ],
        category="Input",
    )


def _as_bool(v):
    return v is True or str(v).lower() in ("1", "true", "yes")


def parse_drop_data(data):
    """Parse a tkdnd <<Drop>> payload into a list of paths.

    Space-separated; paths with spaces are brace-wrapped. Parsed by hand (not
    tk.splitlist) so Windows backslash paths are never mangled by Tcl escapes.
    This is the reference implementation; the exported component mirrors it.
    """
    data = str(data).strip()
    paths, i, n = [], 0, len(data)
    while i < n:
        if data[i] == "{":
            j = data.find("}", i)
            if j == -1:
                paths.append(data[i + 1:]); break
            paths.append(data[i + 1:j]); i = j + 1
        elif data[i].isspace():
            i += 1
        else:
            j = i
            while j < n and not data[j].isspace():
                j += 1
            paths.append(data[i:j]); i = j
    return [p for p in paths if p]


# --------------------------------------------------------------------------
# design-canvas preview (visual only)
# --------------------------------------------------------------------------
def render_preview(node, parent):
    p = node.props
    frame = ctk.CTkFrame(parent, fg_color=T.BG_ELEV, corner_radius=T.RADIUS)
    if p.get("title", ""):
        ctk.CTkLabel(frame, text=p.get("title", "File Upload"),
                     font=(T.FONT_FAMILY, 13, "bold")).pack(anchor="w", padx=10, pady=(8, 2))
    zone = ctk.CTkFrame(frame, fg_color=T.BG_CANVAS, corner_radius=8, height=56,
                        border_width=1, border_color=T.BORDER)
    zone.pack(fill="x", padx=10, pady=4)
    zone.pack_propagate(False)
    ctk.CTkLabel(zone, text="⬆  " + p.get("placeholder", "Drag files here or click Browse"),
                 text_color=T.TEXT_DIM).pack(expand=True)
    row = ctk.CTkFrame(frame, fg_color="transparent")
    row.pack(fill="x", padx=10, pady=2)
    ctk.CTkButton(row, text=p.get("button_text", "Browse Files"), width=110, height=26).pack(side="left")
    if _as_bool(p.get("allow_folders", False)):
        ctk.CTkButton(row, text="Browse Folder", width=110, height=26).pack(side="left", padx=(6, 0))
    if _as_bool(p.get("show_clear", True)):
        ctk.CTkButton(row, text="Clear", width=60, height=26, fg_color="transparent",
                      border_width=1).pack(side="right")
    if _as_bool(p.get("show_path", True)):
        ctk.CTkEntry(frame, placeholder_text="File path", height=28).pack(fill="x", padx=10, pady=3)
    if _as_bool(p.get("show_name", True)):
        ctk.CTkLabel(frame, text="No file selected", anchor="w",
                     text_color=T.TEXT_FAINT).pack(fill="x", padx=10)
    dnd = "drag-drop ON" if _as_bool(p.get("allow_dnd", True)) else "drag-drop off"
    ctk.CTkLabel(frame, text=dnd, anchor="w", text_color=T.TEXT_FAINT,
                 font=(T.FONT_FAMILY, 9)).pack(fill="x", padx=10, pady=(0, 6))
    return frame


# --------------------------------------------------------------------------
# code generation
# --------------------------------------------------------------------------
_CONFIG_KEYS = list(DEFAULTS.keys())


def instance_line(node, ident, parent_ref, indent):
    g = node.geometry
    w, h = int(g["width"]), int(g["height"])
    x, y = int(g["x"]), int(g["y"])
    parts = [f"width={w}", f"height={h}"]
    for k in _CONFIG_KEYS:
        if k not in node.props:
            continue
        v = node.props[k]
        if k in ("allow_multiple", "allow_folders", "allow_dnd", "show_name",
                 "show_path", "editable_path", "show_clear"):
            parts.append(f"{k}={bool(_as_bool(v))}")
        elif k == "max_size_mb":
            try:
                parts.append(f"{k}={int(v)}")
            except (TypeError, ValueError):
                pass
        else:
            parts.append(f"{k}={str(v)!r}")
    return [
        f"{indent}app.{ident} = _FileUpload({parent_ref}, {', '.join(parts)})",
        f"{indent}app.{ident}.place(x={x}, y={y})",
    ]


# The self-contained component emitted into generated_ui.py (no package imports).
COMPONENT_SOURCE = '''
from tkinter import filedialog
import os


def _enable_file_dnd(widget, callback):
    """Enable external (OS) file drag-and-drop on `widget`. Returns True if active.

    Uses tkinterdnd2 if available, loading the tkdnd package onto the existing
    root (the CustomTkinter root is NOT replaced). Degrades silently to
    Browse/manual entry when tkinterdnd2 is not installed.
    """
    try:
        from tkinterdnd2 import TkinterDnD, DND_FILES
    except Exception:
        return False
    try:
        root = widget.winfo_toplevel()
        if not getattr(root, "_tkdnd_loaded", False):
            TkinterDnD._require(root)
            root._tkdnd_loaded = True
        widget.drop_target_register(DND_FILES)
        widget.dnd_bind("<<Drop>>", callback)
        return True
    except Exception:
        return False


class _FileUpload(ctk.CTkFrame):
    """A reusable file-upload component: drop zone + browse + validation."""

    def __init__(self, master, title="File Upload",
                 placeholder="Drag files here or click Browse",
                 button_text="Browse Files", extensions="All files:*.*",
                 allow_multiple=False, allow_folders=False, allow_dnd=True,
                 max_size_mb=0, show_name=True, show_path=True,
                 editable_path=True, show_clear=True, on_change=None, **kw):
        super().__init__(master, **kw)
        self.extensions = extensions
        self.allow_multiple = allow_multiple
        self.allow_folders = allow_folders
        self.max_size_mb = max_size_mb
        self.on_change = on_change        # user hook: fn(list_of_paths)
        self.paths = []                   # validated selected paths
        self.last_error = ""
        self.pack_propagate(False)        # keep the configured width/height

        if title:
            ctk.CTkLabel(self, text=title, font=ctk.CTkFont(weight="bold")).pack(
                anchor="w", padx=10, pady=(8, 2))
        self.drop_zone = ctk.CTkFrame(self, fg_color=("gray85", "gray20"), corner_radius=8,
                                      height=64, border_width=1)
        self.drop_zone.pack(fill="x", padx=10, pady=4)
        self.drop_zone.pack_propagate(False)
        self.placeholder_label = ctk.CTkLabel(self.drop_zone, text=placeholder)
        self.placeholder_label.pack(expand=True)

        row = ctk.CTkFrame(self, fg_color="transparent")
        row.pack(fill="x", padx=10, pady=2)
        self.browse_button = ctk.CTkButton(row, text=button_text, width=120, command=self._browse)
        self.browse_button.pack(side="left")
        if allow_folders:
            self.folder_button = ctk.CTkButton(row, text="Browse Folder", width=120,
                                               command=self.browse_folder)
            self.folder_button.pack(side="left", padx=(6, 0))
        if show_clear:
            self.clear_button = ctk.CTkButton(row, text="Clear", width=70, fg_color="transparent",
                                              border_width=1, command=self.clear_file)
            self.clear_button.pack(side="right")

        if show_path:
            self.path_entry = ctk.CTkEntry(self, placeholder_text="File path")
            self.path_entry.pack(fill="x", padx=10, pady=4)
            if editable_path:
                self.path_entry.bind("<Return>", lambda e: self._set_paths([self.path_entry.get()]))
            else:
                self.path_entry.configure(state="disabled")
        else:
            self.path_entry = None

        if show_name:
            self.name_label = ctk.CTkLabel(self, text="No file selected", anchor="w")
            self.name_label.pack(fill="x", padx=10)
        else:
            self.name_label = None

        self.status_label = ctk.CTkLabel(self, text="", anchor="w", font=ctk.CTkFont(size=11))
        self.status_label.pack(fill="x", padx=10, pady=(0, 8))

        self.dnd_enabled = False
        if allow_dnd:
            self.dnd_enabled = (_enable_file_dnd(self.drop_zone, self.on_file_drop)
                                or _enable_file_dnd(self, self.on_file_drop))
            self._bind_dnd_feedback()

    # --- drag-over visual feedback ---
    def _bind_dnd_feedback(self):
        try:
            self.drop_zone.dnd_bind("<<DropEnter>>", lambda e: self.drop_zone.configure(border_color="#3b82f6"))
            self.drop_zone.dnd_bind("<<DropLeave>>", lambda e: self.drop_zone.configure(border_color=("gray70", "gray30")))
        except Exception:
            pass

    # --- filetypes / extensions ---
    def _filetypes(self):
        out = []
        for grp in str(self.extensions or "All files:*.*").split("|"):
            grp = grp.strip()
            if not grp:
                continue
            if ":" in grp:
                label, pats = grp.split(":", 1)
            else:
                label, pats = "Files", grp
            patterns = " ".join(p.strip() for p in pats.replace(";", " ").split()) or "*.*"
            out.append((label.strip(), patterns))
        return out or [("All files", "*.*")]

    def _allowed_exts(self):
        exts = set()
        for _label, pats in self._filetypes():
            for p in pats.split():
                if p == "*.*":
                    return None               # everything allowed
                if p.startswith("*."):
                    exts.add(p[1:].lower())
        return exts or None

    # --- browse handlers ---
    def _browse(self):
        self.browse_multiple_files() if self.allow_multiple else self.browse_file()

    def browse_file(self):
        p = filedialog.askopenfilename(filetypes=self._filetypes())
        if p:
            self._set_paths([p])

    def browse_multiple_files(self):
        ps = filedialog.askopenfilenames(filetypes=self._filetypes())
        if ps:
            self._set_paths(list(ps))

    def browse_folder(self):
        d = filedialog.askdirectory()
        if d:
            self._set_paths([d])

    @staticmethod
    def _parse_drop_data(data):
        """Parse a tkdnd <<Drop>> payload into a list of paths.

        tkdnd gives a space-separated list; paths containing spaces are wrapped
        in braces. We parse it by hand (not tk.splitlist) so Windows backslash
        paths are never mangled by Tcl escape handling.
        """
        data = str(data).strip()
        paths, i, n = [], 0, len(data)
        while i < n:
            if data[i] == "{":
                j = data.find("}", i)
                if j == -1:
                    paths.append(data[i + 1:]); break
                paths.append(data[i + 1:j]); i = j + 1
            elif data[i].isspace():
                i += 1
            else:
                j = i
                while j < n and not data[j].isspace():
                    j += 1
                paths.append(data[i:j]); i = j
        return [p for p in paths if p]

    def on_file_drop(self, event):
        self._set_paths(self._parse_drop_data(event.data))
        try:
            self.drop_zone.configure(border_color=("gray70", "gray30"))
        except Exception:
            pass

    # --- validation ---
    def validate_file(self, path):
        """Return (ok, message). Checks existence, extension, and max size."""
        is_dir = os.path.isdir(path)
        if not os.path.exists(path):
            return False, "Not found: " + os.path.basename(path)
        if is_dir:
            return (self.allow_folders, "" if self.allow_folders else "Folders not allowed")
        allowed = self._allowed_exts()
        if allowed is not None:
            ext = os.path.splitext(path)[1].lower()
            if ext not in allowed:
                return False, "Invalid type: " + (ext or "(none)")
        if self.max_size_mb and os.path.getsize(path) > self.max_size_mb * 1024 * 1024:
            return False, "Too large (> %d MB): %s" % (self.max_size_mb, os.path.basename(path))
        return True, ""

    # --- state / display ---
    def _set_paths(self, paths):
        valid, errors = [], []
        for p in paths:
            ok, msg = self.validate_file(p)
            (valid if ok else errors).append(p if ok else msg)
        self.paths = valid
        self.last_error = "; ".join(errors)
        self._update_display()
        if self.on_change and valid:
            try:
                self.on_change(valid)
            except Exception as exc:
                self.status_label.configure(text="callback error: %s" % exc)

    def _update_display(self):
        if self.path_entry is not None:
            state = self.path_entry.cget("state")
            self.path_entry.configure(state="normal")
            self.path_entry.delete(0, "end")
            self.path_entry.insert(0, ", ".join(self.paths))
            self.path_entry.configure(state=state)
        if self.name_label is not None:
            self.name_label.configure(
                text=", ".join(os.path.basename(p) for p in self.paths) if self.paths else "No file selected")
        if self.last_error:
            self.status_label.configure(text="\\u26a0 " + self.last_error, text_color="#ef4444")
        elif self.paths:
            self.status_label.configure(text="\\u2713 %d selected" % len(self.paths), text_color="#22c55e")
        else:
            self.status_label.configure(text="")

    def clear_file(self):
        self.paths = []
        self.last_error = ""
        self._update_display()

    def process_files(self, func=None):
        """Run `func` (or print) on each selected path. Your processing hook."""
        for p in self.paths:
            (func or print)(p)
        return list(self.paths)

    # --- accessors ---
    def get_paths(self):
        return list(self.paths)

    def get_path(self):
        return self.paths[0] if self.paths else ""
'''
