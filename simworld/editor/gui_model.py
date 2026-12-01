"""Pure field/texture adapters shared by GUI callbacks; no graphics imports."""

import json
from dataclasses import dataclass, field
from math import isfinite
from operator import index

import numpy as np

from ..registry import FieldInfo
from .errors import ValidationError
from .fields import coerce_value
from .hierarchy import build_tree, display_name, flatten_tree

__all__ = ["format_value", "parse_text_value", "dpg_color_to_rgb", "rgba_to_texture"]
__all__ += ["PANELS", "SHORTCUTS", "HIERARCHY_LIMIT", "DirtyFlags", "compute_layout", "HierarchyRow", "hierarchy_rows", "clamp_int"]
__all__ += ["FrameGate"]
_SEQUENCES = {"tuple", "vec2", "color"}
PANELS = ("hierarchy", "inspector", "world", "prefabs", "palette", "toolbar", "viewport", "console", "title")
_TOPICS = {
    "world": ("hierarchy", "inspector", "world", "prefabs", "viewport", "toolbar", "title"),
    "selection": ("hierarchy", "inspector", "viewport"),
    "mode": ("toolbar", "title", "viewport"),
    "scene": ("hierarchy", "inspector", "world", "prefabs", "palette", "viewport", "toolbar", "title"),
    "tool": ("palette", "toolbar"),
}
HIERARCHY_LIMIT = 400
SHORTCUTS = (
    ("Ctrl+N", "New scene"), ("Ctrl+O", "Open scene"), ("Ctrl+S", "Save"), ("Ctrl+Shift+S", "Save as"),
    ("Ctrl+Z", "Undo"), ("Ctrl+Y / Ctrl+Shift+Z", "Redo"), ("Ctrl+D", "Duplicate"), ("Delete", "Delete selected"),
    ("F2", "Rename selected"), ("F5", "Play or pause"), ("Shift+F5", "Stop and restore"), ("F10", "Step once"),
    ("F", "Frame world"), ("Q / B / P", "Select, paint or spawn tool over viewport"),
    ("Mouse wheel", "Zoom at cursor"), ("Middle drag / Space+drag", "Pan view"),
    ("Left click/drag", "Use the selected tool"), ("Shift+click", "Toggle entity selection"),
)


class DirtyFlags:
    """Remember pending panel refreshes until each consumer takes its flag."""

    def __init__(self):
        self._dirty = set(PANELS)

    def mark(self, *panels):
        unknown = set(panels) - set(PANELS)
        if unknown:
            raise ValueError(f"Unknown panels: {sorted(unknown)}")
        self._dirty.update(panels)

    def on_topic(self, topic):
        self.mark(*_TOPICS.get(topic, ()))

    def take(self, panel):
        if panel not in PANELS:
            raise ValueError(f"Unknown panel {panel!r}.")
        dirty = panel in self._dirty
        self._dirty.discard(panel)
        return dirty


