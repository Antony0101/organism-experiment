"""Detached paint geometry shared by editor previews and input tools.

These helpers read grid metadata and values. They never execute an edit, create
a history entry, advance the simulation or consume random numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, floor, hypot, isfinite
from fractions import Fraction

import numpy as np

from ..errors import SimWorldError
from ..registry import FieldInfo
from .commands_world import Brush, PaintCells, PaintLayer, brush_cells
from .errors import ValidationError
from .fields import coerce_value

__all__ = ["PaintPreview", "brush_preview", "SampledCell", "sample_cell", "rectangle_preview", "line_preview"]


@dataclass(frozen=True)
class PaintPreview:
    """Immutable affected cells, half-open bounds and a readable explanation."""

    cells: tuple[tuple[int, int], ...]
    bounds: tuple[int, int, int, int] | None
    description: str


@dataclass(frozen=True)
class SampledCell:
    """A detached Python value and the layer cell from which it was read."""

    layer: str
    cell: tuple[int, int]
    value: object
    description: str


def sample_cell(world, layer_name, point) -> SampledCell:
    """Read a supported scalar or vector cell without changing editor state.

    World coordinates use floor and half-open grid bounds. Integer values retain
    all storage bits; nested vector values become independent Python lists.
    Values that cannot serve as finite Python paint values are rejected.
    """
    try:
        layer = world.layers.get(layer_name)
    except TypeError as error:
        raise ValidationError("Select an existing layer to sample.") from error
    if layer is None:
        raise ValidationError(f"Unknown sample layer {layer_name!r}.")
    if layer.dtype.kind not in "biuf":
        raise ValidationError("Sampling requires a real numeric layer.")
    if hasattr(point, "x") and hasattr(point, "y"):
        point = point.x, point.y
    x, y = coerce_value(FieldInfo("position", "tuple", meta={"widget": "vec2"}), point)
    cell = floor(x), floor(y)
    if not layer.in_bounds(*cell):
        raise ValidationError(f"Cell {cell} is outside layer {layer_name!r} "
                              f"(width {layer.width}, height {layer.height}).")

    def detached(value):
        if isinstance(value, list):
            return [detached(item) for item in value]
        if layer.dtype.kind == "b":
            return bool(value)
        if layer.dtype.kind in "iu":
            return int(value)
        value = float(value)
        if not isfinite(value):
            raise ValidationError("Sampled paint values must be finite Python numbers.")
        return value

    value = detached(layer.data[cell[1], cell[0]].tolist())
    terrain_text = ""
    if not layer.shape and (layer.kind == "terrain" or layer.name == "terrain"):
        terrain = world.terrains.by_id.get(value)
        terrain_text = (f"; terrain {terrain.name!r} (id {value})" if terrain is not None
                        else f"; unknown terrain id {value}")
    description = (f"{layer_name} cell {cell}: {value!r}; "
                   f"dtype {layer.dtype}, cell shape {layer.shape}{terrain_text}.")
    return SampledCell(layer_name, cell, value, description)


def brush_preview(world, layer_name, point, brush) -> PaintPreview:
    """Describe the exact clipped footprint used by :class:`PaintLayer`.

    Bounds contain every candidate cell and exclude their upper coordinates.
    An empty footprint has no bounds. Values follow the command's numeric,
    vector broadcasting, terrain-name and erase-default rules, including when
    the pointer is outside the grid. Returned data has no mutable world aliases.
    """
    try:
        layer = world.layers.get(layer_name)
    except TypeError as error:
        raise ValidationError("Select an existing layer to preview paint.") from error
    if layer is None:
        raise ValidationError(f"Unknown paint layer {layer_name!r}.")
    if layer.dtype.kind not in "biuf":
        raise ValidationError("Painting requires a real numeric layer.")
    if not isinstance(brush, Brush):
        raise ValidationError("A paint preview requires a Brush.")
    checked_brush = Brush(**vars(brush))
    if hasattr(point, "x") and hasattr(point, "y"):
        point = point.x, point.y
    x, y = coerce_value(FieldInfo("position", "tuple", meta={"widget": "vec2"}), point)
    cells = tuple(brush_cells(checked_brush.shape, x, y, checked_brush.radius,
                              layer.width, layer.height))

    # Reuse command validation without do(): even an off-grid preview must not
    # advertise an invalid value merely because its footprint happens to be empty.
    probe = PaintLayer(layer_name, x, y, checked_brush)
    try:
        probe._prepare(world, [cells[0] if cells else (0, 0)],
                       checked_brush.value, checked_brush.mode)
    except SimWorldError as error:
        if isinstance(error, ValidationError):
            raise
        raise ValidationError(f"Invalid paint preview: {error}") from error

    bounds = None
    if cells:
        xs, ys = zip(*cells)
        bounds = min(xs), min(ys), max(xs) + 1, max(ys) + 1
    bounds_text = "outside grid" if bounds is None else f"bounds {bounds} (upper edges excluded)"
    value = layer.default if checked_brush.mode == "erase" else checked_brush.value
    description = (f"{layer_name} ({layer.dtype}, cell shape {layer.shape}): "
                   f"{checked_brush.mode} {value!r}; {len(cells)} cells; {bounds_text}.")
    return PaintPreview(cells, bounds, description)


def rectangle_preview(world, layer_name, start, end, brush) -> PaintPreview:
    """Describe a filled rectangle containing both floored endpoint cells.

    Endpoints may arrive in either order and are clipped to the grid. Brush
    radius and shape do not expand the rectangle; mode and value retain normal
    painting rules. Preparation validates every affected value without writing.
    """
    try:
        layer = world.layers.get(layer_name)
    except TypeError as error:
        raise ValidationError("Select an existing layer to preview a rectangle.") from error
    if layer is None:
        raise ValidationError(f"Unknown paint layer {layer_name!r}.")
    if layer.dtype.kind not in "biuf":
        raise ValidationError("Painting requires a real numeric layer.")

    def cell(point):
        if hasattr(point, "x") and hasattr(point, "y"):
            point = point.x, point.y
        x, y = coerce_value(FieldInfo("position", "tuple", meta={"widget": "vec2"}), point)
        return floor(x), floor(y)

    x0, y0 = cell(start)
    x1, y1 = cell(end)
    left, right = max(0, min(x0, x1)), min(layer.width, max(x0, x1) + 1)
    top, bottom = max(0, min(y0, y1)), min(layer.height, max(y0, y1) + 1)
    cells = tuple((x, y) for y in range(top, bottom) for x in range(left, right))
    command = PaintCells(layer_name, cells, brush)
    try:
        command._prepare(world, cells or ((0, 0),), command.brush.value, command.brush.mode)
    except SimWorldError as error:
        if isinstance(error, ValidationError):
            raise
        raise ValidationError(f"Invalid rectangle preview: {error}") from error
    bounds = (left, top, right, bottom) if cells else None
    value = layer.default if command.brush.mode == "erase" else command.brush.value
    description = (f"Rectangle on {layer_name} ({layer.dtype}, cell shape {layer.shape}): "
                   f"{command.brush.mode} {value!r}; {len(cells)} cells; "
                   f"bounds {bounds} (upper edges excluded).")
    return PaintPreview(cells, bounds, description)


def _clipped_segment(start, end, width, height, radius):
    """Clip before sampling, including huge finite coordinates without overflow."""
    start, end = sorted((start, end))
    a = tuple(Fraction(value) for value in start)
    delta = tuple(Fraction(end[i]) - a[i] for i in range(2))
    lower, upper = Fraction(0), Fraction(1)
    margin = Fraction(radius) + 1  # Includes the containing-cell brush rule.
    for origin, direction, limit in zip(a, delta, (width, height)):
        low, high = -margin, Fraction(limit) + margin
        if not direction:
            if not low <= origin <= high:
                return None
            continue
        entry, exit = sorted(((low - origin) / direction, (high - origin) / direction))
        lower, upper = max(lower, entry), min(upper, exit)
        if lower > upper:
            return None
    return tuple(tuple(float(a[i] + delta[i] * t) for i in range(2)) for t in (lower, upper))


def _line_cells(start, end, brush, width, height):
    """Union half-cell-spaced brush dabs without revisiting every overlap.

    For each cell center, distance along a segment is convex. Circle distance
    reaches its minimum at the projection; square distance at an axis crossing
    or where the absolute X/Y distances meet. Check neighboring sample indices
    at those minima, plus the endpoints. This keeps wide brushes proportional
    to the candidate grid size rather than brush area times number of dabs.
    """
    clipped = _clipped_segment(start, end, width, height, brush.radius)
    if clipped is None:
        return ()
    (ax, ay), (bx, by) = clipped
    dx, dy = bx - ax, by - ay
    count = max(1, ceil(hypot(dx, dy) * 2))
    samples = np.arange(count + 1, dtype=float) / count
    sx, sy = ax + dx * samples, ay + dy * samples
    left, right = max(0, floor(min(ax, bx) - brush.radius - .5)), min(width, floor(max(ax, bx) + brush.radius + .5) + 1)
    top, bottom = max(0, floor(min(ay, by) - brush.radius - .5)), min(height, floor(max(ay, by) + brush.radius + .5) + 1)
    if left >= right or top >= bottom:
        return ()
    mask = np.zeros((bottom - top, right - left), dtype=bool)
    xs = np.arange(left, right, dtype=float) + .5
    for row, y in enumerate(range(top, bottom)):
        px, py = xs - ax, y + .5 - ay
        if count == 1:
            candidates = [np.zeros_like(xs), np.ones_like(xs)]
        elif brush.shape == 'circle':
            candidates = [(px * dx + py * dy) / (dx * dx + dy * dy)] if dx or dy else [np.zeros_like(xs)]
        else:
            candidates = [np.zeros_like(xs), np.ones_like(xs)]
            for numerator, denominator in ((px, dx), (np.full_like(xs, py), dy),
                                           (px - py, dx - dy), (px + py, dx + dy)):
                if denominator:
                    candidates.append(numerator / denominator)
        for candidate in candidates:
            ordinal = np.clip(candidate * count, 0, count)
            for index in (np.floor(ordinal).astype(int), np.ceil(ordinal).astype(int)):
                xdist, ydist = np.abs(xs - sx[index]), np.abs(y + .5 - sy[index])
                inside = (xdist * xdist + ydist * ydist <= brush.radius ** 2 if brush.shape == 'circle'
                          else np.maximum(xdist, ydist) <= brush.radius)
                mask[row] |= inside
    # The established brush includes the containing cell even at radius zero.
    cx, cy = np.floor(sx).astype(int), np.floor(sy).astype(int)
    valid = (left <= cx) & (cx < right) & (top <= cy) & (cy < bottom)
    mask[cy[valid] - top, cx[valid] - left] = True
    return tuple((int(x + left), int(y + top)) for y, x in np.argwhere(mask))


def line_preview(world, layer_name, start, end, brush) -> PaintPreview:
    """Preview a clipped, direction-independent union of interpolated brush dabs.

    Clip the segment to the brush-expanded grid, then sample at Euclidean gaps
    of at most half a world cell, including both endpoints. There is no fixed
    dab cap. Every unique cell is painted once, including in Add mode.
    """
    try:
        layer = world.layers.get(layer_name)
    except TypeError as error:
        raise ValidationError('Select an existing layer to preview a line.') from error
    if layer is None:
        raise ValidationError(f'Unknown paint layer {layer_name!r}.')
    if layer.dtype.kind not in 'biuf':
        raise ValidationError('Painting requires a real numeric layer.')
    if not isinstance(brush, Brush):
        raise ValidationError('A line preview requires a Brush.')
    brush = Brush(**vars(brush))
    def point(value):
        if hasattr(value, 'x') and hasattr(value, 'y'):
            value = value.x, value.y
        return tuple(coerce_value(FieldInfo('position', 'tuple', meta={'widget': 'vec2'}), value))
    cells = _line_cells(point(start), point(end), brush, layer.width, layer.height)
    command = PaintCells(layer_name, cells, brush)
    try:
        command._prepare(world, cells or ((0, 0),), brush.value, brush.mode)
    except SimWorldError as error:
        if isinstance(error, ValidationError):
            raise
        raise ValidationError(f'Invalid line preview: {error}') from error
    bounds = None
    if cells:
        xs, ys = zip(*cells)
        bounds = min(xs), min(ys), max(xs) + 1, max(ys) + 1
    value = layer.default if brush.mode == 'erase' else brush.value
    return PaintPreview(cells, bounds,
                        f'Line on {layer_name} ({layer.dtype}, cell shape {layer.shape}): '
                        f'{brush.shape}, radius {brush.radius:g}; {brush.mode} {value!r}; '
                        f'{len(cells)} cells; bounds {bounds} (upper edges excluded).')
