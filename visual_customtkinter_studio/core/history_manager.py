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
        return copy.deepcopy((m.nodes, m.settings, m.custom_code, m.source, m.linked))

    def _restore(self, state):
        # what is replaced was saved first, so edits made to the code since then are not lost
        m = self.model
        m.nodes, m.settings, m.custom_code, m.source, m.linked = copy.deepcopy(state)
        self.model._notify()

    def apply(self):
        self.before = self._state()
        self.change() if self.after is None else self._restore(self.after)

    def revert(self):
        self.after = self._state()
        self._restore(self.before)


class HistoryManager:
    """``ready()`` says if the design may change now; ``update()`` writes a change into an
    imported program, or returns False to refuse it."""

    def __init__(self, model: ProjectModel, ready=lambda: True, update=lambda: True):
        self.model = model
        self._ready, self._update = ready, update
        self._undo: list[Command] = []
        self._redo: list[Command] = []

    def do(self, command: Command, check=True) -> bool:
        """Run a command; False if it was refused, and nothing changed."""
        if check and not self._ready():
            return False
        # batch: observers run once, after the stacks are up to date
        with self.model.batch():
            command.apply()
            if not self._update():
                command.revert()
                return False
            self._undo.append(command)
            self._redo.clear()
        return True

    def _step(self, source, target, run):
        if not source or not self._ready():
            return
        with self.model.batch():
            cmd = source.pop()
            run(cmd)
            self._update()
            target.append(cmd)

    def undo(self):
        self._step(self._undo, self._redo, lambda cmd: cmd.revert())

    def redo(self):
        self._step(self._redo, self._undo, lambda cmd: cmd.apply())

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)
