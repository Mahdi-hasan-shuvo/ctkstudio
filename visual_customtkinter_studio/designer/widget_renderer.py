"""Render a WidgetNode as a real, live CustomTkinter widget.

The design canvas shows actual ``CTk*`` widgets (true WYSIWYG), so these are
constructed from the node's properties exactly as the exported code will be —
minus ``command`` (canvas widgets must not fire user handlers). Construction is
guarded: an invalid property value falls back to a safe subset so a bad color
never blanks the canvas.
"""
from __future__ import annotations

import customtkinter as ctk

CLASSES = {
    "Frame": ctk.CTkFrame,
    "Label": ctk.CTkLabel,
    "Button": ctk.CTkButton,
    "Entry": ctk.CTkEntry,
    "Textbox": ctk.CTkTextbox,
    "Checkbox": ctk.CTkCheckBox,
    "RadioButton": ctk.CTkRadioButton,
    "Switch": ctk.CTkSwitch,
    "Slider": ctk.CTkSlider,
    "ProgressBar": ctk.CTkProgressBar,
    # V2 simple input widgets
    "ComboBox": ctk.CTkComboBox,
    "Search": ctk.CTkEntry,
    "Password": ctk.CTkEntry,
    "NumberInput": ctk.CTkEntry,
    "DateInput": ctk.CTkEntry,
    # V2 containers
    "ScrollableFrame": ctk.CTkScrollableFrame,
    "Tabview": ctk.CTkTabview,
}

_SKIP = {"command", "font_family", "font_size", "font_weight", "tabs"}
_INT_KEYS = {"from_", "to", "number_of_steps", "border_width", "corner_radius"}
_SAFE_SUBSET = {"text", "placeholder_text"}


def live_kwargs(node) -> dict:
    """Build real (non-string) constructor kwargs for a live widget."""
    props = node.props
    kw: dict = {}

    fam, size, weight = props.get("font_family"), props.get("font_size"), props.get("font_weight")
    if fam or size or weight:
        try:
            kw["font"] = ctk.CTkFont(
                family=fam or "Segoe UI",
                size=int(size) if size else 13,
                weight=weight if weight in ("normal", "bold") else "normal",
            )
        except Exception:
            pass

    for k, v in props.items():
        if k in _SKIP or v is None or v == "":
            continue
        if k in _INT_KEYS:
            try:
                v = int(v)
            except (TypeError, ValueError):
                continue
        if k == "values" and isinstance(v, str):
            v = [s.strip() for s in v.split(",") if s.strip()]
        kw[k] = v
    return kw


def render(node, parent, registry):
    """Construct the live widget for ``node`` under ``parent``."""
    from visual_customtkinter_studio.widgets import composite
    if composite.is_composite(node.type):
        try:
            return composite.render(node, parent, registry)
        except Exception:
            return ctk.CTkFrame(parent)

    cls = CLASSES.get(node.type, ctk.CTkFrame)
    kw = live_kwargs(node)
    try:
        widget = cls(parent, **kw)
    except Exception:
        safe = {k: v for k, v in kw.items() if k in _SAFE_SUBSET}
        try:
            widget = cls(parent, **safe)
        except Exception:
            widget = cls(parent)

    # give value widgets a sensible initial value so they read as "real"
    try:
        if node.type == "ProgressBar":
            widget.set(0.5)
        elif node.type == "Slider":
            widget.set(int(node.props.get("from_", 0)))
    except Exception:
        pass
    return widget
