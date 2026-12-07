"""Render a WidgetNode on the design canvas by running its generated code.

The canvas executes exactly the lines an export would contain, so a widget can
never look different in the designer, the preview and the exported app. Only
``command`` is left out (canvas widgets must not fire user handlers), and the
FileUpload preview skips OS drag-and-drop.
"""
from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import customtkinter as ctk
from customtkinter.windows.widgets.scaling import ScalingTracker

from visual_customtkinter_studio.core.code_generator import node_lines
from visual_customtkinter_studio.core.widget_node import WidgetNode
from visual_customtkinter_studio.widgets import fileupload

_components: dict = {}


def _component_namespace() -> dict:
    if not _components:
        _components["ctk"] = ctk
        exec(compile(fileupload.COMPONENT_SOURCE, "<FileUpload component>", "exec"), _components)
    return _components


@contextmanager
def zoomed(factor: float):
    """Widgets created inside the block are drawn at ``factor`` (fonts included)."""
    previous = ScalingTracker.widget_scaling
    ScalingTracker.widget_scaling = factor
    try:
        yield
    finally:
        ScalingTracker.widget_scaling = previous


def outer(widget):
    """The outermost Tk widget (CTkScrollableFrame hides its real frame)."""
    return getattr(widget, "_parent_frame", widget)


def render(node, parent, registry):
    """Create and place the live widget for ``node``. Returns (widget, error)."""
    before = set(parent.children)
    try:
        return _run(node, parent, registry, node.props), None
    except Exception as exc:
        # an invalid value: show the widget with its defaults and report why
        for name in set(parent.children) - before:
            parent.children[name].destroy()
        return _run(node, parent, registry, registry.get_spec(node.type)["defaults"]), exc


def _run(node, parent, registry, props):
    props = {k: v for k, v in props.items() if k != "command"}
    if node.type == "FileUpload":
        props["allow_dnd"] = False
    clone = WidgetNode(node.id, node.type, node.name, node.parent_id, props, node.geometry, [])
    app = SimpleNamespace()
    ns = dict(_component_namespace(), app=app, _parent=parent)
    exec("\n".join(node_lines(clone, "widget", "_parent", "", registry)), ns)
    return app.widget
