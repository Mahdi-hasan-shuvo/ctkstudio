"""The CTk Studio IDE shell.

Owns the single source of truth (ProjectModel), the history manager, the
widget registry, and the preview engine, and wires the five panes together:
toolbar (top), widget library (left), design canvas and code editor (centre),
and properties inspector (right). Panels observe the model and
refresh themselves on every change.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

import customtkinter as ctk

from visual_customtkinter_studio import theme as T
from visual_customtkinter_studio.core.widget_registry import build_default_registry
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.history_manager import (
    HistoryManager, AddCommand, RemoveCommand, CompositeCommand, AddSubtreeCommand, MoveCodeCommand,
)
from visual_customtkinter_studio.core import component_store
from visual_customtkinter_studio.designer import grouping
from visual_customtkinter_studio.designer.alignment import snap
from visual_customtkinter_studio.core.preview_engine import PreviewEngine
from visual_customtkinter_studio.core import code_generator, code_sync, project_serializer, source_sync
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.panels.toolbar import Toolbar
from visual_customtkinter_studio.panels.widget_library import WidgetLibrary
from visual_customtkinter_studio.panels.properties_panel import PropertiesPanel
from visual_customtkinter_studio.panels.code_editor import CodeEditor
from visual_customtkinter_studio.designer.canvas import DesignCanvas


class _Panes(tk.PanedWindow):
    """Draggable panes that keep their proportions when the window resizes.

    ``sizes`` holds each divider as a share (float) of the total, or as a fixed
    pixel size (int) of the pane before (> 0) or after (< 0) it. A paned window
    ignores what its children ask for, so content can never block a divider.
    """

    def __init__(self, master, orient, defaults):
        super().__init__(master, orient=orient, bg=T.BORDER, bd=0, sashwidth=6, sashpad=0, sashrelief="flat",
                         opaqueresize=True, width=1, height=1)
        self.vertical = orient == "vertical"
        self.defaults, self.sizes = list(defaults), list(defaults)
        self._mins = []
        self._arranging = None
        self.bind("<Configure>", self._on_configure)
        self.bind("<B1-Motion>", lambda e: self.after_idle(self._remember))
        self.bind("<ButtonRelease-1>", lambda e: self._remember())
        self.bind("<Double-Button-1>", self._reset)

    def add_pane(self, widget, minsize, stretch="always"):
        self.add(widget, minsize=minsize, stretch=stretch)
        self._mins.append(minsize)

    def _on_configure(self, _event):
        self.arrange()                          # now, so nothing lags behind the window edge,
        if not self._arranging:                 # and after Tk has done its own distribution
            self._arranging = self.after_idle(self._arrange_again)

    def _arrange_again(self):
        self._arranging = None
        self.arrange()

    def _total(self):
        return self.winfo_height() if self.vertical else self.winfo_width()

    def _visible(self):
        return [i for i, p in enumerate(self.panes()) if not self.getboolean(self.panecget(p, "hide"))]

    def arrange(self):
        """Place every divider from the remembered sizes, within the minimums."""
        total, shown = self._total(), self._visible()
        if total <= 1 or len(shown) < 2:
            return
        for k in range(len(self.sizes)):
            if k not in shown or not any(i > k for i in shown):
                continue                        # this divider is hidden with its pane
            size = self.sizes[k]
            pos = size * total if isinstance(size, float) else size if size > 0 else total + size - 6
            low = sum(self._mins[i] + 6 for i in shown if i <= k) - 6
            high = total - sum(self._mins[i] + 6 for i in shown if i > k)
            pos = int(max(low, min(pos, high)))
            self.sash_place(k, *((1, pos) if self.vertical else (pos, 1)))
            self.update_idletasks()

    def _remember(self):
        total, shown = self._total(), self._visible()
        if len(shown) != len(self.panes()) or total <= 1:
            return
        for k, size in enumerate(self.sizes):
            pos = self.sash_coord(k)[1 if self.vertical else 0]
            self.sizes[k] = pos / total if isinstance(size, float) else pos if size > 0 else pos + 6 - total

    def _reset(self, event):
        hit = self.tk.splitlist(self.identify(event.x, event.y))        # e.g. (0, "sash")
        if hit:
            k = int(hit[0])
            self.sizes[k] = self.defaults[k]
            self.arrange()

    def set_hidden(self, widget, hidden):
        self.paneconfigure(widget, hide=hidden)
        self.update_idletasks()
        self.arrange()


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.geometry("1360x860")
        self.minsize(1100, 620)
        self.configure(fg_color=T.BG_APP)

        self.registry = build_default_registry()
        self.model = ProjectModel()
        self.history = HistoryManager(self.model, self._program_is_read, self._update_program)
        self.preview = PreviewEngine()
        self.project_path: str | None = None
        self.export_dir: str | None = None
        self.selected_id: str | None = None
        self._pending_drop: str | None = None
        self._ghost = None
        self._clipboard: list[dict] = []
        self._hidden: set[str] = set()
        self._preview_errors: list[str] = []
        self._preview_job = None
        self._saved_state = None

        self._build_layout()
        self._bind_shortcuts()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._load_model(self.model)

    # --- layout -----------------------------------------------------------
    def _build_layout(self):
        """Full-height sidebars with the canvas above the editor between them."""
        callbacks = {
            "new": self.cmd_new, "open": self.cmd_open, "save": self.cmd_save,
            "import": self.cmd_import_py,
            "undo": self.cmd_undo, "redo": self.cmd_redo,
            "preview": self.cmd_preview, "stop": self.cmd_stop,
            "export": self.cmd_export_single, "export_project": self.cmd_export_project,
            "theme": self.cmd_theme, "fit": self.cmd_zoom_fit,
            "zoom_in": lambda: self.cmd_zoom(0.1), "zoom_out": lambda: self.cmd_zoom(-0.1),
        }
        self.toolbar = Toolbar(self, callbacks)
        self.toolbar.pack(side="top", fill="x")
        self.status = ctk.CTkLabel(self, text="Ready", anchor="w", height=22, text_color=T.TEXT_DIM,
                                   font=(T.FONT_FAMILY, 11))
        self.status.pack(side="bottom", fill="x", padx=T.PAD)

        self.side_panes = _Panes(self, "horizontal", (205, -290))
        self.side_panes.pack(side="top", fill="both", expand=True)
        self.library = WidgetLibrary(self.side_panes, self.registry,
                                     on_begin_drag=self._on_palette_drag,
                                     on_add=self._library_add,
                                     on_save_component=self.save_selected_as_component)
        self.main_panes = _Panes(self.side_panes, "vertical", (0.64,))
        self.inspector = PropertiesPanel(self.side_panes, self)
        self.side_panes.add_pane(self.library, 170, "never")
        self.side_panes.add_pane(self.main_panes, 420)
        self.side_panes.add_pane(self.inspector, 240, "never")

        self.canvas_panel = DesignCanvas(self.main_panes, self)
        self.code_editor = CodeEditor(self.main_panes, self)
        self.main_panes.add_pane(self.canvas_panel, 160)
        self.main_panes.add_pane(self.code_editor, 110)

    def toggle_panel(self, name):
        """Show/hide "library", "inspector", "editor" or "canvas"."""
        self._hidden ^= {name}
        if {"editor", "canvas"} <= self._hidden:        # never leave the centre empty
            self._hidden.discard("canvas" if name == "editor" else "editor")
        for key, (panes, widget) in {
            "library": (self.side_panes, self.library), "inspector": (self.side_panes, self.inspector),
            "canvas": (self.main_panes, self.canvas_panel), "editor": (self.main_panes, self.code_editor),
        }.items():
            panes.set_hidden(widget, key in self._hidden)

    def toggle_editor_maximized(self):
        self.toggle_panel("canvas")

    def toggle_fullscreen(self, on=None):
        self.attributes("-fullscreen", not self.attributes("-fullscreen") if on is None else on)

    # --- model refresh ----------------------------------------------------
    def _on_model_changed(self):
        self.toolbar.set_undo_redo(self.history.can_undo(), self.history.can_redo())
        mode = self.model.settings.get("appearance", "dark")
        if self.toolbar.theme_menu.get() != mode.capitalize():          # changed by undo or pasted code
            ctk.set_appearance_mode(mode)
            self.toolbar.theme_menu.set(mode.capitalize())
        self.canvas_panel.sync()
        self.selected_id = self.canvas_panel.selected_id
        self.code_editor.refresh_generated()
        self.code_editor.sync_custom()
        self._refresh_inspector()
        self.update_title()

    def before_selection_change(self):
        self.inspector.flush_pending()          # a half-typed value belongs to the old widget

    def on_canvas_select(self, node_id):
        self.selected_id = node_id
        self._refresh_inspector()

    def _refresh_inspector(self):
        self.inspector.show(self.model.nodes.get(self.selected_id))

    def on_zoom_changed(self, zoom, fit):
        self.toolbar.set_zoom(round(zoom * 100), fit)

    # --- unsaved changes --------------------------------------------------
    def _state(self):
        return json.dumps(project_serializer.to_dict(self.model), sort_keys=True)

    def is_dirty(self) -> bool:
        return self._state() != self._saved_state

    def update_title(self):
        name = os.path.basename(self.project_path) if self.project_path else "Untitled"
        self.title(f"{'● ' if self.is_dirty() else ''}{name} — CTk Studio")

    def _confirm_discard(self) -> bool:
        """True when it is safe to replace or close the current project."""
        self.inspector.flush_pending()
        if not self.is_dirty():
            return True
        answer = messagebox.askyesnocancel("Unsaved changes", "Save your changes first?", parent=self)
        return False if answer is None else self.cmd_save() if answer else True

    # --- keyboard shortcuts ----------------------------------------------
    def _typing(self) -> bool:
        """True while a text field or the code editor has the keyboard."""
        w = self.focus_get()
        return w is not None and w.winfo_class() in ("Entry", "Text")

    def _bind_shortcuts(self):
        def design(fn):                         # must not fire while the user is typing
            return lambda e: None if self._typing() else (fn(), "break")[1]

        def always(fn):
            return lambda e: (fn(), "break")[1]

        nudge = self.canvas_panel.nudge
        for seq, fn in {
            "<Delete>": self.delete_selected, "<BackSpace>": self.delete_selected,
            "<Control-z>": self.cmd_undo, "<Control-y>": self.cmd_redo, "<Control-Shift-Z>": self.cmd_redo,
            "<Control-c>": self.copy_selected, "<Control-x>": self.cut_selected, "<Control-v>": self.paste,
            "<Control-d>": self.duplicate_selected, "<Control-a>": self.select_all,
            "<Control-g>": self.group_selected, "<Control-Shift-G>": self.ungroup_selected,
            "<Control-k>": self.save_selected_as_component,
            "<Control-equal>": lambda: self.cmd_zoom(0.1), "<Control-minus>": lambda: self.cmd_zoom(-0.1),
            "<Left>": lambda: nudge(-10, 0), "<Right>": lambda: nudge(10, 0),
            "<Up>": lambda: nudge(0, -10), "<Down>": lambda: nudge(0, 10),
            "<Control-Left>": lambda: nudge(-1, 0), "<Control-Right>": lambda: nudge(1, 0),
            "<Control-Up>": lambda: nudge(0, -1), "<Control-Down>": lambda: nudge(0, 1),
            "<KeyPress-space>": lambda: self._set_space(True),
        }.items():
            self.bind(seq, design(fn))
        for seq, fn in {
            "<Control-s>": self.cmd_save, "<Control-Shift-S>": lambda: self.cmd_save(save_as=True),
            "<Control-o>": self.cmd_open, "<Control-n>": self.cmd_new,
            "<F5>": self.cmd_preview, "<Shift-F5>": self.cmd_stop,
            "<Control-Key-0>": self.cmd_zoom_fit, "<Control-Key-1>": lambda: self.canvas_panel.set_zoom(1.0),
            "<Control-b>": lambda: self.toggle_panel("library"),
            "<Control-i>": lambda: self.toggle_panel("inspector"),
            "<Control-j>": lambda: self.toggle_panel("editor"),
            "<Control-m>": self.toggle_editor_maximized,
            "<F11>": self.toggle_fullscreen,
        }.items():
            self.bind(seq, always(fn))
        self.bind("<KeyRelease-space>", lambda e: self._set_space(False))
        self.bind("<Escape>", lambda e: self._escape())
        self.bind_all("<B1-Motion>", self._global_motion, add="+")
        self.bind_all("<ButtonRelease-1>", self._global_release, add="+")

    def _set_space(self, down):
        if down != self.canvas_panel.space_down:
            self.canvas_panel.space_down = down
            self.canvas_panel.canvas.configure(cursor="fleur" if down else "")

    def _escape(self):
        if self.attributes("-fullscreen"):
            self.toggle_fullscreen(False)
        elif not self._typing():
            self.canvas_panel.select(None)

    def show_context_menu(self, x, y):
        menu = tk.Menu(self, tearoff=0, bg=T.BG_ELEV, fg=T.TEXT, activebackground=T.ACCENT,
                       activeforeground=T.TEXT, disabledforeground=T.TEXT_FAINT, bd=0)
        some = "normal" if self.canvas_panel.selected_ids else "disabled"
        many = "normal" if len(self.canvas_panel.selected_ids) > 1 else "disabled"
        node = self.model.nodes.get(self.selected_id)
        is_group = "normal" if node and node.type == "Frame" and node.children else "disabled"
        paste = "normal" if self._clipboard else "disabled"
        for label, key, fn, state in (
                ("Cut", "Ctrl+X", self.cut_selected, some),
                ("Copy", "Ctrl+C", self.copy_selected, some),
                ("Paste", "Ctrl+V", self.paste, paste),
                ("Duplicate", "Ctrl+D", self.duplicate_selected, some),
                ("Delete", "Del", self.delete_selected, some),
                ("Group", "Ctrl+G", self.group_selected, many),
                ("Ungroup", "Ctrl+Shift+G", self.ungroup_selected, is_group),
                ("Save as component…", "Ctrl+K", self.save_selected_as_component, some)):
            menu.add_command(label=label, accelerator=key, command=fn, state=state)
        menu.tk_popup(x, y)

    def _selection(self) -> list[str]:
        """Selected ids in stacking order, without children of selected parents."""
        ids = set(grouping.prune_covered(self.model, list(self.canvas_panel.selected_ids)))
        return [n for n in self._walk(self.model.root_id) if n in ids]

    def _walk(self, node_id):
        for child in self.model.children_of(node_id):
            yield child.id
            yield from self._walk(child.id)

    def delete_selected(self):
        ids = self._selection()
        if ids and self.history.do(CompositeCommand([RemoveCommand(self.model, i) for i in ids])):
            self.set_status(f"Deleted {len(ids)} widget(s)")

    def select_all(self):
        self.canvas_panel.select_many(self.model.get(self.model.root_id).children)

    def copy_selected(self):
        ids = self._selection()
        if ids:
            # deep copy: later edits must not change what was copied
            self._clipboard = copy.deepcopy([component_store.capture(self.model, i) for i in ids])
            self.set_status(f"Copied {len(ids)} widget(s)")

    def cut_selected(self):
        self.copy_selected()
        self.delete_selected()

    def paste(self):
        parent = self.model.root_id
        node = self.model.nodes.get(self.selected_id)
        if node:                                # into a selected container, else beside the selection
            copied = {t["root"] for t in self._clipboard}
            inside = self.model.is_container(node.id) and node.id not in copied
            parent = node.id if inside else node.parent_id
        self._insert(self._clipboard, parent)

    def duplicate_selected(self):
        ids = self._selection()
        if ids:
            self._insert([component_store.capture(self.model, i) for i in ids], self.model.get(ids[0]).parent_id)

    def _insert(self, templates, parent_id):
        """Add copies of captured subtrees, children included, as one undo step."""
        if not templates:
            return
        names, commands, roots = self._name_factory(), [], []
        tab = None
        if self.model.get(parent_id).type == "Tabview":
            tab = self.canvas_panel._widgets[parent_id].get()
        for template in templates:
            nodes, root_id = component_store.instantiate(copy.deepcopy(template), parent_id, names)
            g = nodes[0].geometry
            g["x"], g["y"] = g.get("x", 0) + 20, g.get("y", 0) + 20
            g.pop("slot", None)
            if tab:
                g["slot"] = tab
            commands.append(AddSubtreeCommand(self.model, nodes, parent_id))
            roots.append(root_id)
        if not self.history.do(CompositeCommand(commands)):
            return
        self.canvas_panel.select_many(roots)
        self.set_status(f"Added {len(roots)} cop{'y' if len(roots) == 1 else 'ies'}")

    def group_selected(self):
        ids = self._selection()
        cmd, frame = grouping.group_command(self.model, ids, self._unique_name)
        if cmd is None:
            self.set_status("Select 2+ top-level widgets to group")
            return
        if not self.history.do(cmd):
            return
        self.canvas_panel.select(frame.id)
        self.set_status("Grouped")

    def ungroup_selected(self):
        sel = self.selected_id
        if not sel:
            return
        cmd = grouping.ungroup_command(self.model, sel)
        if cmd is None:
            self.set_status("Select a group (frame) to ungroup")
            return
        if self.history.do(cmd):
            self.set_status("Ungrouped")

    # --- custom components ------------------------------------------------
    def save_selected_as_component(self):
        sel = self.selected_id
        if not sel or sel == self.model.root_id or sel not in self.model.nodes:
            self.set_status("Select a widget to save as a component")
            return
        name = simpledialog.askstring("Save component", "Component name:", parent=self)
        if not name:
            return
        template = component_store.capture(self.model, sel)
        component_store.save_component(name, template)
        if hasattr(self, "library"):
            self.library.refresh_components()
        self.set_status(f"Saved component '{name}'")

    def add_component(self, name, x=60, y=60, parent_id=None, slot=None):
        try:
            template = component_store.load_component(name)
        except Exception as e:
            self.set_status(f"Could not load component: {e}", error=True)
            return None
        parent_id = parent_id or self.model.root_id
        nodes, root_id = component_store.instantiate(template, parent_id, name_factory=self._name_factory())
        g = nodes[0].geometry
        g["x"], g["y"] = snap(x), snap(y)
        g.pop("slot", None)
        if slot:
            g["slot"] = slot
        if not self.history.do(AddSubtreeCommand(self.model, nodes, parent_id)):
            return None
        self.canvas_panel.select(root_id)
        self.set_status(f"Added component '{name}'")
        return root_id

    def set_status(self, text: str, error: bool = False):
        self.status.configure(text=text, text_color=T.DANGER if error else T.TEXT_DIM)

    # --- widget creation --------------------------------------------------
    def _unique_name(self, type_key: str) -> str:
        return self._name_factory()(type_key)

    def _name_factory(self):
        """Like ``_unique_name``, but also unique among names not added yet."""
        used = {n.name for n in self.model.nodes.values()}

        def make(type_key):
            i = 1
            while f"{type_key.lower()}_{i}" in used:
                i += 1
            used.add(f"{type_key.lower()}_{i}")
            return f"{type_key.lower()}_{i}"
        return make

    def add_widget(self, type_key, x=None, y=None, parent_id=None):
        """Add at a position, or (from the library) on the next free diagonal spot."""
        if x is None:
            taken = {(n.geometry["x"], n.geometry["y"]) for n in self.model.nodes.values()}
            x = y = 40
            while (x, y) in taken:
                x, y = x + 20, y + 20
        spec = self.registry.get_spec(type_key)
        w, h = spec["default_size"]
        node = new_node(
            type_key, self._unique_name(type_key), parent_id or self.model.root_id,
            props=dict(spec["defaults"]),
            geometry={"manager": "place", "x": int(x), "y": int(y), "width": w, "height": h},
        )
        if not self.history.do(AddCommand(self.model, node, node.parent_id)):
            return None
        self.canvas_panel.select(node.id)
        self.set_status(f"Added {type_key}")
        return node

    def _library_add(self, token):
        if token.startswith("@component:"):
            self.add_component(token.split(":", 1)[1])
        else:
            self.add_widget(token)

    def _on_palette_drag(self, type_key, event):
        self._pending_drop = type_key
        label = type_key.split(":", 1)[1] if type_key.startswith("@component:") else type_key
        self._make_ghost(label)

    def _make_ghost(self, text):
        self._destroy_ghost()
        g = tk.Toplevel(self)
        g.overrideredirect(True)
        try:
            g.attributes("-alpha", 0.9)
        except Exception:
            pass
        tk.Label(g, text=f"  {text}  ", bg=T.ACCENT, fg="white",
                 font=(T.FONT_FAMILY, 10)).pack()
        self._ghost = g
        self._move_ghost()

    def _move_ghost(self):
        if self._ghost is not None:
            x = self.winfo_pointerx() + 12
            y = self.winfo_pointery() + 14
            try:
                self._ghost.geometry(f"+{x}+{y}")
            except Exception:
                pass

    def _destroy_ghost(self):
        if self._ghost is not None:
            try:
                self._ghost.destroy()
            except Exception:
                pass
            self._ghost = None

    def _global_motion(self, event):
        if self._pending_drop:
            self._move_ghost()

    def _global_release(self, event):
        if not self._pending_drop:
            return
        type_key = self._pending_drop
        self._pending_drop = None
        self._destroy_ghost()
        pos = self.canvas_panel.pointer_over_canvas()
        if pos is not None:
            self.canvas_panel.drop(type_key, pos[0], pos[1])

    # --- toolbar commands -------------------------------------------------
    def cmd_new(self):
        if self._confirm_discard():
            self._load_model(ProjectModel())
            self.set_status("New project")

    def _load_model(self, model: ProjectModel, path=None, saved=True):
        self.canvas_panel.select(None)
        self.model = model
        self.history = HistoryManager(model, self._program_is_read, self._update_program)
        self.project_path = path
        self._saved_state = self._state() if saved else None
        mode = model.settings.get("appearance", "dark")
        ctk.set_appearance_mode(mode)
        self.toolbar.theme_menu.set(mode.capitalize())
        model.subscribe(self._on_model_changed)
        self.code_editor.load_project()
        self.canvas_panel.fit(render=False)     # pick the zoom first, so it renders once
        self._on_model_changed()

    def cmd_open(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(filetypes=[("VCTS project", "*.vcts.json"), ("All", "*.*")])
        if not path:
            return
        try:
            model = project_serializer.load(path)
            unknown = {n.type for n in model.nodes.values() if n.type != "Window" and not self.registry.has(n.type)}
            if unknown:
                raise project_serializer.ProjectLoadError(f"Unknown widget types: {', '.join(sorted(unknown))}")
        except (project_serializer.ProjectLoadError, OSError, UnicodeDecodeError) as e:
            messagebox.showerror("Open failed", str(e))
            self.set_status(f"Open failed: {e}", error=True)
            return
        self._load_model(model, path)
        self.set_status(f"Opened {os.path.basename(path)}")

    def cmd_save(self, save_as=False) -> bool:
        self.inspector.flush_pending()
        path = None if save_as else self.project_path
        path = path or filedialog.asksaveasfilename(
            defaultextension=".vcts.json", filetypes=[("VCTS project", "*.vcts.json")])
        if not path:
            return False
        try:
            project_serializer.save(self.model, path)
        except OSError as e:
            messagebox.showerror("Save failed", str(e))
            return False
        self.project_path, self._saved_state = path, self._state()
        self.update_title()
        self.set_status(f"Saved {os.path.basename(path)}")
        return True

    def cmd_import_py(self):
        if not self._confirm_discard():
            return
        path = filedialog.askopenfilename(filetypes=[("Python", "*.py"), ("All", "*.*")])
        if not path:
            return
        try:
            code = open(path, encoding="utf-8").read()
            model = ProjectModel()
            keep = source_sync.can_keep(code)                   # nothing here executes the file
            plan = code_sync.extract(code, self.registry)
            if keep and plan.own_window:
                plan = source_sync.load(model, code, self.registry)
            else:
                plan.apply_to(model)
        except SyntaxError as e:
            messagebox.showerror("Import failed", f"Could not parse the file:\n{e}")
            self.set_status("Import failed: syntax error", error=True)
            return
        except Exception as e:
            messagebox.showerror("Import failed", str(e))
            return
        self._load_model(model, saved=False)
        self.set_status(f"Imported {len(plan.nodes)} widget(s). Your code is kept in Custom Code.")
        self._report_code_widgets(plan)

    def move_code_to_design(self):
        """Turn widgets written in the Custom Code tab into design widgets (one undo step)."""
        self.inspector.flush_pending()
        model, code = self.model, self.model.custom_code
        existing = {n.name for n in model.nodes.values() if n.id != model.root_id}
        try:
            own_window = code_sync.extract(code, self.registry).own_window
            replace = False
            if own_window and existing:
                replace = messagebox.askyesnocancel(
                    "Move to the design", "This code is a complete app, and your design already has widgets.\n\n"
                    "Yes: replace the current design\nNo: keep it and add the new widgets\n\nYou can undo this.", parent=self)
                if replace is None:
                    return
            if own_window and (replace or not existing) and source_sync.can_keep(code):
                program = source_sync.with_start(code)          # kept whole; the design is a view of it
                source_sync.read(program, self.registry)
                self._show_program(program)
                return
            plan = code_sync.extract(code, self.registry, () if replace else existing)
        except code_sync.CodeSyncError as e:
            self._show_code_problem(e.line, e.message)
            return
        except SyntaxError as e:
            self._show_code_problem(e.lineno or 1, e.msg)
            return

        def change():
            if replace:
                for child in list(model.get(model.root_id).children):
                    model.remove(child)
                model.get(model.root_id).geometry.pop("weights", None)
            plan.apply_to(model, window=own_window and (replace or not existing))
        self.history.do(MoveCodeCommand(model, change))
        self.canvas_panel.canvas.focus_set()    # so Ctrl+Z undoes this, not typing
        self.set_status(f"Moved {len(plan.nodes)} widget(s) to the design. Your other code is in Custom Code.")
        self._report_code_widgets(plan)

    # --- imported programs (see source_sync) -------------------------------
    def _show_program(self, code):
        """Make the design show ``code``, as one undo step."""
        plans = []
        self.history.do(MoveCodeCommand(self.model, lambda: plans.append(
            source_sync.load(self.model, code, self.registry, start=False))), check=False)
        self.canvas_panel.canvas.focus_set()
        self.set_status(f"The design shows {len(plans[0].nodes)} widget(s) of your program. Your code is kept.")
        self._report_code_widgets(plans[0])

    def _update_program(self) -> bool:
        """Write a design change into the program; False, with the reason shown, if that is not safe."""
        try:
            source_sync.update(self.model, self.registry)
        except code_sync.CodeSyncError as e:
            self.set_status(f"Not changed. Line {e.line} of your code: {e.message}", error=True)
            return False
        return True

    def _program_is_read(self) -> bool:
        """The design may only change while it shows what Custom Code says."""
        self.code_editor.store_typing()
        if source_sync.is_current(self.model, self.registry):
            return True
        if self.read_typing():
            self.set_status("The design now shows your latest code. Please repeat the change.")
        return False

    def read_typing(self) -> bool:
        """Show a program that was edited as text in the design; False if it cannot be read yet."""
        model, code = self.model, self.model.custom_code
        if source_sync.is_current(model, self.registry):
            return True
        try:
            source_sync.read(code, self.registry)
        except (SyntaxError, code_sync.CodeSyncError) as e:
            line, why = (e.line, e.message) if isinstance(e, code_sync.CodeSyncError) else (e.lineno or 1, e.msg)
            self.set_status(f"The design waits for your code. Line {line}: {why}", error=True)
            return False
        return self.history.do(MoveCodeCommand(
            model, lambda: source_sync.load(model, code, self.registry, start=False)), check=False)

    def code_problems(self, code):
        return code_sync.problems(code, program=self.model.source is not None)

    def _report_code_widgets(self, plan):
        if plan.notes:
            messagebox.showinfo("Some parts stay in your code", "These still run in the preview and the exported app, "
                                "but the canvas does not show them (line numbers of the original code):\n\n"
                                + "\n".join(f"Line {line}: {why}" for line, why in plan.notes[:20])
                                + ("\n…" if len(plan.notes) > 20 else ""), parent=self)

    def _show_code_problem(self, line, message):
        if "editor" in self._hidden:
            self.toggle_panel("editor")
        self.code_editor.goto_line(line, error=True)
        self.set_status(f"Custom Code, line {line}: {message}", error=True)

    def _code_is_ready(self) -> bool:
        """False, with the line shown, if the custom code cannot work in the app."""
        self.code_editor.store_typing()
        found = self.code_problems(self.model.custom_code)
        if found:
            self._show_code_problem(*found[0])
        return not found

    def cmd_undo(self):
        self.history.undo()
        self.set_status("Undo")

    def cmd_redo(self):
        self.history.redo()
        self.set_status("Redo")

    # --- preview ----------------------------------------------------------
    def cmd_preview(self):
        self.inspector.flush_pending()
        if not self._code_is_ready():
            return
        if not self.export_dir:
            self.export_dir = tempfile.mkdtemp(prefix="vcts_preview_")
        # throwaway folder: the model's custom code is canonical, so rewrite app.py
        code_generator.export_project(self.model, self.registry, self.export_dir, overwrite_app=True)
        self._preview_errors = []
        self.code_editor.clear_output(code_generator.generate_app_with_map(self.model)[1])
        self.code_editor.append_output([("note", "Preview started\n")])
        self.preview.start(self.export_dir)
        self.set_status("Preview running…")
        if self._preview_job:
            self.after_cancel(self._preview_job)
        self._preview_job = self.after(150, self._poll_preview)

    def _poll_preview(self):
        self._preview_job = None
        done = self.preview.is_drained()        # checked first, so nothing printed last is missed
        chunks = self.preview.poll_output()
        errors = [text for kind, text in chunks if kind == "err"]
        if chunks:
            self.code_editor.append_output(chunks)
        if errors:
            if not self._preview_errors:        # bring the first error into view
                self.code_editor._set_mode("output")
                if "editor" in self._hidden:
                    self.toggle_panel("editor")
            self._preview_errors += errors
            self.set_status("Preview error — " + self._preview_errors[-1].strip()[:140], error=True)
        if not done:
            self._preview_job = self.after(150, self._poll_preview)
            return
        self.code_editor.append_output([("note", "Preview ended\n")])
        if not self._preview_errors:
            self.set_status("Preview ended")

    def cmd_stop(self):
        self.preview.stop()
        self.set_status("Preview stopped")

    # --- export -----------------------------------------------------------
    def cmd_export_project(self):
        self.inspector.flush_pending()
        d = filedialog.askdirectory(title="Export project to folder")
        if not d:
            return
        app_path = os.path.join(d, "app.py")
        try:
            existing = self._read(app_path)
            if self.model.source is not None:           # app.py is the whole program
                if not self._code_is_ready() or existing not in (None, self.model.custom_code) and not messagebox.askyesno(
                        "Replace app.py?", f"{app_path}\nalready exists. Replace it with your program from the studio?",
                        parent=self):
                    return
                code_generator.export_project(self.model, self.registry, d, overwrite_app=True)
                self.set_status(f"Exported to {d}")
                return
            if not existing and not self._code_is_ready():      # an existing app.py keeps its own code
                return
            code_generator.export_project(self.model, self.registry, d, existing_app=existing)
        except OSError as e:
            messagebox.showerror("Export failed", str(e))
            return
        if existing:
            self._report_kept_file(app_path, existing)
        self.set_status(f"Exported to {d}" + (" (your existing app.py was kept)" if existing else ""))

    def cmd_export_single(self):
        self.inspector.flush_pending()
        path = filedialog.asksaveasfilename(defaultextension=".py", filetypes=[("Python", "*.py")])
        if not path:
            return
        try:
            existing = self._read(path) if self.model.source is None else None
            if not existing and not self._code_is_ready():
                return
            src = code_generator.generate_single_file(self.model, self.registry, existing)
            with open(path, "w", encoding="utf-8") as f:
                f.write(src)
        except code_generator.GeneratedRegionError as e:
            messagebox.showerror("Export aborted — your code was NOT overwritten", str(e))
            self.set_status("Export aborted: generated-region markers missing", error=True)
            return
        except OSError as e:
            messagebox.showerror("Export failed", str(e))
            return
        if existing:
            self._report_kept_file(path, existing)
        self.set_status(f"Exported {os.path.basename(path)}")

    @staticmethod
    def _read(path):
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as f:
            return f.read()

    def _report_kept_file(self, path, existing):
        """Re-exporting keeps the user's file, so new handlers must be added by hand."""
        missing = code_generator.missing_handlers(self.model, existing)
        if missing:
            messagebox.showwarning(
                "Add these methods", f"Your code in {os.path.basename(path)} was kept, but the design now uses "
                "handlers it does not have. The app will not start until you add them:\n\n"
                + "\n".join(f"def {n}(self):" for n in missing))

    # --- view -------------------------------------------------------------
    def cmd_theme(self, value: str):
        """The designed app's appearance (the studio itself is always dark)."""
        old = self.model.settings.get("appearance", "dark")
        ready = self._program_is_read()
        self.model.settings["appearance"] = value.lower()
        if not ready or not self._update_program():
            self.model.settings["appearance"] = old
            self.toolbar.theme_menu.set(old.capitalize())
            return
        ctk.set_appearance_mode(value.lower())
        self.toolbar.theme_menu.set(value)
        self.model._notify()
        self.set_status(f"App theme: {value}")

    def cmd_zoom(self, step):
        self.canvas_panel.set_zoom(round(self.canvas_panel.zoom * 10 + step * 10) / 10)

    def cmd_zoom_fit(self):
        self.canvas_panel.fit()

    def _on_close(self):
        if not self._confirm_discard():
            return
        self.preview.stop()
        if self.export_dir:
            shutil.rmtree(self.export_dir, ignore_errors=True)
        self.destroy()
