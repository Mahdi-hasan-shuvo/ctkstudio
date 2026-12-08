"""Imported programs keep their own source: a visual edit changes only that widget's code."""
import difflib
import json
import pathlib
import subprocess
import sys

import pytest

from visual_customtkinter_studio.core import code_generator as cg
from visual_customtkinter_studio.core import project_serializer, source_sync
from visual_customtkinter_studio.core.code_sync import CodeSyncError
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.tests.test_code_sync import CLASS_APP, DASHBOARD, MAIN_APP, REG, SCRIPT_APP, SCROLL_APP

# the program from the bug report: studio widgets, Browse handlers and a module-level command
FORM = (pathlib.Path(__file__).parent / "data" / "browse_form.txt").read_text(encoding="utf-8")


def load(code):
    model = ProjectModel()
    source_sync.load(model, code, REG)
    return model


def named(model):
    return {n.name: n for n in model.nodes.values()}


def changed(before, after):
    """(removed lines, added lines), without indentation."""
    diff = [d for d in difflib.ndiff(before.splitlines(), after.splitlines()) if d[:2] in ("- ", "+ ")]
    return [d[2:].strip() for d in diff if d[0] == "-"], [d[2:].strip() for d in diff if d[0] == "+"]


@pytest.mark.parametrize("code", [CLASS_APP, SCRIPT_APP, MAIN_APP, SCROLL_APP, DASHBOARD])
def test_import_then_export_gives_back_the_same_file(code, tmp_path):
    model = load(code)
    assert len(model.nodes) > 2
    cg.export_project(model, REG, str(tmp_path))
    assert (tmp_path / "app.py").read_text(encoding="utf-8") == code
    assert cg.generate_single_file(model, REG, None) == cg.generate_ui(model, REG) == code
    again = project_serializer.from_dict(json.loads(json.dumps(project_serializer.to_dict(model))))
    assert source_sync.render(again, REG) == code


def test_each_visual_edit_changes_only_its_own_code():
    model = load(FORM)
    start = model.custom_code
    assert start.startswith(FORM.rstrip("\n"))          # only the missing start lines were added
    nodes = named(model)
    nodes["start_btn"].geometry.update(x=12, height=70)
    nodes["filename_button"].props["text"] = "Open"
    nodes["filename"].geometry["y"] = 90
    removed, added = changed(start, source_sync.render(model, REG))
    assert added == [
        "app.filename.place(x=5, y=90)",
        "app.filename_button = ctk.CTkButton(app.filename, text='Open', width=80)",
        "app.start_btn = ctk.CTkButton(app, width=710, height=70, font=ctk.CTkFont(weight='bold'), text='Start', "
        "state='normal',command=start_process)",
        "app.start_btn.place(x=12, y=390),",
    ]
    assert len(removed) == 4


def test_browse_and_commands_still_work_after_editing_and_export(tmp_path):
    model = load(FORM.replace("def start_process():\n    pass", "def start_process():\n    print('START', items)"))
    nodes = named(model)
    nodes["filename_button"].props["text"] = "Open"
    nodes["sixth_file"].geometry["x"] = 350
    for kind in ("FilePicker", "FileUpload"):           # and ones added in the designer
        spec = REG.get_spec(kind)
        model.add(new_node(kind, "new_" + kind.lower(), model.root_id, props=dict(spec["defaults"])), model.root_id)
    model.custom_code = source_sync.render(model, REG)
    cg.export_project(model, REG, str(tmp_path))
    (tmp_path / "picked.txt").write_text("x")
    check = '''
import app, tkinter.filedialog as fd
fd.askopenfilename = lambda **k: "picked.txt"
a = app.App(); a.update()
for name in ("filename", "second_file", "third_file", "fourth_file", "fifth_file", "sixth_file", "new_filepicker"):
    getattr(a, name + "_button").invoke()
    assert getattr(a, name + "_entry").get() == "picked.txt", name
a.start_btn.invoke()
a.new_fileupload._browse() if hasattr(a.new_fileupload, "_browse") else a.new_fileupload.browse()
print(a.filename_button.cget("text"), a.sixth_file.winfo_x(), a.new_fileupload.winfo_class())
a.destroy()
'''
    p = subprocess.run([sys.executable, "-c", check], cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0 and not p.stderr, p.stderr
    assert p.stdout.split("\n")[:2] == ["START []", "Open 350 Frame"]


def test_layout_properties_and_settings_of_a_class_program():
    model = load(CLASS_APP)
    nodes = named(model)
    nodes["user"].geometry = {"manager": "place", "x": 7, "y": 8, "width": 210, "height": 28}
    nodes["ok"].props["fg_color"] = "red"
    nodes["header"].props["text_color"] = "blue"        # set by a later configure()
    nodes["header"].props["font_size"] = 30
    model.settings.update(title="Sign in", width=500)
    out = source_sync.render(model, REG)
    _, added = changed(CLASS_APP, out)
    assert added == [
        "self.title('Sign in')",
        'self.geometry("500x360")',
        "header = ctk.CTkLabel(self, text=TITLE, font=ctk.CTkFont(family='Arial', size=30, weight='bold'))",
        'self.user = ctk.CTkEntry(self, height=28, placeholder_text="User", width=210)'.replace("height=28, ", ""),
        "self.user.place(x=7, y=8)",
        "header.configure(text_color='blue')",
        "self.ok = ctk.CTkButton(self.bar, fg_color='red', text=\"Log in\", command=self.login)",
    ]


def test_a_widget_made_in_a_loop_can_be_edited_alone():
    model = load(DASHBOARD)
    label = next(n for n in model.nodes.values() if n.props.get("text") == "Email:")
    label.props["text"] = "E-mail"
    out = source_sync.render(model, REG)
    texts = [n.props.get("text") for n in load(out).nodes.values()]
    assert {"Name:", "E-mail", "Phone:"} <= set(texts) and "Email:" not in texts
    before, after = DASHBOARD.split("        for i, field in"), out.split("        label = ")
    assert out.startswith(before[0])                    # everything around the loop is untouched
    assert out.endswith(DASHBOARD[DASHBOARD.index("        customtkinter.CTkProgressBar("):])
    assert out.count("self.inputs.append(box)") == 3


def test_deleting_a_widget_that_code_still_uses_is_refused_with_the_line():
    model = load(FORM)
    entry = named(model)["filename_entry"]
    model.remove(entry.id)
    with pytest.raises(CodeSyncError) as e:
        source_sync.render(model, REG)
    assert "filename_entry" in FORM.splitlines()[e.value.line - 1]

    model = load(FORM)
    model.remove(named(model)["amount"].id)
    removed, added = changed(model.custom_code, source_sync.render(model, REG))
    assert added == [] and len(removed) == 2 and all("app.amount" in line for line in removed)
