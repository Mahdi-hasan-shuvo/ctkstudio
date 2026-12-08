"""The code generator: turn a ProjectModel into clean, runnable Python.

Two output shapes, both preserving the user's own code:

* **Separate files** (default, safest): ``generated_ui.py`` holds a
  ``build_ui(app)`` function that is regenerated freely and never hand-edited;
  ``app.py`` is the user's ``ctk.CTk`` subclass with a ``# region: user-code``
  block the generator never touches.
* **Single file**: one module with a ``# region: generated`` / ``# endregion``
  guard block. Regeneration rewrites only what is between the markers;
  everything outside is preserved verbatim.

Widgets are created as attributes on the app instance (``app.name``), so a
``command`` property wires straight to ``app.<method>`` and the user's handlers
in ``app.py`` can reach every widget.
"""
from __future__ import annotations

import ast
import keyword
import os
import re
import symtable
import tkinter

GENERATED_BEGIN = "# region: generated"
GENERATED_END = "# endregion"

# props that are not real CTk constructor kwargs / handled specially
_META_PROPS = {"font_family", "font_size", "font_weight", "command", "tabs"}

# saved by older versions of the inspector, but CTk rejects them
_UNSUPPORTED = {("Label", "border_width"), ("Label", "border_color"), ("ProgressBar", "state")}


# what a node's geometry["options"] may pass on to its layout call
LAYOUT_OPTIONS = {
    "pack": {"side", "fill", "expand", "anchor", "padx", "pady", "ipadx", "ipady"},
    "grid": {"sticky", "rowspan", "columnspan", "padx", "pady", "ipadx", "ipady"},
    "place": {"relx", "rely", "relwidth", "relheight", "anchor"},
}


class GeneratedRegionError(Exception):
    """Raised when a single-file source to regenerate is missing its markers."""


def command_ident(cmd) -> str:
    """Sanitize a free-text command into a valid Python identifier (or '')."""
    base = re.sub(r"\W+", "_", str(cmd or "").strip()).strip("_")
    if not base:
        return ""
    if base[0].isdigit():
        base = "cmd_" + base
    if keyword.iskeyword(base):
        base = base + "_"
    if not base.isidentifier():
        base = "cmd_" + re.sub(r"\W+", "_", base)
    return base


def safe_identifier(name: str, taken: set) -> str:
    """Return a valid, unique Python identifier derived from ``name``."""
    base = re.sub(r"\W+", "_", (name or "").strip()).strip("_")
    if not base or not base[0].isalpha() and base[0] != "_":
        base = "widget_" + base if base else "widget"
    if not base.isidentifier():
        base = "widget_" + re.sub(r"\W+", "_", base)
    if keyword.iskeyword(base):
        base = base + "_"
    ident = base
    i = 2
    while ident in taken:
        ident = f"{base}_{i}"
        i += 1
    taken.add(ident)
    return ident


def _format_value(value):
    """Render a Python literal for a prop value."""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, (list, tuple)) and len(value) == 2:
        return repr(tuple(map(str, value)))     # a (light mode, dark mode) colour
    return repr(str(value))


def _kwargs_for(node) -> list[str]:
    """Build the constructor kwarg strings for one node."""
    props = node.props
    parts: list[str] = []

    # fold font_* into a CTkFont(...)
    fam = props.get("font_family")
    size = props.get("font_size")
    weight = props.get("font_weight")
    if fam or size or weight:
        font_bits = []
        if fam:
            font_bits.append(f"family={_format_value(fam)}")
        if size:
            font_bits.append(f"size={int(size)}")
        if weight:
            font_bits.append(f"weight={_format_value(weight)}")
        parts.append("font=ctk.CTkFont(" + ", ".join(font_bits) + ")")

    for key, value in props.items():
        if key in _META_PROPS:
            continue
        if value is None or value == "" and key != "text":      # no text is not the same as the default text
            continue
        if (node.type, key) in _UNSUPPORTED or not key.isidentifier() or keyword.iskeyword(key):
            # names are written out as code (and the canvas runs it): allow nothing but names
            continue
        if key == "values" and isinstance(value, str):
            items = [s.strip() for s in value.split(",") if s.strip()]
            parts.append(f"values={items!r}")
            continue
        parts.append(f"{key}={_format_value(value)}")

    # command wires to an app method (bare reference, not a string)
    cmd = command_ident(props.get("command"))
    if cmd:
        parts.append(f"command=app.{cmd}")
    return parts


