"""The Visual CustomTkinter Studio IDE shell.

Owns the single source of truth (ProjectModel), the history manager, the
widget registry, and the preview engine, and wires the five panes together:
toolbar (top), widget library (left), design canvas (center), properties
inspector (right), and code editor (bottom). Panels observe the model and
refresh themselves on every change.
"""
from __future__ import annotations

import os
import tempfile
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog

import customtkinter as ctk

from visual_customtkinter_studio import theme as T
from visual_customtkinter_studio.core.widget_registry import build_default_registry
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.history_manager import (
    HistoryManager, AddCommand, RemoveCommand, CompositeCommand, AddSubtreeCommand,
)
from visual_customtkinter_studio.core import component_store
from visual_customtkinter_studio.designer import grouping
from visual_customtkinter_studio.designer.alignment import snap
from visual_customtkinter_studio.core.preview_engine import PreviewEngine
from visual_customtkinter_studio.core import code_generator, project_serializer, importer
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.panels.toolbar import Toolbar
from visual_customtkinter_studio.panels.widget_library import WidgetLibrary
from visual_customtkinter_studio.panels.properties_panel import PropertiesPanel
from visual_customtkinter_studio.panels.code_editor import CodeEditor
from visual_customtkinter_studio.designer.canvas import DesignCanvas


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")
        self.title("Visual CustomTkinter Studio")
        self.geometry("1360x860")
        self.minsize(1120, 700)
        self.configure(fg_color=T.BG_APP)

        self.registry = build_default_registry()
        self.model = ProjectModel()
        self.history = HistoryManager(self.model)
        self.preview = PreviewEngine()
        self.project_path: str | None = None
        self.export_dir: str | None = None
        self.selected_id: str | None = None
        self.zoom = 100
        self._pending_drop: str | None = None
        self._ghost = None
        # resizable Design/Code split
        self.DEFAULT_EDITOR_H = 220
        self.MIN_EDITOR_H = 120
        self.MIN_CANVAS_H = 220
        self.editor_height = self.DEFAULT_EDITOR_H
        self._split_y = 0

        self._build_layout()
        self._bind_shortcuts()
        self.model.subscribe(self._on_model_changed)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._on_model_changed()

    # --- layout -----------------------------------------------------------
    def _build_layout(self):
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        callbacks = {
            "new": self.cmd_new, "open": self.cmd_open, "save": self.cmd_save,
            "import": self.cmd_import_py,
            "undo": self.cmd_undo, "redo": self.cmd_redo,
            "preview": self.cmd_preview, "stop": self.cmd_stop,
            "export": self.cmd_export_single, "export_project": self.cmd_export_project,
            "theme": self.cmd_theme, "zoom_in": self.cmd_zoom_in, "zoom_out": self.cmd_zoom_out,
        }
        self.toolbar = Toolbar(self, callbacks)
        self.toolbar.grid(row=0, column=0, sticky="ew")

        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=1, column=0, sticky="nsew", padx=T.PAD, pady=(T.PAD, 0))
        main.grid_rowconfigure(0, weight=1)
        main.grid_columnconfigure(1, weight=1)

        self.library = WidgetLibrary(main, self.registry,
                                     on_begin_drag=self._on_palette_drag,
                                     on_add=self._library_add,
                                     on_save_component=self.save_selected_as_component)
        self.library.grid(row=0, column=0, sticky="nsew", padx=(0, T.PAD))

        self.canvas_panel = DesignCanvas(main, self)
        self.canvas_panel.grid(row=0, column=1, sticky="nsew")

        self.inspector = PropertiesPanel(main, self)
        self.inspector.grid(row=0, column=2, sticky="nsew", padx=(T.PAD, 0))

        # draggable splitter between the design area and the code editor
        self.splitter = ctk.CTkFrame(self, height=7, fg_color=T.BORDER, corner_radius=0)
        self.splitter.grid(row=2, column=0, sticky="ew", padx=T.PAD)
        grip = ctk.CTkLabel(self.splitter, text="⬌", text_color=T.TEXT_FAINT,
                            font=(T.FONT_FAMILY, 8))
        grip.place(relx=0.5, rely=0.5, anchor="center")
        for w in (self.splitter, grip):
            w.configure(cursor="sb_v_double_arrow")
            w.bind("<Button-1>", self._splitter_press)
            w.bind("<B1-Motion>", self._splitter_drag)
            w.bind("<Double-Button-1>", lambda e: self._splitter_reset())
            w.bind("<Enter>", lambda e: self.splitter.configure(fg_color=T.ACCENT))
            w.bind("<Leave>", lambda e: self.splitter.configure(fg_color=T.BORDER))

        self.code_editor = CodeEditor(self, self)
        self.code_editor.configure(height=self.editor_height)
        self.code_editor.grid(row=3, column=0, sticky="nsew", padx=T.PAD, pady=(T.PAD_S, T.PAD_S))

        self.status = ctk.CTkLabel(self, text="Ready", anchor="w",
                                   text_color=T.TEXT_DIM, font=(T.FONT_FAMILY, 11))
        self.status.grid(row=4, column=0, sticky="ew", padx=T.PAD, pady=(0, 6))

        self.bind("<Configure>", self._on_window_configure, add="+")

    # --- design/code splitter -------------------------------------------
    def _splitter_press(self, event):
        self._split_y = event.y_root

    def _splitter_drag(self, event):
        dy = event.y_root - self._split_y
        self._split_y = event.y_root
        self._set_editor_height(self.editor_height - dy)   # drag up -> taller editor

    def _set_editor_height(self, h):
        total = self.winfo_height()
        if total <= 1:
            self.editor_height = max(self.MIN_EDITOR_H, int(h))
            self.code_editor.configure(height=self.editor_height)
            return
        toolbar_h = self.toolbar.winfo_height() or 52
        max_h = max(self.MIN_EDITOR_H, total - toolbar_h - 7 - 34 - self.MIN_CANVAS_H)
        self.editor_height = max(self.MIN_EDITOR_H, min(int(h), max_h))
        self.code_editor.configure(height=self.editor_height)

    def _splitter_reset(self):
        self._set_editor_height(self.DEFAULT_EDITOR_H)
        self.set_status("Panel split reset")

    def _on_window_configure(self, event):
        if event.widget is self:
            # keep the editor within bounds as the window resizes (position preserved)
            self._set_editor_height(self.editor_height)

    def _panel(self, master, **kw):
        opts = dict(fg_color=T.BG_PANEL, corner_radius=T.RADIUS,
                    border_width=1, border_color=T.BORDER)
        opts.update(kw)
        return ctk.CTkFrame(master, **opts)

    def _build_center_placeholder(self, master):
        f = self._panel(master, fg_color=T.BG_CANVAS)
        ctk.CTkLabel(f, text="Design canvas\n(enabled in the next build step)",
                     text_color=T.TEXT_FAINT, font=(T.FONT_FAMILY, 14)).place(relx=0.5, rely=0.5, anchor="center")
        return f

    def _build_inspector_placeholder(self, master):
        f = self._panel(master, width=280)
        f.grid_propagate(False)
        ctk.CTkLabel(f, text="  PROPERTIES", anchor="w", text_color=T.TEXT_DIM,
                     font=(T.FONT_FAMILY, 11, "bold")).pack(fill="x", pady=(T.PAD, T.PAD_S), padx=T.PAD)
        ctk.CTkLabel(f, text="Select a widget", text_color=T.TEXT_FAINT,
                     font=(T.FONT_FAMILY, 12)).pack(pady=20)
        return f

    def _build_editor_placeholder(self, master):
        f = self._panel(master, height=200)
        f.grid_propagate(False)
        ctk.CTkLabel(f, text="  CODE", anchor="w", text_color=T.TEXT_DIM,
                     font=(T.FONT_FAMILY, 11, "bold")).pack(fill="x", pady=(T.PAD, T.PAD_S), padx=T.PAD)
        return f

    # --- model refresh ----------------------------------------------------
    def _on_model_changed(self):
        self.toolbar.set_undo_redo(self.history.can_undo(), self.history.can_redo())
        if hasattr(self, "canvas_panel"):
            self.canvas_panel.rebuild()
        if hasattr(self, "code_editor"):
            self.code_editor.refresh_generated()
        self._refresh_inspector()

    def on_canvas_select(self, node_id):
        self.selected_id = node_id
        self._refresh_inspector()

    def _refresh_inspector(self):
        if not hasattr(self, "inspector"):
            return
        node = self.model.get(self.selected_id) if self.selected_id in self.model.nodes else None
        self.inspector.show(node)

    # --- keyboard shortcuts ----------------------------------------------
    def _bind_shortcuts(self):
        self.bind("<Delete>", lambda e: self.delete_selected())
        self.bind("<BackSpace>", lambda e: self.delete_selected())
        self.bind("<Control-z>", lambda e: self.cmd_undo())
        self.bind("<Control-y>", lambda e: self.cmd_redo())
        self.bind("<Control-d>", lambda e: self.duplicate_selected())
        self.bind("<Control-s>", lambda e: self.cmd_save())
        self.bind("<Control-g>", lambda e: self.group_selected())
        self.bind("<Control-G>", lambda e: self.ungroup_selected())      # Ctrl+Shift+G
        self.bind("<Control-Shift-G>", lambda e: self.ungroup_selected())
        self.bind("<Control-k>", lambda e: self.save_selected_as_component())
        self.bind_all("<B1-Motion>", self._global_motion, add="+")
        self.bind_all("<ButtonRelease-1>", self._global_release, add="+")

    def delete_selected(self):
        ids = [i for i in getattr(self.canvas_panel, "selected_ids", set())
               if i in self.model.nodes and i != self.model.root_id]
        if not ids and self.selected_id and self.selected_id in self.model.nodes:
            ids = [self.selected_id]
        # drop any node whose ancestor is also selected — removing the ancestor
        # already removes the whole subtree (else RemoveCommand hits a KeyError)
        ids = grouping.prune_covered(self.model, ids)
        ids = [i for i in ids if i != self.model.root_id]
        if not ids:
            return
        cmds = [RemoveCommand(self.model, i) for i in ids]
        self.history.do(cmds[0] if len(cmds) == 1 else CompositeCommand(cmds))
        self.selected_id = None
        self.canvas_panel.selected_ids = set()
        self.set_status(f"Deleted {len(ids)} widget(s)")

    def group_selected(self):
        ids = list(getattr(self.canvas_panel, "selected_ids", set()))
        cmd, frame = grouping.group_command(self.model, ids, self._unique_name)
        if cmd is None:
            self.set_status("Select 2+ top-level widgets to group")
            return
        self.history.do(cmd)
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
        self.history.do(cmd)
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

    def add_component(self, name, x=60, y=60, parent_id=None):
        try:
            template = component_store.load_component(name)
        except Exception as e:
            self.set_status(f"Could not load component: {e}", error=True)
            return None
        parent_id = parent_id or self.model.root_id
        nodes, root_id = component_store.instantiate(template, parent_id, name_factory=self._unique_name)
        nodes[0].geometry["x"] = snap(x)
        nodes[0].geometry["y"] = snap(y)
        self.history.do(AddSubtreeCommand(self.model, nodes, parent_id))
        self.canvas_panel.select(root_id)
        self.set_status(f"Added component '{name}'")
        return root_id

    def duplicate_selected(self):
        sel = self.selected_id
        if not sel or sel == self.model.root_id or sel not in self.model.nodes:
            return
        src = self.model.get(sel)
        geo = dict(src.geometry)
        geo["x"] = geo.get("x", 0) + 12
        geo["y"] = geo.get("y", 0) + 12
        node = new_node(src.type, self._unique_name(src.type), src.parent_id,
                        props=dict(src.props), geometry=geo)
        self.history.do(AddCommand(self.model, node, src.parent_id))
        self.canvas_panel.select(node.id)
        self.set_status("Duplicated widget")

    def set_status(self, text: str, error: bool = False):
        self.status.configure(text=text, text_color=T.DANGER if error else T.TEXT_DIM)

    # --- widget creation --------------------------------------------------
    def _unique_name(self, type_key: str) -> str:
        base = type_key.lower()
        existing = {n.name for n in self.model.nodes.values()}
        i = 1
        name = f"{base}_{i}"
        while name in existing:
            i += 1
            name = f"{base}_{i}"
        return name

    def add_widget(self, type_key, x=40, y=40, parent_id=None):
        spec = self.registry.get_spec(type_key)
        w, h = spec["default_size"]
        node = new_node(
            type_key, self._unique_name(type_key), parent_id or self.model.root_id,
            props=dict(spec["defaults"]),
            geometry={"manager": "place", "x": int(x), "y": int(y), "width": w, "height": h},
        )
        self.history.do(AddCommand(self.model, node, node.parent_id))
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
        if not messagebox.askokcancel("New project", "Discard the current design?"):
            return
        self._load_model(ProjectModel())
        self.project_path = None
        self.set_status("New project")

    def _load_model(self, model: ProjectModel):
        self.model = model
        self.history = HistoryManager(self.model)
        self.selected_id = None
        self.model.subscribe(self._on_model_changed)
        self._on_model_changed()

    def cmd_open(self):
        path = filedialog.askopenfilename(filetypes=[("VCTS project", "*.vcts.json"), ("All", "*.*")])
        if not path:
            return
        try:
            model = project_serializer.load(path)
        except project_serializer.ProjectLoadError as e:
            messagebox.showerror("Open failed", str(e))
            self.set_status(f"Open failed: {e}", error=True)
            return
        self._load_model(model)
        self.project_path = path
        self.set_status(f"Opened {os.path.basename(path)}")

    def cmd_save(self):
        path = self.project_path or filedialog.asksaveasfilename(
            defaultextension=".vcts.json", filetypes=[("VCTS project", "*.vcts.json")])
        if not path:
            return
        project_serializer.save(self.model, path)
        self.project_path = path
        self.set_status(f"Saved {os.path.basename(path)}")

    def cmd_import_py(self):
        path = filedialog.askopenfilename(filetypes=[("Python", "*.py"), ("All", "*.*")])
        if not path:
            return
        try:
            code = open(path, encoding="utf-8").read()
            model, report = importer.import_source(code, self.registry)   # never executes the file
        except SyntaxError as e:
            messagebox.showerror("Import failed", f"Could not parse the file:\n{e}")
            self.set_status("Import failed: syntax error", error=True)
            return
        except Exception as e:
            messagebox.showerror("Import failed", str(e))
            return
        self._load_model(model)
        self.project_path = None
        messagebox.showinfo("Import report", "\n".join(report))
        self.set_status(report[0])

    def cmd_undo(self):
        self.history.undo()
        self._on_model_changed()
        self.set_status("Undo")

    def cmd_redo(self):
        self.history.redo()
        self._on_model_changed()
        self.set_status("Redo")

    def _ensure_export_dir(self) -> str:
        if not self.export_dir:
            self.export_dir = tempfile.mkdtemp(prefix="vcts_preview_")
        return self.export_dir

    def cmd_preview(self):
        d = self._ensure_export_dir()
        # preview dir is throwaway: model.custom_code is canonical, so always
        # regenerate app.py (never freeze a stale copy with old handlers)
        code_generator.export_project(self.model, self.registry, d, overwrite_app=True)
        self.preview.start(d)
        self._preview_err_nav = False
        self.set_status("Preview running…")
        self.after(400, self._poll_preview_errors)

    def _poll_preview_errors(self):
        from visual_customtkinter_studio.core.preview_engine import summarize_error
        err = self.preview.poll_errors()
        if err:
            # show the failing line + exception; don't jump the Custom Code view
            # (the line number indexes the generated app.py, not the user fragment)
            self.set_status("Preview error — " + summarize_error(err)[:140], error=True)
        if self.preview.is_running():
            self.after(500, self._poll_preview_errors)

    def cmd_stop(self):
        self.preview.stop()
        self.set_status("Preview stopped")

    def cmd_export_project(self):
        d = filedialog.askdirectory(title="Export project to folder")
        if not d:
            return
        app_path = os.path.join(d, "app.py")
        existing = open(app_path, encoding="utf-8").read() if os.path.exists(app_path) else None
        code_generator.export_project(self.model, self.registry, d, existing_app=existing)
        self.set_status(f"Exported project to {d}")

    def cmd_export_single(self):
        path = filedialog.asksaveasfilename(defaultextension=".py", filetypes=[("Python", "*.py")])
        if not path:
            return
        existing = open(path, encoding="utf-8").read() if os.path.exists(path) else None
        try:
            src = code_generator.generate_single_file(self.model, self.registry, existing)
        except code_generator.GeneratedRegionError as e:
            messagebox.showerror("Export aborted — your code was NOT overwritten", str(e))
            self.set_status("Export aborted: generated-region markers missing", error=True)
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(src)
        self.set_status(f"Exported {os.path.basename(path)}")

    def cmd_theme(self, value: str):
        ctk.set_appearance_mode(value.lower())
        self.model.set_settings(appearance=value.lower())
        self.set_status(f"Theme: {value}")

    def cmd_zoom_in(self):
        self.zoom = min(300, self.zoom + 10)
        self.toolbar.set_zoom(self.zoom)
        self._apply_zoom()

    def cmd_zoom_out(self):
        self.zoom = max(30, self.zoom - 10)
        self.toolbar.set_zoom(self.zoom)
        self._apply_zoom()

    def _apply_zoom(self):
        if hasattr(self, "canvas_panel"):
            self.canvas_panel.set_scale(self.zoom / 100.0)

    def _on_close(self):
        try:
            self.preview.stop()
        finally:
            self.destroy()
