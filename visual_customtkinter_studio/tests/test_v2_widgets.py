"""V2 widget registry + code generation tests."""
import ast

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_registry import build_default_registry
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.code_generator import generate_ui, generate_app
from visual_customtkinter_studio.widgets import composite

REG = build_default_registry()


def _model_with(type_key, props=None):
    m = ProjectModel()
    m.add(new_node(type_key, type_key.lower() + "_1", m.root_id, props=props or {}), m.root_id)
    return m


def test_input_widgets_registered():
    types = set(REG.list_types())
    for t in ["ComboBox", "Search", "Password", "NumberInput", "DateInput",
              "FilePicker", "FolderPicker"]:
        assert t in types, t
    assert "Input" in REG.categories()


def test_combobox_values_emitted_as_list():
    m = _model_with("ComboBox", {"values": "Red, Green, Blue"})
    src = generate_ui(m, REG)
    assert "values=['Red', 'Green', 'Blue']" in src
    ast.parse(src)


def test_filepicker_generates_browse_handler():
    m = _model_with("FilePicker", {"placeholder_text": "Pick", "button_text": "Open",
                                    "file_types": "Images:*.png;*.jpg | All:*.*", "multiple": True})
    src = generate_ui(m, REG)
    assert "askopenfilenames" in src           # multiple -> plural API
    assert "filetypes=[('Images', '*.png *.jpg'), ('All', '*.*')]" in src
    assert "app.browse_filepicker_1 = _browse_filepicker_1" in src
    assert ".configure(command=app.browse_filepicker_1)" in src
    ast.parse(src)


def test_filepicker_single_uses_askopenfilename():
    m = _model_with("FilePicker", {"multiple": False})
    src = generate_ui(m, REG)
    assert "askopenfilename(" in src and "askopenfilenames" not in src
    ast.parse(src)


def test_folderpicker_uses_askdirectory():
    m = _model_with("FolderPicker")
    src = generate_ui(m, REG)
    assert "askdirectory()" in src
    ast.parse(src)


def test_password_entry_has_show():
    m = _model_with("Password", {"placeholder_text": "pw", "show": "*"})
    src = generate_ui(m, REG)
    assert "show='*'" in src
    ast.parse(src)


def test_parse_filetypes():
    assert composite.parse_filetypes("Images:*.png;*.jpg | All:*.*") == [
        ("Images", "*.png *.jpg"), ("All", "*.*")]
    assert composite.parse_filetypes("") == [("All files", "*.*")]


def test_full_app_with_picker_parses():
    m = _model_with("FilePicker", {"multiple": True})
    ast.parse(generate_app(m))
    ast.parse(generate_ui(m, REG))


# --- Phase 2 composites/containers ---------------------------------------
def test_advanced_widgets_registered():
    types = set(REG.list_types())
    for t in ["Tabview", "ScrollableFrame", "Table", "Navigation"]:
        assert t in types, t
    assert "Advanced" in REG.categories()


def test_tabview_generates_tabs_and_parents_children():
    m = ProjectModel()
    tv = new_node("Tabview", "tabs_1", m.root_id, props={"tabs": "One, Two"})
    m.add(tv, m.root_id)
    child = new_node("Button", "b1", tv.id, props={"text": "X"},
                     geometry={"manager": "place", "x": 10, "y": 10, "width": 80, "height": 30, "slot": "Two"})
    m.add(child, tv.id)
    src = generate_ui(m, REG)
    assert "app.tabs_1.add('One')" in src and "app.tabs_1.add('Two')" in src
    assert "app.tabs_1.tab('Two')" in src       # child parented into its slot
    ast.parse(src)


def test_table_generates_grid():
    m = _model_with("Table", {"columns": "A, B", "rows": "1:2 | 3:4"})
    src = generate_ui(m, REG)
    assert "_cols =" in src and ".grid(" in src
    ast.parse(src)


def test_navigation_generates_buttons():
    m = _model_with("Navigation", {"title": "Nav", "items": "Home, Away"})
    src = generate_ui(m, REG)
    assert "'Home'" in src and "CTkButton" in src
    ast.parse(src)


def test_scrollableframe_is_container_and_parses():
    m = ProjectModel()
    sf = new_node("ScrollableFrame", "sf_1", m.root_id)
    m.add(sf, m.root_id)
    m.add(new_node("Label", "l1", sf.id, props={"text": "inside"}), sf.id)
    src = generate_ui(m, REG)
    assert "ctk.CTkScrollableFrame(app" in src
    assert "ctk.CTkLabel(app.sf_1" in src        # child parented into the scroll frame
    ast.parse(src)
