"""Tests for ProjectModel (Task 2)."""
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node


def test_new_model_has_root_window():
    m = ProjectModel()
    assert m.root_id in m.nodes
    assert m.get(m.root_id).type == "Window"
    assert m.children_of(m.root_id) == []


def test_add_places_child_under_parent():
    m = ProjectModel()
    n = new_node("Button", "btn", m.root_id)
    m.add(n, m.root_id)
    assert n.id in m.nodes
    assert n.id in [c.id for c in m.children_of(m.root_id)]


def test_remove_returns_whole_subtree():
    m = ProjectModel()
    frame = new_node("Frame", "frame", m.root_id)
    m.add(frame, m.root_id)
    a = new_node("Label", "a", frame.id)
    b = new_node("Button", "b", frame.id)
    m.add(a, frame.id)
    m.add(b, frame.id)
    removed = m.remove(frame.id)
    assert {r.id for r in removed} == {frame.id, a.id, b.id}
    assert frame.id not in m.nodes and a.id not in m.nodes and b.id not in m.nodes


def test_set_prop_updates_value():
    m = ProjectModel()
    n = new_node("Button", "btn", m.root_id)
    m.add(n, m.root_id)
    m.set_prop(n.id, "text", "Click me")
    assert m.get(n.id).props["text"] == "Click me"


def test_move_and_resize():
    m = ProjectModel()
    n = new_node("Button", "btn", m.root_id)
    m.add(n, m.root_id)
    m.move(n.id, 50, 60)
    m.resize(n.id, 200, 44)
    g = m.get(n.id).geometry
    assert (g["x"], g["y"], g["width"], g["height"]) == (50, 60, 200, 44)


def test_observers_fire_on_mutation():
    m = ProjectModel()
    calls = []
    m.subscribe(lambda: calls.append(1))
    n = new_node("Label", "l", m.root_id)
    m.add(n, m.root_id)
    m.set_prop(n.id, "text", "x")
    assert len(calls) >= 2


def test_reparent_moves_node_between_containers():
    m = ProjectModel()
    frame = new_node("Frame", "frame", m.root_id)
    m.add(frame, m.root_id)
    btn = new_node("Button", "b", m.root_id)
    m.add(btn, m.root_id)
    m.reparent(btn.id, frame.id, 10, 10)
    assert m.get(btn.id).parent_id == frame.id
    assert btn.id in [c.id for c in m.children_of(frame.id)]
    assert btn.id not in [c.id for c in m.children_of(m.root_id)]
