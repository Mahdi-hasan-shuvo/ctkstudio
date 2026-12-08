"""Best-effort import of existing Tkinter/CustomTkinter source (V2 phase 6).

The file is parsed with ``ast`` and **never executed**. We recognize widget
construction of the two shapes this tool and typical hand-written apps use:

    self.<name> = ctk.CTkWidget(<parent>, **literal_kwargs)      # class style
    app.<name>  = ctk.CTkWidget(<parent>, **literal_kwargs)      # build_ui style

plus the following ``.place()/.pack()/.grid()`` call for geometry. Anything that
is not a literal construction — loops, computed values, unknown widgets, fonts —
is skipped and reported, so the import is honest rather than lossy-in-silence.
"""
from __future__ import annotations

import ast

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import new_node

CTK_TO_TYPE = {
    "CTkFrame": "Frame", "CTkLabel": "Label", "CTkButton": "Button",
    "CTkEntry": "Entry", "CTkTextbox": "Textbox", "CTkCheckBox": "Checkbox",
    "CTkRadioButton": "RadioButton", "CTkSwitch": "Switch", "CTkSlider": "Slider",
    "CTkProgressBar": "ProgressBar", "CTkComboBox": "ComboBox",
    "CTkOptionMenu": "OptionMenu", "CTkSegmentedButton": "SegmentedButton",
    "CTkScrollableFrame": "ScrollableFrame", "CTkTabview": "Tabview",
}
_OWNERS = {"self", "app"}


def _literal(node):
    """Return a Python literal for simple ast values, else None."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.List):
        vals = [e.value for e in node.elts if isinstance(e, ast.Constant)]
        if len(vals) == len(node.elts):
            return ", ".join(str(v) for v in vals)
    return None


def _ctk_class(call):
    """If ``call`` is ctk.CTk<Widget>(...), return the class name, else None."""
    f = call.func
    if isinstance(f, ast.Attribute) and f.attr.startswith("CTk"):
        return f.attr
    if isinstance(f, ast.Name) and f.id.startswith("CTk"):
        return f.id
    return None


def _owner_attr(node):
    """For self.X / app.X return 'X', else None."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) \
            and node.value.id in _OWNERS:
        return node.attr
    return None


def import_source(code: str, registry):
    """Parse ``code`` -> (ProjectModel, report_lines). Raises SyntaxError on bad code."""
    tree = ast.parse(code)
    model = ProjectModel()
    report: list[str] = []

    order: list[str] = []            # widget attr-names in creation order
    specs: dict[str, dict] = {}      # name -> {type, parent, props, geo}

    # assigns inside loops are not static widgets — skip + report them
    loop_assigns = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.For, ast.While, ast.AsyncFor)):
            for d in ast.walk(n):
                if isinstance(d, ast.Assign):
                    loop_assigns.add(id(d))

    def handle_assign(node):
        name = _owner_attr(node.targets[0]) if node.targets else None
        if not name or not isinstance(node.value, ast.Call):
            return
        cls = _ctk_class(node.value)
        if cls is None:
            return
        if id(node) in loop_assigns:
            report.append(f"Skipped widget '{name}' created inside a loop (not a static widget)")
            return
        if cls not in CTK_TO_TYPE:
            report.append(f"Skipped unsupported widget {cls} ('{name}')")
            return
        call = node.value
        # parent
        parent_name = None
        if call.args:
            p = call.args[0]
            if isinstance(p, ast.Name) and p.id in _OWNERS:
                parent_name = None               # top level
            else:
                pa = _owner_attr(p)
                parent_name = pa                 # self.frame -> 'frame'
                if pa is None:
                    report.append(f"Widget '{name}': parent not understood, placed at top level")
        props, geo = {}, {}
        for kw in call.keywords:
            if kw.arg in ("width", "height"):
                v = _literal(kw.value)
                if isinstance(v, (int, float)):
                    geo[kw.arg] = int(v)
                continue
            if kw.arg == "command":
                m = _owner_attr(kw.value)
                if m:
                    props["command"] = m
                continue
            if isinstance(kw.value, ast.List) and kw.arg != "values":
                # a list color/tuple etc. — don't flatten into a bogus string
                report.append(f"Widget '{name}': skipped list value for '{kw.arg}'")
                continue
            v = _literal(kw.value)
            if v is None:
                report.append(f"Widget '{name}': skipped non-literal '{kw.arg}'")
                continue
            props[kw.arg] = v
        specs[name] = {"type": CTK_TO_TYPE[cls], "parent": parent_name, "props": props, "geo": geo}
        order.append(name)

    def handle_geometry(node):
        # app.NAME.place(...) / .pack() / .grid()
        if not isinstance(node, ast.Expr) or not isinstance(node.value, ast.Call):
            return
        call = node.value
        f = call.func
        if not isinstance(f, ast.Attribute) or f.attr not in ("place", "pack", "grid"):
            return
        name = _owner_attr(f.value)
        if name is None or name not in specs:
            return
        geo = specs[name]["geo"]
        geo["manager"] = f.attr
        for kw in call.keywords:
            if kw.arg in ("x", "y", "width", "height", "row", "column"):
                v = _literal(kw.value)
                if isinstance(v, (int, float)):
                    geo[kw.arg] = int(v)

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            handle_assign(node)
        elif isinstance(node, ast.Expr):
            handle_geometry(node)

    # build the model in creation order (parents first where possible)
    name_to_id: dict[str, str] = {}
    pending = list(order)
    guard = 0
    while pending and guard < len(order) + 5:
        guard += 1
        for name in list(pending):
            spec = specs[name]
            parent_name = spec["parent"]
            if parent_name and parent_name not in name_to_id:
                continue                         # wait for parent
            parent_id = name_to_id.get(parent_name, model.root_id) if parent_name else model.root_id
            dsize = registry.get_spec(spec["type"])["default_size"] if registry.has(spec["type"]) else (120, 32)
            g = {"manager": spec["geo"].get("manager", "place"),
                 "x": spec["geo"].get("x", 20), "y": spec["geo"].get("y", 20),
                 "width": spec["geo"].get("width", dsize[0]),
                 "height": spec["geo"].get("height", dsize[1])}
            g.update({k: spec["geo"][k] for k in ("row", "column") if k in spec["geo"]})
            node = new_node(spec["type"], name, parent_id, props=spec["props"], geometry=g)
            model.add(node, parent_id)
            name_to_id[name] = node.id
            pending.remove(name)

    if not order:
        report.append("No recognizable CustomTkinter widgets were found.")
    report.insert(0, f"Imported {len(name_to_id)} widget(s).")
    return model, report
