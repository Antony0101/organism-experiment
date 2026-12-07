"""Bounded row presentation over the complete immutable hierarchy model."""

from __future__ import annotations

from dataclasses import dataclass

from .hierarchy_model import HierarchyModel, HierarchyModelRow

__all__ = ["HIERARCHY_WINDOW_LIMIT", "HierarchyWindow", "hierarchy_window"]

HIERARCHY_WINDOW_LIMIT = 400


@dataclass(frozen=True)
class HierarchyWindow:
    """A row slice with zero-based start and exclusive stop in the full model.

    ``total`` counts rows after filtering and collapse, before this window.
    ``max_start`` permits starting at the final row, producing a short tail.
    Rows retain the source model's objects, order and full entity identities.
    """

    rows: tuple[HierarchyModelRow, ...]
    start: int
    stop: int
    total: int
    limit: int
    max_start: int


def hierarchy_window(model: HierarchyModel, *, start=0,
                     limit=HIERARCHY_WINDOW_LIMIT) -> HierarchyWindow:
    """Slice the complete model without modifying its rows or presentation state.

    Controls must be Python integers; booleans are rejected. Negative starts
    clamp to zero and starts beyond the model clamp to its final row. A positive
    limit controls only the maximum number of returned rows.
    """
    if type(start) is not int or type(limit) is not int:
        raise TypeError("Hierarchy window start and limit must be integers, not booleans.")
    if limit < 1:
        raise ValueError("Hierarchy window limit must be positive.")
    total = len(model.rows)
    max_start = max(total - 1, 0)
    start = min(max(start, 0), max_start)
    stop = min(total, start + limit)
    return HierarchyWindow(model.rows[start:stop], start, stop, total, limit, max_start)
