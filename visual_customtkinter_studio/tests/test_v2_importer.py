"""V2 best-effort Python import tests."""
from visual_customtkinter_studio.core.widget_registry import build_default_registry
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core import importer, code_generator

REG = build_default_registry()


def test_import_roundtrips_this_tools_export():
    # build a project, generate our own build_ui, import it back
    m = ProjectModel()
    m.add(new_node("Entry", "name_entry", m.root_id, props={"placeholder_text": "Name"},
                   geometry={"manager": "place", "x": 40, "y": 40, "width": 160, "height": 32}), m.root_id)
    m.add(new_node("Button", "submit", m.root_id, props={"text": "Go", "command": "on_go"},
                   geometry={"manager": "place", "x": 40, "y": 90, "width": 140, "height": 32}), m.root_id)
    src = code_generator.generate_ui(m, REG)

    imported, report = importer.import_source(src, REG)
    names = {n.name: n for n in imported.nodes.values() if n.name != "App"}
    assert "name_entry" in names and "submit" in names
    assert names["name_entry"].type == "Entry"
    assert names["name_entry"].props.get("placeholder_text") == "Name"
    assert names["submit"].props.get("command") == "on_go"
    assert names["submit"].geometry["x"] == 40 and names["submit"].geometry["y"] == 90


def test_import_handwritten_class():
    code = (
        "import customtkinter as ctk\n"
        "class App(ctk.CTk):\n"
        "    def __init__(self):\n"
        "        super().__init__()\n"
        "        self.frame = ctk.CTkFrame(self, width=200, height=150)\n"
        "        self.frame.place(x=10, y=10)\n"
        "        self.lbl = ctk.CTkLabel(self.frame, text='Hi')\n"
        "        self.lbl.place(x=5, y=5)\n"
        "        self.btn = ctk.CTkButton(self, text='Click')\n"
        "        self.btn.pack()\n"
    )
    m, report = importer.import_source(code, REG)
    by_name = {n.name: n for n in m.nodes.values()}
    assert by_name["frame"].type == "Frame"
    assert by_name["lbl"].parent_id == by_name["frame"].id     # nesting recovered
    assert by_name["lbl"].props.get("text") == "Hi"
    assert by_name["btn"].geometry["manager"] == "pack"


def test_import_reports_unsupported_and_nonliteral():
    code = (
        "import customtkinter as ctk\n"
        "class App(ctk.CTk):\n"
        "    def __init__(self):\n"
        "        self.c = ctk.CTkCanvas(self)\n"              # unsupported widget
        "        self.b = ctk.CTkButton(self, text=some_var)\n"  # non-literal kwarg
    )
    m, report = importer.import_source(code, REG)
    joined = " | ".join(report)
    assert "CTkCanvas" in joined
    assert "non-literal" in joined


def test_import_empty_reports_nothing_found():
    m, report = importer.import_source("x = 1\n", REG)
    assert any("No recognizable" in r for r in report)
