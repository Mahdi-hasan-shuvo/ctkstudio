"""Regression tests for V2 review findings."""
import ast

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.widget_registry import build_default_registry
from visual_customtkinter_studio.core import code_generator, importer
from visual_customtkinter_studio.core import component_store as CS
from visual_customtkinter_studio.widgets import composite
from visual_customtkinter_studio.designer import grouping

REG = build_default_registry()


# #1 / #4 — prune descendants whose ancestor is also selected
def test_prune_covered_drops_descendants():
    m = ProjectModel()
    frame = new_node("Frame", "f", m.root_id)
    m.add(frame, m.root_id)
    child = new_node("Button", "b", frame.id)
    m.add(child, frame.id)
    assert grouping.prune_covered(m, [frame.id, child.id]) == [frame.id]
    assert set(grouping.prune_covered(m, [child.id])) == {child.id}


# #2 — stale Tabview slot must fall back, not emit .tab('Missing')
def test_tabview_stale_slot_falls_back():
    m = ProjectModel()
    tv = new_node("Tabview", "tv", m.root_id, props={"tabs": "Home, About"})
    m.add(tv, m.root_id)
    child = new_node("Button", "b", tv.id, props={"text": "X"},
                     geometry={"manager": "place", "x": 5, "y": 5, "width": 60, "height": 28, "slot": "Tab 2"})
    m.add(child, tv.id)
    src = code_generator.generate_ui(m, REG)
    assert ".tab('Tab 2')" not in src        # stale tab not referenced
    assert ".tab('Home')" in src             # fell back to a real tab
    ast.parse(src)


# #3 — duplicate tab names deduped
def test_tab_names_dedupes():
    node = new_node("Tabview", "tv", None, props={"tabs": "A, A, B"})
    assert composite.tab_names(node) == ["A", "B"]
    m = ProjectModel()
    tv = new_node("Tabview", "tv", m.root_id, props={"tabs": "A, A"})
    m.add(tv, m.root_id)
    src = code_generator.generate_ui(m, REG)
    assert src.count("app.tv.add('A')") == 1
    ast.parse(src)


# #5 — ungroup a nested frame keeps children at the correct level + position
def test_ungroup_nested_frame_reparents_to_actual_parent():
    m = ProjectModel()
    outer = new_node("Frame", "outer", m.root_id,
                     geometry={"manager": "place", "x": 100, "y": 100, "width": 400, "height": 300})
    m.add(outer, m.root_id)
    grp = new_node("Frame", "grp", outer.id,
                   geometry={"manager": "place", "x": 20, "y": 20, "width": 200, "height": 150})
    m.add(grp, outer.id)
    kid = new_node("Button", "kid", grp.id,
                   geometry={"manager": "place", "x": 10, "y": 10, "width": 80, "height": 30})
    m.add(kid, grp.id)
    cmd = grouping.ungroup_command(m, grp.id)
    cmd.apply()
    assert m.get(kid.id).parent_id == outer.id              # stays under outer, not root
    assert m.get(kid.id).geometry["x"] == 30                # 20 (grp) + 10 (kid)
    assert grp.id not in m.nodes


# #6 — component filenames do not collide for distinct display names
def test_component_filenames_distinct(tmp_path):
    m = ProjectModel()
    a = new_node("Button", "a", m.root_id)
    m.add(a, m.root_id)
    tpl = CS.capture(m, a.id)
    CS.save_component("My Comp", tpl, store_dir=str(tmp_path))
    CS.save_component("My/Comp", tpl, store_dir=str(tmp_path))
    names = CS.list_components(store_dir=str(tmp_path))
    assert "My Comp" in names and "My/Comp" in names        # both survive
    assert CS.load_component("My/Comp", store_dir=str(tmp_path)) is not None


# #7 — file picker derived names don't collide with another widget
def test_filepicker_derived_names_unique():
    m = ProjectModel()
    m.add(new_node("FilePicker", "file", m.root_id), m.root_id)
    m.add(new_node("Entry", "file_entry", m.root_id, props={"placeholder_text": "x"}), m.root_id)
    src = code_generator.generate_ui(m, REG)
    ast.parse(src)
    # the picker's entry and the standalone entry must be different attributes
    assert src.count("app.file_entry = ") <= 1


# #8 — importer skips (and reports) widgets created inside a loop
def test_importer_skips_loop_widgets():
    code = (
        "import customtkinter as ctk\n"
        "class App(ctk.CTk):\n"
        "    def __init__(self):\n"
        "        self.ok = ctk.CTkButton(self, text='ok')\n"
        "        for i in range(3):\n"
        "            self.btn = ctk.CTkButton(self, text='x')\n"
    )
    m, report = importer.import_source(code, REG)
    names = {n.name for n in m.nodes.values()}
    assert "ok" in names
    assert "btn" not in names                               # loop widget skipped
    assert any("loop" in r.lower() for r in report)


# #10 — importer does not coerce a list kwarg into a bogus string
def test_composites_disable_geometry_propagation():
    # regression: composite frames shrank to their content in the exported app,
    # so canvas/preview/export sizes disagreed. They must keep the intended size.
    fp = ProjectModel()
    fp.add(new_node("FilePicker", "fp", fp.root_id,
                    geometry={"manager": "place", "x": 0, "y": 0, "width": 490, "height": 40}), fp.root_id)
    assert "pack_propagate(False)" in code_generator.generate_ui(fp, REG)

    tb = ProjectModel()
    tb.add(new_node("Table", "tb", tb.root_id), tb.root_id)
    assert "grid_propagate(False)" in code_generator.generate_ui(tb, REG)

    nav = ProjectModel()
    nav.add(new_node("Navigation", "nav", nav.root_id), nav.root_id)
    assert "pack_propagate(False)" in code_generator.generate_ui(nav, REG)


def test_importer_skips_list_kwargs_except_values():
    code = (
        "import customtkinter as ctk\n"
        "class App(ctk.CTk):\n"
        "    def __init__(self):\n"
        "        self.b = ctk.CTkButton(self, fg_color=['#fff', '#000'], text='ok')\n"
    )
    m, report = importer.import_source(code, REG)
    b = next(n for n in m.nodes.values() if n.name == "b")
    assert "fg_color" not in b.props                        # not a joined string
    assert b.props.get("text") == "ok"
