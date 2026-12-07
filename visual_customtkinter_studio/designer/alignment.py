"""Snap-to-grid and alignment helpers for the design canvas."""
from __future__ import annotations

GRID = 10


def snap(value: float, grid: int = GRID) -> int:
    """Snap a single coordinate to the nearest grid line."""
    return int(round(value / grid) * grid)


def snap_point(x: float, y: float, grid: int = GRID) -> tuple[int, int]:
    return snap(x, grid), snap(y, grid)


def guide_snaps(moving, others, threshold: int = 6):
    """Snap a moving box to nearby sibling edges and report guide lines.

    ``moving`` and each item of ``others`` is ``(x, y, w, h)``. Returns
    ``(snapped_x, snapped_y, guides)`` where guides is a list of
    ``("v", x)`` / ("h", y)`` lines to draw. Compares left/center/right (for
    vertical guides) and top/center/bottom (for horizontal).
    """
    x, y, w, h = moving
    v_edges = [x, x + w / 2.0, x + w]
    h_edges = [y, y + h / 2.0, y + h]

    best_vx = None
    best_vd = threshold + 1
    vguide = None
    best_hy = None
    best_hd = threshold + 1
    hguide = None

    for (ox, oy, ow, oh) in others:
        for me in v_edges:
            for oe in (ox, ox + ow / 2.0, ox + ow):
                d = abs(me - oe)
                if d < best_vd:
                    best_vd = d
                    best_vx = x + (oe - me)
                    vguide = oe
        for me in h_edges:
            for oe in (oy, oy + oh / 2.0, oy + oh):
                d = abs(me - oe)
                if d < best_hd:
                    best_hd = d
                    best_hy = y + (oe - me)
                    hguide = oe

    snapped_x = int(round(best_vx)) if best_vx is not None else int(x)
    snapped_y = int(round(best_hy)) if best_hy is not None else int(y)
    guides = []
    if vguide is not None:
        guides.append(("v", int(round(vguide))))
    if hguide is not None:
        guides.append(("h", int(round(hguide))))
    return snapped_x, snapped_y, guides


def snap_move(box, others, dx, dy, grid: int = GRID, threshold: float = 5):
    """Where a dragged ``(x, y, w, h)`` lands: sibling edges win, then the grid.

    Returns ``(x, y, guides)``. ``grid=1`` with no ``others`` moves freely.
    """
    x, y, w, h = box
    rx, ry = x + dx, y + dy
    gx, gy, guides = guide_snaps((rx, ry, w, h), others, threshold)
    kinds = {k for k, _ in guides}
    return (gx if "v" in kinds else snap(rx, grid), gy if "h" in kinds else snap(ry, grid), guides)


def resize_box(box, handle: str, dx, dy, grid: int = GRID, min_size=(20, 16)):
    """Resize ``(x, y, w, h)`` by one handle; the opposite edges never move."""
    x, y, w, h = box
    left, top, right, bottom = x, y, x + w, y + h
    if "e" in handle:
        right = max(snap(right + dx, grid), left + min_size[0])
    if "w" in handle:
        left = min(snap(left + dx, grid), right - min_size[0])
    if "s" in handle:
        bottom = max(snap(bottom + dy, grid), top + min_size[1])
    if "n" in handle:
        top = min(snap(top + dy, grid), bottom - min_size[1])
    return left, top, right - left, bottom - top
