"""Tests for the code generator (Task 3)."""
import ast

import pytest

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_registry import build_default_registry
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core import code_generator as cg
from visual_customtkinter_studio.core.code_generator import (
    generate_ui, generate_app, generate_single_file, safe_identifier,
)

REG = build_default_registry()


def _empty():
    return ProjectModel()


def _one_button(name="button", text="Click"):
    m = ProjectModel()
    m.add(new_node("Button", name, m.root_id, props={"text": text}), m.root_id)
    return m


def _two_same_name():
    m = ProjectModel()
    m.add(new_node("Button", "button", m.root_id, props={"text": "A"}), m.root_id)
    m.add(new_node("Button", "button", m.root_id, props={"text": "B"}), m.root_id)
    return m


def _nested():
    m = ProjectModel()
    frame = new_node("Frame", "frame", m.root_id)
    m.add(frame, m.root_id)
    m.add(new_node("Label", "label", frame.id, props={"text": "Inside"}), frame.id)
    return m


def test_generated_ui_is_valid_python():
    ast.parse(generate_ui(_one_button(), REG))


def test_generated_ui_creates_widget_attribute():
    src = generate_ui(_one_button(name="submit"), REG)
    assert "app.submit = ctk.CTkButton(" in src
    assert "app.submit.place(" in src


def test_duplicate_names_get_unique_identifiers():
    src = generate_ui(_two_same_name(), REG)
    ast.parse(src)
    # exactly one "app.button =" assignment; the second is renamed
    assert src.count("app.button = ") == 1
    assert "app.button_2 = " in src or "app.button2 = " in src


def test_invalid_name_sanitized():
    assert safe_identifier("2 my btn", set()).isidentifier()
    assert safe_identifier("", set()).isidentifier()
    assert safe_identifier("class", set()).isidentifier()  # keyword avoided


def test_nested_child_uses_parent_reference():
    src = generate_ui(_nested(), REG)
    ast.parse(src)
    assert "app.frame = ctk.CTkFrame(app" in src
    assert "app.label = ctk.CTkLabel(app.frame" in src


def test_empty_project_exports_runnable_app():
    ast.parse(generate_app(_empty()))
    ast.parse(generate_ui(_empty(), REG))


def test_app_has_user_region_markers():
    src = generate_app(_one_button())
    assert "# region: user-code" in src and "# endregion" in src
    assert '__name__ == "__main__"' in src


def test_command_prop_wires_to_app_method():
    m = ProjectModel()
    m.add(new_node("Button", "go", m.root_id, props={"text": "Go", "command": "on_go"}), m.root_id)
    src = generate_ui(m, REG)
    assert "command=app.on_go" in src
    ast.parse(src)


def test_font_props_fold_into_ctkfont():
    m = ProjectModel()
    m.add(new_node("Label", "t", m.root_id,
                   props={"text": "Hi", "font_family": "Roboto", "font_size": 20, "font_weight": "bold"}),
          m.root_id)
    src = generate_ui(m, REG)
    assert "ctk.CTkFont(" in src and "Roboto" in src
    ast.parse(src)


def test_app_injects_custom_code_into_user_region():
    m = _one_button()
    m.custom_code = "def greet(self):\n    print('hi', self.button)\n"
    src = generate_app(m)
    assert "def greet(self):" in src
    ast.parse(src)


def test_app_emits_stub_for_undefined_command():
    m = ProjectModel()
    m.add(new_node("Button", "go", m.root_id, props={"text": "Go", "command": "do_it"}), m.root_id)
    src = generate_app(m)          # no custom code defines do_it
    assert "def do_it(self):" in src
    ast.parse(src)


def test_app_does_not_duplicate_defined_command():
    m = ProjectModel()
    m.add(new_node("Button", "go", m.root_id, props={"command": "handler"}), m.root_id)
    m.custom_code = "def handler(self):\n    print('mine')\n"
    src = generate_app(m)
    assert src.count("def handler(self):") == 1
    ast.parse(src)


def test_app_without_custom_code_still_runnable():
    src = generate_app(_one_button())
    assert "def setup(self):" in src
    ast.parse(src)


def test_command_with_bad_names_still_produces_valid_python():
    for cmd in ["1handler", "return", "do it!", "class", "my-handler"]:
        m = ProjectModel()
        m.add(new_node("Button", "b", m.root_id, props={"command": cmd}), m.root_id)
        ui = generate_ui(m, REG)
        app = generate_app(m)
        ast.parse(ui)   # call site must be valid
        ast.parse(app)  # stub must be valid


def test_preview_export_overwrites_app_with_new_custom_code(tmp_path):
    m = _one_button()
    cg.export_project(m, REG, str(tmp_path))            # first write
    m.custom_code = "def extra(self):\n    return 7\n"
    cg.export_project(m, REG, str(tmp_path), overwrite_app=True)
    app_src = (tmp_path / "app.py").read_text(encoding="utf-8")
    assert "def extra(self):" in app_src                # preview sees new code


def test_export_default_preserves_existing_app(tmp_path):
    m = _one_button()
    cg.export_project(m, REG, str(tmp_path))
    p = tmp_path / "app.py"
    p.write_text(p.read_text(encoding="utf-8") + "\n# my hand edit\n", encoding="utf-8")
    cg.export_project(m, REG, str(tmp_path))            # default: must NOT clobber
    assert "# my hand edit" in p.read_text(encoding="utf-8")


def test_single_file_missing_marker_raises_not_scaffolds():
    first = generate_single_file(_one_button(), REG, None)
    damaged = first.replace("# endregion", "# end-region")  # user broke a marker
    with pytest.raises(cg.GeneratedRegionError):
        generate_single_file(_two_same_name(), REG, damaged)


def test_single_file_preserves_user_code_outside_region():
    first = generate_single_file(_one_button(), REG, None)
    ast.parse(first)
    assert "# region: generated" in first and "# endregion" in first
    # user adds a method AFTER the generated region (outside the markers)
    edited = first.replace(
        "if __name__",
        "    def my_handler(self):\n        return 42  # mine\n\n\nif __name__",
    )
    ast.parse(edited)
    again = generate_single_file(_two_same_name(), REG, edited)
    assert "return 42  # mine" in again       # user code survived
    assert "app.button = ctk.CTkButton" in again  # generated region refreshed
    ast.parse(again)
