"""FileUpload component (V3) code-generation tests."""
import ast

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_registry import build_default_registry
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.code_generator import generate_ui, generate_app

REG = build_default_registry()


def _model(props=None):
    m = ProjectModel()
    m.add(new_node("FileUpload", "upload_1", m.root_id, props=props or {},
                   geometry={"manager": "place", "x": 20, "y": 20, "width": 300, "height": 200}), m.root_id)
    return m


def test_fileupload_registered():
    assert "FileUpload" in REG.list_types()
    spec = REG.get_spec("FileUpload")
    keys = {f["key"] for f in spec["prop_schema"]}
    for k in ("extensions", "allow_multiple", "allow_folders", "allow_dnd",
              "max_size_mb", "show_name", "show_path", "editable_path", "show_clear"):
        assert k in keys, k


def test_generated_component_has_all_handlers():
    src = generate_ui(_model({"allow_multiple": True}), REG)
    ast.parse(src)
    for sym in ("class _FileUpload", "def _enable_file_dnd", "def browse_file",
                "def browse_multiple_files", "def browse_folder", "def on_file_drop",
                "def clear_file", "def validate_file", "def process_files",
                "def get_paths", "def get_path"):
        assert sym in src, sym


def test_instance_line_passes_config():
    src = generate_ui(_model({"allow_multiple": True, "allow_folders": True,
                              "extensions": "Images:*.png", "max_size_mb": 5,
                              "allow_dnd": False}), REG)
    assert "app.upload_1 = _FileUpload(app, " in src
    assert "allow_multiple=True" in src
    assert "allow_folders=True" in src
    assert "allow_dnd=False" in src
    assert "max_size_mb=5" in src
    assert "extensions='Images:*.png'" in src
    assert "app.upload_1.place(x=20, y=20)" in src
    ast.parse(src)


def test_fileupload_disables_geometry_propagation():
    # the component must keep its configured size (regression: it shrank to content)
    src = generate_ui(_model(), REG)
    assert "self.pack_propagate(False)" in src


def test_component_not_injected_when_unused():
    m = ProjectModel()
    m.add(new_node("Button", "b", m.root_id, props={"text": "hi"}), m.root_id)
    src = generate_ui(m, REG)
    assert "_FileUpload" not in src          # no bloat for projects without it
    ast.parse(src)


def test_app_with_fileupload_parses():
    ast.parse(generate_app(_model()))
    ast.parse(generate_ui(_model(), REG))


def test_drop_parser_handles_windows_and_spaced_paths():
    from visual_customtkinter_studio.widgets import fileupload as FU
    # backslash Windows path must survive intact (regression: tk.splitlist mangled it)
    assert FU.parse_drop_data(r"C:\Users\me\good.txt") == [r"C:\Users\me\good.txt"]
    # braced path with spaces + a second bare path
    assert FU.parse_drop_data("{C:/Users/me/a file.txt} C:/b.txt") == \
        ["C:/Users/me/a file.txt", "C:/b.txt"]
    # the generated component embeds the same algorithm
    assert "_parse_drop_data" in FU.COMPONENT_SOURCE


def test_generated_component_uses_manual_drop_parser_not_splitlist():
    src = generate_ui(_model(), REG)
    assert "_parse_drop_data" in src
    assert ".splitlist(" not in src      # the mangling API must not be CALLED
