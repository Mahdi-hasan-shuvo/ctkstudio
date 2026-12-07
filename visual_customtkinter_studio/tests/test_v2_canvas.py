"""V2 canvas-core tests: composite history, grouping, alignment guides."""
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.history_manager import (
    HistoryManager, AddCommand, CompositeCommand, ReparentCommand,
)
from visual_customtkinter_studio.designer import grouping
from visual_customtkinter_studio.designer.alignment import guide_snaps


def _name_factory(base="group"):
    counter = {"n": 0}

    def make(prefix):
        counter["n"] += 1
        return f"{prefix}_{counter['n']}"
    return make


def test_composite_command_is_one_undo():
    m = ProjectModel()
    h = HistoryManager(m)
    a = new_node("Button", "a", m.root_id)
    b = new_node("Label", "b", m.root_id)
    h.do(CompositeCommand([AddCommand(m, a, m.root_id), AddCommand(m, b, m.root_id)]))
    assert a.id in m.nodes and b.id in m.nodes
    h.undo()                                   # one undo removes BOTH
    assert a.id not in m.nodes and b.id not in m.nodes
    h.redo()
    assert a.id in m.nodes and b.id in m.nodes


def test_group_wraps_selection_in_frame():
    m = ProjectModel()
    h = HistoryManager(m)
    a = new_node("Button", "a", m.root_id, geometry={"manager": "place", "x": 50, "y": 50, "width": 100, "height": 30})
    b = new_node("Label", "b", m.root_id, geometry={"manager": "place", "x": 200, "y": 120, "width": 80, "height": 28})
    m.add(a, m.root_id)
    m.add(b, m.root_id)
    cmd, frame = grouping.group_command(m, [a.id, b.id], _name_factory())
    assert cmd is not None
    h.do(cmd)
    assert m.get(a.id).parent_id == frame.id
    assert m.get(b.id).parent_id == frame.id
    # child coords are now relative to the frame (non-negative, inside bounds)
    assert m.get(a.id).geometry["x"] >= 0 and m.get(a.id).geometry["y"] >= 0
    # one undo dissolves the whole group back to top level
    h.undo()
    assert m.get(a.id).parent_id == m.root_id and m.get(b.id).parent_id == m.root_id
    assert frame.id not in m.nodes


def test_group_needs_two_nodes():
    m = ProjectModel()
    a = new_node("Button", "a", m.root_id)
    m.add(a, m.root_id)
    cmd, frame = grouping.group_command(m, [a.id], _name_factory())
    assert cmd is None and frame is None


def test_ungroup_restores_absolute_coords():
    m = ProjectModel()
    h = HistoryManager(m)
    a = new_node("Button", "a", m.root_id, geometry={"manager": "place", "x": 50, "y": 50, "width": 100, "height": 30})
    b = new_node("Label", "b", m.root_id, geometry={"manager": "place", "x": 200, "y": 120, "width": 80, "height": 28})
    m.add(a, m.root_id)
    m.add(b, m.root_id)
    cmd, frame = grouping.group_command(m, [a.id, b.id], _name_factory())
    h.do(cmd)
    un = grouping.ungroup_command(m, frame.id)
    h.do(un)
    assert m.get(a.id).parent_id == m.root_id
    assert m.get(a.id).geometry["x"] == 50 and m.get(a.id).geometry["y"] == 50  # back to absolute
    assert frame.id not in m.nodes


def test_guide_snaps_aligns_edges():
    # dragged box near another box's left edge should snap and report a guide
    moving = (103, 60, 100, 30)      # x,y,w,h — left edge 103
    others = [(100, 200, 80, 28)]    # left edge 100
    snapped_x, snapped_y, guides = guide_snaps(moving, others, threshold=6)
    assert snapped_x == 100          # snapped to the other's left edge
    assert any(g[0] == "v" for g in guides)