def _tab_names(node) -> list:
    from visual_customtkinter_studio.widgets import composite
    return composite.tab_names(node)


def _ordered_nodes(model):
    """Depth-first: every parent appears before its children."""
    out = []

    def walk(node_id):
        for child in model.children_of(node_id):
            out.append(child)
            walk(child.id)

    walk(model.root_id)
    return out


def _layout_options(g, manager) -> str:
    """Extra pack/grid/place arguments as code: known names with plain values only."""
    if "options" not in g:
        return "" if manager == "place" else ", padx=4, pady=4"
    out = ""
    for key, value in sorted(dict(g["options"]).items()):
        pair = isinstance(value, (list, tuple)) and len(value) == 2 and all(type(v) in (int, float) for v in value)
        if key in LAYOUT_OPTIONS[manager] and (pair or type(value) in (int, float, bool, str)):
            out += f", {key}={tuple(value) if pair else value!r}"
    return out


def weight_lines(node, ref) -> list[str]:
    """Grid weights of a container (or of a Tabview's tabs) and whether it fits its children."""
    g = node.geometry
    parts = [(ref, g.get("weights") or {})]
    if node.type == "Tabview":
        parts += [(f"{ref}.tab({tab!r})", weights) for tab, weights in (g.get("tab_weights") or {}).items()
                  if tab in _tab_names(node)]
    lines = [f"{where}.grid_{axis}configure({int(cell)}, weight={int(weight)})"
             for where, weights in parts
             for axis in ("column", "row") for cell, weight in sorted(dict(weights.get(axis) or {}).items())
             if str(cell).isdecimal() and type(weight) is int]
    if g.get("propagate") is False and node.type in ("Frame", "SegmentedButton"):
        lines += [f"{ref}.pack_propagate(False)", f"{ref}.grid_propagate(False)"]
    return lines


def node_lines(node, ident, parent_ref, indent, registry) -> list[str]:
    """Every line that creates and places one widget.

    This is the single source of truth for how a widget looks: exports write
    these lines to disk and the design canvas executes the very same lines.
    """
    from visual_customtkinter_studio.widgets import composite

    if composite.is_composite(node.type):
        return composite.generate(node, ident, parent_ref, indent, registry)

    g = node.geometry
    w, h = int(g["width"]), int(g["height"])
    ref = f"{indent}app.{ident}"
    # CTk widgets take width/height in the constructor, not in place()
    kwargs = [f"width={w}", f"height={h}"] + _kwargs_for(node)
    ctk_class = registry.get_spec(node.type)["ctk_class"]
    lines = [f"{ref} = ctk.{ctk_class}({parent_ref}, {', '.join(kwargs)})"]

    if node.type == "Tabview":                  # tabs must exist before their children
        lines += [f"{ref}.add({tab!r})" for tab in _tab_names(node)]
    if node.type == "ScrollableFrame":
        # CTk applies width/height to the inner area only; pin the outer size
        lines.append(f"{ref}._parent_frame.configure(width={w}, height={h})")
        lines.append(f"{ref}._parent_frame.grid_propagate(False)")

    manager = g.get("manager", "place")
    if manager == "grid":
        options = _layout_options(g, "grid")
        lines.append(f"{ref}.grid(row={int(g.get('row', 0))}, column={int(g.get('column', 0))}{options})")
    elif manager == "pack":
        lines.append(f"{ref}.pack({_layout_options(g, 'pack')[2:]})")
    else:
        lines.append(f"{ref}.place(x={int(g['x'])}, y={int(g['y'])}{_layout_options(g, 'place')})")
    return lines + weight_lines(node, ref)


