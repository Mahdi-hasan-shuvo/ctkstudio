"""Tests for HistoryManager (Task 2)."""
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.history_manager import (
    HistoryManager, AddCommand, RemoveCommand, MoveCommand, SetPropCommand,
)
from visual_customtkinter_studio.core.widget_node import new_node


def test_undo_add_removes_node_redo_restores():
    m = ProjectModel()
    h = HistoryManager(m)
    n = new_node("Button", "btn", m.root_id)
    h.do(AddCommand(m, n, m.root_id))
    assert n.id in m.nodes
    h.undo()
    assert n.id not in m.nodes
    h.redo()
    assert n.id in m.nodes
    # geometry preserved across undo/redo
    assert m.get(n.id).geometry["width"] > 0


def test_undo_remove_restores_subtree():
    m = ProjectModel()
    h = HistoryManager(m)
    frame = new_node("Frame", "frame", m.root_id)
    h.do(AddCommand(m, frame, m.root_id))
    a = new_node("Label", "a", frame.id)
    b = new_node("Button", "b", frame.id)
    h.do(AddCommand(m, a, frame.id))
    h.do(AddCommand(m, b, frame.id))
    h.do(RemoveCommand(m, frame.id))
    assert frame.id not in m.nodes
    h.undo()
    assert {frame.id, a.id, b.id}.issubset(set(m.nodes))
    assert a.id in [c.id for c in m.children_of(frame.id)]


def test_undo_move_restores_position():
    m = ProjectModel()
    h = HistoryManager(m)
    n = new_node("Button", "btn", m.root_id)
    h.do(AddCommand(m, n, m.root_id))
    h.do(MoveCommand(m, n.id, 5, 5, 99, 120))  # from (5,5) to (99,120)
    assert m.get(n.id).geometry["x"] == 99
    h.undo()
    assert m.get(n.id).geometry["x"] == 5


def test_undo_setprop_restores_old_value():
    m = ProjectModel()
    h = HistoryManager(m)
    n = new_node("Button", "btn", m.root_id, props={"text": "old"})
    h.do(AddCommand(m, n, m.root_id))
    h.do(SetPropCommand(m, n.id, "text", "old", "new"))
    assert m.get(n.id).props["text"] == "new"
    h.undo()
    assert m.get(n.id).props["text"] == "old"


def test_can_undo_redo_flags():
    m = ProjectModel()
    h = HistoryManager(m)
    assert not h.can_undo() and not h.can_redo()
    h.do(AddCommand(m, new_node("Label", "l", m.root_id), m.root_id))
    assert h.can_undo() and not h.can_redo()
    h.undo()
    assert not h.can_undo() and h.can_redo()


def test_new_action_clears_redo_stack():
    m = ProjectModel()
    h = HistoryManager(m)
    h.do(AddCommand(m, new_node("Label", "l1", m.root_id), m.root_id))
    h.undo()
    assert h.can_redo()
    h.do(AddCommand(m, new_node("Label", "l2", m.root_id), m.root_id))
    assert not h.can_redo()
