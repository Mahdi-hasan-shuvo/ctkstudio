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

import keyword
import os
import re

GENERATED_BEGIN = "# region: generated"
GENERATED_END = "# endregion"

# props that are not real CTk constructor kwargs / handled specially
_META_PROPS = {"font_family", "font_size", "font_weight", "command", "tabs"}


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
        if value is None or value == "":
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


def _first_tab(node) -> str:
    return _tab_names(node)[0]


def _ordered_nodes(model):
    """Depth-first: every parent appears before its children."""
    out = []

    def walk(node_id):
        for child in model.children_of(node_id):
            out.append(child)
            walk(child.id)

    walk(model.root_id)
    return out


def _build_body(model, registry, indent="    ") -> str:
    """Emit the body of build_ui: creation + placement lines."""
    idents: dict[str, str] = {}
    taken: set = set()
    lines: list[str] = []
    from visual_customtkinter_studio.widgets import composite

    for node in _ordered_nodes(model):
        ident = safe_identifier(node.name, taken)
        idents[node.id] = ident
        # reserve the derived attribute names a picker emits, so a later widget
        # can't claim e.g. app.<ident>_entry and shadow the picker's field
        if node.type in ("FilePicker", "FolderPicker"):
            for suffix in ("_entry", "_button", "_files"):
                taken.add(ident + suffix)
            taken.add("browse_" + ident)
        spec = registry.get_spec(node.type)
        ctk_class = spec["ctk_class"]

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

        # composite / data-driven widgets emit their own block
        if composite.is_composite(node.type):
            lines.extend(composite.generate(node, ident, parent_ref, indent, registry))
            continue

        g = node.geometry
        # CTk widgets require width/height in the constructor, not in place()
        size_kwargs = [f"width={int(g['width'])}", f"height={int(g['height'])}"]
        kwargs = size_kwargs + _kwargs_for(node)
        lines.append(f"{indent}app.{ident} = ctk.{ctk_class}({parent_ref}, {', '.join(kwargs)})")

        # a Tabview must create its tabs before children are parented into them
        if node.type == "Tabview":
            for tab in _tab_names(node):
                lines.append(f"{indent}app.{ident}.add({tab!r})")

        manager = g.get("manager", "place")
        # children placed inside a Tabview tab use pack (the tab has no absolute geometry)
        if node.parent_id != model.root_id and model.get(node.parent_id).type == "Tabview":
            lines.append(f"{indent}app.{ident}.place(x={int(g['x'])}, y={int(g['y'])})")
        elif manager == "grid":
            lines.append(f"{indent}app.{ident}.grid(row={g.get('row', 0)}, column={g.get('column', 0)}, padx=4, pady=4)")
        elif manager == "pack":
            lines.append(f"{indent}app.{ident}.pack(padx=4, pady=4)")
        else:
            lines.append(f"{indent}app.{ident}.place(x={int(g['x'])}, y={int(g['y'])})")
    if not lines:
        lines.append(f"{indent}pass")
    return "\n".join(lines)


def generate_ui(model, registry) -> str:
    """Return the ``generated_ui.py`` source."""
    body = _build_body(model, registry)
    component_blocks = ""
    if any(n.type == "FileUpload" for n in model.nodes.values()):
        from visual_customtkinter_studio.widgets import fileupload
        component_blocks += "\n" + fileupload.COMPONENT_SOURCE.strip() + "\n\n"
    return (
        '"""Auto-generated UI. DO NOT EDIT BY HAND — regenerated by Visual CustomTkinter Studio."""\n'
        "import customtkinter as ctk\n\n"
        f"{component_blocks}"
        "\ndef build_ui(app):\n"
        '    """Create every widget as an attribute on `app`."""\n'
        f"{body}\n"
    )


def generate_app(model) -> str:
    """Return the ``app.py`` source, injecting the user's custom code."""
    import textwrap

    s = model.settings
    title = repr(s.get("title", "My Application"))
    width = int(s.get("width", 900))
    height = int(s.get("height", 600))
    appearance = repr(s.get("appearance", "dark"))
    theme = repr(s.get("color_theme", "blue"))

    custom = (getattr(model, "custom_code", "") or "").strip()
    if custom:
        user_block = textwrap.indent(custom + "\n", "    ")
    else:
        user_block = (
            "    def setup(self):\n"
            '        """Runs once after the UI is built. Add startup logic here."""\n'
            "        pass\n"
        )

    # Emit a stub for every widget command that the user has not defined yet,
    # so the exported app always runs instead of crashing on a missing handler.
    commands: list[str] = []
    for node in model.nodes.values():
        ident = command_ident(node.props.get("command"))
        if ident and ident not in commands:
            commands.append(ident)
    for name in commands:
        if f"def {name}(" not in custom:
            user_block += (
                f"\n    def {name}(self):\n"
                f'        """TODO: implement {name}. Auto-stubbed by the designer."""\n'
                "        pass\n"
            )
    return (
        "import customtkinter as ctk\n"
        "from generated_ui import build_ui\n\n\n"
        "class App(ctk.CTk):\n"
        "    def __init__(self):\n"
        "        super().__init__()\n"
        f"        ctk.set_appearance_mode({appearance})\n"
        f"        ctk.set_default_color_theme({theme})\n"
        f"        self.title({title})\n"
        f'        self.geometry("{width}x{height}")\n'
        "        build_ui(self)\n"
        "        if hasattr(self, 'setup'):\n"
        "            self.setup()\n\n"
        "    # region: user-code  (your code — never overwritten by the designer)\n"
        f"{user_block}"
        "    # endregion\n\n\n"
        'if __name__ == "__main__":\n'
        "    app = App()\n"
        "    app.mainloop()\n"
    )


def generate_single_file(model, registry, existing_source: str | None) -> str:
    """Return a single-file app. Preserve code outside the guarded region."""
    body = _build_body(model, registry, indent="    ")
    generated_region = (
        f"{GENERATED_BEGIN}\n"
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

    # fresh single-file scaffold
    s = model.settings
    return (
        '"""Single-file CustomTkinter app from Visual CustomTkinter Studio."""\n'
        "import customtkinter as ctk\n\n\n"
        f"{generated_region}\n\n\n"
        "class App(ctk.CTk):\n"
        "    def __init__(self):\n"
        "        super().__init__()\n"
        f"        ctk.set_appearance_mode({repr(s.get('appearance', 'dark'))})\n"
        f"        self.title({repr(s.get('title', 'My Application'))})\n"
        f'        self.geometry("{int(s.get("width", 900))}x{int(s.get("height", 600))}")\n'
        "        build_ui(self)\n\n"
        "    # --- Your code below (preserved across regeneration) ---\n\n\n"
        'if __name__ == "__main__":\n'
        "    App().mainloop()\n"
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
