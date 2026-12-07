"""Detached state descriptions for exact editor undo and play verification."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
import dataclasses as dc
from hashlib import sha1
import json
from math import isfinite

import numpy as np

__all__ = ["world_fingerprint", "store_order", "WorldSnapshot"]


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
        "systems": {name: {key: getattr(definition, key) for key in ("enabled", "stage", "order", "every", "module")}
                    for name, definition in sorted(world._systems.items())},
    }


@dc.dataclass
class _LayerState:
    attrs: dict
    original: object

    def restore_into(self):
        layer, attrs = self.original, deepcopy(self.attrs)
        data = attrs.pop("data")
        live = layer.data
        if live.shape == data.shape and live.dtype == data.dtype:
            live[...] = data
        else:
            live = data
        vars(layer).clear()
        vars(layer).update(attrs, data=live)
        return layer


@dc.dataclass
class WorldSnapshot:
    """Detached play state, retaining code and uncopyable resources by reference.

    shared_resources names the resource values which could not be copied. Their
    internal mutations cannot be rewound. Cached Brain.policy is deeply copied,
    including its configuration stamp and custom runtime state; an uncopyable
    policy rejects capture before Preview starts.
    The original RNG is retained so live code keeps its references; rng_state
    is the detached state restored into that generator on every rewind.
    """

    stores: dict
    alloc: dict
    names: dict
    entity_names: dict
    prefabs: dict
    layers: dict
    terrains: dict
    settings: dict
    resources: dict
    shared_resources: set
    rng: object
    rng_state: dict
    module_enabled: dict
    system_enabled: dict
    system_schedule: dict
    applied: object
    rejected: object
    runtime_resources: dict

    @classmethod
    def capture(cls, world):
        runtime = {"rng": deepcopy(world.rng), "settings": deepcopy(world.settings)}
        resources, shared = {}, set()
        memo = {id(world.resources[key]): value for key, value in runtime.items()}
        for key, value in world.resources.items():
            if key in ("rng", "settings"):
                continue
            try:
                trial_memo = dict(memo)
                resources[key] = deepcopy(value, trial_memo)
                memo = trial_memo
            except Exception:
                resources[key] = value
                shared.add(key)
        return cls(
            deepcopy(world._stores), deepcopy(world._alloc.to_dict()),
            deepcopy(world._names), deepcopy(world._entity_names), deepcopy(world._prefabs),
            {name: _LayerState(deepcopy(vars(layer)), layer) for name, layer in world.layers.items()},
            deepcopy(world.terrains.by_name), dc.asdict(world.settings), resources, shared,
            world.rng, deepcopy(world.rng.bit_generator.state),
            {name: module.enabled for name, module in world.modules.items()},
            {name: system.enabled for name, system in world._systems.items()},
            {name: (system.stage, system.order, system.every) for name, system in world._systems.items()},
            deepcopy(world.actions.applied), deepcopy(world.actions.rejected),
            runtime,
        )

    def restore(self, world):
        """Rewind data in the existing world; code/profiling remain live.

        Captured layer objects are restored even if play replaced their names.
        Compatible current arrays stay in place. Restore is repeatable.
        """
        from ..ecs import EntityAllocator

        stores = deepcopy(self.stores)
        for name, saved in stores.items():
            live = world._stores.setdefault(name, {})
            live.clear()
            live.update(saved)
        for name in world._stores.keys() - stores.keys():
            world._stores[name].clear()
        world._alloc = EntityAllocator.from_dict(deepcopy(self.alloc))
        for target, saved in ((world._names, self.names), (world._entity_names, self.entity_names),
                              (world._prefabs, self.prefabs)):
            target.clear()
            target.update(deepcopy(saved))
        vars(world.settings).clear()
        vars(world.settings).update(deepcopy(self.settings))
        for name in list(world.layers):
            if name not in self.layers:
                world.layers.pop(name)
        for name, saved in self.layers.items():
            world.layers[name] = saved.restore_into()
        world.terrains.by_name.clear()
        world.terrains.by_name.update(deepcopy(self.terrains))
        world.terrains.by_id.clear()
        world.terrains.by_id.update({terrain.id: terrain for terrain in world.terrains.by_name.values()})
        world.terrains._rebuild()
        world.resources.clear()
        resource_memo = {id(self.resources[key]): self.resources[key] for key in self.shared_resources}
        resource_memo.update({id(self.runtime_resources["rng"]): self.rng,
                              id(self.runtime_resources["settings"]): world.settings})
        world.resources.update(deepcopy(self.resources, resource_memo))
        world.resources["settings"] = world.settings
        world.resources["rng"] = self.rng
        world.rng.bit_generator.state = deepcopy(self.rng_state)
        for name, enabled in self.module_enabled.items():
            world.modules[name].enabled = enabled
        for name, enabled in self.system_enabled.items():
            world._systems[name].enabled = enabled
        for name, (stage, order, every) in self.system_schedule.items():
            definition = world._systems[name]
            definition.stage, definition.order, definition.every = stage, order, every
        world.scheduler._sorted = None
        world.actions.queue.clear()
        world.events.queue.clear()
        world.commands._ops.clear()
        world._dying.clear()
        for target, saved in ((world.actions.applied, self.applied), (world.actions.rejected, self.rejected)):
            target.clear()
            target.update(deepcopy(saved))
        world.spatial.cell_size = world.settings.cell_size
        world.spatial.clear()
        world.sync_spatial()
        world._paths_changed()