def _component_source(model) -> str:
    """Helper classes the generated UI needs (only when it uses them)."""
    if any(n.type == "FileUpload" for n in model.nodes.values()):
        from visual_customtkinter_studio.widgets import fileupload
        return fileupload.COMPONENT_SOURCE.strip() + "\n\n\n"
    return ""


def _build_body(model, registry, indent="    ") -> str:
    """Emit the body of build_ui: creation + placement lines."""
    idents: dict[str, str] = {}
    taken: set = set()
    lines: list[str] = weight_lines(model.get(model.root_id), f"{indent}app")

    for node in _ordered_nodes(model):
        ident = safe_identifier(node.name, taken)
        idents[node.id] = ident
        # reserve the derived attribute names a picker emits, so a later widget
        # can't claim e.g. app.<ident>_entry and shadow the picker's field
        if node.type in ("FilePicker", "FolderPicker"):
            for suffix in ("_entry", "_button", "_files"):
                taken.add(ident + suffix)
            taken.add("browse_" + ident)
        # parent reference — a Tabview parents its children into a named tab
        if node.parent_id == model.root_id:
            parent_ref = "app"
        else:
            parent_node = model.get(node.parent_id)
            parent_ident = idents.get(node.parent_id, "app")
            if parent_node.type == "Tabview":
                tabs = _tab_names(parent_node)
                slot = node.geometry.get("slot")
                if slot not in tabs:            # stale/renamed tab -> fall back
                    slot = tabs[0]
                parent_ref = f"app.{parent_ident}.tab({slot!r})"
            else:
                parent_ref = f"app.{parent_ident}"

        lines.extend(node_lines(node, ident, parent_ref, indent, registry))
    if not lines:
        lines.append(f"{indent}pass")
    return "\n".join(lines)


def generate_ui(model, registry) -> str:
    """Return the ``generated_ui.py`` source (an imported program: all of it, as it is)."""
    if model.source is not None:
        return model.custom_code
    return (
        '"""Auto-generated UI. DO NOT EDIT BY HAND — regenerated by CTk Studio."""\n'
        "import customtkinter as ctk\n\n\n"
        f"{_component_source(model)}"
        "def build_ui(app):\n"
        '    """Create every widget as an attribute on `app`."""\n'
        f"{_build_body(model, registry)}\n"
    )


# --- custom code -----------------------------------------------------------
def _is_method(node) -> bool:
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    args = node.args.posonlyargs + node.args.args
    if args and args[0].arg in ("self", "cls"):
        return True
    return any(isinstance(d, ast.Name) and d.id in ("staticmethod", "classmethod", "property")
               for d in node.decorator_list)


def string_lines(tree) -> set:
    """Lines that continue a string: re-indenting them would change its value."""
    return {line for n in ast.walk(tree)
            if isinstance(n, ast.JoinedStr) or isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes))
            for line in range(n.lineno + 1, n.end_lineno + 1)}


