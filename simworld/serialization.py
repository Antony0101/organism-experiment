"""Version 1 world data, lossless arrays and UTF-8 JSON/gzip persistence."""

from __future__ import annotations

import base64
import binascii
import dataclasses as dc
from copy import deepcopy
import gzip
import json
from math import prod
from os import PathLike
from pathlib import Path
import zlib

import numpy as np

from .errors import SerializationError, SimWorldError, UnknownComponentError
from .registry import COMPONENTS, _json_value, component_from_dict, component_to_dict

FORMAT = "simworld"
VERSION = 1
_RESERVED = {"time", "tick", "dt", "rng", "settings"}


def _jsonable(value):
    """Copy supported state to JSON values without converting integers to floats."""
    if isinstance(value, np.ndarray):
        return _jsonable(value.tolist())
    if isinstance(value, np.generic):
        return _jsonable(value.item())
    if dc.is_dataclass(value) and not isinstance(value, type):
        return _jsonable(dc.asdict(value))
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(item) for item in value]
    return _json_value(value)


def _check_array_dtype(dtype: np.dtype) -> None:
    """Require a raw-byte dtype that can be reconstructed from dtype.str."""
    if dtype.hasobject or dtype.fields is not None or dtype.itemsize == 0:
        raise SerializationError(
            f"Array dtype {dtype!r} cannot be restored from the v1 raw-byte format."
        )


def _encode_array(array: np.ndarray) -> dict:
    """Encode C-order bytes with the complete shape and original byte order."""
    if not isinstance(array, np.ndarray):
        raise SerializationError("Array encoding requires a NumPy array.")
    _check_array_dtype(array.dtype)
    return {
        "dtype": array.dtype.str,
        "shape": list(array.shape),
        "data": base64.b64encode(zlib.compress(array.tobytes(), 3)).decode("ascii"),
    }


def _decode_array(payload: dict) -> np.ndarray:
    """Validate a v1 payload and restore independent, writable array storage."""
    if not isinstance(payload, dict):
        raise SerializationError("Array payload must be a dictionary.")
    try:
        dtype_text, shape, encoded = payload["dtype"], payload["shape"], payload["data"]
    except KeyError as exc:
        raise SerializationError(f"Array payload is missing {exc.args[0]!r}.") from exc

    if not isinstance(dtype_text, str):
        raise SerializationError("Array dtype must be a string.")
    try:
        dtype = np.dtype(dtype_text)
    except (TypeError, ValueError) as exc:
        raise SerializationError(f"Invalid array dtype {dtype_text!r}: {exc}") from exc
    _check_array_dtype(dtype)

    if not isinstance(shape, list) or any(
        not isinstance(size, int) or isinstance(size, bool) or size < 0
        for size in shape
    ):
        raise SerializationError("Array shape must be a list of non-negative integers.")
    if not isinstance(encoded, str):
        raise SerializationError("Array data must be base64 text.")
    try:
        raw = zlib.decompress(base64.b64decode(encoded, validate=True))
    except (binascii.Error, ValueError, zlib.error) as exc:
        raise SerializationError(f"Invalid array data: {exc}") from exc

    expected = prod(shape) * dtype.itemsize
    if len(raw) != expected:
        raise SerializationError(
            f"Array bytes do not match shape {shape!r} and dtype {dtype.str!r}: "
            f"expected {expected}, got {len(raw)}."
        )
    try:
        return np.frombuffer(raw, dtype=dtype).reshape(shape).copy()
    except (TypeError, ValueError, OverflowError) as exc:
        raise SerializationError(f"Could not restore array shape {shape!r}: {exc}") from exc


def world_to_dict(world) -> dict:
    """Capture the v1 data format; Python definitions and runtime queues are omitted."""
    resources = {}
    for name, value in world.resources.items():
        if name in _RESERVED:
            continue
        try:
            converted = _jsonable(value)
            json.dumps(converted)
        except (SerializationError, TypeError, ValueError, RecursionError):
            continue
        resources[name] = converted
    layers = []
    for layer in world.layers.values():
        layers.append({
            "name": layer.name, "dtype": layer.dtype.str,
            "default": _jsonable(layer.default), "shape": list(layer.shape),
            "min": layer.min, "max": layer.max, "decay": layer.decay_rate,
            "diffusion": layer.diffusion_rate, "color": _jsonable(layer.color),
            "tooltip": layer.tooltip, "kind": layer.kind,
            "props": _jsonable(layer.props), "array": _encode_array(layer.data),
        })
    return _jsonable({
        "format": FORMAT, "version": VERSION, "settings": dc.asdict(world.settings),
        "time": world.time, "tick": world.tick, "dt": world.dt,
        "rng_state": world.rng.bit_generator.state,
        "modules": [{"name": state.name, "options": state.options, "enabled": state.enabled}
                    for state in world.modules.values() if state.name != "core"],
        "disabled_systems": [sd.name for sd in world.scheduler.ordered() if not sd.enabled],
        "terrains": [world.terrains.by_id[key].to_dict() for key in sorted(world.terrains.by_id)],
        "layers": layers, "prefabs": world._prefabs,
        "entities": {"allocator": world._alloc.to_dict(), "names": world._names},
        "components": {name: [[entity, component_to_dict(comp)] for entity, comp in store.items()]
                       for name, store in world._stores.items()},
        "resources": resources,
    })


