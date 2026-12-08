"""Right sidebar: the properties inspector.

Shows the selected widget's fields, or the app window's when nothing is
selected. One form is built per widget type and then reused, so changing the
selection only refreshes values. Every edit is validated, then committed
through the history manager.
"""
from __future__ import annotations

import keyword
import tkinter as tk
from tkinter import colorchooser

import customtkinter as ctk

from visual_customtkinter_studio import theme as T
from visual_customtkinter_studio.designer.canvas import _GeoEdit

_WINDOW = "Window"
_GEO = {"x": "X", "y": "Y", "width": "Width", "height": "Height"}


class _Edit:
    """Generic undoable edit: a setter plus old/new values."""

    def __init__(self, setter, old, new):
        self._setter, self.old, self.new = setter, old, new

    def apply(self):
        self._setter(self.new)

    def revert(self):
        self._setter(self.old)


class PropertiesPanel(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=0)
        self.app = app
        self._node = None                       # None: the app window
        self._type = None
        self._forms: dict[str, ctk.CTkFrame] = {}
        self._fields: dict[str, dict] = {}      # type -> {key: field}
        self._value_widgets: dict[str, dict] = {}

        ctk.CTkLabel(self, text="PROPERTIES", height=22, anchor="w", text_color=T.TEXT_DIM,
                     font=(T.FONT_FAMILY, 11, "bold")).pack(fill="x", pady=(3, 2), padx=T.PAD + 4)
        self.title = ctk.CTkLabel(self, text="", height=22, anchor="w", text_color=T.ACCENT,
                                  font=(T.FONT_FAMILY, 13, "bold"))
        self.title.pack(fill="x", padx=T.PAD + 4)
        self.body = ctk.CTkScrollableFrame(self, fg_color="transparent", corner_radius=0)
        self.body.pack(fill="both", expand=True, padx=(T.PAD_S, 0), pady=(0, 2))

    # --- public ----------------------------------------------------------
    def show(self, node):
        self._node = node
        kind = node.type if node else _WINDOW
        if kind != self._type:
            if self._type:
                self._forms[self._type].pack_forget()
            self._type = kind
            if kind not in self._forms:
                self._build_form(kind)
            self._forms[kind].pack(fill="x")
            self.body._parent_canvas.yview_moveto(0)
            self._value_widgets = self._fields[kind]
        count = len(self.app.canvas_panel.selected_ids)
        self.title.configure(text="App window" if node is None else
                             f"{kind}  ({count} selected)" if count > 1 else kind)
        for field in self._value_widgets.values():
            if not field["editing"]():
                field["set"](self._value(field))

    def flush_pending(self):
        """Commit a value that is still being typed (focus has not left yet)."""
        for field in self._value_widgets.values():
            if field["editing"]():
                field["commit"]()

    # --- reading and writing values --------------------------------------
    def _value(self, field):
        where, key = field["where"], field["key"]
        if where == "settings":
            return self.app.model.settings.get(key, "")
        if where == "name":
            return self._node.name
        if where == "geo":                      # what is on screen, if the layout decides it
            canvas, node = self.app.canvas_panel, self._node
            by_layout = canvas.is_managed(node) if key in "xy" else canvas.is_stretched(node) or not node.geometry[key]
            if by_layout and node.id in canvas._widgets:
                return canvas.absolute_geometry(node)[key]
        return (self._node.geometry if where == "geo" else self._node.props).get(key, "")

    def _commit(self, field, new):
        old = self._value(field)
        if new == old or (new == "" and old is None):
            return
        model, where, key = self.app.model, field["where"], field["key"]
        nid = self._node.id if self._node else None
        canvas = self.app.canvas_panel
        if where == "geo":
            node = self._node
            by_layout = canvas.is_managed(node) if key in "xy" else canvas.is_stretched(node)
            # pack/grid would ignore the number: keep the widget where it is and apply it there
            geometry = canvas.absolute_geometry(node) if by_layout else node.geometry
            self.app.history.do(_GeoEdit(model, nid, node.geometry, {**geometry, key: new}))
            return

        def setter(v):
            if where == "settings":
                model.set_settings(**{key: v})
                return
            node = model.get(nid)
            if where == "name":
                node.name = v
            elif v == "":
                node.props.pop(key, None)       # empty means "use the CTk default"
            else:
                node.props[key] = v
            model._notify()

        self.app.history.do(_Edit(setter, old, new))

    def _commit_text(self, field, raw):
        """Validate what was typed; on a problem, explain it and restore the value."""
        try:
            value = self._parse(field, raw)
        except ValueError as problem:
            self.app.set_status(f"{field['label']}: {problem}", error=True)
            field["set"](self._value(field))
            return
        self._commit(field, value)

    def _parse(self, field, raw):
        kind, where = field["kind"], field["where"]
        if where == "name":
            return self._check_name(raw.strip())
        if kind == "int":
            raw = raw.strip()
            if raw == "" and where == "props":
                return ""
            try:
                value = int(float(raw))
            except ValueError:
                raise ValueError("enter a whole number") from None
            if field["key"] in ("width", "height") and value < 1 or where == "settings" and value < 100:
                raise ValueError("that is too small")
            if value < 0 and where == "props" and field["key"] not in ("from_", "to"):
                raise ValueError("cannot be negative")
            return value
        if kind == "color" and raw.strip():
            raw = raw.strip()
            if raw == "transparent" and field["key"] == "fg_color":
                return raw
            try:
                self.winfo_rgb(raw)
            except tk.TclError:
                raise ValueError(f"“{raw}” is not a colour (try #3b82f6)") from None
            return raw
        return raw

    def _check_name(self, name):
        if name == self._node.name:
            return name
        if not name.isidentifier() or keyword.iskeyword(name):
            raise ValueError("use letters, digits and _ (it becomes self.<name>)")
        if hasattr(ctk.CTk, name) or name in ("tk", "children", "master", "setup"):
            raise ValueError(f"“{name}” is reserved by the window itself")
        if any(n.name == name for n in self.app.model.nodes.values()):
            raise ValueError(f"another widget is already called “{name}”")
        return name

    # --- building a form -------------------------------------------------
    def _build_form(self, kind):
        self._forms[kind] = self._form = ctk.CTkFrame(self.body, fg_color="transparent")
        self._fields[kind] = self._building = {}
        if kind == _WINDOW:
            self._section("Window")
            self._add("settings", "title", "Title", "text")
            self._add("settings", "width", "Width", "int")
            self._add("settings", "height", "Height", "int")
            ctk.CTkLabel(self._form, text="Select a widget to edit it.\nDrag one from the left to add it.",
                         justify="left", anchor="w", text_color=T.TEXT_DIM,
                         font=(T.FONT_FAMILY, 11)).pack(fill="x", padx=4, pady=16)
            return
        self._section("Layout")
        self._add("name", "__name__", "Name", "text")
        for key, label in _GEO.items():
            self._add("geo", key, label, "int")
        self._section("Properties")
        for f in self.app.registry.get_spec(kind)["prop_schema"]:
            self._add("props", f["key"], f["label"], f["kind"], f.get("choices"))

    def _section(self, title):
        ctk.CTkLabel(self._form, text=title.upper(), height=20, anchor="w", text_color=T.TEXT_FAINT,
                     font=(T.FONT_FAMILY, 10, "bold")).pack(fill="x", pady=(6, 1), padx=4)

    def _add(self, where, key, label, kind, choices=None):
        row = ctk.CTkFrame(self._form, fg_color="transparent")
        row.pack(fill="x", pady=1, padx=(4, 2))
        ctk.CTkLabel(row, text=label, anchor="w", width=112, height=26, text_color=T.TEXT_DIM,
                     font=(T.FONT_FAMILY, 11)).pack(side="left")
        field = {"where": where, "key": key, "label": label, "kind": kind, "editing": lambda: False}
        {"bool": self._switch, "choice": self._choice}.get(kind, self._entry)(row, field, choices)
        self._building["geo_" + key if where == "geo" else key] = field

    def _switch(self, row, field, _choices):
        sw = ctk.CTkSwitch(row, text="", width=40, height=26, command=lambda: self._commit(field, bool(sw.get())))
        sw.pack(side="left")
        field["widget"] = sw
        field["set"] = lambda v: sw.select() if v is True or str(v).lower() == "true" else sw.deselect()

    def _choice(self, row, field, choices):
        om = ctk.CTkOptionMenu(row, values=list(choices), height=26, width=60, fg_color=T.BG_ELEV, button_color=T.BORDER,
                               text_color=T.TEXT, font=(T.FONT_FAMILY, 11), command=lambda v: self._commit(field, v))
        om.pack(side="left", fill="x", expand=True)
        field["widget"] = om
        field["set"] = lambda v: om.set(v or choices[0])

    def _entry(self, row, field, _choices):
        e = ctk.CTkEntry(row, height=26, width=60, fg_color=T.BG_ELEV, border_color=T.BORDER, border_width=1,
                         text_color=T.TEXT, font=(T.FONT_FAMILY, 11))
        swatch = None
        if field["kind"] == "color":
            swatch = tk.Label(row, width=2, relief="solid", bd=1, cursor="hand2")
            swatch.pack(side="right", padx=(4, 0))
            swatch.bind("<Button-1>", lambda ev: self._pick_color(field))
        e.pack(side="left", fill="x", expand=True)

        def set_value(v):
            field["shown"] = text = "" if v is None else " / ".join(v) if isinstance(v, (list, tuple)) else str(v)
            if e.get() != text:
                e.delete(0, "end")
                e.insert(0, text)
            if swatch is not None:
                try:
                    swatch.configure(bg=text or T.BG_ELEV)
                except tk.TclError:             # "transparent"
                    swatch.configure(bg=T.BG_ELEV)

        def commit(_event=None):
            typed = e.get()
            if typed != field["shown"]:
                field["shown"] = typed          # no longer pending, whatever the outcome
                self._commit_text(field, typed)

        def cancel(_event):
            set_value(self._value(field))
            self.app.canvas_panel.canvas.focus_set()

        # text that differs from what we last showed is being typed: refreshes leave it alone
        field.update(widget=e, set=set_value, commit=commit, shown="", editing=lambda: e.get() != field["shown"])
        e.bind("<Return>", commit)
        e.bind("<FocusOut>", commit)
        e.bind("<Escape>", cancel)

    def _pick_color(self, field):
        current = str(self._value(field))
        _rgb, color = colorchooser.askcolor(color=current if current.startswith("#") else T.ACCENT, parent=self)
        if color:
            self._commit(field, color)
