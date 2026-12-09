# simworld

A Python engine for experimenting with 2D simulations. Create entities, attach
components that hold their data, and write systems that update them over time.
NumPy grids represent terrain and fields such as food or heat. The engine can
render a world as text or save a PNG without opening a window.

The project was built incrementally from [BLUEPRINT.md](BLUEPRINT.md). It
includes a headless scene editor, an optional Dear PyGui application and a new
optional Qt frontend with independent desktop editor windows.

## Project status

The **Editor v2 native desktop milestone (EV2-001–023)** is complete. Open
independent Entities, Components, Systems and World windows through the
[Qt desktop frontend](#independent-desktop-editor-windows). **EV2-001–100 of 100**
are complete, including policy correctness, recoverable saves, startup recovery,
guided world creation, portable scenes, workspace presets and direct painting
previews, region/box selection, group moves/snapping, guided entity creation,
prefab batches, seeded terrain preview/Apply, validated instance fields, resets,
atomic multi-edit, component copy/paste, readable entity references, typed Brain
configuration, structured rule conditions/actions, reviewed schema migration,
undoable system stage/frequency edits, retained project Python buffers with
syntax checks/file Save, reviewed templates/activation and actual system
observations/profiling, complete hierarchy browsing with bounded row ranges,
keyboard workflows and readable font/theme preferences. Native scaling and
accessibility exposure are probed within recorded limits.
The [local release handoff](plans/editor-v2/release-handoff.md)
records the fresh 3,702-test pass, isolated installations, measured interaction
limits and configurations that remain unverified.
The [desktop user guide](docs/desktop-guide.md) explains the delivered controls,
draft/save boundaries, source activation and recovery.

**Steps 001–194 of 194 are complete. The Phase 0–10 gates have passed.** The current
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
entity creation, deletion, duplication, naming, hierarchy and component edits
are available. World commands cover grid painting, definitions, settings,
resources, schedule controls and prefabs. User component schemas, reversible play
snapshots and structured editor logs are implemented; see the
[developer guide](docs/developer-guide.md#headless-editor-foundations).
Scenes now support schemas/plugins, embedded or compressed sidecar arrays,
gzip and staged saves. Projects coordinate schemas, plugins, scenes and prefab
files, with explicit plugin change detection and reload. The headless editor now
provides camera/picking/drag tools, RGBA viewport overlays, inspector models and
session history, selection and entity/world editing workflows. Continuous paint
strokes, pointer tools, reversible play/pause/stop, bounded simulation advancement,
and scene/project operations now run through the session. See the
[editor workflow guide](docs/developer-guide.md#editor-sessions-and-editing-workflows).
The [demo project](examples/projects/demo_project/project.json) includes a user
schema, toxin plugin and three prefabs; regenerate it with
`.venv/bin/python examples/projects/build_demo_project.py`.
The optional [editor window](#optional-editor-window) includes simulation/history
controls, a selectable hierarchy with rename/reparent actions, and terrain,
brush and overlay controls around a fitted viewport. Inspector/world/prefab panels,
scene/project dialogs, component schemas and plugin/help menus are also available.
Viewport pointer tools and keyboard shortcuts, a filtered console, application
status and both editor launch commands are available. The real-input harness passed 29 checks under isolated Xvfb;
its unexercised paths are recorded in the generated results. Definition helpers are available from the
package root; see the [plugin guide](docs/plugin-guide.md). Worlds default to
`modules=()`; opt into extensions with constructor modules or `world.use(...)`.

The [native desktop editor](#independent-desktop-editor-windows) shares the engine
and editing session across Simulation, Entities, Components, Systems and World
windows. Its implementation and current verification are tracked separately in
the [Editor v2 progress log](plans/editor-v2/progress.md); the original 194-step
results above do not establish the new frontend's acceptance.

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
- [Independent desktop editor windows](#independent-desktop-editor-windows)
- [Optional editor window](#optional-editor-window)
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
| Dear PyGui (optional editor checks) | 2.3.1 |

Pygame and Dear PyGui were installed separately for optional window checks;
neither is included in requirements-dev.txt. These versions
describe the existing environment. Fresh-environment recreation from the
pins has not yet been verified. Step 193 separately verified fresh editable
core/all-extras installs with floating dependencies, which selected NumPy 2.5.5;
performance/state comparisons used the recorded NumPy 2.5.4 environment. The requirements do not lock Python itself or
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
The viewer is an optional example; the editor has separate workflows.
Core imports, headless PNG output and viewer --help work without pygame.

## Independent desktop editor windows

Install the optional Qt Widgets dependency and launch from the repository root:

```bash
.venv/bin/python -m pip install -e '.[desktop]'
.venv/bin/python -m simworld.editor.desktop examples/projects/demo_project
```

The repository's Bash launcher uses `.venv` and automatically selects the WSLg
Wayland socket when available:

```bash
./run_editor.sh
./run_editor.sh examples/projects/demo_project
```

No environment activation is needed. Relative target paths use the repository
root, even when the script is invoked from elsewhere. An explicit
`QT_QPA_PLATFORM` setting is preserved.

If no window appears, run `./run_editor.sh --debug --reset-layout` and wait
12 seconds for startup diagnostics. This reports the selected display and
startup stage while bypassing saved window positions. See
[startup troubleshooting](docs/desktop-guide.md#linux-display-startup).

In the Simulation window, **File → New project…** creates a project with a saved
starting world. **File → Save project as…** saves your current standalone world
as a project, or creates a copy of the open project. **Save project** updates the
active scene, shared schemas, prefab files and metadata; **Project settings…**
changes its name and startup scene. Scene Save, Save As, Save All and their
shortcuts remain available. See [project saving](docs/desktop-guide.md#create-save-and-update-projects)
for folder selection, copying and Python source boundaries.

Hover over desktop fields and buttons for their purpose, expected values and
examples. Press **F1** on a focused control for its explanation, or **Shift+F1**
then click a control. Every window also has a **Help** menu. See
[input help and formats](docs/desktop-guide.md#input-help-and-formats).

The installed console command launches the same frontend:

```bash
.venv/bin/simworld-desktop examples/projects/demo_project
```

Both accept an optional project directory or scene/world file. For example, pass
`examples/projects/demo_project/scenes/main.scene.json` to open that scene, or
omit the target for a new session. Use `--help` for launcher arguments. This
frontend needs a graphical desktop and Qt's platform libraries; it does not
require Dear PyGui. The existing `python -m simworld.editor` and
`simworld-editor` commands still launch the Dear PyGui frontend below.

On Ubuntu with X11, the verification environment also needed these system
libraries. Install them if they are absent; pip supplies Qt itself:

```bash
sudo apt-get install libxcb-cursor0 libxcb-icccm4 libxcb-util1 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-xkb1 libxkbcommon-x11-0
```

On WSLg, if `Failed to create wl_display` appears while the socket exists at
`/mnt/wslg/runtime-dir/wayland-0`, the following process-only command was verified
to open all five windows on Qt 6.12.1:

```bash
QT_QPA_PLATFORM=wayland WAYLAND_DISPLAY=/mnt/wslg/runtime-dir/wayland-0 \
  .venv/bin/python -m simworld.editor.desktop
```

This bypasses a missing socket under the current runtime directory. See
[Linux display startup](docs/desktop-guide.md#linux-display-startup) for the
X11 alternative and the bounded WSLg startup evidence; full Wayland workflow
validation remains separate from that smoke check.

Use **Window → Entities / Components / Systems / World** to open four independent
OS windows alongside Simulation. Each can move and resize separately. They share
one world, entity selection, Undo/Redo history and simulation clock; reopening a
window raises the same editor. Window → Reset workspace retrieves misplaced
windows and restores section layouts. Geometry restoration is best effort under
the window manager.

**Ctrl+Shift+P** searches editor actions, shortcuts and help from any editor.
Unavailable actions explain why. Each editing window has resizable sections and
a View menu; hiding a section keeps its drafts. **Window → Workspace presets**
offers Build, Inspect and Code window sets. Presets keep any window with pending
drafts visible and never apply or discard those drafts. Layout preferences are
saved separately from scenes.

Choose a tool beside the viewport, or focus the viewport and press **Q** (Select),
**M** (Box select), **B** (freehand Paint), **P** (Place prefab), **I** (Sample cell),
**R** (Paint rectangle), **L** (Paint line) or **G** (Select fill region). The nearby controls show the relevant layer,
value, mode, radius and shape. Enter a number or JSON vector and click **Apply
brush**. Hovering previews a freehand footprint without painting. Sample cell
copies a scalar/vector value into the brush and returns to Paint.

For a rectangle or line, press inside the world, drag to preview, and release to
commit **one Undo**. Rectangle endpoints include both floored cells; radius and
shape apply to freehand/line brushes. Lines interpolate between endpoints even
after a fast drag, applying Add once per cell. **Escape**, focus loss, hiding or
resizing the canvas, switching tools or opening a dialog cancels an unfinished
rectangle/line. Existing freehand strokes keep their already-painted cells when
ended. Authoring is disabled in Preview/Paused; **Restore Edit state** returns to
the captured authored world and discards simulated changes.

Box selection supports Shift to add entities. With Select, dragging a selected
entity previews moving the whole selection together; release creates one Undo.
**Snap to cell centers** is an explicit preference for selection/placement and
preserves group offsets. G-drag selects a persistent cell region, and **Fill
selected region** applies its value/mode as one edit.

**Entities → Create** or **Edit → Create entity** opens a guided form with Marker,
Organism and Advanced component presets, optional name, coordinates and field
overrides. Browsing/Cancel creates nothing; confirmed creation is one Undo.
Organism components need the corresponding world modules to run their behavior.

Place prefab shows a detached ghost before clicking. **Count** places 1–100
instances with explicit x/y spacing; snapping affects the anchor and preserves
the spacing. Every instance must fit. One click creates one Undo, including the
whole batch. Hovering runs no constructors/factories and draws no simulation RNG.

**World → Generate terrain** previews Noise bands or Feature blobs using an
explicit seed and existing terrain definitions. Choose **Preview terrain**, then
**Apply generated terrain** to replace terrain as one Undo. Editing the controls
requires a fresh preview. Entities and other layers stay intact; Close discards
the candidate. The generation seed is separate from the simulation seed.

| Window | Current editing controls |
| --- | --- |
| Simulation | World viewport, selection/dragging, pan/zoom, paint/spawn tool routing, Play/Pause/Step/Stop and shared Undo/Redo; scene File actions |
| Entities | Search IDs/names and instance fields; create/duplicate/name/parent/delete; edit/reset fields, multi-edit shared values, copy/paste component data, repair references and configure Brain policies/conditions/actions |
| Components | Inspect type fields/defaults/constraints/ownership/usages and Python source; review migrations before applying or deleting supported user data schemas |
| Systems | Edit enabled/order/stage/frequency/module gates; preview next-pass eligibility; inspect Python source, draft/save owned project plugins and explicitly reload a plugin |
| World | Edit supported settings and JSON resources, layer/terrain definitions and properties; preview/apply seeded terrain; choose paint layers/terrain, brushes and numeric overlays |

Field text is a draft: **Enter** or **Apply** commits it; **Discard** reloads the
current value. Switching windows preserves pending edits. A stale target or base
value produces a conflict rather than overwriting newer data. File → Save All
review lists pending drafts across windows before saving the authored scene.
Closing an auxiliary editor resolves its scene-form drafts. Python buffers have
their own lifecycle: hiding/closing them retains their text, and scene Save All
does not save Python. Closing Simulation or choosing Quit reviews unsaved source
buffers separately from scene drafts and unsaved scene data. Cancel keeps the
editor open.

Entities browses the complete hierarchy with branch expansion, name/full-ID
and required-component filters, plus match/context/total counts. At most 400 Qt
rows are materialized in one range; Earlier/Later, First row, Reveal primary and
full-model keyboard navigation reach the rest without dropping hidden selections.

**Escape** in a field discards only that field draft. Text Undo stays local;
Delete/Duplicate shortcuts require viewport or entity-hierarchy focus. Custom
dialogs use explicit Enter/default behavior. **Edit → Display preferences…**
offers Light/High contrast and 8–22 point fonts, saved separately from the scene.
Scrollable layouts preserve pending text, focus, caret and local Undo.

Entities shows common component fields first and validates beside each input.
**Reset field** and **Reset component** use registered defaults; required fields
without defaults and readonly/runtime fields explain their exclusions. Select
several entities to see shared values, **mixed** values and missing-component
counts. **Edit all** validates every target and creates one Undo.

**Copy/Paste component data** reviews a versioned JSON payload before changing
an existing component. Runtime caches are excluded. Entity references clear by
default; preserving them requires live full IDs from the same document.
Reference fields also offer **Choose target**, **Frame target** and **Clear**.
**Configure Brain** provides typed built-in parameters and a marked Advanced JSON
fallback for custom policies. For Rule brains, **Edit rule conditions** edits
existing comparisons/AND clauses while retaining actions and aliases. Accept the
condition draft, then Apply the Brain form to commit one undoable change.
**Edit rule actions / examples** adds typed built-in requests, supported brain
delegates and example rules without executing them. Both child dialogs update
the parent draft; outer Apply creates the scene edit. Earlier matching rules
take priority, so an Always rule can hide later examples.

Component schema Apply/Delete first reviews affected live instances, scene
prefabs, default/type changes and possible data loss. A changed schema or usage
requires a fresh review. Supported migrations preserve exact Undo/Redo
identities; affected persisted project prefab files and invalid carried values
reject before mutation. Python-owned component types show their owner and
source rather than exposing a generated-schema editor.

Launching without a target offers **Welcome** after any recovery review. Choose
**Create world** for dimensions, seed and an empty or moving-agent template,
**Try example** for runnable agents, or **Open project** / **Recent projects**.
File → New scene uses the same creation form and retains the current project.
Open scene, Open project and Save As use file/folder pickers; **File → Enter a
path** provides an explicit typed fallback, including `~/` paths.

**File → Project browser** lists scenes, prefabs, schemas and plugins by type.
Open selected scene uses the shared Save/Discard/Cancel and draft review.
Other entries show their paths and purpose; browsing Python never executes it.
Refresh preserves the selected file and current work. The compact status shows
project/scene identity, dirty state and the last successful manual save; hover
for full paths. Failed saves, Cancel and autosave do not replace that timestamp.
Save As outside the current project becomes a standalone scene after success.

Scenes use relative plugin directories and omit redundant absolute plugin-file
metadata. Move the project with its plugin directory to retain those links.
Older scenes still load; saved plugin file paths are never executed. Opening
scenes/projects executes their trusted Python prerequisites. If Save changes the
inputs being opened, the editor validates again against the completed save;
plugin setup may run during both preparations. External Python effects cannot
be rolled back.

Preview and Paused prevent scene authoring. Use **Stop / Restore** before saving:
it restores the pre-play edit state and discards simulated changes. The current
snapshot preserves supported cached policies and their runtime state; uncopyable
general resources retain their documented rewind limitations. Brain kind/params
edits now invalidate stale behavior lazily, and undo/redo preserves captured
policy state. Scene files save configuration rather than running policy caches;
see the [policy-cache contract](plans/editor-v2/policy-cache-contract.md).

System stage/frequency edits use scene Undo/Redo and persist as versioned source
overrides. Compatible plugin reload retains them; a changed default for an edited
property, changed owner or missing overridden system rejects reload. The next-pass
preview uses committed values and explains system/module/frequency gates.

**Edit selected plugin source** opens a separate text buffer for a loaded regular
Python file directly in the current project's `plugins/` directory. Typing changes
no disk file or running code. **Check syntax** compiles without executing; **Save
source** (or Ctrl+S in that buffer) atomically replaces that file after validation.
External edits require review of the captured disk version before replacing it
or adopting it. Source Save has no scene Undo and does not mark scene edits saved.
The buffer shows separate baseline, disk and applied-code identities. Reload is
the explicit action that executes trusted saved Python; saving never activates
it. Old-document buffers remain available read-only for copying or discarding.
**Create custom system** previews a unique project plugin template and opens the
created file in a retained buffer. **Reload** reviews exact saved source before
activation. With unsaved text, choose **Save and Reload**, **Reload reviewed saved
disk** while retaining the buffer, or Cancel. First activation executes only the
selected file. Component replacement or removal of systems explains any cleared
incompatible scene history.

Scene/project saves now journal all affected scene, layer, schema and metadata
files and recover an interrupted commit before loading. Edit-only recovery
captures run after two quiet seconds and never mark the scene clean or overwrite
manual saves. Status reports pending, available or failed recovery. Bundles live
in `recovery/` beside the Qt settings file. Startup and **File → Recovery
captures** offer Restore, Keep for later and Dismiss. Restore validates a detached
candidate before replacement and marks recovered data dirty. It requires matching
Python prerequisites and explicit approval before executing them. Retention keeps
the latest valid capture, including untitled work; successful manual saves clean
up only their matching recovery history. Recovery
captures omit running policy state and require external Python definitions;
[format and coverage details](plans/editor-v2/recovery-format.md) describe the limits.
The foundation verification snapshot passed 12 X11 workflow checks; its full suite passed 1,864
tests with no skips. The [verification record](plans/editor-v2/native-verification.json)
and [window captures](docs/artifacts/editor-v2-native.png) preserve the evidence.
The EV2-024–033 batch passed **1,925 tests with no skips**, including **14 native
workflow checks**; its [separate verification record](plans/editor-v2/trust-verification.json)
preserves that batch's source hashes and coverage limits. The EV2-037
[reliability gate](plans/editor-v2/reliability-verification.json) passed **1,965
tests and 18 native checks**. The EV2-034–043
[verification record](plans/editor-v2/workspace-verification.json) records the
earlier workspace batch. The EV2-048
[workspace phase gate](plans/editor-v2/workspace-phase-verification.json) passed
**2,097 tests without skips**, including real create/picker/save/move/reopen
workflows. The [EV2-044–053 batch record](plans/editor-v2/authoring-batch-verification.json)
preserves that dated suite and seven supplemental native painting checks. The
[EV2-063 authoring phase gate](plans/editor-v2/authoring-phase-verification.json)
passed **2,640 tests without skips**, including **50 native Qt workflow groups**
overall and 17 new direct-authoring groups. See the inspected
[group movement](docs/artifacts/editor-v2-group-translation-preview.png),
[prefab batch](docs/artifacts/editor-v2-prefab-batch-ghost.png) and
[terrain generation](docs/artifacts/editor-v2-generation-noise.png) captures.
The [EV2-064–073 inspector batch](plans/editor-v2/inspector-batch-verification.json)
passed **3,056 tests, zero skips, in 269.77s**, with **57 native Qt workflow groups**, including seven new physical-input groups.
The [EV2-077 inspector phase gate](plans/editor-v2/inspector-phase-verification.json)
passed **3,161 tests with zero failures/skips**, including **74 native assertion
groups across six probes**. That total includes seven repeated earlier inspector
flows. The [EV2-074–083 batch record](plans/editor-v2/systems-batch-verification.json)
records the subsequent system/source checks and their limits. The batch passed
**3,362 tests, zero failures/skips, in 410.01s**. Inspected
[schedule](docs/artifacts/editor-v2-system-schedule.png) and
[source-buffer](docs/artifacts/editor-v2-source-buffer.png) layouts are offscreen
Qt captures. The [EV2-087 system-authoring gate](plans/editor-v2/system-authoring-phase-verification.json)
passed **3,534 tests, zero failures/skips, in 483.06s**, including 88 native
assertion groups across seven probes. Fourteen new groups cover physical source
authoring/activation, schedule edits, observed execution and saved-scene reopening.
The total includes seven repeated earlier inspector assertions.
The [EV2-084–093 batch](plans/editor-v2/authoring-scale-batch-verification.json)
passed **3,693 tests, zero failures/skips, in 607.66s**, with 102 native assertion groups across nine
fresh reports. These include the same seven accessibility groups at DPR 1 and
emulated uniform DPR 1.5. Qt and external private-bus AT-SPI objects are observed;
screen-reader usability and physical mixed/dual-monitor configurations remain
NOT RUN. The [interaction baseline](plans/editor-v2/interaction-baseline.md)
retains pre-hierarchy timings and source rather than claiming an unmeasured speedup.
The final [EV2-099 regression gate](plans/editor-v2/release-regression-verification.json)
passed **3,702 tests, zero failures/skips, in 624.51s**. Fresh isolated core,
desktop and retained Dear PyGui wheel installs passed; a separate actual-xcb
lifetime stress run passed four checks. The [release handoff](plans/editor-v2/release-handoff.md)
links the new audits, measured no-change performance decision and native captures.
Physical dual-monitor,
mixed-DPI and other-platform behavior are not established by single-screen or
offscreen checks. See the [desktop developer documentation](docs/developer-guide.md#optional-native-desktop-application)
for lifecycle and scope details.

## Optional editor window

This section describes the existing Dear PyGui frontend and its recorded checks.

Install the optional dependency, then launch from the repository root on a
desktop with a working display and OpenGL context:

```bash
.venv/bin/python -m pip install -e '.[editor]'
.venv/bin/python -m simworld.editor examples/projects/demo_project --size 1600x900 --font-size 15
```

The installed console command opens the same editor:

```bash
.venv/bin/simworld-editor examples/projects/demo_project
```

The optional target is a project directory or a scene/world file. Omit it for a
new session. --size accepts positive WIDTHxHEIGHT dimensions; the native window
has a 900×560 minimum. --font-size accepts a positive finite number. Use --help
to inspect the arguments. A script can also provide its own session:

```bash
.venv/bin/python - <<'PY'
from simworld.editor import EditorSession
from simworld.editor.gui_dpg import EditorApp

session = EditorSession()
session.open_project("examples/projects/demo_project")
EditorApp(session).run()
PY
```

EditorApp is an explicit optional import. Importing the engine or
`simworld.editor` remains usable without Dear PyGui. The current window supports
Play/Pause/Stop/Step, speed, undo/redo, hierarchy selection and entity actions,
terrain/brush settings, numeric layer fills, overlays and view toggles. Its property
tabs edit entity fields/components, world definitions/settings/scheduling and
prefabs through undoable commands. File menus provide text-path scene/project
operations, recent scenes, optional layer sidecars and Save/Discard/Cancel
confirmation. Component schemas and plugin reload/create actions have their own
dialogs. The hierarchy caps visible rows at 400 and supports filtering and rename.
Closing the window releases its native context and subscriptions; start a new
process to open another editor window because this Dear PyGui version can crash
when recreating its context in the same process.

In the viewport, left click/drag uses Select, Paint or Spawn; Shift+click toggles
an entity's selection. Middle drag or Space+left drag pans, the wheel zooms at
the cursor, and F fits the world. Q/B/P choose the corresponding tools while
the pointer is over the viewport. A drag or stroke stays captured until its
button is released, including a release outside the image. Painting, spawning
and other world edits require edit mode; Stop restores the pre-play state.

F5 plays/pauses, Shift+F5 stops, and F10 steps once. Ctrl+S saves; Ctrl+Z and
Ctrl+Y undo/redo. Help → Keyboard shortcuts lists the full mapping. Focused
text/value controls keep their editing keys, including Delete and Ctrl shortcuts;
F5/F10 still control simulation. Modal dialogs suppress application shortcuts.
The console replays existing logs, filters by minimum severity, colors levels,
keeps at most 400 visible lines and offers Clear/Auto-scroll. Status displays
the scene/dirty state, population, hovered cell/terrain, camera zoom and an
estimate of toolkit frames per second.

File dialogs use typed paths; there is no Browse picker. File → Quit
checks unsaved changes; the native window close button bypasses that confirmation
and its dirty-close behavior has not been acceptance-tested.

Real-window subprocess checks have verified startup/cleanup, fixed layout,
texture upload and resizing, idle redraw suppression, the toolbar/hierarchy/
palette callbacks, inspector/world/prefab edits, File/schema/plugin dialogs and
help menus, and a 65-frame demo run whose programmatic Play/Stop restores
the exact edit state. Additional controlled-sensor checks exercise frame-spanning
pointer capture and typing/modal shortcut guards; console checks cover replay,
filtering, line bounds and status. Both launch commands opened a native window
for five frames. These checks invoke callbacks or controlled input sensors;
the separate [capture harness](examples/editor_capture.py) uses real xdotool
input under Xvfb. Its [generated result](out/editor-capture/editor_verification.txt)
records **29/29 PASS**, including inspector numeric typing, text-focus protection,
menu/schema navigation and visible failed-Open errors. The six application
screenshots were inspected. The Phase 9 suite passed **1,806 tests with no skips**.
Both runs used Dear PyGui 2.3.1 with Linux software OpenGL. Other inspector
widgets, several file/schema/plugin menu paths, prefab spawning and Shift
multi-selection remain unverified through physical input. Other platforms,
hardware OpenGL and high-DPI layouts remain unverified. See the [GUI developer documentation](docs/developer-guide.md#optional-dear-pygui-application)
for ownership, frame order and exact verification limits.

The final fresh-environment suite passed **1,834 tests with no skips**, and its
real-input capture passed **29/29 checks**. Fresh core-only and all-extras editable
installs passed. See the [final verification report](out/final_verification.md)
for exact commands, performance comparisons, retained artifacts and known limits.
That report is the original 194-step snapshot: it records the then-existing
Brain cache gap and absolute plugin options.file path. The later
[policy-cache contract](plans/editor-v2/policy-cache-contract.md) fixes stale
behavior after Brain configuration edits and defines runtime-state restoration;
the old report's test counts and limits are historical evidence, not a new run.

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
| Editor commands and projects | Validated undo/redo, transactions, schemas, snapshots/logs, scenes/sidecars/recents and ordered project/plugin/prefab workflows |
| Editor view models | Camera transforms, entity picking/drag commands, RGBA terrain/entity/overlay rendering and detached inspector command rows |
| Editor sessions | History/dirty tokens, selection, entity/world/schema edits, continuous strokes, pointer routing, reversible play, bounded advancement, scene/project I/O and plugin reload |
| Editor window | Optional Dear PyGui lifecycle/layout, fitted viewport and throttled refresh; simulation/history, hierarchy, brush/layer/overlay, inspector/world/prefab, scene/project/schema dialogs, plugin/help menus, pointer/keyboard tools, filtered console/status and launch commands |
| Independent desktop editors | Optional Qt frontend with five OS windows sharing one session/history/clock; instance/type/system/world forms, detached drafts, scene save review and per-window layout preferences; native verification tracked separately |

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
| [Task list](tasks/README.md) | Record new work, request implementation by task ID, and review completion checks |
| [Developer reference PDF](docs/simworld-developer-reference.pdf) | Dated printable engine/editor snapshot and public interface catalog; current desktop changes are in the developer guide; [sources and rebuild instructions](docs/reference/README.md) |
| [Desktop user guide](docs/desktop-guide.md) | Independent windows, instance/type editing, shared Undo, source Save/Reload, Preview/Restore, drafts and recovery |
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
  editor/         Headless commands, models and sessions; optional Dear PyGui and Qt frontends
tests/            Fixtures, behavior checks and executable README examples
examples/         Ecosystem/toxin/config demos, editor demo project, JSON recipe and optional pygame viewer
benchmarks/       Repeatable demo, walkers and fields timing CLI
docs/             Developer guide, contracts and milestone artifacts
plans/            Sequential implementation steps and progress evidence
tasks/            New task requests, statuses and per-task verification records
BLUEPRINT.md      Specification for the intended complete project
pyproject.toml    Package metadata, dependencies, extras and pytest configuration
```

The core runtime uses stdlib and NumPy. It must remain independent of the editor,
Dear PyGui, PySide6 and pygame. Packaging declares `test`, `editor`, `desktop` and `viewer` extras;
the recorded environment contains the test dependencies and pygame 2.6.1 for
the optional viewer check. Dear PyGui 2.3.1 was installed separately for the
Linux real-window and physical-input checks. Cross-platform GUI support remains
unverified; the capture result lists the remaining physical-input gaps.

## Development workflow

New work can be tracked in [tasks/README.md](tasks/README.md). Ask to add a task
to record it, then ask to implement its ID when ready. Each task is verified
before it is marked Done; completed task files remain available for reference.

All 194 numbered implementation steps are complete. See the [final verification report](out/final_verification.md) for commands, results, measured performance and known limitations.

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
