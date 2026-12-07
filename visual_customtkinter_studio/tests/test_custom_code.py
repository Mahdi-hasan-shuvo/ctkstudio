"""Custom code must work in the exported app exactly as the user wrote it."""
import ast
import subprocess
import sys

import pytest

from visual_customtkinter_studio.core import code_generator as cg
from visual_customtkinter_studio.core.history_manager import HistoryManager, RemoveCommand
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.widget_registry import build_default_registry

REG = build_default_registry()
CODE = '''\
import os
from collections import Counter

COUNT = {"n": 0}   # a global
LIMIT: int = 3


def helper(x):
    return x * 2


class Job:
    name = "job"


# handler
def on_go(self):
    text = """Text
  with odd indentation"""
    for _ in range(LIMIT):
        COUNT["n"] += helper(1)
    print(os.path.basename("a/b"), COUNT["n"], Job.name, self.LIMIT, Counter("aab")["a"])
    print(repr(text))


@staticmethod
def util():
    return 7
'''


def _model(code=CODE, **props):
    m = ProjectModel()
    m.custom_code = code
    m.add(new_node("Button", "go", m.root_id, props={"text": "Go", "command": "on_go", **props}), m.root_id)
    return m


def _run(folder, call):
    p = subprocess.run([sys.executable, "-c", f"import app; a = app.App(); a.update(); {call}; a.destroy()"],
                       cwd=folder, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    return p.stdout


@pytest.mark.parametrize("single", [False, True])
def test_imports_globals_helpers_and_classes_are_visible_in_handlers(tmp_path, single):
    m = _model()
    m.add(new_node("FileUpload", "up", m.root_id), m.root_id)
    if single:
        (tmp_path / "app.py").write_text(cg.generate_single_file(m, REG, None), encoding="utf-8")
    else:
        cg.export_project(m, REG, str(tmp_path))
    out = _run(tmp_path, "a.go.invoke(); print(a.util())")       # through the real button
    assert "b 6 job 3 2" in out and "7" in out
    assert r"'Text\n  with odd indentation'" in out               # strings are not re-indented


def test_error_lines_map_back_to_the_custom_code_tab():
    src, line_map = cg.generate_app_with_map(_model())
    app_lines, code_lines = src.splitlines(), CODE.splitlines()
    assert line_map
    for app_line, custom_line in line_map.items():
        assert app_lines[app_line - 1].strip() == code_lines[custom_line - 1].strip()


def test_broken_custom_code_is_still_written_out():
    assert "def oops(:" in cg.generate_app(_model("def oops(:"))


def test_commands_may_use_window_methods():
    src = cg.generate_app(_model("", command="destroy"))
    assert "def destroy" not in src                               # a stub would break closing
    ast.parse(src)


def test_reexport_reports_handlers_the_kept_file_lacks():
    m = _model("", command="brand_new")
    assert cg.missing_handlers(m, "class App:\n    def other(self): pass") == ["brand_new"]
    assert cg.missing_handlers(m, "class App:\n    def brand_new(self): pass") == []


def test_single_file_regeneration_keeps_user_code_and_adds_components():
    first = cg.generate_single_file(_model(), REG, None)
    edited = first.replace("# handler", "# MY EDIT")
    m = _model()
    m.add(new_node("FileUpload", "up", m.root_id), m.root_id)
    again = cg.generate_single_file(m, REG, edited)
    assert "# MY EDIT" in again and "class _FileUpload" in again
    ast.parse(again)


def test_observers_run_once_per_command_with_the_history_up_to_date():
    m = _model()
    h, seen = HistoryManager(m), []
    m.subscribe(lambda: seen.append((h.can_undo(), h.can_redo())))
    first = m.get(m.root_id).children[0]
    m.add(new_node("Label", "l", m.root_id), m.root_id)
    seen.clear()
    h.do(RemoveCommand(m, first))
    h.undo()
    assert seen == [(True, False), (False, True)]
    assert m.get(m.root_id).children[0] == first                  # stacking order restored
