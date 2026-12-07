"""Tests for the project serializer (Task 4)."""
import json

import pytest

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.project_serializer import (
    save, load, to_dict, from_dict, ProjectLoadError,
)


def _sample():
    m = ProjectModel()
    frame = new_node("Frame", "frame", m.root_id)
    m.add(frame, m.root_id)
    btn = new_node("Button", "go", frame.id, props={"text": "Go"}, geometry={"manager": "place", "x": 7, "y": 8, "width": 120, "height": 30})
    m.add(btn, frame.id)
    m.set_settings(title="Demo")
    return m, frame, btn


def test_roundtrip_preserves_tree(tmp_path):
    m, frame, btn = _sample()
    path = tmp_path / "proj.vcts.json"
    save(m, str(path))
    loaded = load(str(path))
    assert set(loaded.nodes) == set(m.nodes)
    lb = loaded.get(btn.id)
    assert lb.type == "Button" and lb.props["text"] == "Go"
    assert lb.geometry["x"] == 7 and lb.geometry["height"] == 30
    assert lb.parent_id == frame.id
    assert btn.id in [c.id for c in loaded.children_of(frame.id)]
    assert loaded.settings["title"] == "Demo"
    assert loaded.root_id == m.root_id


def test_to_from_dict_roundtrip():
    m, _, btn = _sample()
    d = to_dict(m)
    m2 = from_dict(d)
    assert m2.get(btn.id).props["text"] == "Go"


def test_load_missing_keys_raises(tmp_path):
    path = tmp_path / "bad.vcts.json"
    path.write_text(json.dumps({"hello": "world"}), encoding="utf-8")
    with pytest.raises(ProjectLoadError):
        load(str(path))


def test_load_non_json_raises(tmp_path):
    path = tmp_path / "junk.vcts.json"
    path.write_text("this is not json {{{", encoding="utf-8")
    with pytest.raises(ProjectLoadError):
        load(str(path))


def test_from_dict_bad_nodes_raises():
    with pytest.raises(ProjectLoadError):
        from_dict({"version": 1, "settings": {}, "root_id": "x", "nodes": None})


def test_from_dict_bad_settings_raises():
    node = {"id": "x", "type": "Window", "name": "a", "parent_id": None,
            "props": {}, "geometry": {}, "children": []}
    with pytest.raises(ProjectLoadError):
        from_dict({"version": 1, "settings": "oops", "root_id": "x", "nodes": [node]})


def test_custom_code_preserved(tmp_path):
    m, _, _ = _sample()
    path = tmp_path / "proj.vcts.json"
    save(m, str(path), custom_code="def foo():\n    return 1\n")
    loaded = load(str(path))
    assert "def foo" in loaded.custom_code
