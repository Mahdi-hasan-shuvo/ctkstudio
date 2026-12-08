"""The project model: the single source of truth for a design.

``ProjectModel`` owns every :class:`WidgetNode` keyed by id, plus an implicit
root ``Window`` node and the app-level settings. All mutations go through its
methods so that observers (the canvas, the inspector, the code view) can
refresh, and so the history manager can wrap them as undoable commands.
"""
from __future__ import annotations

from contextlib import contextmanager
from typing import Callable, Optional

from visual_customtkinter_studio.core.widget_node import WidgetNode, new_node


class ProjectModel:
    def __init__(self):
        self.nodes: dict[str, WidgetNode] = {}
        self._observers: list[Callable[[], None]] = []
        self._batch_depth = 0
        self._batch_dirty = False
        root = new_node("Window", "App", None)
        root.geometry = {"manager": "root", "x": 0, "y": 0, "width": 900, "height": 600}
        self.root_id = root.id
        self.nodes[root.id] = root
        self.settings = {
            "title": "My Application",
            "width": 900,
            "height": 600,
            "appearance": "dark",
            "color_theme": "blue",
        }
        # user's custom Python for single-file mode; preserved across regen
        self.custom_code = ""
        # An imported program keeps its own source (see source_sync): `source` is the text the
        # design was read from, `linked` that text with the visual edits. custom_code shows it.
        self.source = None
        self.linked = None

    # --- observers ---------------------------------------------------------
    def subscribe(self, callback: Callable[[], None]):
        self._observers.append(callback)

    @contextmanager
    def batch(self):
        """Collapse every notification inside the block into one at the end."""
        self._batch_depth += 1
        try:
            yield
        finally:
            self._batch_depth -= 1
            if self._batch_depth == 0 and self._batch_dirty:
                self._batch_dirty = False
                self._notify()

    def _notify(self):
        if self._batch_depth:
            self._batch_dirty = True
            return
        for cb in list(self._observers):
            cb()

    # --- queries -----------------------------------------------------------
    def get(self, node_id: str) -> WidgetNode:
        return self.nodes[node_id]

    def children_of(self, node_id: str) -> list[WidgetNode]:
        parent = self.nodes[node_id]
        return [self.nodes[cid] for cid in parent.children if cid in self.nodes]

    def is_container(self, node_id: str) -> bool:
        node = self.nodes[node_id]
        return node.type in ("Window", "Frame", "ScrollableFrame", "Tabview")

    # --- mutations (each notifies) ----------------------------------------
    def add(self, node: WidgetNode, parent_id: str):
        node.parent_id = parent_id
        self.nodes[node.id] = node
        parent = self.nodes[parent_id]
        if node.id not in parent.children:
            parent.children.append(node.id)
        self._notify()

    def _collect_subtree(self, node_id: str) -> list[WidgetNode]:
        out = [self.nodes[node_id]]
        for cid in list(self.nodes[node_id].children):
            if cid in self.nodes:
                out.extend(self._collect_subtree(cid))
        return out

    def remove(self, node_id: str) -> list[WidgetNode]:
        """Remove node and its whole subtree. Returns removed nodes."""
        subtree = self._collect_subtree(node_id)
        node = self.nodes[node_id]
        if node.parent_id and node.parent_id in self.nodes:
            parent = self.nodes[node.parent_id]
            if node_id in parent.children:
                parent.children.remove(node_id)
        for n in subtree:
            self.nodes.pop(n.id, None)
        self._notify()
        return subtree

    def index_in_parent(self, node_id: str) -> int:
        return self.nodes[self.nodes[node_id].parent_id].children.index(node_id)

    def restore_subtree(self, nodes: list[WidgetNode], parent_id: str, index: Optional[int] = None):
        """Re-insert a previously removed subtree (used by undo), at ``index`` if given."""
        for n in nodes:
            self.nodes[n.id] = n
        root = nodes[0]
        parent = self.nodes.get(parent_id)
        if parent is not None and root.id not in parent.children:
            parent.children.insert(len(parent.children) if index is None else index, root.id)
        self._notify()

    def move(self, node_id: str, x: int, y: int):
        g = self.nodes[node_id].geometry
        g["x"], g["y"] = x, y
        self._notify()

    def resize(self, node_id: str, width: int, height: int):
        g = self.nodes[node_id].geometry
        g["width"], g["height"] = width, height
        self._notify()

    def set_prop(self, node_id: str, key: str, value):
        self.nodes[node_id].props[key] = value
        self._notify()

    def reparent(self, node_id: str, new_parent_id: str, x: int, y: int, index: Optional[int] = None):
        node = self.nodes[node_id]
        if node.parent_id and node.parent_id in self.nodes:
            old = self.nodes[node.parent_id]
            if node_id in old.children:
                old.children.remove(node_id)
        node.parent_id = new_parent_id
        siblings = self.nodes[new_parent_id].children
        siblings.insert(len(siblings) if index is None else index, node_id)
        node.geometry["x"], node.geometry["y"] = x, y
        self._notify()

    def set_settings(self, **kw):
        self.settings.update(kw)
        self._notify()
