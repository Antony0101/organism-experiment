# Building worlds from configuration recipes

A configuration describes how to create a new world. It supplies settings,
definitions and construction operations. A saved world instead records an
existing world's entities, allocator, clock, arrays and RNG state. Use recipes
for repeatable starting conditions and save/load for continuation.

## A dictionary or a JSON file

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import world_from_config

recipe = {
    "width": 6, "height": 3, "seed": 7,
    "modules": [],
    "layers": {"heat": {"default": 0, "fill": 2}},
    "prefabs": {"marker": {"Position": {}, "Appearance": {"color": [255, 200, 0]}}},
}
world = world_from_config(recipe)
assert world.layers["heat"].total() == 36
assert "fill" not in world.layers["heat"].props
assert recipe["layers"]["heat"]["fill"] == 2

with TemporaryDirectory() as directory:
    path = Path(directory, "recipe.json")
    path.write_text(json.dumps(recipe), encoding="utf-8")
    restored_recipe = world_from_config(path)
assert restored_recipe.to_dict() == world.to_dict()
```

The function accepts a dictionary, string path or pathlib.Path. It deep-copies
dictionary input before validation or application; definitions and later world
edits do not modify the caller's nested data. Files are UTF-8 JSON objects.

Allowed top-level keys are width, height, seed, dt, cell_size, settings, extra,
modules, plugins, terrains, layers, fields, prefabs, terrain_init and spawn.
Unknown keys raise ConfigError, including save-format keys such as version.
Malformed files and failed construction operations preserve their original
exception in __cause__ and identify the relevant file or recipe location.

## Defaults and settings

Defaults are width=64, height=64, seed=0, dt=1.0 and cell_size=8.0. Additional
settings belong in the settings object: energy_component, default_speed and
shuffle_actions. Width, height, seed, dt, cell_size and extra are top-level keys.
Extra holds application data; an omitted value or null becomes an empty mapping.

Omitting modules loads all six built-ins in their canonical order: terrain,
resources, movement, metabolism, reproduction and ageing. Explicit modules: []
keeps only core services. This differs from the World constructor, whose default
module list is empty.

A module entry is a name or an object with name and an optional options mapping.
Dependencies are loaded through World.use; repeated module names retain their
first loaded options. For example:

```python
from simworld import world_from_config

world = world_from_config({
    "modules": [{"name": "reproduction", "options": {"max_population": 50}}],
    "settings": {"shuffle_actions": False},
    "extra": {"experiment": "small population"},
})
assert world.module_options("reproduction")["max_population"] == 50
assert world.settings.shuffle_actions is False
```

## Definition order

JSON key order does not determine dependencies. Application always follows:

1. World settings.
2. Modules and their options.
3. Explicit plugin directories.
4. Terrain definitions.
5. Layer definitions and optional fills.
6. Field definitions.
7. Prefab definitions.
8. Terrain initialization.
9. Prefab populations.

Terrain entries are dictionaries of World.define_terrain arguments, including
name and id. Additional properties, such as fertility or char, become terrain
props. Layers and fields are mappings from names to their World definition
arguments. A layer's optional fill is a recipe operation, removed before the
definition call; zero is a valid explicit fill. Fields can therefore reference
terrain properties established earlier. Prefabs map names to component/field
dictionaries and are validated through World.define_prefab.

Plugins are lists of directories. They execute source through World.load_plugins
before later definitions reference their components or data. Relative paths are
resolved from the process working directory, including when the recipe came
from a different directory. Paths are not interpreted relative to the JSON file.
See the [plugin guide](plugin-guide.md) for ownership and failure boundaries.

Input copying protects the recipe. It does not turn world creation into an
external-effects transaction: plugin or module setup can register global classes
and perform other Python effects before a later recipe operation fails.

## Terrain initialization

terrain_init always applies fill, then noise, then each blobs entry, then each
rects entry. Later painting can overwrite earlier cells; list order matters.
Noise takes bands of `[terrain, upper_threshold]` pairs, optional scale and
octaves. Blobs take terrain, count and optional radius bounds. Both use only
world.rng. Fill and rectangles use no random draws.

A rectangle supplies terrain, x, y, w and h. Coordinates and sizes must be
integers; booleans, negatives and rectangles extending outside the world are
rejected. Painting uses rows y:y+h and columns x:x+w. A validated zero width or
height is a no-op: it allocates no terrain grid and sends no path notification.
Even a no-op must reference a known terrain. Successful painting invalidates
cached paths through the existing world hooks.

```python
from simworld import world_from_config

recipe = {
    "width": 8, "height": 4, "seed": 5, "modules": [],
    "terrains": [{"name": "land", "id": 0},
                 {"name": "rock", "id": 1, "passable": False}],
    "terrain_init": {"fill": "land", "rects": [
        {"terrain": "rock", "x": 3, "y": 0, "w": 1, "h": 4}]},
    "prefabs": {"walker": {"Position": {}}},
    "spawn": [{"prefab": "walker", "count": 5, "area": [0, 0, 8, 4]}],
}
first = world_from_config(recipe)
second = world_from_config(recipe)
assert first.count("Position") == 5
assert all(first.terrains.passable_at(p.x, p.y) for _, p in first.query("Position"))
assert first.to_dict() == second.to_dict()
```

## Population placement

Each spawn entry names a prefab. Count defaults to one and must be a nonnegative
integer. Zero creates no entities and draws no placement randomness. Prefabs
without Position also need no placement randomness. Entries apply in list order.

For an unpinned Position prefab, the engine requests one batch of count positions
through worldgen.random_positions, then spawns independent prefab instances.
Area uses half-open bounds `[x0, y0, x1, y1]` inside the world. passable_only
defaults to true; setting it to false allows generated positions on blocked cells.
An impossible passable request raises ConfigError with the sampling error as its
cause. Prefab coordinates alone do not pin placement; they are replaced by the
generated coordinates.

Overrides follow World.spawn_prefab semantics. Any explicit Position,
Position.x or Position.y override suppresses all automatic placement for that
entry. This includes an empty Position mapping, a component instance and
Position: null to remove the component. A single supplied axis keeps the other
prefab/default axis. Position added to a nonposition prefab through an override
uses those explicit/default coordinates. Area and passability govern generated
coordinates, so they do not reposition pinned instances. Several pinned instances
can intentionally share the same coordinates.

Nested component overrides and dotted field overrides leave prefab templates
unchanged. Each spawned entity receives independent component data.

The full [config_world.json example](../examples/config_world.json) is the recipe
from BLUEPRINT.md §7.6: an 80×80 world, water/mud blobs, a regrowing nutrient
field and 60 grazers. From the repository root:

```bash
.venv/bin/python -c 'from simworld import world_from_config; w = world_from_config("examples/config_world.json"); print(w.count(), w.tick)'
```

The result starts at 60 entities and tick zero. Identical recipes produce the
same world and subsequent RNG state in the recorded Python/NumPy environment.
Changing recipe order within lists, modules or random construction operations
can change RNG draw order and therefore the resulting world.

The [config demo](../examples/config_demo.py) loads this same file by default,
advances it and optionally renders a PNG. It contains no terrain, component or
prefab setup logic. Supply a custom recipe as its first argument:

```bash
.venv/bin/python examples/config_demo.py examples/config_world.json --steps 100 --out out/config-final.png
```

The default recipe is located relative to the script, so it works from another
working directory. An explicitly supplied relative filename uses the current
working directory. This is recipe construction; existing state, queues and
Python policy caches are not resumed by re-reading the recipe.
