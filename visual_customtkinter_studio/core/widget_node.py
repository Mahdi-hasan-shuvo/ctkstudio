"""The core widget data model.

A ``WidgetNode`` is one node in the design tree. Identity is a UUID
(``node.id``) that never changes, so renames and name collisions can never
break references. Everything the canvas, inspector, and code generator need
to know about a widget lives here.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Optional


def _default_geometry() -> dict:
    return {"manager": "place", "x": 0, "y": 0, "width": 140, "height": 40}


@dataclass
class WidgetNode:
    """One widget in the design tree.

    Attributes:
        id: Stable unique identifier (uuid4 hex). Never reused, never changed.
        type: Registry type key, e.g. ``"Button"``.
        name: User-facing name; becomes the Python attribute name on export.
        parent_id: ``id`` of the containing node, or ``None`` for top level
            (children of the implicit window).
        props: Widget properties keyed by registry prop keys.
        geometry: Layout info: ``manager`` (place/pack/grid), ``x``, ``y``,
            ``width``, ``height`` plus any manager-specific options.
        children: Ordered list of child node ids (for containers).
    """

    id: str
    type: str
    name: str
    parent_id: Optional[str] = None
    props: dict = field(default_factory=dict)
    geometry: dict = field(default_factory=_default_geometry)
    children: list = field(default_factory=list)


def new_node(
    type: str,
    name: str,
    parent_id: Optional[str],
    *,
    props: Optional[dict] = None,
    geometry: Optional[dict] = None,
    id: Optional[str] = None,
) -> WidgetNode:
    """Create a fresh node with a unique id and sensible geometry defaults."""
    geo = _default_geometry()
    if geometry:
        geo.update(geometry)
    return WidgetNode(
        id=id or uuid.uuid4().hex,
        type=type,
        name=name,
        parent_id=parent_id,
        props=dict(props) if props else {},
        geometry=geo,
        children=[],
    )
