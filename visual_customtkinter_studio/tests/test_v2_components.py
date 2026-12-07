"""V2 custom-component store tests."""
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core import component_store as CS
from visual_customtkinter_studio.core.history_manager import HistoryManager, AddSubtreeCommand


def _frame_with_children():
    m = ProjectModel()
    frame = new_node("Frame", "card", m.root_id,
                     geometry={"manager": "place", "x": 20, "y": 20, "width": 200, "height": 120})
    m.add(frame, m.root_id)
    m.add(new_node("Label", "title", frame.id, props={"text": "Hi"}), frame.id)
    m.add(new_node("Button", "ok", frame.id, props={"text": "OK"}), frame.id)
    return m, frame


def test_capture_includes_subtree():
    m, frame = _frame_with_children()
    tpl = CS.capture(m, frame.id)
    assert tpl["root"] == frame.id
    assert len(tpl["nodes"]) == 3                 # frame + 2 children


def test_instantiate_remaps_ids_and_preserves_structure():
    m, frame = _frame_with_children()
    tpl = CS.capture(m, frame.id)
    nodes, root_id = CS.instantiate(tpl, m.root_id)
    old_ids = {n["id"] for n in tpl["nodes"]}
    new_ids = {n.id for n in nodes}
    assert old_ids.isdisjoint(new_ids)            # all fresh ids
    assert nodes[0].id == root_id and nodes[0].parent_id == m.root_id
    # children of the new root are the other two new nodes
    assert len(nodes[0].children) == 2
    assert set(nodes[0].children) == {nodes[1].id, nodes[2].id}


def test_save_list_load_roundtrip(tmp_path):
    m, frame = _frame_with_children()
    tpl = CS.capture(m, frame.id)
    CS.save_component("My Card", tpl, store_dir=str(tmp_path))
    assert "My Card" in CS.list_components(store_dir=str(tmp_path))
    loaded = CS.load_component("My Card", store_dir=str(tmp_path))
    assert len(loaded["nodes"]) == 3


def test_instantiate_into_model_via_command():
    m, frame = _frame_with_children()
    tpl = CS.capture(m, frame.id)
    h = HistoryManager(m)
    nodes, root_id = CS.instantiate(tpl, m.root_id)
    h.do(AddSubtreeCommand(m, nodes, m.root_id))
    assert root_id in m.nodes
    assert len(m.children_of(root_id)) == 2
    h.undo()                                       # one undo removes the whole instance
    assert root_id not in m.nodes


def test_delete_component(tmp_path):
    m, frame = _frame_with_children()
    CS.save_component("X", CS.capture(m, frame.id), store_dir=str(tmp_path))
    CS.delete_component("X", store_dir=str(tmp_path))
    assert "X" not in CS.list_components(store_dir=str(tmp_path))
