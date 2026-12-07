"""The WYSIWYG design canvas (approach C).

Real CustomTkinter widgets are embedded in a ``tk.Canvas`` via
``create_window`` — so what you see is exactly what the exported app renders —
while the canvas itself owns all interaction: selection, drag-to-move,
8-handle resize, snap-to-grid, and drops from the widget library. Nested
widgets (inside a Frame) are placed within their parent widget; selection
geometry is read from the live widget, so it is correct at any nesting depth.
"""
from __future__ import annotations

import tkinter as tk

import customtkinter as ctk

from visual_customtkinter_studio import theme as T
from visual_customtkinter_studio.designer.widget_renderer import render
from visual_customtkinter_studio.designer.alignment import snap, guide_snaps
from visual_customtkinter_studio.widgets import composite
from visual_customtkinter_studio.core.history_manager import AddCommand, CompositeCommand
from visual_customtkinter_studio.core.widget_node import new_node

HANDLE = 4  # half-size of a resize handle in px
MARGIN = (40, 30)  # canvas inset where the "window" surface begins
MIN_W, MIN_H = 20, 16


class _GeoEdit:
    """Undoable full-geometry change (covers move and resize from any handle)."""

    def __init__(self, model, node_id, old: dict, new: dict):
        self.model = model
        self.node_id = node_id
        self.old = dict(old)
        self.new = dict(new)

    def _set(self, geo):
        g = self.model.get(self.node_id).geometry
        g.update(geo)
        self.model._notify()

    def apply(self):
        self._set(self.new)

    def revert(self):
        self._set(self.old)


