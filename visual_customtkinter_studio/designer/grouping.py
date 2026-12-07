"""Group / ungroup as single undoable operations.

Grouping wraps the selected top-level widgets in a new Frame sized to their
bounding box and reparents them into it (coordinates made relative). Ungrouping
reverses it: children move back to the top level with absolute coordinates and
the frame is removed. Both are returned as one ``CompositeCommand`` so a group
or ungroup is a single undo.
"""
from __future__ import annotations

from visual_customtkinter_studio.core.widget_node import new_node
from visual_customtkinter_studio.core.history_manager import (
    CompositeCommand, AddCommand, RemoveCommand, ReparentCommand,
)

PAD = 8


def group_command(model, node_ids, name_factory):
    """Return (CompositeCommand, frame_node) grouping the given top-level ids,
    or (None, None) if fewer than two valid top-level nodes."""
    nodes = [model.get(i) for i in node_ids
             if i in model.nodes and model.get(i).parent_id == model.root_id]
    if len(nodes) < 2:
        return None, None

    minx = min(n.geometry["x"] for n in nodes)
    miny = min(n.geometry["y"] for n in nodes)
    maxx = max(n.geometry["x"] + n.geometry["width"] for n in nodes)
    maxy = max(n.geometry["y"] + n.geometry["height"] for n in nodes)
    fx, fy = minx - PAD, miny - PAD
    fw, fh = (maxx - minx) + 2 * PAD, (maxy - miny) + 2 * PAD

    frame = new_node("Frame", name_factory("group"), model.root_id,
                     geometry={"manager": "place", "x": fx, "y": fy, "width": fw, "height": fh})
    cmds = [AddCommand(model, frame, model.root_id)]
    for n in nodes:
        cmds.append(ReparentCommand(model, n.id, frame.id,
                                    n.geometry["x"] - fx, n.geometry["y"] - fy))
    return CompositeCommand(cmds), frame


def ungroup_command(model, frame_id):
    """Return a CompositeCommand that dissolves a group frame, or None."""
    if frame_id not in model.nodes:
        return None
    frame = model.get(frame_id)
    if frame.type != "Frame" or not frame.children:
        return None
    fx, fy = frame.geometry["x"], frame.geometry["y"]
    cmds = []
    for child in model.children_of(frame_id):
        cmds.append(ReparentCommand(model, child.id, model.root_id,
                                    fx + child.geometry["x"], fy + child.geometry["y"]))
    cmds.append(RemoveCommand(model, frame_id))
    return CompositeCommand(cmds)
