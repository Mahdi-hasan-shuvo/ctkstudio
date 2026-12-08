"""Pasted programs: widgets move to the design, everything else stays as code.

The strongest check is behavioural: the exported app must look and act like the
program that was pasted. Each sample therefore runs twice in real processes.
"""
import ast
import json
import subprocess
import sys

import pytest

from visual_customtkinter_studio.core import code_generator as cg
from visual_customtkinter_studio.core import code_sync, project_serializer
from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.widget_registry import build_default_registry

REG = build_default_registry()

CLASS_APP = '''\
import customtkinter as ctk

TITLE = "Login"
ctk.set_appearance_mode("dark")


class LoginApp(ctk.CTk):
    WIDTH = 420

    def __init__(self):
        super().__init__()
        self.title(TITLE)
        self.geometry(f"{LoginApp.WIDTH}x360")
        self.resizable(False, False)
        self.attempts = 0
        self.grid_columnconfigure(0, weight=1)
        header = ctk.CTkLabel(self, text=TITLE, font=("Arial", 22, "bold"))
        header.grid(row=0, column=0, pady=(20, 10), sticky="ew")
        self.user = ctk.CTkEntry(self, placeholder_text="User", width=200)
        self.user.grid(row=1, column=0, padx=20, pady=5, sticky="ew")
        self.build_buttons()
        self.user.bind("<Return>", lambda event: self.login())
        header.configure(text_color="orange")

    def build_buttons(self):
        # a frame with the actions
        self.bar = ctk.CTkFrame(self)
        self.bar.grid(row=2, column=0, pady=10)
        self.ok = ctk.CTkButton(self.bar, text="Log in", command=self.login)
        self.ok.pack(side="left", padx=6, pady=6)
        ctk.CTkButton(self.bar, text="Clear", width=80, command=lambda: self.user.delete(0, "end")).pack(side="left")
        for i in range(len("ab")):
            ctk.CTkCheckBox(self.bar, text=f"Opt {i}").pack(side="left")

    def login(self):
        """Keep
      this docstring exactly."""
        self.attempts += 1
        print("LOGIN", self.user.get(), self.attempts)


if __name__ == "__main__":
    app = LoginApp()
    app.mainloop()
'''

SCRIPT_APP = '''\
import customtkinter as ctk
from functools import partial

names = ["a", "b"]
count = 0

def on_go():
    global count
    count += 1
    result.configure(text=f"{entry.get()} {count} {var.get()}")
    print("GO", result.cget("text"))

root = ctk.CTk()
root.title("Script")
root.geometry("400x420")
var = ctk.StringVar(value="x")
entry = ctk.CTkEntry(root)
entry.pack(pady=12, fill="x", padx=30)
entry.insert(0, "hello")
button = ctk.CTkButton(root, text="Go", command=on_go)
button.pack()
switch = ctk.CTkSwitch(root, text="", variable=var, onvalue="on", offvalue="off")
switch.pack(pady=3)
result = ctk.CTkLabel(root, text="")
result.pack(pady=8)
tabs = ctk.CTkTabview(root, height=120)
tabs.pack()
first = tabs.add("One")
tabs.add("Two")
ctk.CTkLabel(first, text="in one").pack(padx=9)
ctk.CTkButton(tabs.tab("Two"), text="in two").pack()
for n in names:
    ctk.CTkLabel(root, text=n).pack()
root.mainloop()
'''

MAIN_APP = '''\
import customtkinter as ctk

def main():
    app = ctk.CTk()
    app.title("Main")
    app.geometry("300x200")
    box = ctk.CTkEntry(app)
    box.place(relx=0.5, rely=0.3, anchor="center")
    def go():
        print("GO", box.get())
    send = ctk.CTkButton(app, text="Send", command=go)
    send.place(x=20, y=120)
    app.mainloop()

if __name__ == "__main__":
    main()
'''

