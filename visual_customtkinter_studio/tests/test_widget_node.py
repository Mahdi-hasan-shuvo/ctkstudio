"""Tests for the widget node model (Task 1)."""
from visual_customtkinter_studio.core.widget_node import WidgetNode, new_node


def test_new_node_has_unique_id():
    a = new_node("Button", "btn1", None)
    b = new_node("Button", "btn2", None)
    assert a.id != b.id
    assert len(a.id) >= 8
    assert a.type == "Button"
    assert a.name == "btn1"


def test_new_node_defaults():
    n = new_node("Label", "lbl", None)
    assert n.parent_id is None
    assert isinstance(n.props, dict)
    assert n.geometry["manager"] == "place"
    assert n.geometry["x"] == 0 and n.geometry["y"] == 0
    assert n.geometry["width"] > 0 and n.geometry["height"] > 0
    assert n.children == []


def test_new_node_overrides():
    n = new_node("Button", "b", "parent-id", props={"text": "Hi"}, geometry={"manager": "place", "x": 5, "y": 6, "width": 10, "height": 11})
    assert n.parent_id == "parent-id"
    assert n.props["text"] == "Hi"
    assert n.geometry["x"] == 5 and n.geometry["height"] == 11


def test_node_is_dataclass_roundtrippable():
    n = new_node("Entry", "e", None)
    # fields we rely on downstream must exist
    for field in ("id", "type", "name", "parent_id", "props", "geometry", "children"):
        assert hasattr(n, field)