class DesignCanvas(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=T.RADIUS,
                         border_width=1, border_color=T.BORDER)
        self.app = app
        self.scale = 1.0
        self.OX, self.OY = MARGIN
        self._widgets: dict[str, ctk.CTkBaseClass] = {}
        self._wrappers: dict[str, object] = {}
        self._items: dict[str, int] = {}
        self._parent_widget: dict[str, object] = {}
        self._drag = None
        self._resize = None
        self._marquee = None
        self._pan = None
        self.selected_id: str | None = None
        self.selected_ids: set = set()

        header = ctk.CTkLabel(self, text="  DESIGN", anchor="w", text_color=T.TEXT_DIM,
                              font=(T.FONT_FAMILY, 11, "bold"))
        header.pack(fill="x", pady=(T.PAD, 2), padx=T.PAD)

        self.canvas = tk.Canvas(self, bg=T.BG_CANVAS, highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True, padx=T.PAD_S, pady=(0, T.PAD_S))
        self.canvas.bind("<ButtonPress-1>", self._canvas_press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Configure>", lambda e: self._draw_selection())
        # middle-mouse drag pans the canvas
        self.canvas.bind("<ButtonPress-2>", self._pan_start)
        self.canvas.bind("<B2-Motion>", self._pan_move)
        self.canvas.bind("<ButtonRelease-2>", lambda e: setattr(self, "_pan", None))

    @property
    def model(self):
        return self.app.model

    # --- coordinate mapping ----------------------------------------------
    def s2c(self, x, y):
        return self.OX + x * self.scale, self.OY + y * self.scale

    # --- rebuild ----------------------------------------------------------
    def rebuild(self):
        for w in list(self._wrappers.values()) + list(self._widgets.values()):
            try:
                w.destroy()
            except Exception:
                pass
        self._widgets.clear()
        self._wrappers.clear()
        self._items.clear()
        self._parent_widget.clear()
        self.canvas.delete("all")
        self._draw_grid()
        self._draw_window_outline()
        for node in self.model.children_of(self.model.root_id):
            self._render_node(node, None)
        self.selected_ids = {i for i in self.selected_ids if i in self.model.nodes}
        if self.selected_id not in self.model.nodes:
            self.selected_id = next(iter(self.selected_ids), None)
        self._draw_selection()

    def _draw_grid(self):
        self.canvas.update_idletasks()
        w = max(self.canvas.winfo_width(), 1200)
        h = max(self.canvas.winfo_height(), 800)
        step = int(20 * self.scale)
        for x in range(self.OX, w, step):
            self.canvas.create_line(x, self.OY, x, h, fill=T.BORDER_SOFT)
        for y in range(self.OY, h, step):
            self.canvas.create_line(self.OX, y, w, y, fill=T.BORDER_SOFT)

    def _draw_window_outline(self):
        ww = self.model.settings.get("width", 900)
        wh = self.model.settings.get("height", 600)
        x0, y0 = self.s2c(0, 0)
        x1, y1 = self.s2c(ww, wh)
        self.canvas.create_rectangle(x0, y0, x1, y1, outline=T.BORDER, width=2, fill="")
        self.canvas.create_text(x0 + 2, y0 - 12, anchor="w", text=f"App window  {ww}×{wh}",
                                fill=T.TEXT_FAINT, font=(T.FONT_FAMILY, 9))

    def _render_node(self, node, parent_widget):
        g = node.geometry
        sw, sh = int(g["width"] * self.scale), int(g["height"] * self.scale)

        if parent_widget is None:
            # Embed in a wrapper frame that is a direct child of the canvas, so
            # complex CTk widgets (ScrollableFrame, Tabview) can be placed via
            # create_window even though their own widget is nested internally.
            wrapper = ctk.CTkFrame(self.canvas, fg_color="transparent")
            widget = render(node, wrapper, self.app.registry)
            self._mount_tabs(node, widget)
            widget.pack(fill="both", expand=True)
            sx, sy = self.s2c(g["x"], g["y"])
            item = self.canvas.create_window(sx, sy, anchor="nw", window=wrapper, width=sw, height=sh)
            self._items[node.id] = item
            self._wrappers[node.id] = wrapper
        else:
            widget = render(node, parent_widget, self.app.registry)
            self._mount_tabs(node, widget)
            try:
                widget.configure(width=sw, height=sh)
            except Exception:
                pass
            widget.place(x=int(g["x"] * self.scale), y=int(g["y"] * self.scale))

        self._widgets[node.id] = widget
        self._parent_widget[node.id] = parent_widget
        self._bind_widget(widget, node.id)

        self._render_children(node, widget)

    def _mount_tabs(self, node, widget):
        if node.type == "Tabview":
            for tab in composite.tab_names(node):
                try:
                    widget.add(tab)
                except Exception:
                    pass

    def _render_children(self, node, widget):
        for child in self.model.children_of(node.id):
            child_parent = widget
            if node.type == "Tabview":
                tabs = composite.tab_names(node)
                slot = child.geometry.get("slot")
                if slot not in tabs:
                    slot = tabs[0]
                try:
                    child_parent = widget.tab(slot)
                except Exception:
                    child_parent = widget
            self._render_node(child, child_parent)

    def _bind_widget(self, widget, node_id):
        # Some CTk composites (e.g. CTkTabview) override bind() to raise
        # NotImplementedError — skip those but still bind their children so the
        # widget is selectable by clicking its interior.
        try:
            widget.bind("<ButtonPress-1>", lambda e, i=node_id: self._press(i, e), add="+")
            widget.bind("<B1-Motion>", self._motion, add="+")
            widget.bind("<ButtonRelease-1>", self._release, add="+")
        except (NotImplementedError, Exception):
            pass
        try:
            children = widget.winfo_children()
        except Exception:
            children = []
        for child in children:
            self._bind_widget(child, node_id)

    # --- selection --------------------------------------------------------
    def select(self, node_id):
        self.selected_ids = set() if node_id is None else {node_id}
        self.selected_id = node_id
        self._draw_selection()
        self.app.on_canvas_select(node_id)

    def select_many(self, ids):
        self.selected_ids = set(ids)
        self.selected_id = next(iter(self.selected_ids)) if self.selected_ids else None
        self._draw_selection()
        self.app.on_canvas_select(self.selected_id)

    def toggle_select(self, node_id):
        if node_id in self.selected_ids:
            self.selected_ids.discard(node_id)
        else:
            self.selected_ids.add(node_id)
        self.selected_id = node_id if node_id in self.selected_ids else (
            next(iter(self.selected_ids)) if self.selected_ids else None)
        self._draw_selection()
        self.app.on_canvas_select(self.selected_id)

    def _canvas_press(self, event):
        # click on empty canvas: deselect and begin a marquee
        self.select(None)
        self._marquee = {"x0": event.x, "y0": event.y}

    def _box_of(self, node_id):
        w = self._widgets.get(node_id)
        if w is None:
            return None
        try:
            x = w.winfo_rootx() - self.canvas.winfo_rootx()
            y = w.winfo_rooty() - self.canvas.winfo_rooty()
            return x, y, w.winfo_width(), w.winfo_height()
        except Exception:
            return None

    def _draw_selection(self):
        self.canvas.delete("overlay")
        self.canvas.update_idletasks()
        ids = [i for i in self.selected_ids if i in self._widgets]
        if not ids:
            return
        single = len(ids) == 1
        for nid in ids:
            box = self._box_of(nid)
            if not box:
                continue
            x, y, bw, bh = box
            self.canvas.create_rectangle(x - 1, y - 1, x + bw + 1, y + bh + 1,
                                         outline=T.ACCENT, width=1, tags=("overlay",))
            if single:
                self._draw_handles(x, y, bw, bh)

    def _draw_handles(self, x, y, bw, bh):
        handles = {
            "nw": (x, y), "n": (x + bw / 2, y), "ne": (x + bw, y),
            "e": (x + bw, y + bh / 2), "se": (x + bw, y + bh),
            "s": (x + bw / 2, y + bh), "sw": (x, y + bh), "w": (x, y + bh / 2),
        }
        for pos, (hx, hy) in handles.items():
            hid = self.canvas.create_rectangle(
                hx - HANDLE, hy - HANDLE, hx + HANDLE, hy + HANDLE,
                fill=T.HANDLE_FILL, outline=T.HANDLE, width=1, tags=("overlay", "handle"))
            self.canvas.tag_bind(hid, "<ButtonPress-1>", lambda e, p=pos: self._start_resize(p, e))
            self.canvas.tag_bind(hid, "<Enter>", lambda e, p=pos: self.canvas.configure(cursor=_CURSORS.get(p, "")))
            self.canvas.tag_bind(hid, "<Leave>", lambda e: self.canvas.configure(cursor=""))

    def _draw_guides(self, guides):
        self.canvas.delete("guide")
        for kind, coord in guides:
            if kind == "v":
                sx, _ = self.s2c(coord, 0)
                self.canvas.create_line(sx, 0, sx, self.canvas.winfo_height(),
                                        fill=T.GUIDE, dash=(3, 2), tags=("overlay", "guide"))
            else:
                _, sy = self.s2c(0, coord)
                self.canvas.create_line(0, sy, self.canvas.winfo_width(), sy,
                                        fill=T.GUIDE, dash=(3, 2), tags=("overlay", "guide"))

    # --- move -------------------------------------------------------------
    def _press(self, node_id, event):
        shift = bool(event.state & 0x0001)
        if shift:
            self.toggle_select(node_id)
        elif node_id not in self.selected_ids:
            self.select(node_id)
        self.app.selected_id = self.selected_id
        # when moving several, don't also shift a child whose parent is moving
        from visual_customtkinter_studio.designer.grouping import prune_covered
        movable = prune_covered(self.model, list(self.selected_ids)) if len(self.selected_ids) > 1 \
            else [i for i in self.selected_ids if i in self.model.nodes]
        self._drag = {
            "xr": event.x_root, "yr": event.y_root, "moved": False,
            "orig": {i: (self.model.get(i).geometry["x"], self.model.get(i).geometry["y"])
                     for i in movable},
        }

    def _motion(self, event):
        if self._resize:
            self._do_resize(event)
            return
        if self._marquee is not None and not self._drag:
            self._update_marquee(event)
            return
        d = self._drag
        if not d:
            return
        dx = (event.x_root - d["xr"]) / self.scale
        dy = (event.y_root - d["yr"]) / self.scale
        self.canvas.delete("guide")
        if len(d["orig"]) == 1:
            nid = next(iter(d["orig"]))
            ox, oy = d["orig"][nid]
            g = self.model.get(nid).geometry
            nx, ny = snap(ox + dx), snap(oy + dy)
            siblings = [(s.geometry["x"], s.geometry["y"], s.geometry["width"], s.geometry["height"])
                        for s in self.model.children_of(self.model.get(nid).parent_id) if s.id != nid]
            gx, gy, guides = guide_snaps((nx, ny, g["width"], g["height"]), siblings)
            g["x"], g["y"] = gx, gy
            self._reposition(nid)
            self._draw_guides(guides)
        else:
            for nid, (ox, oy) in d["orig"].items():
                g = self.model.get(nid).geometry
                g["x"], g["y"] = snap(ox + dx), snap(oy + dy)
                self._reposition(nid)
        self._draw_selection()
        d["moved"] = True

    def _release(self, event):
        if self._resize:
            self._end_resize()
            return
        if self._marquee is not None:
            self._finish_marquee(event)
            return
        d = self._drag
        self._drag = None
        self.canvas.delete("guide")
        if d and d["moved"]:
            cmds = []
            for nid, (ox, oy) in d["orig"].items():
                g = self.model.get(nid).geometry
                new = dict(g)
                old = dict(g, x=ox, y=oy)
                g.update(old)  # rewind so history.apply writes the move once
                cmds.append(_GeoEdit(self.model, nid, old, new))
            if len(cmds) == 1:
                self.app.history.do(cmds[0])
            elif cmds:
                self.app.history.do(CompositeCommand(cmds))

    # --- marquee ----------------------------------------------------------
    def _update_marquee(self, event):
        self.canvas.delete("marquee")
        m = self._marquee
        self.canvas.create_rectangle(m["x0"], m["y0"], event.x, event.y,
                                     outline=T.ACCENT, dash=(2, 2), tags=("marquee",))

    def _finish_marquee(self, event):
        m = self._marquee
        self._marquee = None
        self.canvas.delete("marquee")
        x0, y0 = min(m["x0"], event.x), min(m["y0"], event.y)
        x1, y1 = max(m["x0"], event.x), max(m["y0"], event.y)
        if abs(x1 - x0) < 4 and abs(y1 - y0) < 4:
            return
        hits = []
        for node in self.model.children_of(self.model.root_id):
            box = self._box_of(node.id)
            if not box:
                continue
            bx, by, bw, bh = box
            if bx >= x0 and by >= y0 and bx + bw <= x1 and by + bh <= y1:
                hits.append(node.id)
        if hits:
            self.select_many(hits)

    def _reposition(self, node_id):
        g = self.model.get(node_id).geometry
        sw, sh = int(g["width"] * self.scale), int(g["height"] * self.scale)
        if self._parent_widget.get(node_id) is None:
            sx, sy = self.s2c(g["x"], g["y"])
            self.canvas.coords(self._items[node_id], sx, sy)
            self.canvas.itemconfigure(self._items[node_id], width=sw, height=sh)
        else:
            w = self._widgets[node_id]
            try:
                w.configure(width=sw, height=sh)
            except Exception:
                pass
            w.place_configure(x=int(g["x"] * self.scale), y=int(g["y"] * self.scale))

    # --- resize -----------------------------------------------------------
    def _start_resize(self, pos, event):
        if not self.selected_id:
            return
        g = self.model.get(self.selected_id).geometry
        self._resize = {"id": self.selected_id, "pos": pos,
                        "xr": event.x_root, "yr": event.y_root,
                        "ox": g["x"], "oy": g["y"], "ow": g["width"], "oh": g["height"],
                        "moved": False}
        return "break"

    def _do_resize(self, event):
        r = self._resize
        dx = (event.x_root - r["xr"]) / self.scale
        dy = (event.y_root - r["yr"]) / self.scale
        x, y, w, h = r["ox"], r["oy"], r["ow"], r["oh"]
        pos = r["pos"]
        if "e" in pos:
            w = r["ow"] + dx
        if "s" in pos:
            h = r["oh"] + dy
        if "w" in pos:
            x = r["ox"] + dx
            w = r["ow"] - dx
        if "n" in pos:
            y = r["oy"] + dy
            h = r["oh"] - dy
        w = max(MIN_W, w)
        h = max(MIN_H, h)
        g = self.model.get(r["id"]).geometry
        g["x"], g["y"], g["width"], g["height"] = snap(x), snap(y), snap(w), snap(h)
        self._reposition(r["id"])
        self._draw_selection()
        r["moved"] = True

    def _end_resize(self):
        r = self._resize
        self._resize = None
        if r and r["moved"]:
            g = self.model.get(r["id"]).geometry
            new = dict(g)
            old = dict(g, x=r["ox"], y=r["oy"], width=r["ow"], height=r["oh"])
            g.update(old)
            self.app.history.do(_GeoEdit(self.model, r["id"], old, new))

    # --- drop from the widget library ------------------------------------
    _CONTAINER_TYPES = ("Frame", "ScrollableFrame", "Tabview")

    def _container_at(self, lx, ly):
        for node in reversed(self.model.children_of(self.model.root_id)):
            if node.type in self._CONTAINER_TYPES:
                g = node.geometry
                if g["x"] <= lx <= g["x"] + g["width"] and g["y"] <= ly <= g["y"] + g["height"]:
                    # drop near the top of a Tabview/ScrollableFrame still lands inside
                    return node.id, max(0, lx - g["x"]), max(0, ly - g["y"])
        return self.model.root_id, lx, ly

    def drop(self, type_key, canvas_x, canvas_y):
        lx = (canvas_x - self.OX) / self.scale
        ly = (canvas_y - self.OY) / self.scale
        lx, ly = max(0, lx), max(0, ly)
        parent_id, rx, ry = self._container_at(lx, ly)
        if type_key.startswith("@component:"):
            name = type_key.split(":", 1)[1]
            self.app.add_component(name, snap(rx), snap(ry), parent_id)
            return None
        spec = self.app.registry.get_spec(type_key)
        w, h = spec["default_size"]
        node = new_node(
            type_key, self.app._unique_name(type_key), parent_id,
            props=dict(spec["defaults"]),
            geometry={"manager": "place", "x": snap(rx), "y": snap(ry), "width": w, "height": h},
        )
        # dropping into a Tabview records which tab (the visible one) it lands in
        if parent_id != self.model.root_id and self.model.get(parent_id).type == "Tabview":
            tv = self._widgets.get(parent_id)
            try:
                node.geometry["slot"] = tv.get()
            except Exception:
                node.geometry["slot"] = composite.tab_names(self.model.get(parent_id))[0]
        self.app.history.do(AddCommand(self.model, node, parent_id))
        self.select(node.id)
        return node

    # --- pan --------------------------------------------------------------
    def _pan_start(self, event):
        self._pan = (event.x, event.y)

    def _pan_move(self, event):
        if self._pan is None:
            return
        dx, dy = event.x - self._pan[0], event.y - self._pan[1]
        self._pan = (event.x, event.y)
        self.OX += dx
        self.OY += dy
        self.canvas.move("all", dx, dy)

    # --- used by toolbar zoom --------------------------------------------
    def set_scale(self, scale: float):
        self.scale = scale
        self.rebuild()

    def pointer_over_canvas(self):
        px, py = self.winfo_pointerx(), self.winfo_pointery()
        cx = px - self.canvas.winfo_rootx()
        cy = py - self.canvas.winfo_rooty()
        if 0 <= cx <= self.canvas.winfo_width() and 0 <= cy <= self.canvas.winfo_height():
            return cx, cy
        return None


_CURSORS = {
    "nw": "size_nw_se", "se": "size_nw_se", "ne": "size_ne_sw", "sw": "size_ne_sw",
    "n": "size_ns", "s": "size_ns", "e": "size_we", "w": "size_we",
}
