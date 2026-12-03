"""Camera math and headless viewport tools; screen and world axes point down."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from math import floor, isfinite

import numpy as np

from ..components import Position, Appearance
from .commands import SetFields

MIN_ZOOM = 0.05
MAX_ZOOM = 400.0
__all__ = ["MIN_ZOOM", "MAX_ZOOM", "Camera"]
__all__ += ["Viewport"]
__all__ += ["ViewportSettings"]
__all__ += ["Overlay", "ramp_lut"]

_RAMPS = {
    "viridis": [(68, 1, 84), (59, 82, 139), (33, 145, 140), (94, 201, 98), (253, 231, 37)],
    "heat": [(0, 0, 0), (200, 0, 0), (255, 200, 0), (255, 255, 255)],
    "gray": [(0, 0, 0), (255, 255, 255)],
    "coolwarm": [(59, 76, 192), (221, 221, 221), (180, 4, 38)],
}


def ramp_lut(name, n=256):
    """Return an independent RGB lookup table interpolated through ramp anchors."""
    if name not in _RAMPS or type(n) is not int or n < 1:
        raise ValueError("Expected a known color ramp and positive integer table size.")
    anchors = np.asarray(_RAMPS[name], dtype=float)
    stops = np.linspace(0, 1, len(anchors))
    return np.stack([np.interp(np.linspace(0, 1, n), stops, anchors[:, channel])
                     for channel in range(3)], axis=-1).astype(np.uint8)


def _positive(value, name):
    if isinstance(value, bool) or not isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive.")
    return value


@dataclass
class Camera:
    """View centre in world units, zoom in pixels per unit, size in pixels."""

    cx: float
    cy: float
    zoom: float = 8.0
    width: int = 640
    height: int = 480

    def __post_init__(self):
        self.resize(self.width, self.height)
        self.set_zoom(self.zoom)
        if not isfinite(self.cx) or not isfinite(self.cy):
            raise ValueError("Camera centre must be finite.")

    def world_to_screen(self, x, y):
        return (x - self.cx) * self.zoom + self.width / 2, (y - self.cy) * self.zoom + self.height / 2

    def screen_to_world(self, sx, sy):
        return (sx - self.width / 2) / self.zoom + self.cx, (sy - self.height / 2) / self.zoom + self.cy

    def set_zoom(self, zoom):
        self.zoom = max(MIN_ZOOM, min(MAX_ZOOM, _positive(zoom, "Zoom")))

    def resize(self, width, height):
        if any(type(v) is not int or v < 0 for v in (width, height)):
            raise ValueError("Viewport dimensions must be nonnegative integers.")
        self.width, self.height = width, height

    def pan(self, dx_px, dy_px):
        self.cx -= dx_px / self.zoom
        self.cy -= dy_px / self.zoom

    def zoom_at(self, sx, sy, factor):
        _positive(factor, "Zoom factor")
        wx, wy = self.screen_to_world(sx, sy)
        self.set_zoom(MAX_ZOOM if factor >= MAX_ZOOM / self.zoom else max(MIN_ZOOM, self.zoom * factor))
        self.cx = wx - (sx - self.width / 2) / self.zoom
        self.cy = wy - (sy - self.height / 2) / self.zoom

    def fit(self, width, height, margin=0.95):
        _positive(width, "World width")
        _positive(height, "World height")
        _positive(margin, "Margin")
        self.cx, self.cy = width / 2, height / 2
        self.set_zoom(max(MIN_ZOOM, min(self.width / width, self.height / height) * margin))

    def visible_rect(self):
        return (*self.screen_to_world(0, 0), *self.screen_to_world(self.width, self.height))


@dataclass
class Overlay:
    layer: str
    ramp: str = "viridis"
    opacity: float = 0.65
    vmin: float | None = None
    vmax: float | None = None
    visible: bool = True

    def __post_init__(self):
        if self.ramp not in _RAMPS or not isfinite(self.opacity) or not 0 <= self.opacity <= 1:
            raise ValueError("Overlay needs a known ramp and opacity in [0, 1].")
        if any(v is not None and not isfinite(v) for v in (self.vmin, self.vmax)):
            raise ValueError("Overlay limits must be finite.")
        if self.vmin is not None and self.vmax is not None and self.vmin > self.vmax:
            raise ValueError("Overlay minimum must not exceed maximum.")


@dataclass
class ViewportSettings:
    show_terrain: bool = True
    show_entities: bool = True
    show_grid: bool = True
    grid_min_px: float = 12.0
    overlays: dict[str, Overlay] = field(default_factory=dict)
    entity_min_px: int = 2
    entity_max_px: int = 12
    background: tuple = (24, 24, 28)
    selection_color: tuple = (255, 220, 0)


@lru_cache(maxsize=64)
def _disk(radius):
    yy, xx = np.mgrid[-radius:radius + 1, -radius:radius + 1]
    mask = xx * xx + yy * yy <= radius * radius
    return yy[mask], xx[mask]


class Viewport:
    """Convert input into picks and commands; callers own command history."""

    def __init__(self, width=640, height=480):
        self.camera = Camera(0, 0, width=width, height=height)
        self.settings = ViewportSettings()
        self._drag = None

    def resize(self, width, height):
        self.camera.resize(width, height)

    def cell_at(self, world, sx, sy):
        x, y = self.camera.screen_to_world(sx, sy)
        if 0 <= sx < self.camera.width and 0 <= sy < self.camera.height and 0 <= x < world.width and 0 <= y < world.height:
            return floor(x), floor(y)
        return None

    def entity_radius_px(self, world, entity):
        appearance = world.get(entity, Appearance) if world.has(entity, Appearance) else None
        size = appearance.size if appearance is not None else 1
        return max(self.settings.entity_min_px, min(self.settings.entity_max_px, round(size * self.camera.zoom * 0.4)))

    def pick(self, world, sx, sy, tolerance_px=4.0):
        if not self.settings.show_entities or not (0 <= sx < self.camera.width and 0 <= sy < self.camera.height):
            return None
        if tolerance_px < 0 or not isfinite(tolerance_px):
            raise ValueError("Picking tolerance must be finite and nonnegative.")
        point = self.camera.screen_to_world(sx, sy)
        world.sync_spatial()
        hits = []
        for distance, entity in world.nearby(point, (self.settings.entity_max_px + tolerance_px) / self.camera.zoom, distances=True):
            if distance * self.camera.zoom <= self.entity_radius_px(world, entity) + tolerance_px:
                hits.append((distance, entity))
        return min(hits)[1] if hits else None

    def pick_rect(self, world, sx0, sy0, sx1, sy1):
        if not self.settings.show_entities:
            return []
        left, right = sorted((sx0, sx1))
        top, bottom = sorted((sy0, sy1))
        if right < 0 or bottom < 0 or left >= self.camera.width or top >= self.camera.height:
            return []
        left, right = max(0, left), min(self.camera.width, right)
        top, bottom = max(0, top), min(self.camera.height, bottom)
        hits = []
        for entity, pos in world.query(Position):
            x, y = self.camera.world_to_screen(pos.x, pos.y)
            if (0 <= x < self.camera.width and 0 <= y < self.camera.height
                    and left <= x <= right and top <= y <= bottom):
                hits.append(entity)
        return sorted(hits)

    def begin_drag(self, world, entity, sx, sy):
        self.end_drag()
        if not world.is_alive(entity):
            return False
        if not world.has(entity, Position):
            return False
        pos = world.get(entity, Position)
        x, y = self.camera.screen_to_world(sx, sy)
        self._drag = (entity, pos.x - x, pos.y - y)
        return True

    def drag_command(self, world, sx, sy):
        if self._drag is None:
            return None
        entity, dx, dy = self._drag
        if not world.is_alive(entity) or not world.has(entity, Position):
            self.end_drag()
            return None
        x, y = self.camera.screen_to_world(sx, sy)
        return SetFields(entity, Position, {"x": max(0, min(world.width - 1e-6, x + dx)),
                                            "y": max(0, min(world.height - 1e-6, y + dy))})

    def end_drag(self):
        self._drag = None

    def _cell_colors(self, world):
        colors = np.full((world.height, world.width, 3), 40, dtype=np.uint8)
        layer = world.terrains.layer
        if self.settings.show_terrain and layer is not None:
            lut = np.full((max(world.terrains.by_id, default=0) + 1, 3), (90, 0, 90), dtype=np.uint8)
            for terrain_id, terrain in world.terrains.by_id.items():
                lut[terrain_id] = terrain.color
            ids = layer.data
            valid = (ids >= 0) & (ids < len(lut))
            colors[:] = (90, 0, 90)
            colors[valid] = lut[ids[valid]]
        for overlay in self.settings.overlays.values():
            if not overlay.visible or overlay.layer not in world.layers:
                continue
            overlay.__post_init__()
            layer = world.layers[overlay.layer]
            data = np.asarray(layer.data, dtype=float)
            if layer.shape:
                data = np.linalg.norm(data.reshape(world.height, world.width, -1), axis=-1)
            valid = np.isfinite(data)
            if not valid.any():
                continue
            low = overlay.vmin if overlay.vmin is not None else layer.min
            high = overlay.vmax if overlay.vmax is not None else layer.max
            low = float(data[valid].min()) if low is None else low
            high = float(data[valid].max()) if high is None else high
            if high < low:
                raise ValueError("Overlay minimum must not exceed maximum.")
            normalized = np.zeros_like(data)
            if high > low:
                normalized[valid] = np.clip((data[valid] - low) / (high - low), 0, 1)
            lookup = ramp_lut(overlay.ramp)[(normalized * 255).astype(np.uint8)]
            colors[valid] = (colors[valid] * (1 - overlay.opacity) + lookup[valid] * overlay.opacity).astype(np.uint8)
        return colors

    @staticmethod
    def _stamp(image, sx, sy, radius, color, *, ring=False):
        dy, dx = _disk(radius)
        if ring:
            mask = dx * dx + dy * dy > max(0, radius - 2) ** 2
            dy, dx = dy[mask], dx[mask]
        cy, cx = round(sy), round(sx)
        yy, xx = cy + dy, cx + dx
        if radius <= cy < image.shape[0] - radius and radius <= cx < image.shape[1] - radius:
            image[yy, xx, :3] = color
            return
        inside = (yy >= 0) & (yy < image.shape[0]) & (xx >= 0) & (xx < image.shape[1])
        image[yy[inside], xx[inside], :3] = color

    def render(self, world, selection=()):
        """Compose world cells once, gather to pixels, then stamp marker disks."""
        camera, settings = self.camera, self.settings
        image = np.empty((camera.height, camera.width, 4), dtype=np.uint8)
        image[:] = (*settings.background, 255)
        if not image.size:
            return image
        wx = (np.arange(camera.width) + 0.5 - camera.width / 2) / camera.zoom + camera.cx
        wy = (np.arange(camera.height) + 0.5 - camera.height / 2) / camera.zoom + camera.cy
        cc, rr = np.floor(wx).astype(np.int64), np.floor(wy).astype(np.int64)
        inside = ((rr[:, None] >= 0) & (rr[:, None] < world.height)
                  & (cc[None, :] >= 0) & (cc[None, :] < world.width))
        cells = np.empty((world.height, world.width, 4), dtype=np.uint8)
        cells[..., :3], cells[..., 3] = self._cell_colors(world), 255
        gathered = cells.view(np.uint32).reshape(world.height, world.width)[
            np.clip(rr, 0, world.height - 1)[:, None], np.clip(cc, 0, world.width - 1)[None, :]]
        packed = image.view(np.uint32).reshape(camera.height, camera.width)
        packed[inside] = gathered[inside]
        if settings.show_grid and camera.zoom >= settings.grid_min_px:
            grid = inside & (((wx - np.floor(wx)) * camera.zoom < 1)[None, :]
                             | ((wy - np.floor(wy)) * camera.zoom < 1)[:, None])
            image[grid, :3] = (image[grid, :3] * 0.78).astype(np.uint8)
        if settings.show_entities:
            selected = set(selection)
            rings = []
            appearances = world._stores.get("Appearance", {})
            for entity, pos in world.query(Position):
                sx, sy = camera.world_to_screen(pos.x, pos.y)
                if not isfinite(sx) or not isfinite(sy):
                    continue
                radius = self.entity_radius_px(world, entity)
                if sx + radius + 2 < 0 or sx - radius - 2 >= camera.width or sy + radius + 2 < 0 or sy - radius - 2 >= camera.height:
                    continue
                appearance = appearances.get(entity)
                color = appearance.color if appearance else (255, 255, 255)
                self._stamp(image, sx, sy, radius, (15, 15, 18))
                self._stamp(image, sx, sy, max(0, radius - 1), color)
                if entity in selected:
                    rings.append((sx, sy, radius + 2))
            for sx, sy, radius in rings:
                self._stamp(image, sx, sy, radius, settings.selection_color, ring=True)
        return image