def _split_custom_code(code: str):
    """Split the Custom Code tab into module-level lines and class-body lines.

    Functions taking ``self`` become methods of App; imports, variables, helper
    functions and classes stay at module level, where methods can see them.
    Each line is ``(text, custom_line_number)`` so errors can be mapped back.
    """
    src = code.split("\n")
    if not code.strip():
        return [], []
    try:
        tree = ast.parse(code)
    except SyntaxError:                         # keep it; Python will report the error
        return [], [("    " + t if t.strip() else "", i) for i, t in enumerate(src, 1)]

    inside_string = string_lines(tree)
    module, methods, start = [], [], 1
    target = methods
    for n in tree.body:
        target = methods if _is_method(n) else module
        target += [(src[i - 1], i) for i in range(start, n.end_lineno + 1)]
        start = max(start, n.end_lineno + 1)
    target += [(src[i - 1], i) for i in range(start, len(src) + 1)]

    # `self.NAME` for a module-level NAME keeps working (older projects rely on it)
    assigned = {t.id for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target]) if isinstance(t, ast.Name)}
    used = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
            and isinstance(n.value, ast.Name) and (n.value.id == "self" or n.value.id[0].isupper())
            and not hasattr(tkinter.Tk, n.attr)}        # `title = "x"` must not replace self.title()
    body = [(f"    {name} = {name}", None) for name in sorted(assigned & used)]
    body += [(t if i in inside_string or not t.strip() else "    " + t, i) for t, i in methods]
    return _trim(module), _trim(body)


def _trim(lines):
    while lines and not lines[0][0].strip():
        lines = lines[1:]
    while lines and not lines[-1][0].strip():
        lines = lines[:-1]
    return lines


def _command_names(model) -> list[str]:
    names = []
    for node in model.nodes.values():
        ident = command_ident(node.props.get("command"))
        if ident and ident not in names:
            names.append(ident)
    return names


def _defined_names(code: str) -> tuple[set, set]:
    """(methods of the app, names that exist at module level) in the custom code."""
    try:
        tree = ast.parse(code)
        table = symtable.symtable(code, "custom", "exec")
    except (SyntaxError, ValueError):
        return set(re.findall(r"^\s*def (\w+)\(", code, re.M)), set()
    methods = {n.name for n in tree.body if _is_method(n)}
    return methods, {s.get_name() for s in table.get_symbols() if s.is_assigned() or s.is_imported()} - methods


def missing_handlers(model, source: str) -> list[str]:
    """Commands the design uses that ``source`` (an existing app file) lacks."""
    return [n for n in _command_names(model)
            if not hasattr(tkinter.Tk, n) and not re.search(rf"\bdef {n}\(|\b{n}\s*=", source)]


def _app_class(model):
    """(module_lines, class_lines) shared by both export shapes."""
    s = model.settings
    custom = getattr(model, "custom_code", "") or ""
    module, body = _split_custom_code(custom)
    lines = [(t, None) for t in (
        "class App(ctk.CTk):",
        "    def __init__(self):",
        "        super().__init__()",
        f"        ctk.set_appearance_mode({s.get('appearance', 'dark')!r})",
        f"        ctk.set_default_color_theme({s.get('color_theme', 'blue')!r})",
        f"        self.title({s.get('title', 'My Application')!r})",
        f"        self.geometry(\"{int(s.get('width', 900))}x{int(s.get('height', 600))}\")",
        "        build_ui(self)",
        "        if hasattr(self, 'setup'):",
        "            self.setup()",
        "",
        "    # region: user-code  (your code — never overwritten by the designer)",
    )]
    if body:
        lines += body
    else:
        lines += [("    def setup(self):", None),
                  ('        """Runs once after the UI is built. Add startup logic here."""', None),
                  ("        pass", None)]
    methods, module_names = _defined_names(custom)
    for name in _command_names(model):
        if name in module_names:                # a handler that does not take self
            lines += [("", None), (f"    {name} = staticmethod({name})", None)]
        elif name not in methods and not hasattr(tkinter.Tk, name):     # a stub, so the app always starts
            lines += [("", None), (f"    def {name}(self):", None),
                      (f'        """TODO: implement {name}. Auto-stubbed by the designer."""', None),
                      ("        pass", None)]
    lines += [(t, None) for t in ("    # endregion", "", "", 'if __name__ == "__main__":',
                                  "    app = App()", "    app.mainloop()", "")]
    return module, lines


def _future_imports(module):
    """Python only accepts ``from __future__`` imports at the top of a file."""
    future = [line for line in module if line[0].startswith("from __future__ import")]
    return future, [line for line in module if line not in future]


