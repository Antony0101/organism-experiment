"""Load and validate hand-written world recipes."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
import dataclasses as dc
import json
from operator import index
from pathlib import Path

from . import worldgen
from .errors import ConfigError, UnknownPrefabError
from .modules import BUILTIN_MODULES
from .world import World, WorldSettings


__all__ = ["world_from_config"]

_KEYS = {
    "width", "height", "seed", "dt", "cell_size", "settings", "extra",
    "modules", "plugins", "terrains", "terrain_init", "layers", "fields",
    "prefabs", "spawn",
}
_TOP_LEVEL_SETTINGS = {"width", "height", "seed", "dt", "cell_size", "extra"}
_SETTINGS = {field.name for field in dc.fields(WorldSettings)} - _TOP_LEVEL_SETTINGS


@contextmanager
def _config_context(context):
    """Keep the recipe location and original cause when an operation fails."""
    try:
        yield
    except Exception as exc:
        raise ConfigError(f"World config {context}: {exc}") from exc


def _require_dict(value):
    if not isinstance(value, dict):
        raise TypeError("Expected a dictionary (JSON object).")


def _require_string_keys(value):
    if any(not isinstance(key, str) for key in value):
        raise TypeError("Dictionary keys must be strings.")


def _require_keys(value, allowed, required=()):
    _require_dict(value)
    _require_string_keys(value)
    unknown = value.keys() - allowed
    if unknown:
        raise ValueError(f"Unknown keys: {', '.join(sorted(unknown))}.")
    missing = set(required) - value.keys()
    if missing:
        raise ValueError(f"Missing required keys: {', '.join(sorted(missing))}.")


def _integer(value):
    if isinstance(value, bool):
        raise TypeError("Expected an integer, not a boolean.")
    return index(value)


def _read_config(config):
    source = f"file {str(config)!r}" if isinstance(config, (str, Path)) else "input"
    with _config_context(source):
        if isinstance(config, (str, Path)):
            config = json.loads(Path(config).read_text(encoding="utf-8"))
        _require_dict(config)
        return deepcopy(config)


def _validate_config(config):
    with _config_context("keys"):
        unknown = config.keys() - _KEYS
        if unknown:
            names = ", ".join(sorted(map(repr, unknown)))
            raise ValueError(
                f"Unknown keys: {names}. Valid keys: {', '.join(sorted(_KEYS))}."
            )

    for section in ("settings", "layers", "fields", "prefabs", "terrain_init"):
        with _config_context(section):
            value = config.get(section, {})
            _require_dict(value)
            _require_string_keys(value)
    with _config_context("extra"):
        if config.get("extra") is not None:
            _require_dict(config["extra"])
    with _config_context("settings"):
        unknown = config.get("settings", {}).keys() - _SETTINGS
        if unknown:
            names = ", ".join(sorted(map(repr, unknown)))
            raise ValueError(
                f"Unknown or top-level settings: {names}. "
                f"Valid additional settings: {', '.join(sorted(_SETTINGS))}."
            )

    for section in ("modules", "plugins", "terrains", "spawn"):
        with _config_context(section):
            if not isinstance(config.get(section, []), list):
                raise TypeError("Expected a list (JSON array).")

    for index, entry in enumerate(config.get("modules", [])):
        with _config_context(f"modules[{index}]"):
            if isinstance(entry, str):
                name = entry
            else:
                _require_dict(entry)
                unknown = entry.keys() - {"name", "options"}
                if unknown:
                    raise ValueError(f"Unknown module entry keys: {sorted(map(repr, unknown))}.")
                if "name" not in entry:
                    raise ValueError("A module entry requires 'name'.")
                name = entry["name"]
                options = entry.get("options", {})
                _require_dict(options)
                _require_string_keys(options)
            if not isinstance(name, str) or not name:
                raise ValueError("A module name must be a nonempty string.")

    for index, directory in enumerate(config.get("plugins", [])):
        with _config_context(f"plugins[{index}]"):
            if not isinstance(directory, (str, Path)):
                raise TypeError("A plugin directory must be a string or Path.")

    for index, entry in enumerate(config.get("terrains", [])):
        with _config_context(f"terrains[{index}]"):
            _require_dict(entry)
            _require_string_keys(entry)
            missing = {"name", "id"} - entry.keys()
            if missing:
                raise ValueError(f"A terrain entry requires {', '.join(sorted(missing))}.")
            if not isinstance(entry["name"], str):
                raise TypeError("A terrain name must be a string.")

    for section in ("layers", "fields", "prefabs"):
        for name, definition in config.get(section, {}).items():
            with _config_context(f"{section}[{name!r}]"):
                _require_dict(definition)
                _require_string_keys(definition)
            if section == "prefabs":
                for component, fields in definition.items():
                    with _config_context(f"prefabs[{name!r}][{component!r}]"):
                        _require_dict(fields)
                        _require_string_keys(fields)

    for index, entry in enumerate(config.get("spawn", [])):
        with _config_context(f"spawn[{index}]"):
            _require_keys(entry, {"prefab", "count", "area", "passable_only", "overrides"}, {"prefab"})
            if not isinstance(entry["prefab"], str):
                raise TypeError("Prefab name must be a string.")
            if _integer(entry.get("count", 1)) < 0:
                raise ValueError("Spawn count must be non-negative.")
            if not isinstance(entry.get("passable_only", True), bool):
                raise TypeError("passable_only must be a boolean.")
            overrides = entry.get("overrides", {})
            _require_dict(overrides)
            _require_string_keys(overrides)
            if "area" in entry and (not isinstance(entry["area"], (list, tuple)) or len(entry["area"]) != 4):
                raise TypeError("Spawn area must contain four coordinate bounds.")
    _validate_terrain_init(config.get("terrain_init", {}))


def _validate_terrain_init(initialization):
    with _config_context("terrain_init"):
        _require_keys(initialization, {"fill", "noise", "blobs", "rects"})
    if "noise" in initialization:
        noise = initialization["noise"]
        with _config_context("terrain_init.noise"):
            _require_keys(noise, {"bands", "scale", "octaves"}, {"bands"})
            if not isinstance(noise["bands"], list):
                raise TypeError("Noise bands must be a list of terrain/threshold pairs.")
            if "octaves" in noise:
                _integer(noise["octaves"])
        for position, band in enumerate(noise["bands"]):
            with _config_context(f"terrain_init.noise.bands[{position}]"):
                if not isinstance(band, (list, tuple)) or len(band) != 2:
                    raise TypeError("Each noise band must be a terrain/threshold pair.")
    for section in ("blobs", "rects"):
        with _config_context(f"terrain_init.{section}"):
            if not isinstance(initialization.get(section, []), list):
                raise TypeError("Expected a list (JSON array).")
        for position, definition in enumerate(initialization.get(section, [])):
            with _config_context(f"terrain_init.{section}[{position}]"):
                if section == "blobs":
                    _require_keys(definition, {"terrain", "count", "radius"}, {"terrain", "count"})
                    _integer(definition["count"])
                    radius = definition.get("radius", (5, 15))
                    if not isinstance(radius, (list, tuple)) or len(radius) != 2:
                        raise TypeError("Blob radius must be a pair of bounds.")
                else:
                    keys = {"terrain", "x", "y", "w", "h"}
                    _require_keys(definition, keys, keys)
                    for coordinate in ("x", "y", "w", "h"):
                        _integer(definition[coordinate])


def _apply_terrain_init(world, initialization):
    if "fill" in initialization:
        with _config_context("terrain_init.fill"):
            world.fill_terrain(initialization["fill"])
    if "noise" in initialization:
        with _config_context("terrain_init.noise"):
            worldgen.terrain_from_noise(world, **initialization["noise"])
    for position, definition in enumerate(initialization.get("blobs", [])):
        with _config_context(f"terrain_init.blobs[{position}]"):
            worldgen.paint_blobs(world, **definition)
    for position, definition in enumerate(initialization.get("rects", [])):
        with _config_context(f"terrain_init.rects[{position}]"):
            terrain_id = world.terrains.id_of(definition["terrain"])
            x, y, width, height = (_integer(definition[key]) for key in ("x", "y", "w", "h"))
            if (min(x, y, width, height) < 0 or x + width > world.width
                    or y + height > world.height):
                raise ValueError("Terrain rectangle must lie entirely inside the world.")
            if width == 0 or height == 0:
                continue
            world.terrains.ensure_layer().data[y:y + height, x:x + width] = terrain_id
            world._paths_changed()


def _spawn_populations(world, entries):
    for index, entry in enumerate(entries):
        with _config_context(f"spawn[{index}]"):
            name, count = entry["prefab"], _integer(entry.get("count", 1))
            if name not in world._prefabs:
                raise UnknownPrefabError(name, world._prefabs)
            overrides = entry.get("overrides", {})
            pinned = any(key.partition(".")[0] == "Position" for key in overrides)
            if "Position" in world._prefabs[name] and not pinned:
                positions = worldgen.random_positions(
                    world, count, area=entry.get("area"),
                    passable_only=entry.get("passable_only", True),
                )
            else:
                positions = [None] * count
            for position in positions:
                supplied = deepcopy(overrides)
                if position is not None:
                    supplied.update({"Position.x": position[0], "Position.y": position[1]})
                world.spawn_prefab(name, **supplied)


def world_from_config(config: dict | str | Path) -> World:
    """Build a new world from a detached recipe in fixed dependency order."""
    config = _read_config(config)
    _validate_config(config)
    with _config_context("settings"):
        world = World(
            width=config.get("width", 64), height=config.get("height", 64),
            seed=config.get("seed", 0), dt=config.get("dt", 1.0),
            cell_size=config.get("cell_size", 8.0), extra=config.get("extra"),
            modules=(), **config.get("settings", {}),
        )
    for index, entry in enumerate(config.get("modules", BUILTIN_MODULES)):
        with _config_context(f"modules[{index}]"):
            if isinstance(entry, str):
                world.use(entry)
            else:
                world.use(entry["name"], **entry.get("options", {}))
    for index, directory in enumerate(config.get("plugins", [])):
        with _config_context(f"plugins[{index}]"):
            world.load_plugins(directory)
    for index, definition in enumerate(config.get("terrains", [])):
        with _config_context(f"terrains[{index}]"):
            world.define_terrain(**definition)
    for name, definition in config.get("layers", {}).items():
        with _config_context(f"layers[{name!r}]"):
            options = dict(definition)
            has_fill = "fill" in options
            fill = options.pop("fill", None)
            layer = world.define_layer(name, **options)
            if has_fill:
                layer.fill(fill)
    for name, definition in config.get("fields", {}).items():
        with _config_context(f"fields[{name!r}]"):
            world.define_field(name, **definition)
    for name, definition in config.get("prefabs", {}).items():
        with _config_context(f"prefabs[{name!r}]"):
            world.define_prefab(name, definition)
    _apply_terrain_init(world, config.get("terrain_init", {}))
    _spawn_populations(world, config.get("spawn", []))
    return world
