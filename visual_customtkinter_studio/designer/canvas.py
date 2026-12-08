"""The WYSIWYG design canvas.

A viewport (``tk.Canvas``) shows one *surface*: a stand-in for the user's app
window. Real CustomTkinter widgets live on that surface, created and placed by
the same generated lines an export contains (see ``widget_renderer``).

* **View** — zoom, pan and "fit" only move or re-render the surface.
* **Sync** — ``sync()`` diffs the model against what is on screen and touches
  only the widgets that changed.
* **Input** — every Tk widget on the surface gets a private bindtag instead of
  its own input bindings, so a click selects a button rather than pressing it.
* **Overlay** — selection boxes, handles and guides are thin frames stacked
  above the surface, so they stay visible and grabbable at any nesting depth.
"""
from __future__ import annotations

import tkinter as tk

import customtkinter as ctk
from customtkinter.windows.widgets.scaling import ScalingTracker

from visual_customtkinter_studio import theme as T
from visual_customtkinter_studio.core.history_manager import AddCommand, CompositeCommand
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.designer.alignment import GRID, resize_box, snap, snap_move
from visual_customtkinter_studio.designer.grouping import prune_covered
from visual_customtkinter_studio.designer.widget_renderer import outer, render, zoomed
from visual_customtkinter_studio.widgets import composite

HANDLE = 8              # handle size, px
MARGIN = 28             # space kept around the surface when fitting
DRAG_THRESHOLD = 3      # px the mouse must travel before a click becomes a drag
MIN_ZOOM, MAX_ZOOM = 0.25, 2.0
SHIFT, CONTROL = 0x0001, 0x0004
ALT = 0x20000           # Windows; elsewhere snapping is simply always on
_CURSORS = {"n": "sb_v_double_arrow", "s": "sb_v_double_arrow",
            "e": "sb_h_double_arrow", "w": "sb_h_double_arrow",
            "nw": "top_left_corner", "se": "bottom_right_corner",
            "ne": "top_right_corner", "sw": "bottom_left_corner"}


class _GeoEdit:
    """Undoable geometry change, optionally moving the node to another parent."""

    def __init__(self, model, node_id, old: dict, new: dict, new_parent=None):
        self.model, self.node_id = model, node_id
        self.old, self.new = dict(old), dict(new)
        self.old_parent = model.get(node_id).parent_id
        self.new_parent = new_parent or self.old_parent
        self.old_index = model.index_in_parent(node_id)

    def _set(self, geo, parent, index=None):
        node = self.model.get(self.node_id)
        if node.parent_id != parent:
            self.model.reparent(self.node_id, parent, geo["x"], geo["y"], index)
        node.geometry.clear()
        node.geometry.update(geo)
        self.model._notify()

    def apply(self):
        self._set(self.new, self.new_parent)

    def revert(self):
        self._set(self.old, self.old_parent, self.old_index)


