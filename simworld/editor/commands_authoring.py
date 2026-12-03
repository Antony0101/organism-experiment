"""Atomic direct-authoring commands and detached gesture calculations."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from copy import deepcopy
from inspect import getattr_static
from math import inf, nextafter
from numbers import Integral
from types import MemberDescriptorType

import numpy as np

from ..registry import FieldInfo
from .commands import Command, Composite, SetFields
from .errors import ValidationError
from .fields import coerce_value, widget_kind

__all__ = ["translation_preview", "TranslateEntities", "SpawnPrefabBatch", "ApplyGeneratedTerrain"]


def _pair(value, label):
    if hasattr(value, "x") and hasattr(value, "y"):
        value = value.x, value.y
    return coerce_value(FieldInfo(label, "tuple", meta={"widget": "vec2"}), value)


def _entities(entities):
    try:
        incoming = list(entities)
    except TypeError as error:
        raise ValidationError("Move targets must be an iterable of entity ids.") from error
    result = []
    seen = set()
    for entity in incoming:
        if isinstance(entity, bool) or not isinstance(entity, Integral) or entity <= 0:
            raise ValidationError("Move targets must be positive integer entity ids.")
        entity = int(entity)
        if entity not in seen:
            seen.add(entity)
            result.append(entity)
    return tuple(result)


def _positions(world, entities):
    """Validate every target and return its actual instances and original values."""
    result = []
    for entity in entities:
        world._alloc.check(entity)
        position = world.get(entity, "Position")
        _pair((position.x, position.y), "Position")
        if type(position).__setattr__ is not object.__setattr__:
            raise ValidationError("Moving entities requires ordinary mutable Position attributes; custom setters are unsupported.")
        for name in ("x", "y"):
            descriptor = getattr_static(type(position), name, None)
            if hasattr(descriptor, "__set__") and not isinstance(descriptor, MemberDescriptorType):
                raise ValidationError(f"Custom Position descriptor setter for {name!r} is unsupported.")
        try:
            world.spatial._cell(position.x, position.y)
        except (TypeError, ValueError, OverflowError) as error:
            raise ValidationError(f"Position cannot be indexed spatially: {error}") from error
        result.append((entity, position, position.x, position.y))
    return tuple(result)


def translation_preview(world, entities, delta, *, origins=None) -> tuple[tuple[int, float, float], ...]:
    """Return ordered target coordinates using one bounded world-space delta.

    Input ids retain their first occurrence. The group keeps all relative
    offsets when it reaches a world edge. Starting coordinates must already be
    inside the world. Optional gesture origins detect edits made since a drag
    began; this function never changes components, spatial data, history or RNG.
    """
    entities = _entities(entities)
    dx, dy = _pair(delta, "translation")
    if origins is not None and not isinstance(origins, Mapping):
        raise ValidationError("Gesture origins must map entity ids to coordinates.")
    positions = _positions(world, entities)
    for entity, position, x, y in positions:
        if origins is not None:
            if entity not in origins:
                raise ValidationError(f"Gesture origin is missing for entity {entity}.")
            if _pair(origins[entity], "gesture origin") != (x, y):
                raise ValidationError(f"Entity {entity} moved after the gesture began; start a new drag.")
    if not positions:
        return ()
    xs, ys = [row[2] for row in positions], [row[3] for row in positions]
    if max(xs) - min(xs) >= world.width or max(ys) - min(ys) >= world.height:
        raise ValidationError("The selected group does not fit inside the world.")
    if any(not (0 <= x < world.width and 0 <= y < world.height) for _, _, x, y in positions):
        raise ValidationError("Starting Position coordinates must be inside the world before moving a group.")
    dx = max(-min(xs), min(nextafter(float(world.width), -inf) - max(xs), dx))
    dy = max(-min(ys), min(nextafter(float(world.height), -inf) - max(ys), dy))
    # Addition can round back onto an excluded upper edge after subtraction.
    while max(xs) + dx >= world.width:
        dx = nextafter(dx, -inf)
    while max(ys) + dy >= world.height:
        dy = nextafter(dy, -inf)
    return tuple((entity, x + dx, y + dy) for entity, _, x, y in positions)


class TranslateEntities(Command):
    """Move a validated group once; redo reuses its prepared target coordinates."""

    label = "Move selected entities"

    def __init__(self, entities, delta, *, origins=None):
        self.entities = _entities(entities)
        self.delta = _pair(delta, "translation")
        if origins is not None and not isinstance(origins, Mapping):
            raise ValidationError("Gesture origins must map entity ids to coordinates.")
        self.origins = None if origins is None else deepcopy(dict(origins))
        self._prepared = False

    @staticmethod
    def _apply(world, targets, expected):
        positions = _positions(world, [entity for entity, _, _ in targets])
        expected = {entity: (x, y) for entity, x, y in expected}
        commands = []
        for (entity, position, x, y), (_, nx, ny) in zip(positions, targets):
            if (x, y) != expected[entity]:
                raise ValidationError(f"Entity {entity} changed outside the expected history state.")
            _pair((nx, ny), "target Position")
            if not (0 <= nx < world.width and 0 <= ny < world.height):
                raise ValidationError("Target Position coordinates must be inside the world.")
            try:
                world.spatial._cell(nx, ny)
            except (TypeError, ValueError, OverflowError) as error:
                raise ValidationError(f"Target Position cannot be indexed spatially: {error}") from error
            command = SetFields(entity, "Position", {"x": nx, "y": ny})
            # Coercion above validates fields, but undo must retain the exact
            # original numeric values/types instead of converting old ints to
            # floats merely because Position's annotation is float.
            command.new = deepcopy({"x": nx, "y": ny})
            commands.append(command)
        if not commands:
            return True
        # Keep both mappings in place. A late spatial-index failure can happen
        # after a child assigns coordinates, and Composite cannot undo that child.
        where = dict(world.spatial._where)
        cells = {cell: set(bucket) for cell, bucket in world.spatial._cells.items()}
        composite = Composite(commands, TranslateEntities.label)
        try:
            composite.do(world)
        except BaseException:
            for _, position, x, y in positions:
                object.__setattr__(position, "x", x)
                object.__setattr__(position, "y", y)
            world.spatial._where.clear()
            world.spatial._where.update(where)
            world.spatial._cells.clear()
            world.spatial._cells.update(cells)
            raise
        return composite.noop

    def do(self, world):
        if not self._prepared:
            targets = translation_preview(world, self.entities, self.delta, origins=self.origins)
            before = tuple((entity, x, y) for entity, _, x, y in _positions(world, self.entities))
            self.noop = self._apply(world, targets, before)
            self._before, self._targets = before, targets
            self._prepared = True
        else:
            self.noop = self._apply(world, self._targets, self._before)

    def undo(self, world):
        self._apply(world, self._before, self._targets)


@contextmanager
def _rng_neutral(world):
    rng, state = world.rng, deepcopy(world.rng.bit_generator.state)
    try:
        yield
    finally:
        world.resources["rng"] = rng
        rng.bit_generator.state = deepcopy(state)


class _SpawnRollback:
    """Failure-only structural rollback retaining existing store/instance identity."""

    def __init__(self, world):
        self.allocator = world._alloc
        self.alloc = deepcopy(world._alloc.to_dict())
        self.stores = {name: (store, tuple(store.items())) for name, store in world._stores.items()}
        self.names = dict(world._names)
        self.entity_names = dict(world._entity_names)
        self.where = dict(world.spatial._where)
        self.cells = {cell: set(bucket) for cell, bucket in world.spatial._cells.items()}

    def restore(self, world):
        world._alloc = self.allocator
        for name in ("generations", "alive", "free"):
            getattr(world._alloc, name)[:] = self.alloc[name]
        for name in list(world._stores):
            if name not in self.stores:
                del world._stores[name]
        for name, (store, items) in self.stores.items():
            store.clear()
            store.update(items)
            world._stores[name] = store
        world._names.clear()
        world._names.update(self.names)
        world._entity_names.clear()
        world._entity_names.update(self.entity_names)
        world.spatial._where.clear()
        world.spatial._where.update(self.where)
        world.spatial._cells.clear()
        world.spatial._cells.update({cell: set(bucket) for cell, bucket in self.cells.items()})


class SpawnPrefabBatch(Command):
    """Prepare every instance, then place the complete batch as one undo entry.

    Preparation and execution preserve the simulation RNG. Captured templates
    are distinct, and constructors/factories do not run again during redo. Failed
    preparation, spawn or undo restores allocator, names, stores and spatial data
    without replacing existing components or ordinary undo with a world snapshot.
    """

    label = "Place prefab batch"

    def __init__(self, prefab, positions, *, names=None):
        if not isinstance(prefab, str):
            raise ValidationError("Choose a prefab name for batch placement.")
        self.prefab = prefab
        try:
            self.positions = tuple(_pair(point, "batch position") for point in positions)
        except TypeError as error:
            raise ValidationError("Batch positions must be coordinate pairs.") from error
        if not 1 <= len(self.positions) <= 100:
            raise ValidationError("Prefab batch must contain from 1 to 100 positions.")
        if names is None:
            self.names = (None,) * len(self.positions)
        else:
            if isinstance(names, (str, bytes)):
                raise ValidationError("Batch names must contain one name or None per position.")
            try:
                self.names = tuple(names)
            except TypeError as error:
                raise ValidationError("Batch names must contain one name or None per position.") from error
            if len(self.names) != len(self.positions):
                raise ValidationError("Batch names must contain one name or None per position.")
        reserved = set()
        for name in self.names:
            if name is not None and not isinstance(name, str):
                raise ValidationError("Batch entity names must be text or None.")
            if name is not None:
                if name in reserved:
                    raise ValidationError(f"Duplicate batch entity name {name!r}.")
                reserved.add(name)
        self.entities = ()
        self._prepared = False

    def _preflight(self, world):
        from .placement_tools import placement_point

        for point in self.positions:
            placement_point(world, point)
        for name in self.names:
            if name is not None and name in world._names:
                raise ValidationError(f"An entity named {name!r} already exists.")

    def _prepare(self, world):
        from ..components import Position
        from ..registry import component_name
        from .commands import CreateEntity
        from .entity_creation import creation_fields
        from .placement_tools import prefab_preview

        prefab_preview(world, self.prefab, self.positions[0])
        children = []
        with _rng_neutral(world):
            for point, name in zip(self.positions, self.names):
                components = world._prefab_components(self.prefab, {})
                position = next((comp for comp in components if component_name(comp) == "Position"), None)
                if position is None:
                    position = Position()
                    components.append(position)
                position.x, position.y = point
                for component in components:
                    component_type = component_name(component)
                    for field in creation_fields((component_type,)):
                        value = coerce_value(field.info, getattr(component, field.info.name), clamp=False,
                                             label=f"{component_type}.{field.info.name}")
                        if widget_kind(field.info) == "entity" and value != 0 and not world.is_alive(value):
                            raise ValidationError(f"{component_type}.{field.info.name}: referenced entity {value} is not alive.")
                world._prepare_spawn(components, name)
                children.append(CreateEntity(components, name=name))
        return Composite(children, self.label)

    def do(self, world):
        self._preflight(world)
        before = _SpawnRollback(world)
        expected = self.entities
        try:
            if not self._prepared:
                group = self._prepare(world)
            else:
                group = self._group
                # Verify the allocator will reproduce the captured ids before
                # changing live stores, even if external code broke LIFO state.
                from ..ecs import EntityAllocator
                trial = EntityAllocator.from_dict(world._alloc.to_dict())
                if tuple(trial.alloc() for _ in self.positions) != expected:
                    raise ValidationError("The allocator changed outside history; the batch cannot redo its original entity ids.")
            with _rng_neutral(world):
                # A callback may throw after allocating the failing child.
                # Undoing only completed children would then violate allocator
                # LIFO order; the failure-only structural guard restores all of
                # them together instead. Ordinary undo still reverses children.
                for child in group.commands:
                    child.do(world)
            entities = tuple(child.entity for child in group.commands)
        except BaseException:
            before.restore(world)
            raise
        self._group, self.entities = group, entities
        self._prepared = True
        self.noop = False

    def undo(self, world):
        before = _SpawnRollback(world)
        try:
            with _rng_neutral(world):
                self._group.undo(world)
        except BaseException:
            before.restore(world)
            raise


class ApplyGeneratedTerrain(Command):
    """Apply captured terrain bytes without replacing unrelated world state.

    Existing layer/data identities and metadata remain intact. Undo and redo
    reject external changes to the expected layer, bytes or terrain definitions.
    Generated ids outside an existing layer's limits reject the whole edit rather
    than silently changing the preview through clamping.
    """

    label = "Apply generated terrain"

    def __init__(self, preview):
        from .terrain_tools import TerrainPreview

        if not isinstance(preview, TerrainPreview):
            raise ValidationError("Apply terrain requires a TerrainPreview.")
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 1
               for value in (preview.width, preview.height)):
            raise ValidationError("Terrain candidate dimensions must be positive integers.")
        if (not isinstance(preview.data, np.ndarray) or preview.data.dtype != np.dtype(np.int16)
                or preview.data.shape != (preview.height, preview.width)):
            raise ValidationError("Terrain candidate must be an int16 scalar grid matching its dimensions.")
        if (not isinstance(preview.terrain_signature, str) or len(preview.terrain_signature) != 64
                or any(char not in "0123456789abcdef" for char in preview.terrain_signature)):
            raise ValidationError("Terrain candidate has an invalid terrain-definition signature.")
        self.width, self.height = preview.width, preview.height
        self.signature = preview.terrain_signature
        self.seed, self.recipe = deepcopy(preview.seed), deepcopy(preview.recipe)
        try:
            self.parameters = deepcopy(dict(preview.parameters))
        except (TypeError, ValueError) as error:
            raise ValidationError("Terrain candidate parameters must be a mapping.") from error
        self._new_bytes = preview.data.tobytes(order="C")
        self._new = np.frombuffer(self._new_bytes, dtype=np.int16).reshape(self.height, self.width)
        self._prepared = False

    def _validate_world(self, world):
        from .terrain_tools import terrain_signature

        if (world.width, world.height) != (self.width, self.height):
            raise ValidationError("Terrain candidate dimensions no longer match this world; preview again.")
        if terrain_signature(world) != self.signature:
            raise ValidationError("Terrain definitions changed since this preview; preview again.")
        unknown = [int(value) for value in np.unique(self._new) if int(value) not in world.terrains.by_id]
        if unknown:
            raise ValidationError(f"Terrain candidate contains unknown terrain ids: {unknown!r}.")

    def _validate_layer(self, layer):
        from ..layers import Layer

        if (not isinstance(layer, Layer) or layer.name != "terrain" or layer.kind != "terrain"
                or layer.width != self.width or layer.height != self.height or tuple(layer.shape) != ()
                or layer.dtype != np.dtype(np.int16) or not isinstance(layer.data, np.ndarray)
                or layer.data.dtype != np.dtype(np.int16) or layer.data.shape != (self.height, self.width)):
            raise ValidationError("Existing terrain must be a scalar int16 terrain layer matching the world dimensions.")
        if not layer.data.flags.writeable:
            raise ValidationError("Existing terrain data is read-only; it cannot be replaced.")

    def _validate_limits(self, layer):
        low = None if layer.min is None else coerce_value(FieldInfo("terrain min", "float"), layer.min)
        high = None if layer.max is None else coerce_value(FieldInfo("terrain max", "float"), layer.max)
        if low is not None and high is not None and low > high:
            raise ValidationError("Existing terrain layer limits are invalid.")
        if ((low is not None and np.any(self._new < low))
                or (high is not None and np.any(self._new > high))):
            raise ValidationError("Generated terrain ids exceed the existing layer limits; change the limits or preview another recipe.")

    @staticmethod
    def _metadata(layer):
        from .state import _normalize

        return _normalize({key: value for key, value in vars(layer).items() if key != "data"})

    def _validate_expected(self, world, expected_bytes, *, absent=False):
        self._validate_world(world)
        if absent:
            if "terrain" in world.layers:
                raise ValidationError("Terrain was added outside the expected history state.")
            layer = self._layer
        else:
            layer = world.layers.get("terrain")
            if layer is not self._layer:
                raise ValidationError("The terrain layer was replaced outside the expected history state.")
        self._validate_layer(layer)
        if layer.data is not self._array or self._metadata(layer) != self._layer_metadata:
            raise ValidationError("Terrain array or metadata changed outside the expected history state.")
        if layer.data.tobytes(order="C") != expected_bytes:
            raise ValidationError("Terrain data changed outside the expected history state.")

    def _commit(self, world, values=None, *, attach=False, remove=False):
        from .commands_world import _layer_changed

        layers = tuple(world.layers.items())
        cache = dict(world.terrains._prop_cache)
        old = self._array.tobytes(order="C")
        try:
            if values is not None:
                self._array[...] = values
            if attach:
                world.layers["terrain"] = self._layer
            elif remove:
                del world.layers["terrain"]
            _layer_changed(world, self._layer)
        except BaseException:
            self._array[...] = np.frombuffer(old, dtype=np.int16).reshape(self.height, self.width)
            world.layers.clear()
            world.layers.update(layers)
            world.terrains._prop_cache.clear()
            world.terrains._prop_cache.update(cache)
            raise

    def do(self, world):
        if not self._prepared:
            self._validate_world(world)
            layer = world.layers.get("terrain")
            existed = layer is not None
            if existed:
                self._validate_layer(layer)
                self._validate_limits(layer)
            else:
                from ..layers import Layer
                layer = Layer("terrain", self.width, self.height, dtype=np.int16,
                              default=min(world.terrains.by_id, default=0),
                              tooltip="terrain id per cell", kind="terrain")
            self._layer, self._array = layer, layer.data
            self._layer_metadata = self._metadata(layer)
            self._old_bytes = layer.data.tobytes(order="C")
            self._old = np.frombuffer(self._old_bytes, dtype=np.int16).reshape(self.height, self.width)
            self._existed = existed
            self.noop = existed and self._old_bytes == self._new_bytes
            if not self.noop:
                self._commit(world, self._new, attach=not existed)
            self._prepared = True
        else:
            self._validate_expected(world, self._old_bytes if self._existed else self._new_bytes,
                                    absent=not self._existed)
            self._validate_limits(self._layer)
            self.noop = self._existed and self._old_bytes == self._new_bytes
            if not self.noop:
                self._commit(world, self._new, attach=not self._existed)

    def undo(self, world):
        self._validate_expected(world, self._new_bytes)
        self._commit(world, self._old if self._existed else None, remove=not self._existed)
