"""Save/load a ProjectModel to a ``.vcts.json`` file.

The on-disk format is a plain JSON document carrying a ``version``, the app
``settings``, the flat list of ``nodes`` (each with id/type/name/parent_id/
props/geometry/children), the ``root_id``, and any ``custom_code``. Loading an
invalid, malformed, or version-mismatched file raises
:class:`ProjectLoadError` so the caller can report it without losing the
current session.
"""
from __future__ import annotations

import json

from visual_customtkinter_studio.core.project_model import ProjectModel
from visual_customtkinter_studio.core.widget_node import WidgetNode

FORMAT_VERSION = 2
_SUPPORTED_VERSIONS = {1, 2}
_REQUIRED_KEYS = {"version", "settings", "nodes", "root_id"}


class ProjectLoadError(Exception):
    """Raised when a project file cannot be loaded."""


def _node_to_dict(n: WidgetNode) -> dict:
    return {
        "id": n.id,
        "type": n.type,
        "name": n.name,
        "parent_id": n.parent_id,
        "props": n.props,
        "geometry": n.geometry,
        "children": n.children,
    }


def to_dict(model: ProjectModel) -> dict:
    return {
        "version": FORMAT_VERSION,
        "settings": model.settings,
        "root_id": model.root_id,
        "nodes": [_node_to_dict(n) for n in model.nodes.values()],
        "custom_code": getattr(model, "custom_code", ""),
        **({} if model.source is None else {"source": model.source}),
    }


def from_dict(d: dict) -> ProjectModel:
    if not isinstance(d, dict) or not _REQUIRED_KEYS.issubset(d.keys()):
        missing = _REQUIRED_KEYS - set(d.keys()) if isinstance(d, dict) else _REQUIRED_KEYS
        raise ProjectLoadError(f"Project file is missing required keys: {sorted(missing)}")
    if d.get("version") not in _SUPPORTED_VERSIONS:
        raise ProjectLoadError(
            f"Unsupported project version {d.get('version')!r} "
            f"(this build reads {sorted(_SUPPORTED_VERSIONS)})"
        )
    # v1 -> v2 migration is a no-op: new fields (geometry['slot'], widget
    # extras) default on access, so legacy files load unchanged.

    nodes = d["nodes"]
    if not isinstance(nodes, list):
        raise ProjectLoadError(f"Project 'nodes' must be a list, got {type(nodes).__name__}")

    model = ProjectModel()
    model.nodes = {}
    for nd in nodes:
        try:
            node = WidgetNode(
                id=nd["id"], type=nd["type"], name=nd["name"],
                parent_id=nd.get("parent_id"), props=dict(nd.get("props", {})),
                geometry=dict(nd.get("geometry", {})), children=list(nd.get("children", [])),
            )
        except (KeyError, TypeError, ValueError) as e:
            raise ProjectLoadError(f"Malformed node in project file: {e}")
        for key in ("x", "y", "width", "height", "row", "column"):
            if not isinstance(node.geometry.get(key, 0), (int, float)):
                raise ProjectLoadError(f"'{node.name}' has an invalid {key} in the project file")
        tabs = node.geometry.get("tab_weights", {})
        all_weights = [node.geometry.get("weights", {})] + (list(tabs.values()) if isinstance(tabs, dict) else [None])
        if not isinstance(node.geometry.get("options", {}), dict) or not all(
                isinstance(w, dict) and all(isinstance(cells, dict) for cells in w.values()) for w in all_weights):
            raise ProjectLoadError(f"'{node.name}' has invalid layout options in the project file")
        model.nodes[node.id] = node

    model.root_id = d["root_id"]
    if model.root_id not in model.nodes:
        raise ProjectLoadError("Project file references a root_id with no matching node")
    try:
        model.settings = dict(d["settings"])
    except (TypeError, ValueError) as e:
        raise ProjectLoadError(f"Project 'settings' is not a valid mapping: {e}")
    model.custom_code = d.get("custom_code", "")
    model.source = d.get("source")
    if not isinstance(model.source, (str, type(None))):
        raise ProjectLoadError("Project 'source' must be text")
    return model


def save(model: ProjectModel, path: str, custom_code: str | None = None):
    if custom_code is not None:
        model.custom_code = custom_code
    with open(path, "w", encoding="utf-8") as f:
        json.dump(to_dict(model), f, indent=2)


def load(path: str) -> ProjectModel:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError as e:
        raise ProjectLoadError(f"Project file not found: {path}") from e
    except json.JSONDecodeError as e:
        raise ProjectLoadError(f"Project file is not valid JSON: {e}") from e
    return from_dict(data)
