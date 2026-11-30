"""Detached state descriptions for exact editor undo and play verification."""

from __future__ import annotations

from collections.abc import Mapping
import dataclasses as dc
from hashlib import sha1
import json
from math import isfinite

import numpy as np

__all__ = ["world_fingerprint", "store_order"]


def store_order(world) -> dict[str, list[int]]:
    """Copy entity iteration order for every populated component store.

    Empty stores are omitted: queries create them, removal retains them and play
    restoration clears extra stores. Their presence has no execution order.
    """
    return {name: list(store) for name, store in sorted(world._stores.items()) if store}


def _normalize(value, active=None):
    """Canonicalize data, ignoring nonserialized dataclass runtime caches.

    Opaque resources are described by type/repr; code by module/qualified name.
    This is a comparison oracle, not a persistence format or a snapshot.
    """
    if isinstance(value, np.generic):
        value = value.item()
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if isfinite(value) else {"__float__": repr(value)}
    active = set() if active is None else active
    identity = id(value)
    if identity in active:
        return {"__cycle__": type(value).__qualname__}
    active.add(identity)
    try:
        if isinstance(value, np.ndarray):
            data = (json.dumps(_normalize(value.tolist(), active), sort_keys=True).encode()
                    if value.dtype.hasobject else value.tobytes(order="C"))
            return {"dtype": str(value.dtype), "shape": list(value.shape),
                    "sha1": sha1(data).hexdigest()}
        if dc.is_dataclass(value) and not isinstance(value, type):
            return {field.name: _normalize(getattr(value, field.name), active)
                    for field in dc.fields(value) if field.metadata.get("serialize", True)}
        if isinstance(value, Mapping):
            if all(isinstance(key, str) for key in value):
                return {key: _normalize(value[key], active) for key in sorted(value)}
            pairs = [[_normalize(key, active), _normalize(item, active)] for key, item in value.items()]
            return {"__mapping__": sorted(pairs, key=lambda pair: json.dumps(pair[0], sort_keys=True))}
        if isinstance(value, (list, tuple)):
            return [_normalize(item, active) for item in value]
        if isinstance(value, (set, frozenset)):
            return {"__set__": sorted((_normalize(item, active) for item in value),
                                     key=lambda item: json.dumps(item, sort_keys=True))}
        if callable(value):
            return {"__callable__": f"{value.__module__}.{value.__qualname__}"} if hasattr(value, "__qualname__") else {
                "__callable__": f"{type(value).__module__}.{type(value).__qualname__}"}
        return {"__type__": f"{type(value).__module__}.{type(value).__qualname__}", "repr": repr(value)}
    finally:
        active.remove(identity)


def world_fingerprint(world) -> dict:
    """Describe world data independently of dictionary/store iteration order.

    Store order is compared separately. Derived spatial/path caches, queues,
    profiling counters and executable definitions are outside this description.
    Brain.policy is excluded through its dataclass serialize=False metadata.
    """
    return {
        "entities": {str(e): {name: _normalize(store[e])
                              for name, store in sorted(world._stores.items()) if e in store}
                     for e in sorted(world.entities())},
        "alive": sorted(world.entities()),
        "allocator": _normalize(world._alloc.to_dict()),
        "names": _normalize(world._names),
        "entity_names": _normalize(world._entity_names),
        "settings": _normalize(world.settings),
        "layers": {name: _normalize(vars(layer)) for name, layer in sorted(world.layers.items())},
        "terrains": {name: _normalize(terrain) for name, terrain in sorted(world.terrains.by_name.items())},
        "prefabs": _normalize(world._prefabs),
        "resources": _normalize({key: value for key, value in world.resources.items()
                                 if key not in ("rng", "settings")}),
        "rng": _normalize(world.rng.bit_generator.state),
        "modules": {name: {"enabled": state.enabled, "options": _normalize(state.options)}
                    for name, state in sorted(world.modules.items())},
        "systems": {name: {key: getattr(definition, key) for key in ("enabled", "stage", "order", "module")}
                    for name, definition in sorted(world._systems.items())},
    }