def generate_app_with_map(model):
    """Return (source, {app_line: custom_code_line})."""
    if model.source is not None:
        code = model.custom_code
        return code, {n: n for n in range(1, code.count("\n") + 2)}
    module, cls = _app_class(model)
    future, module = _future_imports(module)
    out = future + [("import customtkinter as ctk", None), ("from generated_ui import build_ui", None)]
    if module:
        out += [("", None)] + module
    out += [("", None), ("", None)] + cls
    return "\n".join(t for t, _ in out), {n: c for n, (_, c) in enumerate(out, 1) if c}


def generate_app(model) -> str:
    """Return the ``app.py`` source, including the user's custom code."""
    return generate_app_with_map(model)[0]


def generate_single_file(model, registry, existing_source: str | None) -> str:
    """Return a single-file app. Preserve code outside the guarded region."""
    if model.source is not None:
        return model.custom_code
    body = _build_body(model, registry, indent="    ")
    generated_region = (
        f"{GENERATED_BEGIN}\n"
        f"{_component_source(model)}"
        "def build_ui(app):\n"
        '    """Auto-generated. Rewritten on every regenerate — edit outside this region."""\n'
        f"{body}\n"
        f"{GENERATED_END}"
    )

    if existing_source and existing_source.strip():
        if GENERATED_BEGIN not in existing_source or GENERATED_END not in existing_source:
            # Never scaffold over a user's file that has lost its markers —
            # that would destroy their code. Refuse and let the caller decide.
            raise GeneratedRegionError(
                "The existing file is missing its generated-region markers "
                f"('{GENERATED_BEGIN}' / '{GENERATED_END}'), so it cannot be "
                "regenerated without overwriting your code. Restore the markers "
                "or export to a new file."
            )
        pre, rest = existing_source.split(GENERATED_BEGIN, 1)
        _old, post = rest.split(GENERATED_END, 1)
        return pre + generated_region + post

    # fresh single-file app: same class and custom code as a project export
    module, cls = _app_class(model)
    future, module = _future_imports(module)
    globals_block = "\n".join(t for t, _ in module)
    return (
        '"""Single-file CustomTkinter app from CTk Studio."""\n'
        + "".join(t + "\n" for t, _ in future)
        + "import customtkinter as ctk\n"
        + (f"\n{globals_block}\n" if module else "")
        + f"\n\n{generated_region}\n\n\n"
        + "\n".join(t for t, _ in cls)
    )


def export_project(model, registry, dest_dir, existing_app: str | None = None,
                   overwrite_app: bool = False):
    """Write generated_ui.py and app.py to ``dest_dir``.

    ``generated_ui.py`` is always (re)written. ``app.py`` is written only if it
    does not already exist on disk (or ``existing_app`` is None), so the user's
    hand-edited code is never clobbered — UNLESS ``overwrite_app`` is True, which
    always regenerates app.py from the model (used for the throwaway preview
    directory, where ``model.custom_code`` is the single source of truth).
    """
    os.makedirs(dest_dir, exist_ok=True)
    ui_path = os.path.join(dest_dir, "generated_ui.py")
    app_path = os.path.join(dest_dir, "app.py")

    if model.source is None:                    # an imported program is complete without it
        with open(ui_path, "w", encoding="utf-8") as f:
            f.write(generate_ui(model, registry))

    if overwrite_app:
        with open(app_path, "w", encoding="utf-8") as f:
            f.write(generate_app(model))
        return {"generated_ui": ui_path, "app": app_path}

    if existing_app is None and os.path.exists(app_path):
        existing_app = open(app_path, encoding="utf-8").read()
    if not existing_app:
        with open(app_path, "w", encoding="utf-8") as f:
            f.write(generate_app(model))
    # if app.py already exists we leave the user's version untouched
    return {"generated_ui": ui_path, "app": app_path}
