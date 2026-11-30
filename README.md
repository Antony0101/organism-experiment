# simworld

A Python engine for experimenting with 2D simulations. Create entities, attach
components that hold their data, and write systems that update them over time.
NumPy grids represent terrain and fields such as food or heat. The engine can
render a world as text or save a PNG without opening a window.

The project is being built incrementally from [BLUEPRINT.md](BLUEPRINT.md), with
a scene editor planned for later phases.

## Project status

**Steps 001–124 of 194 are complete. The Phase 0–6 gates have passed.** The current
engine supports entities, components, scheduling, deferred
commands, queued events and stage-boundary dispatch, grids, terrain, spatial
queries, seeded world generation and headless rendering. Queued actions now
support movement, resource consumption/emission, attack events and custom
handlers. Brains run automatically with random-walk, field-seeking, callable and
declarative rule policies. All six built-ins are available, including metabolism,
ageing and reproduction with independent inherited state and configurable population limits.
Grid A* and reusable path caches with automatic terrain invalidation are available. The saved
[20×20 milestone PNG](docs/artifacts/phase-2-grid.png) was validated and visually
inspected.

Event handlers run at stage boundaries; emitting an event only queues it.
The [behavior guide](docs/behavior-guide.md) explains action processing and policy
configuration with runnable examples. GoTo navigation and world introspection
are available. Worlds support JSON/gzip persistence and plugin source loading
with transactional reload, live component migration and painted-layer
preservation. Configuration recipes build seeded worlds from dictionaries or JSON.
Headless editor foundations now provide field validation, state fingerprints,
store-order comparisons, command history, merging and transactions. Undoable
entity creation, deletion, duplication, naming, hierarchy edits and component
addition/removal are available; see the
[developer guide](docs/developer-guide.md#headless-editor-foundations).
Component-field/layer editing commands, snapshots and the GUI remain later steps. Definition
helpers are available from the package root; see the [plugin guide](docs/plugin-guide.md).
The declared `simworld-editor` entry point cannot launch yet. Worlds default to
`modules=()`; opt into extensions with constructor modules or `world.use(...)`.

## Contents

- [Installation](#installation)
- [Quick start](#quick-start)
- [Define your own components](#define-your-own-components)
- [Use layers and terrain](#use-layers-and-terrain)
- [Submit actions](#submit-actions)
- [Handle events](#handle-events)
- [Use brains and modules](#use-brains-and-modules)
- [Write a module or load a plugin](#write-a-module-or-load-a-plugin)
- [Generate terrain and save an image](#generate-terrain-and-save-an-image)
- [Find grid paths](#find-grid-paths)
- [Save and restore a world](#save-and-restore-a-world)
- [Build a world from a recipe](#build-a-world-from-a-recipe)
- [Optional live viewer](#optional-live-viewer)
- [Measure performance](#measure-performance)
- [Available features](#available-features)
- [Run the checks](#run-the-checks)
- [Documentation](#documentation)
- [Repository layout](#repository-layout)
- [Development workflow](#development-workflow)

## Installation

Use **Python 3.12 or newer** for the pinned development environment. From the
repository root:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
```

[requirements-dev.txt](requirements-dev.txt) installs this checkout in editable
mode with its test extra. Changes under `simworld/` take effect without
reinstalling. If `.venv` already exists, use its interpreter directly; activation
is optional. Run the Python examples below with `.venv/bin/python`.

To use the dependency ranges in [pyproject.toml](pyproject.toml) instead of the
recorded pins, install with:

```bash
.venv/bin/python -m pip install -e '.[test]'
```

Package metadata declares Python 3.10+ and NumPy 1.22+. The development pins
require Python 3.12+ because they use NumPy 2.5.4. The recorded Linux x86_64
environment is:

| Tool or library | Version |
| --- | --- |
| Python | 3.12.3 |
| NumPy | 2.5.4 |
| pytest | 9.2.0 |
| pip | 24.0 |
| pygame (optional viewer check) | 2.6.1 |

Pygame was installed separately for the optional viewer check. These versions
describe the existing environment. Fresh-environment recreation from the
pins has not yet been verified. The requirements do not lock Python itself or
isolated build dependencies. Use matching Python/NumPy versions and the same RNG
call order when comparing seeded results.

## Quick start

Create an entity and a system that moves it each step:

<!-- run -->
```python
from simworld import Position, World

world = World(width=20, height=10, seed=7, dt=0.5)
walker = world.spawn(Position(2, 3), name="walker")

@world.system(stage="act")
def move(world):
    for entity, position in world.query(Position):
        position.x += 2 * world.dt

world.run(steps=4)
position = world.get(walker, Position)
print(f"Position: ({position.x}, {position.y}); tick: {world.tick}")
assert (position.x, position.y) == (6, 3)
assert world.tick == 4 and world.time == 2.0
```

An **entity** is an integer identity. A **component**, such as Position, stores
its data. A **system** is a function that changes that data. The scheduler calls
the registered system once per step here; four half-second steps move the walker
four units to the right.

Use `world.step()` for a single step or `world.run(steps)` for several. The world
advances its clock after a successful scheduled pass. Systems use the stages
`input`, `sense`, `decide`, `act`, `update` and `late`, in that order.

## Define your own components

Use `@component` to register a data class. `prop` adds field metadata, such as a
tooltip, for reflection and future tools:

<!-- run -->
```python
from simworld import Position, World, component, prop

@component(category="example")
class DemoEnergy:
    amount: float = prop(10.0, tooltip="Energy available to this entity.")

world = World()
entity = world.spawn(Position(2, 3), DemoEnergy())

@world.system(stage="update")
def spend_energy(world):
    for entity, position, energy in world.query(Position, DemoEnergy):
        position.x += 1
        energy.amount -= 1

world.run(steps=3)
assert world.get(entity, DemoEnergy).amount == 7
assert world.get(entity, Position) == Position(5, 3)
```

Queries return an entity id followed by its requested components. Components can
also be found by their registered names. Use `world.commands` to queue structural
changes during a system; the scheduler applies them after each system and at
stage boundaries. See the developer guide for registration, ownership and stale
entity behavior.

## Use layers and terrain

Terrain stores a named cell type; a layer stores a value in every cell. This
example uses a non-square world to make coordinate order visible:

<!-- run -->
```python
from simworld import World

world = World(width=4, height=3)
world.define_terrain("land", 0)
world.define_terrain("rock", 1, passable=False)
world.fill_terrain("land")
world.set_terrain(2, 1, "rock")
assert world.terrain_at(2, 1).name == "rock"
assert not world.terrains.passable_at(2, 1)

heat = world.define_layer("heat", default=0.0, min=0)
heat.set(3, 1, 2.5)
assert heat.data.shape == (3, 4)
assert heat.data[1, 3] == heat.get(3, 1) == 2.5
assert heat.take(3, 1, 10) == 2.5  # Returns the amount actually removed.
assert heat.get(3, 1) == 0
```

World coordinates are `(x, y)` and arrays are `[y, x]`. Layer methods apply their
documented bounds and clamping rules. Direct array edits bypass those methods;
use terrain APIs when cached paths must be invalidated immediately.

## Submit actions

An action is a request, such as moving or consuming food. Submitting it queues
the request; the scheduler applies it in the act stage:

<!-- run -->
```python
from simworld import Move, Position, World

world = World(5, 3, seed=7)
entity = world.spawn(Position(0.5, 1.5))
world.act(entity, Move(1, 0))
assert world.get(entity, Position) == Position(0.5, 1.5)
world.step()
assert world.get(entity, Position) == Position(1.5, 1.5)
assert world.actions.applied["move"] == 1
```

Movement respects terrain, available energy and speed. Brains, shown below,
choose action requests automatically during decide. Requests compete in a seeded
random order by default; later actions see changes made by earlier ones.

## Handle events

Register a handler directly into a World, then emit a named payload. The handler
runs when the scheduler reaches a stage boundary:

<!-- run -->
```python
from simworld import World

world = World()

@world.on("ready")
def remember(world, event):
    world.resources["message"] = event.message

world.emit("ready", message="Simulation started")
assert "message" not in world.resources
world.step()
assert world.resources["message"] == "Simulation started"
```

Global `@on(...)` functions can be attached with `world.register(function)`.
Handlers can emit more events, which are delivered in the same FIFO dispatch.
The default limit is 100,000 events per dispatch. Direct
`world.events.dispatch()` delivers pending events without advancing the clock;
apply `world.commands` explicitly afterward if those handlers queued commands.

## Use brains and modules

Brains decide during the `decide` stage and submit action requests. The `act`
stage applies them. Modules add optional behavior; loading `resources` schedules
field updates, and loading `movement` provides per-entity speed configuration.
Both depend on `terrain`, which loads automatically.

<!-- run -->
```python
from simworld import Brain, Mover, Position, World

world = World(6, 6, seed=12, modules=("movement", "resources"))
world.define_terrain("ground", 0, fertility=1)
food = world.define_field("food", max=4, regrow=0.25, regrow_by="fertility")
walker = world.spawn(Position(2, 2), Mover(speed=1), Brain.of("random_walk"))
world.run(3)

position = world.get(walker, Position)
assert 0 <= position.x < 6 and 0 <= position.y < 6
assert food.mean() == 2.3125
assert world.actions.applied["move"] == 3
```

Use `world.disable_module("resources")` to pause field evolution and
`world.enable_module("resources")` to resume it. Repeated loading preserves the
first options. Loading modules leaves existing entity data in place.

## Write a module or load a plugin

A module groups definitions for a world. Its setup function runs once and can
read options supplied to use. Systems registered during setup belong to that
module, so its enable flag gates their execution:

<!-- run -->
```python
from simworld import Module, World

class Growth(Module):
    name = "readme_growth"
    requires = ("terrain",)

    def setup(self, world, rate=0.5):
        world.define_layer("growth", default=0.0)

        @world.system(stage="update")
        def grow(world):
            world.layers["growth"].add(1, 0, rate * world.dt)

world = World(3, 2)
world.use(Growth(), rate=0.5)
world.run(2)
assert world.layers["growth"].get(1, 0) == 1
assert world.module_options("readme_growth") == {"rate": 0.5}
world.disable_module("readme_growth")
world.step()
assert world.layers["growth"].get(1, 0) == 1
```

A plugin is a Python file discovered in an explicitly supplied directory. This
example writes its own temporary file and loads its component, field and system:

<!-- run -->
```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import COMPONENTS, Position, World

source = '''from simworld import component, define_field, prop, system
@component
class ReadmeSignal:
    strength: float = prop(0.5, min=0)

define_field("signal", initial=0, max=4)

@system(stage="update")
def emit_signal(world):
    for entity, position, signal in world.query("Position", "ReadmeSignal"):
        world.layers["signal"].add(position, signal.strength * world.dt)
'''

with TemporaryDirectory() as directory:
    Path(directory, "signal.py").write_text(source, encoding="utf-8")
    world = World(3, 2)
    assert world.load_plugins(directory) == ["plugin:signal"]
    world.spawn(Position(1.5, 0.5), COMPONENTS.get("ReadmeSignal").cls())
    world.run(2)
    assert world.layers["signal"].get(1, 0) == 1
    assert world.scheduler.get("emit_signal").module == "plugin:signal"
```

Plugin files execute Python code. Saved paths never execute implicitly: pass
plugins=[directory] to World.load when restoring plugin behavior. See the
[plugin guide](docs/plugin-guide.md) for reload, live-data migration and rollback
boundaries, and the [persistence guide](docs/persistence-guide.md) for code/schema
requirements during continuation.

The shipped [toxin plugin](examples/plugin_toxin/toxin.py) and its
[headless demo](examples/plugin_demo.py) use a 30×30 world, a 10×10 poisoned
patch and twenty moving victim-prefab entities:

```bash
.venv/bin/python examples/plugin_demo.py --steps 60 --seed 7
```

It prints observed survivors every ten ticks. Field decay/diffusion runs before
basal metabolism, then the toxin system subtracts local dose × damage rate × dt.
Victims depleted by poison are removed by the next metabolism update, whose
death cause is `starvation`. Movement can carry victims into or out of the patch.

## Generate terrain and save an image

This independent example paints water blobs, spreads a food field, places
entities on passable terrain and writes a **160×96** PNG named `world.png` in the
current directory:

<!-- run -->
```python
from simworld import Appearance, Position, World, save_frame, worldgen

world = World(width=20, height=12, seed=7, modules=())
world.define_terrain("ground", 1, color=(60, 110, 50), char=".")
world.define_terrain("water", 2, passable=False, color=(35, 90, 185), char="~")
world.fill_terrain("ground")
worldgen.paint_blobs(world, "water", count=3, radius=(1, 3))

food = world.define_field("food", max=10, diffusion=0.2, color=(240, 210, 40))
food.set(15, 3, 10)
food.diffuse(food.diffusion_rate, mask=world.terrains.mask("ground"))
for x, y in worldgen.random_positions(world, 5):
    world.spawn(Position(x, y), Appearance(color=(255, 255, 255)))

path = save_frame(world, "world.png", scale=8)
assert path.is_file()
```

World coordinates use **`(x, y)`**; raw layer arrays use **`data[y, x]`**. The
rendered origin is at the top left, with y increasing downward. Field evolution
is explicit in this module-free example: defining metadata alone does not install
an update system. Load `resources` for scheduled evolution. PNG output needs only stdlib and NumPy, without
Pillow, pygame or Dear PyGui.

## Find grid paths

PathFinder returns grid-cell routes and reuses cached suffixes for entities
further along a path. A* respects terrain costs, blocked cells and diagonal corner
constraints. GoTo actions and brains use these routes for automatic navigation.

<!-- run -->
```python
from simworld import World, get_pathfinder

world = World(5, 3)
world.define_terrain("ground", 0)
world.define_terrain("rock", 1, passable=False)
world.set_terrain(2, 1, "rock")
finder = get_pathfinder(world)  # Repeated calls return this world's shared finder.
route = finder.find((0, 1), (4, 1), diagonal=False)
assert route[0] == (0, 1) and route[-1] == (4, 1)
assert (2, 1) not in route
assert finder.find(route[1], route[-1], diagonal=False) == route[1:]
assert finder.stats.searches == 1 and finder.stats.cache_hits == 1

world.set_terrain(1, 1, "rock")
assert finder.stats.invalidations == 1  # Terrain APIs clear the cache immediately.
```

Treat returned routes as read-only. Terrain APIs invalidate shared and custom
finders immediately. Direct terrain array edits are detected on the first query
in the next tick; call `finder.invalidate()` to use such an edit immediately. The
[pathfinding guide](docs/pathfinding-guide.md) explains costs, search limits,
cache ownership and the independent optimality checks.

For automatic navigation, attach a GoToBrain through Brain:

<!-- run -->
```python
from simworld import Brain, GoToBrain, Position, World

world = World(6, 3)
entity = world.spawn(Position(0.5, 1.5), Brain.of(GoToBrain(4.5, 1.5)))
world.run(8)
assert world.get(entity, Position) == Position(4.5, 1.5)
assert world.get(entity, Brain).get_policy().state == "arrived"
```

To run the ecosystem example for 300 steps with periodic statistics and PNG frames:

```bash
.venv/bin/python examples/demo_water_mud.py --steps 300 --out out/step-104-ecosystem
```

For a smaller 1,000-tick exercise:

```bash
.venv/bin/python examples/demo_water_mud.py --steps 1000 --size 20 --organisms 8 --max-population 12 --seed 7 --out out
```

The builder defaults to a 200×200 world with 300 organisms. The smaller command
above is the verified 1,000-tick exercise. `world.describe()` prints a data and
registration inventory; `world.describe_data()` returns that inventory as a dict.
The CLI reports tick, population, mean energy, mean speed gene and total food at
tick zero, every 25 ticks and the final tick. It writes matching frame_NNNN.png
files and final.png into --out. Numbers depend on the seed and environment;
extinction and population growth are outcomes of the model. Generated out/
PNG artifacts are kept locally and ignored by Git; benchmark text logs remain
available for review and version control.

## Save and restore a world

Save after a completed tick to preserve entity ids, layer data, component order
and random-generator state. The `.gz` suffix selects compressed JSON.

<!-- run -->
```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import Brain, Position, World

world = World(8, 5, seed=7)
entity = world.spawn(Position(3.5, 2.5), Brain.of("random_walk"), name="walker")
world.run(5)
with TemporaryDirectory() as directory:
    path = world.save(Path(directory) / "world.json.gz")
    restored = World.load(path)
assert restored.entity("walker") == entity
world.run(10)
restored.run(10)
assert world.to_dict() == restored.to_dict()
```

The [persistence guide](docs/persistence-guide.md) explains the format, registered
code requirements and runtime state excluded from a save. Named callable brains
are supported; anonymous callable brains raise SerializationError.

## Build a world from a recipe

Use a dictionary or UTF-8 JSON file for reproducible starting conditions:

<!-- run -->
```python
import json
from pathlib import Path
from simworld import world_from_config

recipe = {
    "width": 8, "height": 4, "seed": 5, "modules": [],
    "terrains": [{"name": "land", "id": 0}],
    "terrain_init": {"fill": "land"},
    "prefabs": {"walker": {"Position": {}}},
    "spawn": [{"prefab": "walker", "count": 3}],
}
first = world_from_config(recipe)
Path("recipe.json").write_text(json.dumps(recipe), encoding="utf-8")
second = world_from_config("recipe.json")
assert first.count("Position") == 3
assert first.to_dict() == second.to_dict()
```

Recipes create new worlds; saves resume existing ones. Omitted modules load all
six built-ins, while `modules: []` keeps core services only. Definitions, terrain
painting and spawning follow a fixed order. See the [configuration guide](docs/config-guide.md)
for overrides and validation, and [config_world.json](examples/config_world.json)
for the full 60-grazer example.

Run the [data-only config demo](examples/config_demo.py) to advance that recipe
and write a final image:

```bash
.venv/bin/python examples/config_demo.py --steps 100 --out out/config-final.png
```

An optional first argument selects a different JSON recipe. The script delegates
setup to world_from_config and reports initial/final population. It constructs a
new world each time; use World.save/load to continue an existing simulation.

## Optional live viewer

The [minimal pygame viewer](examples/viewer_pygame.py) displays the ecosystem using
the public engine renderer. Install its extra and run it from the checkout:

```bash
.venv/bin/python -m pip install -e '.[viewer]'
.venv/bin/python examples/viewer_pygame.py --size 80 --entities 100 --scale 5
```

Space pauses/resumes; Escape or the window close control quits. One simulation
step runs per frame while playing. The title shows tick and population. --fps
sets the display limit, and --frames limits a smoke run (zero means until closed).
The viewer is an optional example; the planned editor has separate workflows.
Core imports, headless PNG output and viewer --help work without pygame.

## Measure performance

Run the repeatable demo, walkers and fields workloads:

```bash
.venv/bin/python benchmarks/bench.py --steps 200 --repeats 3
```

Defaults use 200×200 worlds, 1,000 entities (zero in fields), 20 warmup steps and
200 measured steps. Each repeat rebuilds the same seeded world; construction and
warmup are outside timing. Output includes machine/versions, individual samples,
population counts and medians. Add --profile for per-system timings or --scenario
to select one workload. See the [benchmark guide](docs/benchmarks.md) for details
and local measurement evidence.

## Available features

| Area | Implemented behavior |
| --- | --- |
| Entities and components | Generation-checked ids, spawn/despawn, component registration/reflection/serialization, access and mutation, queries/counts, names and prefab templates |
| Scheduling | System registration, ordered stages, enable/disable flags, every-N execution, profiling, World step/run loops and deferred structural commands |
| Actions and brains | Seeded action ordering, movement, resources, attack events, custom handlers and scheduled random-walk, field-seeking, GoTo, callable and rule policies |
| Extension modules | All six built-ins; field evolution, energy/diet/attack effects, ageing, automatic reproduction, mutation and population caps; per-world options/enablement |
| Pathfinding | Deterministic A*, terrain-weighted costs, no corner cutting, independent Dijkstra verification, bounded route/failure caches, suffix reuse, automatic terrain invalidation and GoTo navigation |
| Events | Payload attribute access, FIFO delivery, specific/wildcard handlers, stable ordering, bounded chained emissions and stage-boundary command flushing |
| Layers | Typed scalar/vector grids, bounds and clamping, add/take, reductions, bilinear sampling, gradients, window views, neighborhoods, masked diffusion and decay |
| Terrain | Name/id definitions, painting, costs/passability, numeric property grids, masks and metadata refresh |
| Spatial queries | Bucket indexing, nearby queries with component filters/distances, lifecycle updates and scheduled Position synchronization |
| World generation | Seeded value noise, terrain bands, ellipse painting and bounded passable-position sampling |
| Rendering | RGB arrays, ASCII maps, field overlays, entity markers, scaling and PNG encoding/file output |
| Persistence | Version 1 world dictionaries, UTF-8 JSON/gzip files, allocator/store/RNG restoration and validated array payloads |
| Plugins | Sorted fresh-source loading, optional setup, ownership, transactional reload, component migration and compatible layer preservation |
| Configuration | Detached dictionary/JSON recipes, ordered definitions/terrain operations, prefab populations, position pins and seeded sampling |

The package root exports the stable engine API: World/settings/configuration,
components and decorators, actions and policies, Layer/Terrain/SpatialHash,
pathfinding, render/PNG helpers, worldgen, definition helpers and all engine errors.
`simworld.__version__` is `"0.1.0"`. See the [developer guide](docs/developer-guide.md)
for the API and its limits. Parent remains available from `simworld.components`.

## Run the checks

Run the accumulated tests and check installed dependencies:

```bash
.venv/bin/python -m pytest tests -q -o addopts=''
.venv/bin/python -m pip --no-cache-dir check
```

To check only this README's examples:

```bash
.venv/bin/python -m pytest tests/test_readme.py
```

Python blocks marked with `<!-- run -->` execute independently in temporary
directories. The `clean_components` fixture restores process-global component
registrations between examples. The complete built-in `world` fixture is available
in tests/conftest.py with the blueprint's terrain definitions.

## Documentation

| Document | Use it for |
| --- | --- |
| [Developer guide](docs/developer-guide.md) | Architecture, runnable examples, API behavior, internal data flow and implementation limits |
| [Behavior guide](docs/behavior-guide.md) | Actions, automatic policies, declarative rules, module loading and field updates |
| [Persistence guide](docs/persistence-guide.md) | Save/load APIs, v1 data layout, exact continuation, registered code and format boundaries |
| [Plugin guide](docs/plugin-guide.md) | Source discovery, ownership, reload transactions and failure boundaries |
| [Configuration guide](docs/config-guide.md) | Recipe defaults, dependency order, definition shapes and reproducible construction |
| [Benchmark guide](docs/benchmarks.md) | Scenario composition, timing boundaries, profiling and local baseline output |
| [Pathfinding guide](docs/pathfinding-guide.md) | Grid costs, A*, independent optimality checks, cache behavior and current invalidation boundary |
| [ECS contracts](docs/ecs-contracts.md) | Entity ids, component data, ordering, scheduling and later integration requirements |
| [Grid contracts](docs/grid-contracts.md) | Coordinates, field evolution, terrain edits, spatial synchronization and the reproducible PNG milestone |
| [Implementation plan](plans/README.md) | The 194-step sequence, phase gates and execution rules |
| [Progress log](plans/progress.md) | Completed work, exact verification results and deferred checks |
| [Blueprint](BLUEPRINT.md) | The intended complete engine and editor; some described features are still planned |

## Repository layout

```text
simworld/         Engine implementation and public API
  modules/        Extension loading and all six built-in simulation modules
  editor/         Headless validation, state comparisons and command history
tests/            Fixtures, behavior checks and executable README examples
examples/         Ecosystem/toxin/config demos, JSON recipe and optional pygame viewer
benchmarks/       Repeatable demo, walkers and fields timing CLI
docs/             Developer guide, contracts and milestone artifacts
plans/            Sequential implementation steps and progress evidence
BLUEPRINT.md      Specification for the intended complete project
pyproject.toml    Package metadata, dependencies, extras and pytest configuration
```

The core runtime uses stdlib and NumPy. It must remain independent of the editor,
Dear PyGui and pygame. Packaging declares `test`, `editor` and `viewer` extras;
the recorded environment contains the test dependencies and pygame 2.6.1 for
the optional viewer check. Editor dependencies and cross-platform GUI support
remain future verification work.

## Development workflow

Work follows one numbered step at a time. **Step 125 — Edit component fields undoably** in [Phase 7](plans/07-editor-core.md) is next.

1. Read the next unchecked step, its blueprint sections and the progress log.
   Inspect repository guidance and git status, preserving existing work.
2. For new behavior, write a focused failing test, implement the scoped change
   and review/refactor it. Documentation and verification tasks use direct checks.
3. Run the step's acceptance checks and relevant regressions. Complete the full
   suite and stated exit gate at each phase boundary.
4. Record actual results, changed files and any skipped checks in the progress
   log, then check off the completed step.
5. Report the result and stop at that boundary. Continue with another step when
   requested.

The workflow does not require committing, pushing or publishing. The plan keeps
later features separate from the behavior currently available in this checkout.
