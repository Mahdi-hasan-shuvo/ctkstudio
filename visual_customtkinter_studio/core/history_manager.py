"""Undo/redo via the command pattern.

Each user-visible mutation is wrapped in a Command with ``apply()`` and
``revert()``. ``HistoryManager.do`` runs a command and pushes it on the undo
stack (clearing redo); ``undo``/``redo`` walk the stacks. Commands capture
whatever state ``revert`` needs at construction or first apply, so undo is
always exact — including restoring a removed subtree.
"""
from __future__ import annotations

import copy

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import WidgetNode


class Command:
    def apply(self):  # pragma: no cover - interface
        raise NotImplementedError

    def revert(self):  # pragma: no cover - interface
        raise NotImplementedError


class AddCommand(Command):
    def __init__(self, model: ProjectModel, node: WidgetNode, parent_id: str):
        self.model = model
        self.node = node
        self.parent_id = parent_id

    def apply(self):
        self.model.add(self.node, self.parent_id)

    def revert(self):
        self.model.remove(self.node.id)


class RemoveCommand(Command):
    def __init__(self, model: ProjectModel, node_id: str):
        self.model = model
        self.node_id = node_id
        self.parent_id = model.get(node_id).parent_id
        self._snapshot: list[WidgetNode] = []

    def apply(self):
        self.parent_id = self.model.get(self.node_id).parent_id
        self.index = self.model.index_in_parent(self.node_id)
        removed = self.model.remove(self.node_id)
        # deep-copy so later edits can't corrupt the undo snapshot
        self._snapshot = [copy.deepcopy(n) for n in removed]

    def revert(self):
        self.model.restore_subtree([copy.deepcopy(n) for n in self._snapshot], self.parent_id, self.index)


class MoveCommand(Command):
    def __init__(self, model, node_id, old_x, old_y, new_x, new_y):
        self.model = model
        self.node_id = node_id
        self.old = (old_x, old_y)
        self.new = (new_x, new_y)

    def apply(self):
        self.model.move(self.node_id, *self.new)

    def revert(self):
        self.model.move(self.node_id, *self.old)


class ResizeCommand(Command):
    def __init__(self, model, node_id, old_w, old_h, new_w, new_h):
        self.model = model
        self.node_id = node_id
        self.old = (old_w, old_h)
        self.new = (new_w, new_h)

    def apply(self):
        self.model.resize(self.node_id, *self.new)

    def revert(self):
        self.model.resize(self.node_id, *self.old)


class SetPropCommand(Command):
    def __init__(self, model, node_id, key, old_value, new_value):
        self.model = model
        self.node_id = node_id
        self.key = key
        self.old_value = old_value
        self.new_value = new_value

    def apply(self):
        self.model.set_prop(self.node_id, self.key, self.new_value)

    def revert(self):
        self.model.set_prop(self.node_id, self.key, self.old_value)


class ReparentCommand(Command):
    def __init__(self, model, node_id, new_parent_id, new_x, new_y):
        self.model = model
        self.node_id = node_id
        self.new_parent_id = new_parent_id
        self.new_xy = (new_x, new_y)
        node = model.get(node_id)
        self.old_parent_id = node.parent_id
        self.old_index = None
        self.old_xy = (node.geometry["x"], node.geometry["y"])

    def apply(self):
        self.old_index = self.model.index_in_parent(self.node_id)
        self.model.reparent(self.node_id, self.new_parent_id, *self.new_xy)

    def revert(self):
        self.model.reparent(self.node_id, self.old_parent_id, *self.old_xy, index=self.old_index)


class AddSubtreeCommand(Command):
    """Insert a whole prebuilt subtree (e.g. an instantiated component)."""

    def __init__(self, model, nodes, parent_id):
        self.model = model
        self.nodes = list(nodes)
        self.parent_id = parent_id
        self.root_id = nodes[0].id

    def apply(self):
        self.model.restore_subtree(self.nodes, self.parent_id)

    def revert(self):
        self.model.remove(self.root_id)


class CompositeCommand(Command):
    """Several commands applied/undone as a single history entry."""

    def __init__(self, commands):
        self.commands = list(commands)

    def apply(self):
        for c in self.commands:
            c.apply()

    def revert(self):
        for c in reversed(self.commands):
            c.revert()


class MoveCodeCommand(Command):
    """Custom code turned into widgets: design and code change together."""

    def __init__(self, model: ProjectModel, change):
        self.model, self.change = model, change
        self.before = self.after = None

    def _state(self):
        m = self.model
        return copy.deepcopy((m.nodes, m.settings, m.custom_code))

    def _restore(self, state):
        # what is replaced was saved first, so edits made to the code since then are not lost
        self.model.nodes, self.model.settings, self.model.custom_code = copy.deepcopy(state)
        self.model._notify()

    def apply(self):
        self.before = self._state()
        self.change() if self.after is None else self._restore(self.after)

    def revert(self):
        self.after = self._state()
        self._restore(self.before)


class HistoryManager:
    def __init__(self, model: ProjectModel):
        self.model = model
        self._undo: list[Command] = []
        self._redo: list[Command] = []

    def do(self, command: Command):
        # batch: observers run once, after the stacks are up to date
        with self.model.batch():
            command.apply()
            self._undo.append(command)
            self._redo.clear()

    def undo(self):
        if not self._undo:
            return
        with self.model.batch():
            cmd = self._undo.pop()
            cmd.revert()
            self._redo.append(cmd)

    def redo(self):
        if not self._redo:
            return
        with self.model.batch():
            cmd = self._redo.pop()
            cmd.apply()
            self._undo.append(cmd)

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)
