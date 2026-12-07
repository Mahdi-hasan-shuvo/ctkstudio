"""Opening a project draws it by executing generated lines, so nothing in a
project file may turn into code other than plain literals."""
import ast
import builtins

import pytest

from visual_customtkinter_studio.core import code_generator as cg
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.widget_registry import build_default_registry

REG = build_default_registry()
EVIL = "0) or pwned() or (0"
STRING = "'); pwned(); ('"


def _calls(src):
    return {n.func.id for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}


@pytest.mark.parametrize("kind", REG.list_types())
def test_project_values_never_become_code(kind):
    props = {k: STRING for k in REG.get_spec(kind)["defaults"]}
    props.update({f["key"]: STRING for f in REG.get_spec(kind)["prop_schema"] if f["kind"] != "int"})
    props["text=pwned(), x"] = 1                         # a hostile property *name*
    for geometry in ({}, {"manager": "grid", "row": EVIL, "column": EVIL}, {"manager": EVIL, "slot": STRING}):
        m = ProjectModel()
        m.add(new_node(kind, STRING, m.root_id, props=props, geometry=geometry), m.root_id)
        try:
            src = cg.generate_ui(m, REG)
        except ValueError:
            continue                                     # refusing is fine
        assert "pwned" not in _calls(src)
        assert _calls(src) <= set(dir(builtins)) | {"_FileUpload", "_enable_file_dnd"}


def test_loading_rejects_non_numeric_geometry():
    from visual_customtkinter_studio.core.project_serializer import ProjectLoadError, from_dict, to_dict
    m = ProjectModel()
    m.add(new_node("Button", "b", m.root_id, geometry={"manager": "grid", "row": EVIL}), m.root_id)
    with pytest.raises(ProjectLoadError):
        from_dict(to_dict(m))
