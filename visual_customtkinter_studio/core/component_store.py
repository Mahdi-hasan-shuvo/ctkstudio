"""Reusable custom components: save a widget subtree and drop it into any project.

A component is a captured subtree (the selected node plus its descendants) stored
as JSON under ``~/.vcts_studio/components/``. Instantiating one remaps every id to
a fresh UUID so the same component can be placed many times and shared across
projects. The store directory is overridable for tests.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import uuid

from visual_customtkinter_studio.core.widget_node import WidgetNode

DEFAULT_STORE = os.path.join(os.path.expanduser("~"), ".vcts_studio", "components")


def _store_dir(store_dir=None):
    d = store_dir or DEFAULT_STORE
    os.makedirs(d, exist_ok=True)
    return d


def _safe_filename(name: str) -> str:
    # include a short hash of the exact display name so distinct names that
    # sanitize to the same slug ("My Comp" vs "My/Comp") never collide.
    base = re.sub(r"[^\w.-]+", "_", name.strip()) or "component"
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:8]
    return f"{base}.{digest}.json"


# --- capture / instantiate ------------------------------------------------
def capture(model, node_id) -> dict:
    """Capture ``node_id`` and its descendants as a component template."""
    nodes = model._collect_subtree(node_id)
    return {
        "root": node_id,
        "nodes": [{
            "id": n.id, "type": n.type, "name": n.name, "parent_id": n.parent_id,
            "props": n.props, "geometry": n.geometry, "children": n.children,
        } for n in nodes],
    }


def instantiate(template: dict, new_parent_id: str, name_factory=None):
    """Return (list_of_new_nodes, new_root_id) with fresh ids, ready to insert."""
    old = template["nodes"]
    idmap = {nd["id"]: uuid.uuid4().hex for nd in old}
    new_nodes = []
    for nd in old:
        parent = nd.get("parent_id")
        new_parent = idmap.get(parent) if parent in idmap else None
        name = nd["name"]
        if name_factory is not None:
            name = name_factory(nd["type"].lower())
        new_nodes.append(WidgetNode(
            id=idmap[nd["id"]], type=nd["type"], name=name, parent_id=new_parent,
            props=dict(nd["props"]), geometry=dict(nd["geometry"]),
            children=[idmap[c] for c in nd["children"] if c in idmap],
        ))
    root = new_nodes[0]
    root.parent_id = new_parent_id
    return new_nodes, root.id


# --- persistence ----------------------------------------------------------
def save_component(name, template, store_dir=None):
    path = os.path.join(_store_dir(store_dir), _safe_filename(name))
    payload = {"name": name, "template": template}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return path


def list_components(store_dir=None):
    d = _store_dir(store_dir)
    names = []
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json"):
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as f:
                    names.append(json.load(f).get("name", fn[:-5]))
            except Exception:
                continue
    return names


def load_component(name, store_dir=None):
    path = os.path.join(_store_dir(store_dir), _safe_filename(name))
    with open(path, encoding="utf-8") as f:
        return json.load(f)["template"]


def delete_component(name, store_dir=None):
    path = os.path.join(_store_dir(store_dir), _safe_filename(name))
    if os.path.exists(path):
        os.remove(path)
