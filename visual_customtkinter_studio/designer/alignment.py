"""Snap-to-grid and alignment helpers for the design canvas."""
from __future__ import annotations

GRID = 10


def snap(value: float, grid: int = GRID) -> int:
    """Snap a single coordinate to the nearest grid line."""
    return int(round(value / grid) * grid)


def snap_point(x: float, y: float, grid: int = GRID) -> tuple[int, int]:
    return snap(x, grid), snap(y, grid)