DASHBOARD = '''\
import customtkinter

customtkinter.set_appearance_mode("dark")
FIELDS = ["Name", "Email", "Phone"]


class App(customtkinter.CTk):
    def __init__(self):
        super().__init__()
        self.title("Dashboard")
        self.geometry(f"{1000}x{560}")
        self.grid_columnconfigure(1, weight=1)
        self.grid_columnconfigure((2, 3), weight=0)
        self.grid_rowconfigure((0, 1, 2), weight=1)

        self.sidebar = customtkinter.CTkFrame(self, width=180, corner_radius=0)
        self.sidebar.grid(row=0, column=0, rowspan=4, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_rowconfigure(4, weight=1)
        self.logo = customtkinter.CTkLabel(self.sidebar, text="Logo", font=customtkinter.CTkFont(size=20, weight="bold"))
        self.logo.grid(row=0, column=0, padx=20, pady=(20, 10))
        self.home = customtkinter.CTkButton(self.sidebar, command=self.go_home)
        self.home.grid(row=1, column=0, padx=20, pady=10)
        self.mode = customtkinter.CTkOptionMenu(self.sidebar, values=["Light", "Dark"], command=self.change_mode)
        self.mode.grid(row=6, column=0, padx=20, pady=(10, 10))

        self.search = customtkinter.CTkEntry(self, placeholder_text="Search")
        self.search.grid(row=3, column=1, columnspan=2, padx=(20, 0), pady=(20, 20), sticky="nsew")
        self.go = customtkinter.CTkButton(master=self, fg_color="transparent", border_width=2,
                                          text_color=("gray10", "#DCE4EE"), text="Go", command=self.go_home)
        self.go.grid(row=3, column=3, padx=(20, 20), pady=(20, 20), sticky="nsew")
        self.notes = customtkinter.CTkTextbox(self, width=250)
        self.notes.grid(row=0, column=1, padx=(20, 0), pady=(20, 0), sticky="nsew")

        self.tabs = customtkinter.CTkTabview(self, width=250)
        self.tabs.grid(row=0, column=2, padx=(20, 0), pady=(20, 0), sticky="nsew")
        self.tabs.add("General")
        self.tabs.add("More")
        self.tabs.tab("General").grid_columnconfigure(0, weight=1)
        self.combo = customtkinter.CTkComboBox(self.tabs.tab("General"), values=["Value 1", "Value 2"])
        self.combo.grid(row=0, column=0, padx=20, pady=(10, 10))
        self.view = customtkinter.CTkSegmentedButton(self.tabs.tab("General"), values=["Day", "Week"])
        self.view.grid(row=1, column=0)

        self.form = customtkinter.CTkFrame(self)
        self.form.grid(row=0, column=3, padx=(20, 20), pady=(20, 0), sticky="nsew")
        self.inputs = []
        for i, field in enumerate(FIELDS):
            label = customtkinter.CTkLabel(self.form, text=f"{field}:")
            label.grid(row=i, column=0, padx=8, pady=6, sticky="w")
            box = customtkinter.CTkEntry(self.form, width=120)
            box.grid(row=i, column=1, padx=8, pady=6)
            self.inputs.append(box)
        customtkinter.CTkProgressBar(self.form, orientation="vertical").grid(row=9, column=1, pady=10)
        self.home.configure(state="disabled", text="Home")

    def go_home(self):
        print("home", self.search.get(), len(self.inputs))

    def change_mode(self, mode):
        customtkinter.set_appearance_mode(mode)


if __name__ == "__main__":
    App().mainloop()
'''

SCROLL_APP = '''\
import customtkinter as ctk
root = ctk.CTk()
root.geometry("500x700")
root.title("Scroll")
entry = ctk.CTkEntry(root)
entry.bind("<Return>", lambda e: go())
entry.pack()

def go():
    print("GO", entry.get())

a = ctk.CTkScrollableFrame(root, width=240, height=220)
a.pack()
b = ctk.CTkScrollableFrame(root, height=90, label_text="Items", corner_radius=0)
b.pack(pady=5)
ctk.CTkButton(a, text="Go", command=go).pack()
root.mainloop()
'''

DRIVER = '''\
import json, runpy, sys
import customtkinter as ctk
def walk(w, rx, ry):
    for c in sorted((c for c in w.winfo_children() if c.winfo_viewable()), key=lambda c: (c.winfo_rooty(), c.winfo_rootx())):
        text = ""
        if type(c).__name__ in ("CTkLabel", "CTkButton", "CTkCheckBox"):
            text = c.cget("text")
        if type(c).__name__.startswith("CTk"):
            yield [type(c).__name__, text, c.winfo_rootx() - rx, c.winfo_rooty() - ry, c.winfo_width(), c.winfo_height()]
        yield from walk(c, rx, ry)
def every(w):
    for c in w.winfo_children():
        yield c
        yield from every(c)
real_mainloop = ctk.CTk.mainloop
def mainloop(self, n=0):
    self.after(700, self.quit)
    real_mainloop(self)                                                  # this is what shows the window
    out = {"title": self.title(), "size": self.geometry().split("+")[0],
           "widgets": list(walk(self, self.winfo_rootx(), self.winfo_rooty()))}
    entry = next(c for c in every(self) if isinstance(c, ctk.CTkEntry))
    entry._entry.focus_force(); self.update()
    entry._entry.event_generate("<KeyPress-q>"); self.update()           # a real key press
    for c in list(every(self)):
        if isinstance(c, ctk.CTkButton) and c.cget("text") in ("Log in", "Go", "Send"):
            c.invoke()
    out["typed"] = entry.get()
    print(json.dumps(out)); self.destroy()
ctk.CTk.mainloop = mainloop
runpy.run_path(sys.argv[1], run_name="__main__")
'''