def compute_layout(width, height, *, menu_h=22, toolbar_h=36, status_h=24, left_w=270, right_w=340, console_h=190):
    width, height = max(640, index(width)), max(420, index(height))
    values = (menu_h, toolbar_h, status_h, left_w, right_w, console_h)
    if any(isinstance(value, bool) or index(value) <= 0 for value in values):
        raise ValueError("Layout dimensions must be positive integers.")
    body_y = menu_h + toolbar_h
    body_h = height - body_y - status_h
    if body_h < 3:
        raise ValueError("Menu, toolbar and status leave no panel space.")
    left_w, right_w = min(left_w, width // 4), min(right_w, width // 3)
    console_h = min(console_h, body_h // 3)
    center_w = width - left_w - right_w
    hierarchy_h = body_h * 55 // 100
    return {
        "toolbar": (0, menu_h, width, toolbar_h),
        "hierarchy": (0, body_y, left_w, hierarchy_h),
        "palette": (0, body_y + hierarchy_h, left_w, body_h - hierarchy_h),
        "viewport": (left_w, body_y, center_w, body_h - console_h),
        "console": (left_w, body_y + body_h - console_h, center_w, console_h),
        "right": (width - right_w, body_y, right_w, body_h),
        "status": (0, height - status_h, width, status_h),
    }


@dataclass(frozen=True)
class HierarchyRow:
    entity: int
    label: str
    depth: int


def hierarchy_rows(world, text_filter="", limit=HIERARCHY_LIMIT):
    limit = index(limit)
    if limit < 0:
        raise ValueError("Hierarchy row limit must be nonnegative.")
    query = text_filter.strip().casefold()
    if query:
        rows = [HierarchyRow(entity, display_name(world, entity), 0) for entity in sorted(world.entities())
                if query in display_name(world, entity).casefold() or query == str(entity)]
    else:
        rows = [HierarchyRow(node.entity, node.label, node.depth) for node in flatten_tree(build_tree(world))]
    return rows[:limit], max(0, len(rows) - limit)


def clamp_int(value, lo, hi, default):
    try:
        value = int(value)
    except (TypeError, ValueError, OverflowError):
        value = default
    return max(lo, min(hi, value))


@dataclass
class FrameGate:
    """Render on demand, cap play frames and wait for a stable texture size."""

    play_fps: float = 30
    settle: float = .15
    _dirty: bool = field(default=True, init=False)
    _last_render: float = field(default=float("-inf"), init=False)
    _wanted: tuple | None = field(default=None, init=False)
    _wanted_since: float = field(default=0., init=False)

    def __post_init__(self):
        if not isfinite(self.play_fps) or self.play_fps <= 0 or not isfinite(self.settle) or self.settle < 0:
            raise ValueError("Frame rate must be positive and resize settling nonnegative.")

    def request(self):
        self._dirty = True

    def should_render(self, now, playing):
        if playing:
            return now - self._last_render >= 1 / self.play_fps - 1e-12
        return self._dirty

    def rendered(self, now):
        self._last_render, self._dirty = now, False

    def size_change(self, current, wanted, now):
        current, wanted = tuple(current), tuple(wanted)
        if len(wanted) != 2 or min(wanted) < 16 or wanted == current:
            self._wanted = None
            return None
        if wanted != self._wanted:
            self._wanted, self._wanted_since = wanted, now
        if now - self._wanted_since >= self.settle - 1e-12:
            self._wanted = None
            return wanted
        return None


def format_value(kind, value):
    """Display sequences as comma-separated numbers, structured data as JSON."""
    try:
        if kind in _SEQUENCES:
            return ", ".join(str(item) for item in value)
        if kind in ("list", "json"):
            return json.dumps(value, ensure_ascii=False, allow_nan=False)
        return str(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError(f"Cannot format {kind}: {exc}") from exc


def parse_text_value(kind, text):
    """Parse text as data; field commands enforce component-specific bounds."""
    try:
        if not isinstance(text, str):
            raise ValueError("Expected text.")
        if kind == "text":
            return text
        if kind in _SEQUENCES:
            value = text.strip()
            if value.startswith(("[", "(")):
                if not value.endswith("]" if value[0] == "[" else ")"):
                    raise ValueError("Sequence brackets do not match.")
                value = value[1:-1].strip()
            value = value.replace(";", ",").removesuffix(",").strip()
            parts = [] if not value else value.split(",")
            result = tuple(float(item) if any(c in item.casefold() for c in ".e") else int(item) for item in parts)
            if any(not isfinite(item) for item in result):
                raise ValueError("Sequence numbers must be finite.")
            length = {"vec2": 2, "color": 3}.get(kind)
            if length is not None and len(result) != length:
                raise ValueError(f"Expected {length} numbers.")
            return result
        if kind in ("list", "json"):
            def reject_constant(token):
                raise ValueError(f"Nonfinite JSON value {token}.")
            value = json.loads(text, parse_constant=reject_constant)
            json.dumps(value, allow_nan=False)
            if kind == "list" and not isinstance(value, list):
                raise ValueError("Expected a JSON list.")
            return value
        raise ValueError(f"{kind!r} does not use a text parser.")
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        raise ValidationError(f"Invalid {kind} value: {exc}") from exc


def dpg_color_to_rgb(values):
    """DPG colors use 0–255 floats; ignore alpha and clamp/round RGB channels."""
    try:
        return coerce_value(FieldInfo("color", "tuple", meta={"widget": "color"}), list(values)[:3], clamp=True)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Invalid color: {exc}") from exc


def rgba_to_texture(rgba):
    """Return independent flat C-contiguous float32 channels in [0, 1]."""
    pixels = np.asarray(rgba)
    if pixels.ndim != 3 or pixels.shape[-1] != 4:
        raise ValueError("Texture input must have shape (height, width, 4).")
    channels = np.array(pixels, dtype=np.float32, order="C", copy=True).reshape(-1)
    if not np.isfinite(channels).all() or (channels < 0).any() or (channels > 255).any():
        raise ValueError("RGBA channels must be finite numbers in [0, 255].")
    channels /= np.float32(255)
    return channels
