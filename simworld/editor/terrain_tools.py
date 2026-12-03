"""Detached, seeded procedural terrain candidates for editor authoring."""

from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
import dataclasses as dc
from hashlib import sha256
import json
from math import isfinite
from numbers import Integral
from types import MappingProxyType

import numpy as np

from ..errors import SimWorldError
from ..registry import FieldInfo
from ..world import World
from .. import worldgen
from .errors import ValidationError
from .fields import coerce_value

__all__ = ["TerrainPreview", "terrain_preview", "terrain_signature"]


@dataclass(frozen=True)
class TerrainPreview:
    """Immutable controls and bytes-backed terrain data, with no live aliases."""

    width: int
    height: int
    seed: int
    recipe: str
    parameters: Mapping
    data: np.ndarray = field(repr=False, compare=False)
    terrain_signature: str


def _canonical(value, active=None):
    """Encode supported metadata by value; opaque object reprs are insufficient."""
    if isinstance(value, np.generic):
        value = value.item()
    if value is None or isinstance(value, (str, bool, int)):
        return value
    if isinstance(value, float):
        return value if isfinite(value) else {"float": repr(value)}
    active = set() if active is None else active
    identity = id(value)
    if identity in active:
        raise ValidationError("Terrain metadata cannot contain cycles for a generation preview.")
    active.add(identity)
    try:
        if isinstance(value, np.ndarray):
            payload = _canonical(value.tolist(), active) if value.dtype.hasobject else value.tobytes().hex()
            return {"array": payload, "dtype": value.dtype.str, "shape": list(value.shape)}
        if isinstance(value, Mapping):
            pairs = [[_canonical(key, active), _canonical(item, active)] for key, item in value.items()]
            return {"mapping": sorted(pairs, key=lambda pair: json.dumps(pair[0], sort_keys=True))}
        if isinstance(value, (tuple, list)):
            return {"tuple" if isinstance(value, tuple) else "list": [_canonical(item, active) for item in value]}
        if dc.is_dataclass(value) and not isinstance(value, type):
            return {"dataclass": f"{type(value).__module__}.{type(value).__qualname__}",
                    "fields": {item.name: _canonical(getattr(value, item.name), active) for item in dc.fields(value)}}
        raise ValidationError(f"Terrain metadata type {type(value).__name__!r} cannot be compared safely for generation.")
    finally:
        active.remove(identity)


def terrain_signature(world) -> str:
    """Hash all terrain definition metadata without reading or creating a layer."""
    records = []
    for key, terrain in sorted(world.terrains.by_name.items()):
        records.append({"key": key, "name": terrain.name, "id": terrain.id,
                        "move_cost": terrain.move_cost, "passable": terrain.passable,
                        "color": tuple(terrain.color), "props": terrain.props})
    canonical = _canonical(records)
    return sha256(json.dumps(canonical, sort_keys=True, ensure_ascii=False,
                             allow_nan=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def _integer(value, label, low, high=None):
    if isinstance(value, bool) or not isinstance(value, Integral) or value < low or (high is not None and value > high):
        bounds = f"from {low} to {high}" if high is not None else f"at least {low}"
        raise ValidationError(f"{label} must be an integer {bounds}.")
    return int(value)


def terrain_preview(world, *, recipe="noise", seed=0, base, feature, scale=40., octaves=4,
                    count=8, radius=(2., 5.)) -> TerrainPreview:
    """Generate a candidate in a separate world using only its explicit seed.

    Noise uses bands (base, .55), (feature, 1); blobs start with base and paint
    feature ellipses. The live terrain grid need not exist. Only registered
    definition data is copied; entities, resources, plugins and factories are
    never loaded into the generation world.
    """
    if not isinstance(recipe, str) or recipe.casefold() not in ("noise", "blobs"):
        raise ValidationError("Choose the noise or blobs terrain recipe.")
    recipe = recipe.casefold()
    seed = _integer(seed, "Seed", 0)
    octaves = _integer(octaves, "Octaves", 1, 8)
    count = _integer(count, "Blob count", 0, 1000)
    scale = coerce_value(FieldInfo("Scale", "float", min=0, max=4096), scale)
    if scale <= 0:
        raise ValidationError("Scale must be greater than zero and at most 4096.")
    radius = coerce_value(FieldInfo("Radius", "tuple", meta={"widget": "vec2"}), radius)
    if not 0 < radius[0] <= radius[1]:
        raise ValidationError("Radius bounds must be positive and ordered from minimum to maximum.")
    try:
        base_name, feature_name = world.terrains.get(base).name, world.terrains.get(feature).name
    except (SimWorldError, TypeError) as error:
        raise ValidationError(f"Choose known base and feature terrains: {error}") from error
    signature = terrain_signature(world)
    candidate = World(world.width, world.height, seed=seed)
    try:
        for terrain in world.terrains.by_name.values():
            candidate.define_terrain(terrain.name, terrain.id, move_cost=terrain.move_cost,
                                     passable=terrain.passable, color=tuple(terrain.color),
                                     **deepcopy(terrain.props))
        if recipe == "noise":
            worldgen.terrain_from_noise(candidate, [(base_name, .55), (feature_name, 1.)],
                                        scale=scale, octaves=octaves)
        else:
            candidate.fill_terrain(base_name)
            with np.errstate(over="ignore", divide="ignore", under="ignore"):
                worldgen.paint_blobs(candidate, feature_name, count, radius=radius)
    except (SimWorldError, TypeError, ValueError, OverflowError) as error:
        raise ValidationError(f"Terrain preview could not be generated: {error}") from error
    # A private bytes owner makes writeability irreversible, unlike merely
    # clearing the flag on an array whose mutable allocation can be re-enabled.
    payload = np.asarray(candidate.layers["terrain"].data, dtype=np.int16).tobytes(order="C")
    data = np.frombuffer(payload, dtype=np.int16).reshape(world.height, world.width)
    parameters = MappingProxyType({"base": base_name, "feature": feature_name, "scale": scale,
                                   "octaves": octaves, "count": count, "radius": tuple(radius)})
    return TerrainPreview(world.width, world.height, seed, recipe, parameters, data, signature)