def run(folder, name="app.py"):
    (folder / "drive.py").write_text(DRIVER, encoding="utf-8")
    p = subprocess.run([sys.executable, "drive.py", name], cwd=folder, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0 and not p.stderr, p.stderr
    *prints, last = p.stdout.splitlines()
    return prints, json.loads(last)


def convert(code, model=None):
    model = model or ProjectModel()
    plan = code_sync.extract(code, REG, {n.name for n in model.nodes.values() if n.id != model.root_id})
    plan.apply_to(model)
    return model, plan


def named(model):
    return {n.name: n for n in model.nodes.values()}


@pytest.mark.parametrize("single", [False, True])
@pytest.mark.parametrize("code", [CLASS_APP, SCRIPT_APP, MAIN_APP, SCROLL_APP, DASHBOARD],
                         ids=["class", "script", "main", "scroll", "dashboard"])
def test_converted_app_looks_and_behaves_like_the_pasted_program(tmp_path, code, single):
    (tmp_path / "original.py").write_text(code, encoding="utf-8")
    model, _ = convert(code)
    assert code_sync.problems(model.custom_code) == []
    if single:
        (tmp_path / "app.py").write_text(cg.generate_single_file(model, REG, None), encoding="utf-8")
    else:
        cg.export_project(model, REG, str(tmp_path))
    prints, original = run(tmp_path, "original.py")
    assert len(original["widgets"]) >= 2 and original["typed"].endswith("q") and prints      # really compared
    assert run(tmp_path) == (prints, original)


def test_class_program_is_split_into_design_and_logic():
    model, plan = convert(CLASS_APP)
    nodes = named(model)
    assert model.settings["title"] == "Login" and model.settings["width"] == 420
    assert nodes["ok"].parent_id == nodes["bar"].id and nodes["ok"].props["command"] == "login"
    assert nodes["header"].props["font_size"] == 22
    assert "class LoginApp" not in model.custom_code and "mainloop" not in model.custom_code
    assert '"""Keep\n      this docstring exactly."""' in model.custom_code
    assert "CTkEntry" not in model.custom_code and "for i in range(len(" in model.custom_code
    line = next(i for i, t in enumerate(CLASS_APP.splitlines(), 1) if "range(len" in t)
    assert any(n == line for n, _ in plan.notes)                  # what stays code is reported with its line


def test_user_functions_are_kept_word_for_word():
    model, _ = convert(SCRIPT_APP)
    start = SCRIPT_APP.index("def on_go"), SCRIPT_APP.index("root = ")
    assert SCRIPT_APP[slice(*start)].strip() in model.custom_code


def test_the_studios_own_export_can_be_pasted_back():
    m = ProjectModel()
    m.custom_code = "def on_go(self):\n    print('hi')\n"
    m.add(new_node("Entry", "entry_1", m.root_id, props={"placeholder_text": "Name"}), m.root_id)
    m.add(new_node("Button", "go", m.root_id, props={"text": "Go", "command": "on_go"}), m.root_id)
    m.add(new_node("ScrollableFrame", "area", m.root_id, props={"label_text": "x"}), m.root_id)
    back, _ = convert(cg.generate_single_file(m, REG, None))
    assert named(back)["entry_1"].props == named(m)["entry_1"].props
    assert named(back)["go"].geometry == named(m)["go"].geometry
    assert cg.generate_ui(back, REG) == cg.generate_ui(m, REG)
    assert "def on_go(self):" in back.custom_code and "build_ui" not in back.custom_code


def test_setup_widgets_and_bare_fragments_can_be_moved():
    for code in ("def setup(self):\n    self.a = ctk.CTkEntry(self)\n    self.a.pack()\n    self.a.focus()\n",
                 "self.a = ctk.CTkEntry(self)\nself.a.pack()\nself.a.focus()\n",
                 "a = ctk.CTkEntry(app)\na.pack()\na.focus()\n"):
        model, _ = convert(code)
        assert named(model)["a"].type == "Entry" and ".focus()" in model.custom_code
        assert code_sync.problems(model.custom_code) == []


def test_a_name_the_design_already_uses_is_refused_with_its_line():
    m = ProjectModel()
    m.add(new_node("Entry", "user", m.root_id), m.root_id)
    with pytest.raises(code_sync.CodeSyncError) as e:
        convert(CLASS_APP, m)
    assert CLASS_APP.splitlines()[e.value.line - 1].strip().startswith("self.user = ")


def test_pasted_code_is_never_executed(tmp_path):
    flag = tmp_path / "ran"
    code = f"open({str(flag)!r}, 'w')\n" + CLASS_APP
    code_sync.problems(code)
    convert(code)
    assert not flag.exists()


@pytest.mark.parametrize("code, line, text", [
    ("x = 1\ndef f(self:\n    pass\n", 2, "never closed"),
    (CLASS_APP, 7, "own window"),
    (SCRIPT_APP, 13, "own window"),
    ("import os\ndef __init__(self):\n    self.n = 1\n", 2, "setup(self)"),
    ("x = 1\nself.entry_1.insert(0, 'x')\n", 2, "setup(self)"),
    ("def build_ui(app):\n    pass\n", 1, "build_ui"),
])
def test_code_that_cannot_work_is_reported_with_its_line(code, line, text):
    found = code_sync.problems(code)
    assert found[0][0] == line and text in found[0][1]


def test_ordinary_code_has_no_problems():
    from visual_customtkinter_studio.tests.test_custom_code import CODE
    assert code_sync.problems(CODE) == []
    assert code_sync.problems("def go():\n    print(app.entry_1.get())\n") == []


@pytest.mark.parametrize("code", [
    "def on_go():\n    print('HANDLER')\n",
    "on_go = lambda: print('HANDLER')\n",
    "try:\n    from missing import on_go\nexcept ImportError:\n    def on_go():\n        print('HANDLER')\n",
    "from __future__ import annotations\ndef on_go(self):\n    print('HANDLER')\n",
])
@pytest.mark.parametrize("single", [False, True])
def test_every_kind_of_handler_is_called(tmp_path, code, single):
    m = ProjectModel()
    m.custom_code = code
    m.add(new_node("Button", "go", m.root_id, props={"command": "on_go"}), m.root_id)
    src = cg.generate_single_file(m, REG, None)
    if single:
        (tmp_path / "app.py").write_text(src, encoding="utf-8")
    else:
        cg.export_project(m, REG, str(tmp_path))
    p = subprocess.run([sys.executable, "-c", "import app; a = app.App(); a.update(); a.go.invoke(); a.destroy()"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert p.stdout.strip() == "HANDLER", p.stderr


def test_a_commented_out_handler_still_gets_a_stub():
    m = ProjectModel()
    m.custom_code = "# def on_go(self):\n#     pass\n"
    m.add(new_node("Button", "go", m.root_id, props={"command": "on_go"}), m.root_id)
    assert "\n    def on_go(self):" in cg.generate_app(m)


def test_layout_options_survive_saving_and_cannot_carry_code():
    model, _ = convert(CLASS_APP)
    again = project_serializer.from_dict(json.loads(json.dumps(project_serializer.to_dict(model))))
    assert cg.generate_ui(again, REG) == cg.generate_ui(model, REG)
    node = named(again)["user"]
    node.geometry["options"] = {"sticky": "'); pwned(); ('", "padx=pwned(), x": 1, "pady": ["pwned()", {}]}
    again.get(again.root_id).geometry["weights"] = {"column": {"0, weight=pwned()) #": 1, "1": "pwned()"}, "x()": {"0": 1}}
    calls = {n.func.id for n in ast.walk(ast.parse(cg.generate_ui(again, REG)))
             if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    assert "pwned" not in calls


def test_a_stray_comma_after_a_layout_call_does_not_hide_the_widget():
    code = CLASS_APP.replace('self.bar.grid(row=2, column=0, pady=10)', 'self.bar.grid(row=2, column=0, pady=10),')
    assert code != CLASS_APP
    assert cg.generate_ui(convert(code)[0], REG) == cg.generate_ui(convert(CLASS_APP)[0], REG)
