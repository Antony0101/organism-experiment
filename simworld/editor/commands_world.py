"""Undoable world edits; no front-end imports or simulation execution."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from math import floor
from numbers import Integral, Real

import numpy as np

from ..registry import FieldInfo, component_to_dict
from .commands import Command, CreateEntity, _alive
from .errors import EditorError, ValidationError
from .fields import coerce_value

__all__ = ["Brush", "brush_cells", "PaintLayer", "PaintCells", "FillLayerRegion", "DefineLayer", "SetLayerProperty"]
__all__ += ["DefineTerrain", "EditTerrain"]
__all__ += ["SetWorldSetting", "SetResourceValue"]
__all__ += ["SetModuleEnabled", "SetSystemEnabled", "SetSystemOrder", "SetSystemStage", "SetSystemEvery"]
__all__ += ["DefinePrefab", "DefinePrefabFromEntity", "DeletePrefab", "SpawnPrefab"]


def _number(value, *, minimum=None, maximum=None, integer=False):
    return coerce_value(FieldInfo("value", "int" if integer else "float", min=minimum, max=maximum), value)


@dataclass
class Brush:
    shape: str = "circle"
    radius: float = 1.5
    mode: str = "set"
    value: object = 1.0

    def __post_init__(self):
        if self.shape not in ("circle", "square"):
            raise ValidationError("Brush shape must be circle or square.")
        if self.mode not in ("set", "add", "erase"):
            raise ValidationError("Brush mode must be set, add or erase.")
        self.radius = _number(self.radius, minimum=0, maximum=512)
        self.value = deepcopy(self.value)


def brush_cells(shape, cx, cy, radius, width, height):
    """Return clipped (x, y) cells in row order, using cell-centre distances."""
    brush = Brush(shape, radius)
    cx, cy = _number(cx), _number(cy)
    width, height = _number(width, minimum=0, integer=True), _number(height, minimum=0, integer=True)
    x0, x1 = max(0, floor(cx - radius - .5)), min(width, floor(cx + radius + .5) + 1)
    y0, y1 = max(0, floor(cy - radius - .5)), min(height, floor(cy + radius + .5) + 1)
    containing = floor(cx), floor(cy)
    cells = []
    for y in range(y0, y1):
        for x in range(x0, x1):
            dx, dy = abs(x + .5 - cx), abs(y + .5 - cy)
            inside = dx * dx + dy * dy <= brush.radius ** 2 if shape == "circle" else max(dx, dy) <= brush.radius
            if inside or (x, y) == containing:
                cells.append((x, y))
    return cells


def _layer(world, name):
    return world.layers[name]


def _layer_changed(world, layer):
    if layer.kind == "terrain" or layer.name == "terrain":
        world.terrains._prop_cache.clear()
        world._paths_changed()


class _LayerEdit(Command):
    """Retain sparse flat-element diffs, including vector-valued cells."""

    def _prepare(self, world, cells, value, mode):
        layer = _layer(world, self.layer)
        if mode not in ("set", "add", "erase"):
            raise ValidationError("Layer mode must be set, add or erase.")
        if layer.dtype.kind not in "biuf":
            raise ValidationError("Painting requires a real numeric layer.")
        if isinstance(value, str) and (layer.kind == "terrain" or layer.name == "terrain") and mode != "erase":
            value = world.terrains.id_of(value)
        if mode == "erase":
            value = layer.default
        coords = np.asarray(cells, dtype=int).reshape(-1, 2)
        old = layer.data[coords[:, 1], coords[:, 0]].copy()
        try:
            integer = layer.dtype.kind in "biu"
            value = np.asarray(value, dtype=object if integer else float)
            new = old.astype(object if integer else float) + value if mode == "add" else np.broadcast_to(value, old.shape).copy()
            for v in new.flat:
                if not isinstance(v, Real) or (not isinstance(v, Integral) and not np.isfinite(v)):
                    raise ValidationError("Paint values must be finite numbers.")
            if layer.min is not None or layer.max is not None:
                new = np.clip(new, layer.min, layer.max)
            if layer.dtype.kind in "biu":
                low, high = (0, 1) if layer.dtype.kind == "b" else (np.iinfo(layer.dtype).min, np.iinfo(layer.dtype).max)
                new = np.array([min(high, max(low, int(v) if isinstance(v, Integral) else round(v))) for v in new.flat], dtype=layer.dtype).reshape(old.shape)
            else:
                with np.errstate(over="raise", invalid="raise"):
                    new = new.astype(layer.dtype)
        except (TypeError, ValueError, OverflowError, FloatingPointError) as exc:
            raise ValidationError(f"Invalid layer edit: {exc}") from exc
        n = int(np.prod(layer.shape)) if layer.shape else 1
        idx = ((coords[:, 1] * layer.width + coords[:, 0])[:, None] * n + np.arange(n)).ravel()
        old, new = old.ravel(), new.ravel()
        changed = old != new
        self.idx, self.old, self.new = idx[changed], old[changed], new[changed]
        self.noop = not len(self.idx)

    def _write(self, world, values):
        layer = _layer(world, self.layer)
        layer.data.flat[self.idx] = values
        _layer_changed(world, layer)

    def undo(self, world):
        self._write(world, self.old)

    def merge(self, newer):
        if type(self) is not type(newer) or self.merge_key is None or self.merge_key != newer.merge_key:
            return False
        entries = {int(i): [old, new] for i, old, new in zip(self.idx, self.old, self.new)}
        for i, old, new in zip(newer.idx, newer.old, newer.new):
            if int(i) in entries:
                entries[int(i)][1] = new
            else:
                entries[int(i)] = [old, new]
        keep = sorted(i for i, (old, new) in entries.items() if old != new)
        self.idx = np.asarray(keep, dtype=int)
        self.old = np.asarray([entries[i][0] for i in keep], dtype=self.old.dtype)
        self.new = np.asarray([entries[i][1] for i in keep], dtype=self.new.dtype)
        return True


class PaintLayer(_LayerEdit):
    label = "Paint layer"

    def __init__(self, layer, x, y, brush, *, stroke=None):
        self.layer, self.x, self.y = layer, _number(x), _number(y)
        self.brush = Brush(**vars(brush))
        self.merge_key = None if stroke is None else ("paint", layer, stroke)
        self._prepared = False

    def do(self, world):
        if not self._prepared:
            layer = _layer(world, self.layer)
            cells = brush_cells(self.brush.shape, self.x, self.y, self.brush.radius, layer.width, layer.height)
            self._prepare(world, cells, self.brush.value, self.brush.mode)
            self._prepared = True
        self.noop = not len(self.idx)
        if not self.noop:
            self._write(world, self.new)


class PaintCells(_LayerEdit):
    """Paint a detached, unique cell set as one atomic sparse history entry.

    Coordinates are strict integer pairs. They must already be clipped to the
    layer: invalid coordinates reject the entire command before any write. Each
    cell is visited once, including in Add mode, regardless of duplicate input.
    """

    def __init__(self, layer, cells, brush, *, label="Paint cells"):
        self.layer, self.label = layer, label
        if not isinstance(brush, Brush):
            raise ValidationError("Painting cells requires a Brush.")
        self.brush = Brush(**vars(brush))
        try:
            detached = deepcopy(list(cells))
            unique = set()
            for pair in detached:
                if isinstance(pair, (str, bytes)):
                    raise TypeError("cell must be an integer coordinate pair")
                pair = tuple(pair)
                if len(pair) != 2 or any(isinstance(value, bool) or not isinstance(value, Integral)
                                         for value in pair):
                    raise TypeError("cell must be an integer coordinate pair")
                unique.add(tuple(int(value) for value in pair))
        except (TypeError, ValueError, OverflowError) as error:
            raise ValidationError("Paint cells must be integer coordinate pairs (booleans are not coordinates).") from error
        self.cells = tuple(sorted(unique, key=lambda cell: (cell[1], cell[0])))
        self._prepared = False

    def do(self, world):
        if not self._prepared:
            layer = _layer(world, self.layer)
            for cell in self.cells:
                if not layer.in_bounds(*cell):
                    raise ValidationError(f"Paint cell {cell} is outside layer {self.layer!r}.")
            self._prepare(world, self.cells, self.brush.value, self.brush.mode)
            self._prepared = True
        self.noop = not len(self.idx)
        if not self.noop:
            self._write(world, self.new)


class FillLayerRegion(_LayerEdit):
    label = "Fill layer region"

    def __init__(self, layer, x0, y0, x1, y1, value=1.0, mode="set"):
        self.layer = layer
        self.rect = tuple(_number(v, integer=True) for v in (x0, y0, x1, y1))
        self.value, self.mode = deepcopy(value), mode
        self._prepared = False

    def do(self, world):
        if not self._prepared:
            layer = _layer(world, self.layer)
            x0, y0, x1, y1 = self.rect
            cells = [(x, y) for y in range(max(0, y0), min(layer.height, y1))
                     for x in range(max(0, x0), min(layer.width, x1))]
            self._prepare(world, cells, self.value, self.mode)
            self._prepared = True
        self.noop = not len(self.idx)
        if not self.noop:
            self._write(world, self.new)


class DefineLayer(Command):
    label = "Define layer"

    def __init__(self, name, dtype=float, default=0, *, kind="layer", **kw):
        self.name, self.dtype, self.default, self.kind = name, dtype, deepcopy(default), kind
        self.kw = deepcopy(kw)

    def do(self, world):
        old = world.layers.get(self.name)
        kw = deepcopy(self.kw)
        if self.kind == "field":
            world.define_field(self.name, initial=kw.pop("initial", self.default), **kw)
        else:
            world.define_layer(self.name, self.dtype, self.default, kind=self.kind, **kw)
        self.old = old

    def undo(self, world):
        layer = world.layers.pop(self.name)
        if self.old is not None:
            world.layers[self.name] = self.old
        _layer_changed(world, layer)


class SetLayerProperty(Command):
    """Change metadata only; changing min/max does not rewrite existing cells."""

    label = "Edit layer property"

    def __init__(self, layer, attr, value):
        self.layer, self.attr = layer, attr
        if attr in ("min", "max"):
            value = None if value is None else _number(value)
        elif attr in ("decay", "diffusion"):
            value = _number(value, minimum=0)
        elif attr == "tooltip":
            value = coerce_value(FieldInfo(attr, "str"), value)
        elif attr == "color":
            value = None if value is None else coerce_value(FieldInfo(attr, "tuple", meta={"widget": "color"}), value)
        elif attr.startswith("props.") and len(attr) > 6:
            value = coerce_value(FieldInfo(attr, "any"), value)
        else:
            raise ValidationError(f"Unsupported layer property {attr!r}.")
        self.value = deepcopy(value)
        self.merge_key = ("layer-property", layer, attr)
        self._captured = False

    def _target(self, world):
        layer = _layer(world, self.layer)
        if self.attr.startswith("props."):
            return layer.props, self.attr[6:]
        return vars(layer), {"decay": "decay_rate", "diffusion": "diffusion_rate"}.get(self.attr, self.attr)

    def do(self, world):
        layer = _layer(world, self.layer)
        lower = self.value if self.attr == "min" else layer.min
        upper = self.value if self.attr == "max" else layer.max
        if lower is not None and upper is not None and lower > upper:
            raise ValidationError("Layer min must not exceed max.")
        target, key = self._target(world)
        exists, old = key in target, deepcopy(target.get(key))
        if exists and old == self.value:
            self.noop = True
            return
        target[key] = deepcopy(self.value)
        if not self._captured:
            self.existed, self.old, self._captured = exists, old, True
        _layer_changed(world, layer)

    def undo(self, world):
        target, key = self._target(world)
        if self.existed:
            target[key] = deepcopy(self.old)
        else:
            target.pop(key, None)
        _layer_changed(world, _layer(world, self.layer))

    def merge(self, newer):
        if not isinstance(newer, SetLayerProperty) or self.merge_key != newer.merge_key:
            return False
        self.value = deepcopy(newer.value)
        return True


def _restore_terrain(world, name, old):
    current = world.terrains.by_name.pop(name, None)
    if current is not None:
        world.terrains.by_id.pop(current.id, None)
    if old is not None:
        world.terrains.by_name[name] = old
        world.terrains.by_id[old.id] = old
    world.terrains._rebuild()


class DefineTerrain(Command):
    label = "Define terrain"

    def __init__(self, name, id, move_cost=1.0, passable=True, color=(128, 128, 128), **props):
        self.name, self.id = name, id
        self.kw = deepcopy(dict(move_cost=move_cost, passable=passable, color=color, **props))

    def do(self, world):
        old = world.terrains.by_name.get(self.name)
        created_layer = "terrain" not in world.layers
        world.define_terrain(self.name, self.id, **deepcopy(self.kw))
        world.terrains.ensure_layer()
        self.old, self.created_layer = old, created_layer

    def undo(self, world):
        _restore_terrain(world, self.name, self.old)
        if self.created_layer:
            world.layers.pop("terrain", None)
            world._paths_changed()


class EditTerrain(Command):
    label = "Edit terrain"

    def __init__(self, name, **changes):
        if changes.keys() - {"move_cost", "passable", "color", "props"}:
            raise ValidationError("Unsupported terrain property.")
        self.name, self.changes = name, deepcopy(changes)
        if "color" in changes:
            self.changes["color"] = coerce_value(FieldInfo("color", "tuple", meta={"widget": "color"}), changes["color"])
        if "passable" in changes:
            self.changes["passable"] = coerce_value(FieldInfo("passable", "bool"), changes["passable"])
        if "move_cost" in changes:
            self.changes["move_cost"] = _number(changes["move_cost"])
        if "props" in changes:
            self.changes["props"] = coerce_value(FieldInfo("props", "dict"), changes["props"])
        self.merge_key = ("terrain", name, tuple(sorted(changes)))

    def do(self, world):
        old = world.terrains.get(self.name)
        data = old.to_dict()
        data.pop("name")
        props = data.pop("props")
        changes = deepcopy(self.changes)
        props.update(changes.pop("props", {}))
        data.update(changes)
        new = world.define_terrain(self.name, **data, **props)
        self.old = old
        self.noop = old == new

    def undo(self, world):
        _restore_terrain(world, self.name, self.old)

    def merge(self, newer):
        if not isinstance(newer, EditTerrain) or self.merge_key != newer.merge_key:
            return False
        changes = deepcopy(newer.changes)
        if "props" in changes:
            changes["props"] = {**self.changes["props"], **changes["props"]}
        self.changes = changes
        return True


def _equal(a, b):
    try:
        return bool(a == b)
    except (TypeError, ValueError):
        return False


class SetWorldSetting(Command):
    label = "Edit world setting"

    def __init__(self, name, value):
        self.name = name
        if name == "seed":
            value = _number(value, minimum=0, integer=True)
        elif name in ("dt", "cell_size", "default_speed"):
            value = _number(value, minimum=0)
            if name != "default_speed" and value == 0:
                raise ValidationError(f"{name} must be positive.")
        elif name == "energy_component":
            value = coerce_value(FieldInfo(name, "str"), value)
        elif name == "shuffle_actions":
            value = coerce_value(FieldInfo(name, "bool"), value)
        elif name.startswith("extra.") and len(name) > 6:
            value = coerce_value(FieldInfo(name, "any"), value)
        else:
            raise ValidationError(f"Unsupported world setting {name!r}; dimensions are fixed.")
        self.value = deepcopy(value)

    def do(self, world):
        if self.name.startswith("extra."):
            key = self.name[6:]
            self.existed, self.old = key in world.settings.extra, deepcopy(world.settings.extra.get(key))
            self.noop = self.existed and _equal(self.old, self.value)
            if not self.noop:
                world.settings.extra[key] = deepcopy(self.value)
            return
        old = getattr(world.settings, self.name)
        self.old = deepcopy(old)
        if self.name == "seed":
            rng = np.random.default_rng(self.value)
            self.old_rng, self.rng_state = world.rng, deepcopy(world.rng.bit_generator.state)
            self.noop = old == self.value and _equal(self.rng_state, rng.bit_generator.state)
            if not self.noop:
                world.resources["rng"] = rng
        else:
            self.noop = old == self.value
            if self.name == "dt":
                self.old_dt = world.resources["dt"]
                self.noop = self.noop and self.old_dt == self.value
            if self.name == "cell_size":
                from ..spatial import SpatialHash
                trial = SpatialHash(self.value)
                trial.sync(world._stores.get("Position", {}))
            if self.noop:
                return
        setattr(world.settings, self.name, deepcopy(self.value))
        self._sync(world)

    def _sync(self, world):
        if self.name == "dt":
            world.resources["dt"] = world.settings.dt
        elif self.name == "cell_size":
            world.spatial.cell_size = world.settings.cell_size
            world.spatial.clear()
            world.sync_spatial()

    def undo(self, world):
        if self.name.startswith("extra."):
            if self.existed:
                world.settings.extra[self.name[6:]] = deepcopy(self.old)
            else:
                world.settings.extra.pop(self.name[6:], None)
            return
        setattr(world.settings, self.name, deepcopy(self.old))
        if self.name == "seed":
            world.resources["rng"] = self.old_rng
            world.rng.bit_generator.state = deepcopy(self.rng_state)
        self._sync(world)
        if self.name == "dt":
            world.resources["dt"] = self.old_dt


class SetResourceValue(Command):
    label = "Edit user resource"

    def __init__(self, key, value):
        if not isinstance(key, str) or key in {"rng", "settings", "time", "tick", "dt"}:
            raise ValidationError(f"Protected or invalid resource name {key!r}.")
        self.key = key
        self.value = coerce_value(FieldInfo(key, "any"), value)

    def do(self, world):
        self.existed, self.old = self.key in world.resources, deepcopy(world.resources.get(self.key))
        self.noop = self.existed and _equal(self.old, self.value)
        if not self.noop:
            world.resources[self.key] = deepcopy(self.value)

    def undo(self, world):
        if self.existed:
            world.resources[self.key] = deepcopy(self.old)
        else:
            world.resources.pop(self.key, None)


class SetModuleEnabled(Command):
    label = "Toggle module"

    def __init__(self, module, enabled):
        self.name = module
        self.enabled = coerce_value(FieldInfo("enabled", "bool"), enabled)

    def do(self, world):
        from ..errors import UnknownModuleError
        if self.name not in world.modules:
            raise UnknownModuleError(self.name, world.modules)
        self.old = world.modules[self.name].enabled
        self.noop = self.old == self.enabled
        if not self.noop:
            world.modules[self.name].enabled = self.enabled

    def undo(self, world):
        world.modules[self.name].enabled = self.old


class SetSystemEnabled(Command):
    label = "Toggle system"

    def __init__(self, system, enabled):
        self.name = system
        self.enabled = coerce_value(FieldInfo("enabled", "bool"), enabled)

    def do(self, world):
        from ..errors import UnknownSystemError
        if self.name not in world._systems:
            raise UnknownSystemError(self.name, world._systems)
        self.old = world._systems[self.name].enabled
        self.noop = self.old == self.enabled
        if not self.noop:
            world.enable_system(self.name, self.enabled)

    def undo(self, world):
        world.enable_system(self.name, self.old)


class SetSystemOrder(Command):
    label = "Edit system order"

    def __init__(self, system, order):
        self.name, self.order = system, _number(order)
        self.merge_key = ("system-order", system)

    def do(self, world):
        from ..errors import UnknownSystemError
        if self.name not in world._systems:
            raise UnknownSystemError(self.name, world._systems)
        self.old = world._systems[self.name].order
        self.noop = self.old == self.order
        if not self.noop:
            world._systems[self.name].order = self.order
            world.scheduler._sorted = None

    def undo(self, world):
        world._systems[self.name].order = self.old
        world.scheduler._sorted = None

    def merge(self, newer):
        if not isinstance(newer, SetSystemOrder) or self.name != newer.name:
            return False
        self.order = newer.order
        return True


class SetSystemStage(Command):
    """Assign an existing stage without replacing/re-registering a system."""

    label = "Edit system stage"

    def __init__(self, system, stage):
        if not isinstance(stage, str):
            raise ValidationError("System stage must name an existing scheduler stage.")
        self.name, self.stage = system, stage
        self.merge_key = ("system-stage", system)

    def do(self, world):
        definition = world.scheduler.get(self.name)
        if self.stage not in world.scheduler.stages:
            raise ValidationError(f"Unknown stage {self.stage!r}. Choose an existing scheduler stage.")
        self.old = definition.stage
        self.noop = self.old == self.stage
        if not self.noop:
            definition.stage = self.stage
            world.scheduler._sorted = None

    def undo(self, world):
        world.scheduler.get(self.name).stage = self.old
        world.scheduler._sorted = None

    def merge(self, newer):
        if not isinstance(newer, SetSystemStage) or self.name != newer.name:
            return False
        self.stage = newer.stage
        return True


class SetSystemEvery(Command):
    """Set an editor frequency; source definitions retain legacy engine rules."""

    label = "Edit system frequency"

    def __init__(self, system, every):
        if type(every) is not int or every < 1:
            raise ValidationError("System frequency must be a positive Python integer, not a boolean or fraction.")
        self.name, self.every = system, every
        self.merge_key = ("system-every", system)

    def do(self, world):
        definition = world.scheduler.get(self.name)
        self.old = definition.every
        self.noop = self.old == self.every
        if not self.noop:
            definition.every = self.every
            world.scheduler._sorted = None

    def undo(self, world):
        world.scheduler.get(self.name).every = self.old
        world.scheduler._sorted = None

    def merge(self, newer):
        if not isinstance(newer, SetSystemEvery) or self.name != newer.name:
            return False
        self.every = newer.every
        return True


class DefinePrefab(Command):
    label = "Define prefab"

    def __init__(self, name, spec):
        self.name, self.spec = name, deepcopy(spec)

    def do(self, world):
        existed, old = self.name in world._prefabs, world._prefabs.get(self.name)
        world.define_prefab(self.name, deepcopy(self.spec))
        self.existed, self.old = existed, old

    def undo(self, world):
        if self.existed:
            world._prefabs[self.name] = self.old
        else:
            world._prefabs.pop(self.name, None)


class DefinePrefabFromEntity(DefinePrefab):
    def __init__(self, world, entity, name):
        _alive(world, entity)
        super().__init__(name, {key: component_to_dict(comp)
                               for key, comp in world.components_of(entity).items() if key != "Parent"})


class DeletePrefab(Command):
    label = "Delete prefab"

    def __init__(self, name):
        self.name = name

    def do(self, world):
        from ..errors import UnknownPrefabError
        if self.name not in world._prefabs:
            raise UnknownPrefabError(self.name, world._prefabs)
        self.old = world._prefabs.pop(self.name)

    def undo(self, world):
        world._prefabs[self.name] = self.old


class SpawnPrefab(CreateEntity):
    def __init__(self, prefab, position=None, overrides=None, name=None):
        super().__init__(name=name, label="Spawn prefab")
        self.prefab, self.overrides = prefab, deepcopy({} if overrides is None else overrides)
        self.position = None if position is None else coerce_value(
            FieldInfo("position", "tuple", meta={"widget": "vec2"}), position)
        self._built = False

    def do(self, world):
        if not self._built:
            from ..components import Position
            self.components = world._prefab_components(self.prefab, self.overrides)
            if self.position is not None:
                pos = next((comp for comp in self.components if isinstance(comp, Position)), None)
                if pos is None:
                    pos = Position()
                    self.components.append(pos)
                pos.x, pos.y = self.position
        super().do(world)
        self._built = True