class DesignCanvas(ctk.CTkFrame):
    def __init__(self, master, app):
        super().__init__(master, fg_color=T.BG_PANEL, corner_radius=0)
        self.app = app
        self.zoom = 1.0
        self.fit_mode = True            # keep the whole design visible and centred
        self._panned = False
        self.OX = self.OY = MARGIN      # surface origin in the viewport
        self._surface_key = None
        self._widgets: dict[str, object] = {}
        self._sig: dict[str, tuple] = {}
        self._geo: dict[str, dict] = {}
        self._order: dict[str, tuple] = {}
        self._paths: dict[str, str] = {}        # outer Tk path -> node id
        self._op: dict | None = None            # the mouse gesture in progress
        self._boxes: dict[str, list] = {}       # overlay frames by key
        self._refit_job = self._zoom_job = None
        self.space_down = False
        self.selected_id: str | None = None
        self.selected_ids: set = set()

        bar = ctk.CTkFrame(self, fg_color="transparent", height=26, corner_radius=0)
        bar.pack(fill="x", padx=T.PAD, pady=(3, 0))
        ctk.CTkLabel(bar, text="DESIGN", height=22, text_color=T.TEXT_DIM,
                     font=(T.FONT_FAMILY, 11, "bold")).pack(side="left")
        self.readout = ctk.CTkLabel(bar, text="", height=22, text_color=T.TEXT_DIM, font=(T.FONT_FAMILY, 11))
        self.readout.pack(side="right")

        # 1x1: never ask for space, just fill what the layout gives
        self.canvas = tk.Canvas(self, bg=T.BG_CANVAS, highlightthickness=0, bd=0, width=1, height=1)
        self.canvas.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        self.surface = tk.Canvas(self.canvas, highlightthickness=0, bd=0)
        self._weights: dict[str, dict] = {}
        self._item = self.canvas.create_window(self.OX, self.OY, anchor="nw", window=self.surface)
        self._caption = self.canvas.create_text(0, 0, anchor="sw", fill=T.TEXT_DIM, font=(T.FONT_FAMILY, 9))

        self._tag = f"VctsDesign{id(self)}"
        for w in (self.canvas, self.surface):
            w.bindtags((str(w), self._tag, str(self.winfo_toplevel()), "all"))
        for seq, fn in {
            "<ButtonPress-1>": self._press, "<B1-Motion>": self._motion, "<ButtonRelease-1>": self._release,
            "<ButtonPress-2>": self._pan_start, "<B2-Motion>": self._motion, "<ButtonRelease-2>": self._release,
            "<ButtonPress-3>": self._context_menu, "<MouseWheel>": self._wheel,
            "<Button-4>": self._wheel, "<Button-5>": self._wheel,
        }.items():
            self.canvas.bind_class(self._tag, seq, fn)
        self.canvas.bind("<Configure>", self._on_viewport_resize)

        self._handles = {}
        for pos, cursor in _CURSORS.items():
            h = tk.Frame(self.canvas, bg=T.TEXT, highlightthickness=1, highlightbackground=T.ACCENT, cursor=cursor)
            h.bind("<ButtonPress-1>", lambda e, p=pos: self._resize_start(p, e))
            h.bind("<B1-Motion>", self._motion)
            h.bind("<ButtonRelease-1>", self._release)
            self._handles[pos] = h

    @property
    def model(self):
        return self.app.model

    @property
    def scale(self) -> float:
        """Screen pixels per design unit (zoom x monitor DPI scaling)."""
        return self.zoom * ScalingTracker.get_window_scaling(self)

    def _window_size(self):
        s = self.model.settings
        return int(s.get("width", 900)), int(s.get("height", 600))

    # --- view: zoom / pan / fit ------------------------------------------
    def _on_viewport_resize(self, _event=None):
        self._place_surface()
        if self.fit_mode:               # re-render once the resize settles
            if self._refit_job:
                self.after_cancel(self._refit_job)
            self._refit_job = self.after(90, self._refit)

    def _refit(self):
        self._refit_job = None
        if self.fit_mode:
            self._apply_zoom(self._fit_zoom())

    def _fit_zoom(self) -> float:
        w, h = self._window_size()
        dpi = ScalingTracker.get_window_scaling(self)
        vw, vh = self.canvas.winfo_width() - 2 * MARGIN, self.canvas.winfo_height() - 2 * MARGIN
        z = min(vw / (w * dpi), vh / (h * dpi), 1.0)
        return max(MIN_ZOOM, int(z * 20 + 1e-6) / 20)   # whole 5% steps

    def fit(self, render=True):
        self.fit_mode, self._panned = True, False
        if render:
            self._apply_zoom(self._fit_zoom())
        else:
            self.zoom = self._fit_zoom()
            self.app.on_zoom_changed(self.zoom, True)

    def set_zoom(self, zoom: float, anchor=None):
        """Zoom to an exact factor, keeping the ``anchor`` viewport point still."""
        zoom = min(MAX_ZOOM, max(MIN_ZOOM, round(zoom, 2)))
        self.fit_mode = False
        if anchor:
            self._panned = True
        ax, ay = anchor or (self.canvas.winfo_width() / 2, self.canvas.winfo_height() / 2)
        ratio = zoom / self.zoom
        self.OX, self.OY = ax - (ax - self.OX) * ratio, ay - (ay - self.OY) * ratio
        self._apply_zoom(zoom)

    def _apply_zoom(self, zoom: float):
        if zoom != self.zoom:
            self.zoom = zoom
            self.sync()
        else:
            self._place_surface()
        self.app.on_zoom_changed(self.zoom, self.fit_mode)

    def _place_surface(self):
        w, h = (v * self.scale for v in self._window_size())
        vw, vh = self.canvas.winfo_width(), self.canvas.winfo_height()
        if not self._panned:            # centred, or pinned to the top-left if too big
            self.OX = max(MARGIN, (vw - w) / 2)
            self.OY = max(MARGIN, (vh - h) / 2)
        else:                           # never lose the design off-screen
            self.OX = min(max(self.OX, 60 - w), vw - 60)
            self.OY = min(max(self.OY, 60 - h), vh - 60)
        self.OX, self.OY = int(self.OX), int(self.OY)
        self.canvas.coords(self._item, self.OX, self.OY)
        self.canvas.coords(self._caption, self.OX, self.OY - 4)
        self._draw_selection()

    def _pan_by(self, dx, dy):
        self.fit_mode, self._panned = False, True
        self.OX += dx
        self.OY += dy
        self._place_surface()
        self.app.on_zoom_changed(self.zoom, False)

    def _wheel(self, event):
        step = 1 if event.num == 4 or getattr(event, "delta", 0) > 0 else -1
        if event.state & CONTROL:
            anchor = (event.x_root - self.canvas.winfo_rootx(), event.y_root - self.canvas.winfo_rooty())
            pending = self.zoom
            if self._zoom_job:          # fast scrolling: render only the final zoom
                self.after_cancel(self._zoom_job[0])
                pending = self._zoom_job[1]
            target = min(MAX_ZOOM, max(MIN_ZOOM, pending + 0.1 * step))
            self._zoom_job = (self.after(40, lambda: self._finish_wheel_zoom(target, anchor)), target)
        elif event.state & SHIFT:
            self._pan_by(60 * step, 0)
        else:
            self._pan_by(0, 60 * step)
        return "break"

    def _finish_wheel_zoom(self, target, anchor):
        self._zoom_job = None
        self.set_zoom(target, anchor)

    # --- sync: model -> widgets ------------------------------------------
    def sync(self):
        """Bring the surface up to date, re-creating only what changed."""
        w, h = self._window_size()
        key = (w, h, self.scale, ctk.get_appearance_mode())
        if key != self._surface_key:
            if self._surface_key is not None and self._surface_key[2] != self.scale:
                self._drop_all()
            self._surface_key = key
            self._draw_surface(w, h)
        self.canvas.itemconfigure(self._caption, text=f"{self.model.settings.get('title', '')}  ·  {w} × {h}")

        for nid in list(self._widgets):
            if nid in self._widgets and nid not in self.model.nodes:
                self._drop(nid)
        self._sync_weights()
        with zoomed(self.zoom):
            self._sync_children(self.model.root_id)

        self.selected_ids = {i for i in self.selected_ids if i in self.model.nodes}
        if self.selected_id not in self.selected_ids:
            self.selected_id = next(iter(self.selected_ids), None)
        self._place_surface()

    def _sync_weights(self):
        """The window's own grid weights (other containers have theirs in their code)."""
        for axis, configure in (("column", self.surface.grid_columnconfigure), ("row", self.surface.grid_rowconfigure)):
            weights = self.model.get(self.model.root_id).geometry.get("weights", {}).get(axis, {})
            new = {int(cell): weight for cell, weight in weights.items() if str(cell).isdecimal() and type(weight) is int}
            for cell in self._weights.get(axis, {}).keys() | new.keys():
                configure(cell, weight=new.get(cell, 0))
            self._weights[axis] = new

    def _draw_surface(self, w, h):
        dark = ctk.get_appearance_mode() == "Dark"
        color = ctk.ThemeManager.theme["CTk"]["fg_color"][1 if dark else 0]
        pw, ph = round(w * self.scale), round(h * self.scale)
        self.surface.configure(bg=color)
        self.canvas.itemconfigure(self._item, width=pw, height=ph)
        self.surface.delete("grid")
        unit = 2 * GRID if 2 * GRID * self.scale >= 10 else 10 * GRID
        line = "#2c2c2c" if dark else "#dedede"
        for gx in range(unit, w, unit):
            self.surface.create_line(gx * self.scale, 0, gx * self.scale, ph, fill=line, tags="grid")
        for gy in range(unit, h, unit):
            self.surface.create_line(0, gy * self.scale, pw, gy * self.scale, fill=line, tags="grid")

    def _sync_children(self, parent_id):
        children = self.model.children_of(parent_id)
        created = False
        for node in children:
            props = {k: v for k, v in node.props.items() if k != "command"}
            manager = node.geometry.get("manager", "place")
            cell = (node.geometry.get("row"), node.geometry.get("column")) if manager == "grid" else None
            sig = (node.type, repr(sorted(props.items())), parent_id, node.geometry.get("slot"),
                   self._container_sig(node), manager, cell, repr(node.geometry.get("options")))
            if self._sig.get(node.id) != sig:
                self._create(node, sig)
                created = True
            elif self._geo[node.id] != node.geometry:
                self._apply_geometry(node)
            self._sync_children(node.id)
        order = tuple(n.id for n in children)
        if created or order != self._order.get(parent_id):
            self._restack(children)
            self._order[parent_id] = order

    @staticmethod
    def _container_sig(node):
        return repr([node.geometry.get(k) for k in ("weights", "tab_weights", "propagate")])

    def _fits_children(self, node):
        """A frame shrinks or grows to its packed or gridded children, whatever its own size says."""
        if node.type == "SegmentedButton":      # fits its texts
            return node.geometry.get("propagate") is not False and node.props.get("dynamic_resizing") is not False
        return node.type == "Frame" and node.geometry.get("propagate") is not False and any(
            c.geometry.get("manager", "place") != "place" for c in self.model.children_of(node.id))

    def is_managed(self, node):
        """True if the layout, not x/y/width/height, decides where the widget is."""
        return node.geometry.get("manager", "place") != "place" or bool(node.geometry.get("options"))

    def is_stretched(self, node):
        options = node.geometry.get("options") or {}
        return bool({"fill", "relwidth", "relheight"} & set(options)) or len(options.get("sticky", "")) > 1 \
            or self._fits_children(node)

    def absolute_geometry(self, node):
        """The same place and size on screen, as plain x/y/width/height."""
        self.canvas.update_idletasks()
        w, parent = outer(self._widgets[node.id]), self._content(node.parent_id, node.geometry.get("slot"))
        g = dict(node.geometry, manager="place",
                 width=round(w.winfo_width() / self.scale), height=round(w.winfo_height() / self.scale),
                 x=round((w.winfo_rootx() - parent.winfo_rootx()) / self.scale),
                 y=round((w.winfo_rooty() - parent.winfo_rooty()) / self.scale))
        g.pop("options", None)
        if self._fits_children(node):
            g["propagate"] = False              # from now on its own size counts
        return g

    def _restack(self, siblings):
        for node in siblings:                   # stacking follows the model's order
            if node.id in self._widgets:
                outer(self._widgets[node.id]).tkraise()

    def _create(self, node, sig):
        tab = None
        if node.id in self._widgets:
            if node.type == "Tabview":
                tab = self._widgets[node.id].get()
            self._drop(node.id)
        widget, error = render(node, self._content(node.parent_id, node.geometry.get("slot")), self.app.registry)
        if error is not None:
            self.app.set_status(f"{node.name}: {error}", error=True)
        if tab and tab in composite.tab_names(node):
            widget.set(tab)
        self._widgets[node.id] = widget
        self._sig[node.id] = sig
        self._geo[node.id] = dict(node.geometry)
        self._paths[str(outer(widget))] = node.id
        self._disarm(outer(widget))

    def _disarm(self, w):
        """Route all input to the designer instead of the live widget."""
        for seq in w.tk.splitlist(w.tk.call("bind", str(w))):
            if seq not in ("<Configure>", "<Destroy>", "<Map>"):    # CTk redraws itself on these
                w.tk.call("bind", str(w), seq, "")
        w.bindtags((str(w), self._tag))
        for child in w.children.values():
            self._disarm(child)

    def _apply_geometry(self, node):
        g, widget = node.geometry, self._widgets[node.id]
        old = self._geo[node.id]
        if (g["width"], g["height"]) != (old["width"], old["height"]):
            if node.type in ("ComboBox", "OptionMenu"):     # CTk does not re-layout these on resize
                with zoomed(self.zoom):
                    self._create(node, self._sig[node.id])
                self._restack(self.model.children_of(node.parent_id))
                return
            outer(widget).configure(width=int(g["width"]), height=int(g["height"]))
        if g.get("manager", "place") == "place":
            widget.place(x=int(g["x"]), y=int(g["y"]))
        self._geo[node.id] = dict(g)

    def _drop(self, node_id):
        frame = outer(self._widgets[node_id])
        path = str(frame)
        for p in [p for p in self._paths if p == path or p.startswith(path + ".")]:
            nid = self._paths.pop(p)
            for table in (self._widgets, self._sig, self._geo, self._order):
                table.pop(nid, None)
        frame.destroy()

    def _drop_all(self):
        for nid in list(self._widgets):
            if nid in self._widgets:            # not already gone with its parent
                self._drop(nid)
        self._order.clear()

    def _content(self, container_id, slot=None):
        """The Tk widget that children of ``container_id`` live in."""
        if container_id == self.model.root_id:
            return self.surface
        node, widget = self.model.get(container_id), self._widgets[container_id]
        if node.type == "Tabview":
            tabs = composite.tab_names(node)
            return widget.tab(slot if slot in tabs else tabs[0])
        return widget

    # --- selection and overlay -------------------------------------------
    def select(self, node_id):
        self.select_many([] if node_id is None else [node_id])

    def select_many(self, ids):
        ids = list(ids)
        self._set_selection(set(ids), ids[-1] if ids else None)

    def toggle_select(self, node_id):
        ids = self.selected_ids ^ {node_id}
        self._set_selection(ids, node_id if node_id in ids else next(iter(ids), None))

    def _set_selection(self, ids, primary):
        self.app.before_selection_change()
        self.selected_ids, self.selected_id = ids, primary
        self._draw_selection()
        self.app.on_canvas_select(primary)

    def _box_of(self, node_id):
        """(x, y, w, h) of a widget as really drawn, in viewport pixels."""
        w = outer(self._widgets[node_id])
        if not w.winfo_viewable():      # e.g. on a tab that is not showing
            return None
        return (w.winfo_rootx() - self.canvas.winfo_rootx(), w.winfo_rooty() - self.canvas.winfo_rooty(),
                w.winfo_width(), w.winfo_height())

    def _outline(self, key, box, color=T.ACCENT):
        """Draw (or with ``box=None`` remove) a 1px rectangle above the surface."""
        if box is None:
            for f in self._boxes.pop(key, []):
                f.destroy()
            return
        if key not in self._boxes:
            self._boxes[key] = [tk.Frame(self.canvas, bg=color) for _ in range(4)]
        x, y, w, h = box
        edges = ((x - 1, y - 1, w + 2, 1), (x - 1, y + h, w + 2, 1),
                 (x - 1, y - 1, 1, h + 2), (x + w, y - 1, 1, h + 2))
        for f, (fx, fy, fw, fh) in zip(self._boxes[key], edges):
            f.place(x=fx, y=fy, width=max(1, fw), height=max(1, fh))
            f.tkraise()

    def _draw_selection(self):
        self.canvas.update_idletasks()
        boxes = {i: self._box_of(i) for i in self.selected_ids if i in self._widgets}
        for key in [k for k in self._boxes if k.startswith("sel:") and not boxes.get(k[4:])]:
            self._outline(key, None)
        for nid, box in boxes.items():
            if box:
                self._outline("sel:" + nid, box)
        box = next(iter(boxes.values())) if len(boxes) == 1 else None
        for pos, h in self._handles.items():
            if box is None:
                h.place_forget()
                continue
            x, y, bw, bh = box
            cx = x if "w" in pos else x + bw if "e" in pos else x + bw / 2
            cy = y if "n" in pos else y + bh if "s" in pos else y + bh / 2
            h.place(x=int(cx - HANDLE / 2), y=int(cy - HANDLE / 2), width=HANDLE, height=HANDLE)
            h.tkraise()

    def _draw_guides(self, guides, content):
        ox = content.winfo_rootx() - self.canvas.winfo_rootx()
        oy = content.winfo_rooty() - self.canvas.winfo_rooty()
        found = dict(guides)
        v, h = found.get("v"), found.get("h")
        self._outline("guide:v", None if v is None else
                      (ox + v * self.scale, 0, 0, self.canvas.winfo_height()), T.GUIDE)
        self._outline("guide:h", None if h is None else
                      (0, oy + h * self.scale, self.canvas.winfo_width(), 0), T.GUIDE)

    # --- mouse ------------------------------------------------------------
    def _node_at(self, widget):
        while widget is not None and widget is not self.canvas:
            nid = self._paths.get(str(widget))
            if nid:
                return nid
            widget = widget.master
        return None

    def _press(self, event):
        self.canvas.focus_set()
        if self.space_down:
            return self._pan_start(event)
        nid = self._node_at(event.widget)
        start = {"x": event.x_root, "y": event.y_root, "moved": False}
        if nid is None:
            keep = set(self.selected_ids) if event.state & SHIFT else set()
            if not keep:
                self.select(None)
            self._op = dict(start, kind="marquee", keep=keep)
            return
        was_multi = nid in self.selected_ids and len(self.selected_ids) > 1
        if event.state & SHIFT:
            self.toggle_select(nid)
        elif nid not in self.selected_ids:
            self.select(nid)
        # a child whose parent is also moving must not move twice
        ids = prune_covered(self.model, list(self.selected_ids))
        if nid in ids:                  # the grabbed widget leads the snapping
            ids.insert(0, ids.pop(ids.index(nid)))
        self._op = dict(start, kind="move", hit=nid, narrow=was_multi and not event.state & SHIFT,
                        widget=event.widget, old={i: dict(self.model.get(i).geometry) for i in ids})

    def _motion(self, event):
        op = self._op
        if not op:
            return
        dx, dy = event.x_root - op["x"], event.y_root - op["y"]
        if op["kind"] == "pan":
            op["x"], op["y"] = event.x_root, event.y_root
            self._pan_by(dx, dy)
            return
        if not op["moved"]:
            if abs(dx) < DRAG_THRESHOLD and abs(dy) < DRAG_THRESHOLD:
                return
            op["moved"] = True
            if op["kind"] in ("move", "resize"):
                self._freeze_positions(op)
        free = bool(event.state & ALT)          # hold Alt: no snapping
        if op["kind"] == "marquee":
            x0, y0 = op["x"] - self.canvas.winfo_rootx(), op["y"] - self.canvas.winfo_rooty()
            self._outline("marquee", (min(x0, x0 + dx), min(y0, y0 + dy), abs(dx), abs(dy)))
        elif op["kind"] == "move":
            self._move(op, dx / self.scale, dy / self.scale, free)
        else:
            self._resize(op, dx / self.scale, dy / self.scale, free)

    def _freeze_positions(self, op):
        """pack/grid widgets get absolute positions the moment they are dragged."""
        op["start"] = {}
        for nid in op["old"]:
            node, w = self.model.get(nid), outer(self._widgets[nid])
            if self.is_managed(node) or self._fits_children(node):
                new = self.absolute_geometry(node)
                node.geometry.clear()
                node.geometry.update(new)
                {"pack": w.pack_forget, "grid": w.grid_forget, "place": w.place_forget}[w.winfo_manager()]()
                if new.get("propagate") is False:
                    w.pack_propagate(False)
                    w.grid_propagate(False)
                    w.configure(width=new["width"], height=new["height"])
                self._sig[nid] = self._sig[nid][:4] + (self._container_sig(node), "place", None, "None")
                self._apply_geometry(node)
            op["start"][nid] = dict(node.geometry)

    def _move(self, op, dx, dy, free):
        if not op["old"]:
            return
        lead = next(iter(op["old"]))
        node, g = self.model.get(lead), op["start"][lead]
        slot = g.get("slot")
        box = (g["x"], g["y"], g["width"], g["height"])
        pw, ph = self._container_size(node.parent_id)
        others = [] if free else [(0, 0, pw, ph)] + [
            tuple(s.geometry[k] for k in ("x", "y", "width", "height"))
            for s in self.model.children_of(node.parent_id)
            if s.id not in op["old"] and s.geometry.get("slot") == slot]
        x, y, guides = snap_move(box, others, dx, dy, 1 if free else GRID, 5 / self.scale)
        if node.parent_id == self.model.root_id:        # keep a grabbable strip in the window
            x = min(max(x, GRID - g["width"]), pw - GRID)
            y = min(max(y, GRID - g["height"]), ph - GRID)
        mx, my = x - g["x"], y - g["y"]
        for nid, s in op["start"].items():              # the whole selection moves as one
            n = self.model.get(nid)
            n.geometry["x"], n.geometry["y"] = s["x"] + mx, s["y"] + my
            self._apply_geometry(n)
        self._draw_selection()
        self._draw_guides(guides, self._content(node.parent_id, slot))
        self._show_readout(node)

    def _resize_start(self, pos, event):
        self.canvas.focus_set()
        nid = self.selected_id
        self._op = {"kind": "resize", "pos": pos, "x": event.x_root, "y": event.y_root, "moved": False,
                    "old": {nid: dict(self.model.get(nid).geometry)}}
        return "break"

    def _resize(self, op, dx, dy, free):
        (nid, g), = op["start"].items()
        node = self.model.get(nid)
        box = resize_box((g["x"], g["y"], g["width"], g["height"]), op["pos"], dx, dy, 1 if free else GRID)
        node.geometry.update(zip(("x", "y", "width", "height"), box))
        self._apply_geometry(node)
        self._draw_selection()
        self._show_readout(node)

    def _release(self, event):
        op, self._op = self._op, None
        for key in ("marquee", "guide:v", "guide:h"):
            self._outline(key, None)
        self.readout.configure(text="")
        if not op or op["kind"] == "pan":
            self.canvas.configure(cursor="")
            return
        if op["kind"] == "marquee":
            if op["moved"]:
                self._finish_marquee(op, event)
            return
        if not op["moved"]:
            if op["kind"] == "move":
                self._click(op)
            return
        target = self._drop_target(op, event) if op["kind"] == "move" else None
        edits = []
        for nid, old in op["old"].items():
            node = self.model.get(nid)
            if op["kind"] == "resize":
                self._settle_size(node, op["start"][nid])
            new, parent = dict(node.geometry), None
            if target:
                parent, content, slot = target
                w = outer(self._widgets[nid])
                new["x"] = max(0, round((w.winfo_rootx() - content.winfo_rootx()) / self.scale))
                new["y"] = max(0, round((w.winfo_rooty() - content.winfo_rooty()) / self.scale))
                new.pop("slot", None)
                if slot:
                    new["slot"] = slot
            node.geometry.clear()
            node.geometry.update(old)           # rewind; the command applies it once
            if new != old or parent:
                edits.append(_GeoEdit(self.model, nid, old, new, parent))
        if edits and not self.app.history.do(edits[0] if len(edits) == 1 else CompositeCommand(edits)):
            self.sync()                         # back to where it was
            return
        if target:
            self.app.set_status(f"Moved into {self.model.get(target[0]).name}")

    def _settle_size(self, node, start):
        """CTk widgets refuse to shrink below their text: store the real size."""
        self.canvas.update_idletasks()
        w = outer(self._widgets[node.id])
        for key, actual in (("width", w.winfo_width()), ("height", w.winfo_height())):
            actual = round(actual / self.scale)
            if node.geometry[key] != start[key] and actual > node.geometry[key] + 1:
                node.geometry[key] = actual

    def _click(self, op):
        nid = op["hit"]
        if op["narrow"]:
            self.select(nid)
        if self.model.get(nid).type == "Tabview":       # clicking a tab shows it
            for name, button in self._widgets[nid]._segmented_button._buttons_dict.items():
                if (str(op["widget"]) + ".").startswith(str(button) + "."):
                    self._widgets[nid].set(name)
                    self._draw_selection()

    def _finish_marquee(self, op, event):
        x0, x1 = sorted((op["x"] - self.canvas.winfo_rootx(), event.x_root - self.canvas.winfo_rootx()))
        y0, y1 = sorted((op["y"] - self.canvas.winfo_rooty(), event.y_root - self.canvas.winfo_rooty()))
        hits = []
        for node in self.model.children_of(self.model.root_id):
            b = self._box_of(node.id)           # touching is enough
            if b and b[0] < x1 and b[1] < y1 and b[0] + b[2] > x0 and b[1] + b[3] > y0:
                hits.append(node.id)
        self.select_many(list(op["keep"]) + [h for h in hits if h not in op["keep"]])

    def _show_readout(self, node):
        g = node.geometry
        self.readout.configure(text=f"{node.name}    x {g['x']}   y {g['y']}    {g['width']} × {g['height']}")

    def _pan_start(self, event):
        self._op = {"kind": "pan", "x": event.x_root, "y": event.y_root}
        self.canvas.configure(cursor="fleur")

    def _context_menu(self, event):
        self.canvas.focus_set()
        nid = self._node_at(event.widget)
        if nid not in self.selected_ids:
            self.select(nid)
        self.app.show_context_menu(event.x_root, event.y_root)

    def nudge(self, dx, dy):
        """Move the selection by keyboard (one undo step per key press)."""
        edits = []
        for nid in prune_covered(self.model, list(self.selected_ids)):
            g = self.model.get(nid).geometry
            if g.get("manager", "place") == "place":
                edits.append(_GeoEdit(self.model, nid, g, dict(g, x=g["x"] + dx, y=g["y"] + dy)))
        if edits:
            self.app.history.do(CompositeCommand(edits))

    # --- containers and drops --------------------------------------------
    def _container_size(self, container_id):
        if container_id == self.model.root_id:
            return self._window_size()
        g = self.model.get(container_id).geometry
        return g["width"], g["height"]

    def container_at(self, x_root, y_root, exclude=()):
        """Deepest container under a screen point: (node id, Tk parent, tab)."""
        found = (self.model.root_id, self.surface, None)
        searching = True
        while searching:
            searching = False
            for node in reversed(self.model.children_of(found[0])):
                if node.id in exclude or not self.model.is_container(node.id):
                    continue
                w = outer(self._widgets[node.id])
                if w.winfo_viewable() and 0 <= x_root - w.winfo_rootx() < w.winfo_width() \
                        and 0 <= y_root - w.winfo_rooty() < w.winfo_height():
                    slot = self._widgets[node.id].get() if node.type == "Tabview" else None
                    found = (node.id, self._content(node.id, slot), slot)
                    searching = True
                    break
        return found

    def _drop_target(self, op, event):
        """The new container when a single widget is dragged into/out of one."""
        if len(op["old"]) != 1:
            return None
        node = self.model.get(next(iter(op["old"])))
        target = self.container_at(event.x_root, event.y_root, exclude=(node.id,))
        if target[0] != node.parent_id:
            return target
        return None

    def drop(self, type_key, canvas_x, canvas_y):
        """Create a widget (or component) at a viewport position."""
        self.canvas.update_idletasks()
        rx, ry = self.canvas.winfo_rootx() + canvas_x, self.canvas.winfo_rooty() + canvas_y
        parent_id, content, slot = self.container_at(rx, ry)
        x = max(0, snap((rx - content.winfo_rootx()) / self.scale))
        y = max(0, snap((ry - content.winfo_rooty()) / self.scale))
        pw, ph = self._container_size(parent_id)
        if type_key.startswith("@component:"):
            self.app.add_component(type_key.split(":", 1)[1], min(x, pw - GRID), min(y, ph - GRID), parent_id, slot)
            return None
        spec = self.app.registry.get_spec(type_key)
        w, h = spec["default_size"]
        geometry = {"manager": "place", "x": max(0, min(x, pw - w)), "y": max(0, min(y, ph - h)),
                    "width": w, "height": h}
        if slot:
            geometry["slot"] = slot
        node = new_node(type_key, self.app._unique_name(type_key), parent_id,
                        props=dict(spec["defaults"]), geometry=geometry)
        if not self.app.history.do(AddCommand(self.model, node, parent_id)):
            return None
        self.select(node.id)
        self.canvas.focus_set()
        return node

    def pointer_over_canvas(self):
        cx = self.winfo_pointerx() - self.canvas.winfo_rootx()
        cy = self.winfo_pointery() - self.canvas.winfo_rooty()
        inside = 0 <= cx <= self.canvas.winfo_width() and 0 <= cy <= self.canvas.winfo_height()
        return (cx, cy) if inside else None
