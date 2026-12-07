"""Right sidebar: the dynamic properties inspector.

Shows editable fields for the selected widget, built from its registry
``prop_schema`` plus a Layout section (name + x/y/width/height). Every edit is
committed through the history manager, so changes update the canvas live and
are undoable. The panel rebuilds its fields only when the *selection* changes;
edits to the current widget just refresh field values, so typing never loses
focus.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import colorchooser

import customtkinter as ctk

from visual_customtkinter_studio import theme as T


class _Edit:
    """Generic undoable edit: a setter plus old/new values."""

    def __init__(self, setter, old, new):
        self._setter = setter
        self.old = old
        self.new = new

    def apply(self):
        self._setter(self.new)

    def revert(self):
        self._setter(self.old)


class PropertiesPanel(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=T.RADIUS,
                         border_width=1, border_color=T.BORDER, width=288)
        self.grid_propagate(False)
        self.app = app
        self._node = None
        self._current_id = None
        self._value_widgets: dict[str, object] = {}

        ctk.CTkLabel(self, text="  PROPERTIES", anchor="w", text_color=T.TEXT_DIM,
                     font=(T.FONT_FAMILY, 11, "bold")).pack(fill="x", pady=(T.PAD, T.PAD_S), padx=T.PAD)
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.body.pack(fill="both", expand=True, padx=T.PAD_S, pady=(0, T.PAD))
        self._show_empty()

    # --- public ----------------------------------------------------------
    def show(self, node):
        if node is None:
            self._node = None
            self._current_id = None
            self._show_empty()
            return
        if node.id == self._current_id:
            self._node = node
            self._refresh_values()
            return
        self._node = node
        self._current_id = node.id
        self._build_fields()

    # --- empty state -----------------------------------------------------
    def _clear(self):
        for w in self.body.winfo_children():
            w.destroy()
        self._value_widgets.clear()

    def _show_empty(self):
        self._clear()
        ctk.CTkLabel(self.body, text="Select a widget\nto edit its properties",
                     text_color=T.TEXT_FAINT, font=(T.FONT_FAMILY, 12)).pack(pady=24)

    # --- field building --------------------------------------------------
    def _section(self, title):
        ctk.CTkLabel(self.body, text=title.upper(), anchor="w", text_color=T.TEXT_FAINT,
                     font=(T.FONT_FAMILY, 10, "bold")).pack(fill="x", pady=(T.PAD, 2), padx=2)

    def _row(self, label):
        row = ctk.CTkFrame(self.body, fg_color="transparent")
        row.pack(fill="x", pady=2, padx=2)
        ctk.CTkLabel(row, text=label, anchor="w", width=104, text_color=T.TEXT_DIM,
                     font=(T.FONT_FAMILY, 11)).pack(side="left")
        return row

    def _build_fields(self):
        self._clear()
        node = self._node
        spec = self.app.registry.get_spec(node.type)

        ctk.CTkLabel(self.body, text=node.type, anchor="w", text_color=T.ACCENT,
                     font=(T.FONT_FAMILY, 13, "bold")).pack(fill="x", padx=2, pady=(2, 4))

        # Layout section
        self._section("Layout")
        self._text_row("Name", node.name, lambda v: self._commit_name(v), key="__name__")
        for key, lbl in [("x", "X"), ("y", "Y"), ("width", "Width"), ("height", "Height")]:
            self._int_row(lbl, node.geometry.get(key, 0),
                          lambda v, k=key: self._commit_geo(k, v), key="geo_" + key)

        # Properties section (from schema)
        self._section("Properties")
        for field in spec["prop_schema"]:
            self._schema_field(field)

    def _schema_field(self, field):
        key, label, kind = field["key"], field["label"], field["kind"]
        value = self._node.props.get(key, "")
        if kind == "bool":
            self._bool_row(label, bool(value), lambda v, k=key: self._commit_prop(k, v), key)
        elif kind == "choice":
            self._choice_row(label, str(value), field.get("choices") or [],
                             lambda v, k=key: self._commit_prop(k, v), key)
        elif kind == "color":
            self._color_row(label, str(value), lambda v, k=key: self._commit_prop(k, v), key)
        elif kind == "int":
            self._int_row(label, value if value != "" else "",
                          lambda v, k=key: self._commit_prop(k, v), key)
        else:
            self._text_row(label, str(value), lambda v, k=key: self._commit_prop(k, v), key)

    # --- field widgets ---------------------------------------------------
    def _entry(self, row):
        e = ctk.CTkEntry(row, height=28, fg_color=T.BG_ELEV, border_color=T.BORDER,
                         font=(T.FONT_FAMILY, 11))
        e.pack(side="left", fill="x", expand=True)
        return e

    def _text_row(self, label, value, commit, key):
        row = self._row(label)
        e = self._entry(row)
        e.insert(0, "" if value is None else str(value))
        e.bind("<Return>", lambda ev: commit(e.get()))
        e.bind("<FocusOut>", lambda ev: commit(e.get()))
        self._value_widgets[key] = ("entry", e)

    def _int_row(self, label, value, commit, key):
        row = self._row(label)
        e = self._entry(row)
        e.insert(0, "" if value == "" else str(value))

        def do_commit(_e=None):
            raw = e.get().strip()
            if raw == "":
                return
            try:
                commit(int(float(raw)))
            except ValueError:
                e.delete(0, "end")
                cur = self._current_int(key)
                e.insert(0, str(cur))

        e.bind("<Return>", do_commit)
        e.bind("<FocusOut>", do_commit)
        self._value_widgets[key] = ("entry", e)

    def _bool_row(self, label, value, commit, key):
        row = self._row(label)
        sw = ctk.CTkSwitch(row, text="", width=40, command=lambda: commit(bool(sw.get())))
        if value:
            sw.select()
        sw.pack(side="left")
        self._value_widgets[key] = ("switch", sw)

    def _choice_row(self, label, value, choices, commit, key):
        row = self._row(label)
        choices = choices or [value or ""]
        om = ctk.CTkOptionMenu(row, values=[str(c) for c in choices], height=28,
                               fg_color=T.BG_ELEV, button_color=T.BORDER,
                               font=(T.FONT_FAMILY, 11), command=lambda v: commit(v))
        if value in [str(c) for c in choices]:
            om.set(value)
        om.pack(side="left", fill="x", expand=True)
        self._value_widgets[key] = ("option", om)

    def _color_row(self, label, value, commit, key):
        row = self._row(label)
        e = self._entry(row)
        e.insert(0, "" if value is None else str(value))
        swatch = tk.Label(row, width=2, bg=self._safe_color(value), relief="solid", bd=1)
        swatch.pack(side="right", padx=(4, 0))

        def pick():
            init = e.get() or "#3b82f6"
            rgb, hexv = colorchooser.askcolor(color=self._safe_color(init), parent=self)
            if hexv:
                e.delete(0, "end")
                e.insert(0, hexv)
                swatch.configure(bg=hexv)
                commit(hexv)

        swatch.bind("<Button-1>", lambda ev: pick())
        e.bind("<Return>", lambda ev: commit(e.get()))
        e.bind("<FocusOut>", lambda ev: commit(e.get()))
        self._value_widgets[key] = ("color", (e, swatch))

    def _safe_color(self, value):
        value = (value or "").strip()
        if value.startswith("#") and len(value) in (4, 7):
            return value
        return T.BG_ELEV

    # --- refresh (no rebuild) --------------------------------------------
    def _current_int(self, key):
        node = self._node
        if key.startswith("geo_"):
            return node.geometry.get(key[4:], 0)
        return node.props.get(key, 0)

    def _refresh_values(self):
        node = self._node
        focused = self.focus_get()
        for key, (kind, widget) in self._value_widgets.items():
            if key == "__name__":
                val = node.name
            elif key.startswith("geo_"):
                val = node.geometry.get(key[4:], "")
            else:
                val = node.props.get(key, "")
            if kind == "entry" or kind == "color":
                entry = widget[0] if kind == "color" else widget
                if entry is focused:
                    continue
                entry.delete(0, "end")
                entry.insert(0, "" if val == "" or val is None else str(val))
                if kind == "color":
                    widget[1].configure(bg=self._safe_color(str(val)))

    # --- commits ---------------------------------------------------------
    def _commit_prop(self, key, new):
        node = self._node
        old = node.props.get(key, "")
        if old == new:
            return
        nid = node.id
        self.app.history.do(_Edit(lambda v: self.app.model.set_prop(nid, key, v), old, new))

    def _commit_geo(self, key, new):
        node = self._node
        old = node.geometry.get(key)
        if old == new:
            return
        nid = node.id

        def setter(v):
            self.app.model.get(nid).geometry[key] = v
            self.app.model._notify()

        self.app.history.do(_Edit(setter, old, new))

    def _commit_name(self, new):
        node = self._node
        new = (new or "").strip()
        old = node.name
        if not new or old == new:
            return
        nid = node.id

        def setter(v):
            self.app.model.get(nid).name = v
            self.app.model._notify()

        self.app.history.do(_Edit(setter, old, new))