def _restore_allocator(data):
    """Validate slot accounting before trusting ids in ordered component stores."""
    from .ecs import EntityAllocator

    generations, alive, free = data["generations"], data["alive"], data["free"]
    if (not all(isinstance(value, list) for value in (generations, alive, free))
            or len(generations) != len(alive)
            or any(type(g) is not int or g <= 0 for g in generations)
            or any(type(flag) is not bool for flag in alive)
            or any(type(slot) is not int or not 0 <= slot < len(alive) for slot in free)
            or len(set(free)) != len(free)
            or set(free) != {i for i, flag in enumerate(alive) if not flag}):
        raise SerializationError("Malformed entity allocator: inconsistent generations/alive/free lists.")
    return EntityAllocator.from_dict(data)


def _restore_world(data, plugins):
    from .world import World

    world = World(**data["settings"])
    for directory in plugins:
        world.load_plugins(directory)
    for module in data["modules"]:
        if not module["name"].startswith("plugin:"):
            world.use(module["name"], **module["options"])
    # Saved definitions are authoritative, including deliberate removals after setup.
    world.layers.clear()
    world.terrains.by_name.clear()
    world.terrains.by_id.clear()
    world.terrains._rebuild()
    for terrain in data["terrains"]:
        definition = dict(terrain)
        props = definition.pop("props", {})
        world.define_terrain(**definition, **props)
    names = set()
    for entry in data["layers"]:
        definition = dict(entry)
        array = _decode_array(definition.pop("array"))
        props = definition.pop("props", {})
        name = definition["name"]
        if name in names:
            raise SerializationError(f"Duplicate layer name {name!r}.")
        names.add(name)
        shape = definition["shape"]
        if (not isinstance(shape, list)
                or any(type(size) is not int or size < 0 for size in shape)
                or array.shape != (world.height, world.width, *shape)):
            raise SerializationError(f"Layer {name!r} array shape disagrees with its world/cell shape.")
        if not isinstance(definition["dtype"], str) or array.dtype != np.dtype(definition["dtype"]):
            raise SerializationError(f"Layer {name!r} array dtype disagrees with its metadata.")
        layer = world.define_layer(**definition, **props, replace=True)
        layer.data = array
    world._prefabs = data["prefabs"]
    world._alloc = _restore_allocator(data["entities"]["allocator"])
    world._stores.clear()
    for name, rows in data["components"].items():
        if name not in COMPONENTS:
            raise UnknownComponentError(
                name, COMPONENTS.names(),
                hint="If it comes from a plugin, pass plugins=[directory] to World.load().",
            )
        if not isinstance(rows, list) or any(
            not isinstance(row, list) or len(row) != 2 or not isinstance(row[1], dict)
            for row in rows
        ):
            raise SerializationError(f"Malformed component rows for {name!r}.")
        store = world._stores.setdefault(name, {})
        for entity, fields in rows:
            if not world.is_alive(entity) or entity in store:
                raise SerializationError(f"Invalid or duplicate entity {entity!r} in component {name!r}.")
            store[entity] = component_from_dict(name, fields)
    world.sync_spatial()
    world._names = data["entities"]["names"]
    world._entity_names = {}
    for name, entity in world._names.items():
        if not isinstance(name, str) or not world.is_alive(entity) or entity in world._entity_names:
            raise SerializationError(f"Invalid entity name reference {name!r}: {entity!r}.")
        world._entity_names[entity] = name
    resources = data["resources"]
    if _RESERVED.intersection(resources):
        raise SerializationError("User resources contain reserved runtime keys.")
    world.resources.update(resources)
    world.resources.update(time=data["time"], tick=data["tick"], dt=data["dt"])
    world.rng.bit_generator.state = data["rng_state"]
    for module in data["modules"]:
        if module["name"] in world.modules:
            world.enable_module(module["name"], module["enabled"])
    disabled = set(data["disabled_systems"])
    for name in world.scheduler.systems:
        world.enable_system(name, name not in disabled)
    return world


def world_from_dict(data, plugins=()):
    """Restore definitions before ordered data; saved plugin paths never execute."""
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise SerializationError(f"Expected world format {FORMAT!r}.")
    if type(data.get("version")) is not int or data["version"] != VERSION:
        raise SerializationError(f"Unsupported world version {data.get('version')!r}; expected {VERSION}.")
    if isinstance(plugins, (str, bytes, PathLike)):
        raise SerializationError(
            "Plugin directories must be a collection; pass plugins=[directory] "
            "instead of a single path."
        )
    try:
        for name, expected in (
            ("settings", dict), ("rng_state", dict), ("modules", list),
            ("disabled_systems", list), ("terrains", list), ("layers", list),
            ("prefabs", dict), ("entities", dict), ("components", dict), ("resources", dict),
        ):
            if not isinstance(data[name], expected):
                raise SerializationError(f"World {name} must be a {expected.__name__}.")
        return _restore_world(deepcopy(data), plugins)
    except (SerializationError, UnknownComponentError):
        raise
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError, SimWorldError) as exc:
        raise SerializationError(f"Malformed world data: {exc}") from exc


def save_world(world, path):
    """Write compact UTF-8 JSON, compressed when the path ends in .gz."""
    path = Path(path)
    text = json.dumps(world_to_dict(world), ensure_ascii=False, separators=(",", ":"))
    try:
        # UTF-8 encoding can fail even after JSON conversion has succeeded.
        text.encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "wt", encoding="utf-8") as stream:
            stream.write(text)
    except (OSError, UnicodeError) as exc:
        raise SerializationError(f"Could not save world to {path}: {exc}") from exc
    return path


def load_world(path, plugins=()):
    """Read a JSON/gzip world; explicit plugin directories are forwarded only."""
    path = Path(path)
    try:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, UnicodeError, json.JSONDecodeError, EOFError, zlib.error) as exc:
        raise SerializationError(f"Could not load world from {path}: {exc}") from exc
    return world_from_dict(data, plugins=plugins)


__all__ = ["FORMAT", "VERSION", "world_to_dict", "world_from_dict", "save_world", "load_world"]
