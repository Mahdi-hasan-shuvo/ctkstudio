"""Regression tests distilled from the V2 QA audit.

These lock in two load-bearing guarantees: every registered widget exports to
valid Python, and the file-picker browse handlers generate correct wiring.
"""
import ast

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_registry import build_default_registry
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.code_generator import generate_ui, generate_app

REG = build_default_registry()


def test_every_registered_widget_exports_valid_python():
    m = ProjectModel()
    y = 10
    for t in REG.list_types():
        w, h = REG.get_spec(t)["default_size"]
        n = new_node(t, t.lower() + "_1", m.root_id, props=dict(REG.get_spec(t)["defaults"]),
                     geometry={"manager": "place", "x": 10, "y": y, "width": w, "height": h})
        m.add(n, m.root_id)
        y += h + 6
    ast.parse(generate_ui(m, REG))     # every widget -> valid build_ui
    ast.parse(generate_app(m))         # valid app.py


def test_filepicker_single_and_multiple_handlers():
    m = ProjectModel()
    m.add(new_node("FilePicker", "one", m.root_id,
                   props={"file_types": "Images:*.png", "multiple": False}), m.root_id)
    m.add(new_node("FilePicker", "many", m.root_id,
                   props={"file_types": "Text:*.txt", "multiple": True}), m.root_id)
    m.add(new_node("FolderPicker", "dir", m.root_id), m.root_id)
    src = generate_ui(m, REG)
    ast.parse(src)
    assert "askopenfilename(" in src                 # single
    assert "askopenfilenames(" in src                # multiple
    assert "app.many_files = list(paths)" in src     # multiple exposes a list var
    assert "askdirectory()" in src                   # folder
    assert "app.browse_one = _browse_one" in src
    assert "app.one_button.configure(command=app.browse_one)" in src
