"""The widget type catalog.

Each registered widget type carries a :class:`WidgetSpec`: the real
CustomTkinter class it maps to, its default property values, its default
canvas size, and a ``prop_schema`` describing every property the inspector
can edit. The registry is the single source of truth that the inspector
(what fields to show), the renderer (which CTk class to build), and the code
generator (which kwargs to emit) all read.
"""
from __future__ import annotations

from typing import Callable


def prop_field(key, label, kind, choices=None, widget_specific=False):
    """Build one entry of a ``prop_schema``.

    kind is one of: ``text``, ``int``, ``color``, ``bool``, ``choice``, ``font``.
    """
    return {
        "key": key,
        "label": label,
        "kind": kind,
        "choices": choices,
        "widget_specific": widget_specific,
    }


class WidgetRegistry:
    """Holds every known widget type, grouped by category."""

    def __init__(self):
        self._specs: dict = {}
        self._category_order: list = []
        self._by_category: dict = {}

    def register(self, type_key, ctk_class, default_size, defaults, prop_schema, category="Basic"):
        self._specs[type_key] = {
            "type": type_key,
            "ctk_class": ctk_class,
            "default_size": tuple(default_size),
            "defaults": dict(defaults),
            "prop_schema": list(prop_schema),
            "category": category,
        }
        if category not in self._by_category:
            self._by_category[category] = []
            self._category_order.append(category)
        self._by_category[category].append(type_key)

    def get_spec(self, type_key):
        return self._specs[type_key]

    def has(self, type_key):
        return type_key in self._specs

    def list_types(self):
        return list(self._specs.keys())

    def categories(self):
        """Ordered mapping of category name -> list of type keys."""
        return {c: list(self._by_category[c]) for c in self._category_order}


# --- shared property-schema fragments -------------------------------------

def _appearance(include_text_color=True, include_border=True):
    fields = [prop_field("fg_color", "Background", "color")]
    if include_text_color:
        fields.append(prop_field("text_color", "Text color", "color"))
    fields.append(prop_field("corner_radius", "Corner radius", "int"))
    if include_border:
        fields.append(prop_field("border_width", "Border width", "int"))
        fields.append(prop_field("border_color", "Border color", "color"))
    return fields


def _font():
    return [
        prop_field("font_family", "Font family", "text"),
        prop_field("font_size", "Font size", "int"),
        prop_field("font_weight", "Font weight", "choice", choices=["normal", "bold"]),
    ]


def _state():
    return [prop_field("state", "State", "choice", choices=["normal", "disabled"])]


def build_default_registry() -> WidgetRegistry:
    """Return a registry populated with all built-in widgets."""
    from visual_customtkinter_studio.widgets import basic_widgets, input_widgets

    reg = WidgetRegistry()
    basic_widgets.register_all(reg)
    input_widgets.register_all(reg)
    try:
        from visual_customtkinter_studio.widgets import advanced_widgets
        advanced_widgets.register_all(reg)
    except Exception:
        pass
    try:
        from visual_customtkinter_studio.widgets import fileupload
        fileupload.register(reg)
    except Exception:
        pass
    return reg
