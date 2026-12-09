# simworld developer guide

This guide explains how the current engine works and how to extend it. It covers
package version **0.1.0**, with implementation **Steps 001–194 complete** and
**Editor v2 EV2-001–100 complete**, as of **7 December 2026**.
The step number matters: the package version alone does not
identify which parts of the blueprint have been built. Phases 0–10 have passed
their verification gates; the [ECS contracts](ecs-contracts.md) and
[grid contracts](grid-contracts.md) record behavior and integration requirements
for later phases. The optional native desktop frontend is subsequent Editor v2
work; its [progress log](../plans/editor-v2/progress.md) records implementation and
verification separately from those original engine/DPG results.
The [desktop user guide](desktop-guide.md) covers current tasks and contains
three independently runnable model examples. The dated PDF remains the
[earlier documented snapshot](reference/README.md), not the current desktop manual.

You can create entities, attach data, query that data, define reusable templates,
register systems, schedule their execution, and queue structural changes. The
engine exposes `World.step()` and `World.run()` to execute systems, apply queued
commands between systems, and advance the simulation clock.
Each world also owns an event queue and handler registrations. Event emission
queues payloads; dispatch at each stage boundary calls handlers and then applies
their queued commands. World.emit, World.on and World.register expose these
services directly. Actions describe requested changes and are processed in the
act stage with validation and success-only energy costs. Brain components store
policy configuration and a lazy runtime cache; automatic decisions run in the
decide stage. All six built-ins provide optional fields, movement, energy,
reproduction and ageing. A* and bounded path caches automatically synchronize
with terrain changes. See the [behavior guide](behavior-guide.md) and
[pathfinding guide](pathfinding-guide.md) for these APIs.

Start with the walkthrough, then follow the sections on the parts you want to
understand. Each Python code block is a complete example that can run in a fresh
Python process with this package installed. Optional window launch commands are
shown separately as shell commands and require the corresponding `editor` or
`desktop` extra and a display.

## Contents

- [Setup and a complete walkthrough](#setup-and-a-complete-walkthrough)
- [Architecture and source map](#architecture-and-source-map)
- [Components and their metadata](#components-and-their-metadata)
- [Registries and component serialization](#registries-and-component-serialization)
- [Entity identity and allocation](#entity-identity-and-allocation)
- [Typed grid allocation](#typed-grid-allocation)
- [Terrain identities](#terrain-identities)
- [World grid APIs](#world-grid-apis)
- [Spatial indexing](#spatial-indexing)
- [Seeded value noise](#seeded-value-noise)
- [Procedural terrain painting](#procedural-terrain-painting)
- [Sampling spawn positions](#sampling-spawn-positions)
- [Headless RGB and ASCII rendering](#headless-rgb-and-ascii-rendering)
- [PNG encoding and saving](#png-encoding-and-saving)
- [World state and ownership](#world-state-and-ownership)
- [Entity and component operations](#entity-and-component-operations)
- [Queries and iteration](#queries-and-iteration)
- [Names and prefabs](#names-and-prefabs)
- [System registration](#system-registration)
- [Queued events and handler registration](#queued-events-and-handler-registration)
- [Action and brain development](#action-and-brain-development)
- [Extension modules](#extension-modules)
- [Life cycles and inheritance](#life-cycles-and-inheritance)
- [Grid pathfinding](#grid-pathfinding)
- [Definition helpers for loading worlds](#definition-helpers-for-loading-worlds)
- [Loading plugin source files](#loading-plugin-source-files)
- [Scheduler execution](#scheduler-execution)
- [Deferred commands](#deferred-commands)
- [Errors and debugging](#errors-and-debugging)
- [Testing and extending the engine](#testing-and-extending-the-engine)
- [Headless editor foundations](#headless-editor-foundations)
- [Scene and project persistence](#scene-and-project-persistence)
- [Viewport coordinates, picking and rendering](#viewport-coordinates-picking-and-rendering)
- [Inspector models and command rows](#inspector-models-and-command-rows)
- [Editor sessions and editing workflows](#editor-sessions-and-editing-workflows)
- [Optional Dear PyGui application](#optional-dear-pygui-application)
- [Optional native desktop application](#optional-native-desktop-application)
- [Browsing the entity hierarchy](#browsing-the-entity-hierarchy)
- [Native keyboard editing](#native-keyboard-editing)
- [Desktop appearance and readable layouts](#desktop-appearance-and-readable-layouts)
- [Native scaling and accessibility evidence](#native-scaling-and-accessibility-evidence)
- [Rule actions, migration review and source conflicts](#rule-actions-migration-review-and-source-conflicts)
- [Editing a system schedule](#editing-a-system-schedule)
- [Actual execution and profiling](#actual-execution-and-profiling)
- [Drafting and saving project Python](#drafting-and-saving-project-python)
- [Creating and activating project systems](#creating-and-activating-project-systems)
- [Python patterns used in this code](#python-patterns-used-in-this-code)
- [Current implementation boundary](#current-implementation-boundary)

## Setup and a complete walkthrough

The package declares Python 3.10 or newer and NumPy. The pinned development
requirements require Python 3.12 or newer because NumPy 2.5.4 requires it. The
recorded environment uses Python 3.12.3, NumPy 2.5.4, and pytest 9.2.0. Using a
Python 3.12+ interpreter, prepare a new environment from the repository root with:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
```

The requirements include an editable installation. Editing a Python file under
`simworld/` therefore changes what the environment imports without reinstalling
the package. If `.venv` already exists, use its interpreter directly.

Here is a small simulation using only implemented features:

```python
from simworld import Appearance, Position, World, component, prop, system

@component(category="example")
class Velocity:
    x: float = prop(1.0, tooltip="Horizontal distance per unit of time.")
    y: float = 0.0

world = World(width=20, height=20, seed=42, dt=0.5)
walker = world.spawn(Position(2, 3), Velocity(4, 0), name="walker")

@system(stage="act", reads=("Velocity",), writes=("Position",))
def move(world):
    for entity, position, velocity in world.query(Position, Velocity):
        position.x += velocity.x * world.dt
        position.y += velocity.y * world.dt
        if not world.has(entity, Appearance):
            world.commands.add(entity, Appearance(size=2))

world.register(move)
world.step()

# The system changes fields and its queued addition is applied before it finishes
# its scheduled turn. The clock advances after the whole pass succeeds.
assert world.get(walker, Position).x == 4
assert world.get(walker, Appearance).size == 2
assert world.commands.apply() == 0
assert world.tick == 1 and world.time == 0.5
```

`walker` is an integer identifying an entity. `Position` and `Velocity` instances
hold that entity's data. `move` supplies behavior. The world stores the data and
the scheduler calls the behavior. The command buffer delays the addition of a
component until `apply()`.

Use `world.run(steps)` for repeated steps. Direct `world.scheduler.run_step()`
executes and flushes commands at the current tick, while leaving time and tick
unchanged. World.step owns clock advancement.

## Architecture and source map

ECS means **entity, component, system**. An entity provides identity, a component
provides data, and a system provides behavior that operates on matching entities.
For example, an entity with Position and Velocity can be moved by a movement
system. Another entity may have Position and Appearance without any Velocity.
There is no requirement to define one large class containing every possible
property and behavior of a simulated object.

The ownership relationships are:

```text
Process
  COMPONENTS registry: names -> class definitions and field metadata
  BRAINS and BRAIN_FUNCTIONS: policy classes and named decision functions
  MODULES: extension definitions
  active registration stack: temporary destinations for system/event/action decorators

World
  settings and resources
  allocator: live slots and generations
  component stores: component name -> entity id -> component instance
  entity names and prefab templates
  layers, terrain definitions and spatial bucket membership
  scheduler: system definitions and execution order
  command buffer: pending mutations and callbacks
  event bus: queued payloads, handler registrations and bounded FIFO dispatch
  action system: definitions, queued requests and execution counters
  modules: loaded options, enablement and descriptions
```

Component definitions are shared across worlds through the global registry.
Entity data, names, prefabs, scheduled system definitions, pending commands,
event queues, handler registrations and action services belong to each world.
Policy definitions are global; instantiated policy caches belong to individual
Brain components. This distinction
explains why registering a component makes its type available everywhere while
spawning an entity affects one world.

| Source | Responsibility |
| --- | --- |
| [simworld/__init__.py](../simworld/__init__.py) | Convenient public imports |
| [simworld/errors.py](../simworld/errors.py) | Exception types and helpful lookup diagnostics |
| [simworld/registry.py](../simworld/registry.py) | Named registries, component decorators, field metadata, component serialization, active registration contexts |
| [simworld/terrain.py](../simworld/terrain.py) | Terrain records, validated registration, lazy grid creation and per-cell cost/passability/property lookup tables |
| [simworld/layers.py](../simworld/layers.py) | Typed NumPy grid allocation, layer metadata and named layer storage |
| [simworld/spatial.py](../simworld/spatial.py) | Standalone spatial buckets, membership synchronization and deterministic radius searches |
| [simworld/worldgen.py](../simworld/worldgen.py) | Seeded value noise, terrain painting and bounded passable-position sampling |
| [simworld/render.py](../simworld/render.py) | RGB/ASCII composition, PNG byte encoding and frame saving |
| [simworld/config.py](../simworld/config.py) | Detached dictionary/JSON recipes, contextual validation and ordered world construction |
| [simworld/serialization.py](../simworld/serialization.py) | V1 world data, exact array payloads and JSON/gzip persistence |
| [simworld/plugin.py](../simworld/plugin.py) | Active-world definition helpers used by plugin source |
| [simworld/components.py](../simworld/components.py) | Position, Appearance, and Parent data types |
| [simworld/ecs.py](../simworld/ecs.py) | Entity ids, slot allocation, allocator undo/serialization, command buffer |
| [simworld/world.py](../simworld/world.py) | World state, grids, spatial lifecycle/nearby queries, entities, prefabs, registration, action/event helpers and energy/death helpers |
| [simworld/systems.py](../simworld/systems.py) | System metadata, decorator, and scheduler |
| [simworld/actions.py](../simworld/actions.py) | Action requests, registration, validation/cost/execution, movement and resource/attack handlers |
| [simworld/brains.py](../simworld/brains.py) | Brain configuration/caches, random walk, field seeking, callable adapters and compiled declarative rules |
| [simworld/modules/base.py](../simworld/modules/base.py) | Module definitions, registration/resolution and per-world state records |
| [simworld/modules/terrain.py](../simworld/modules/terrain.py) | Opt-in terrain definitions and allocation |
| [simworld/modules/movement.py](../simworld/modules/movement.py) | Mover component and terrain dependency |
| [simworld/modules/resources.py](../simworld/modules/resources.py) | Scheduled decay, regrowth, stable diffusion and clamping |
| [simworld/modules/metabolism.py](../simworld/modules/metabolism.py) | Energy/Metabolism, food conversion, basal use and attack effects |
| [simworld/modules/ageing.py](../simworld/modules/ageing.py) | Age accumulation and lifespan deaths |
| [simworld/modules/reproduction.py](../simworld/modules/reproduction.py) | Reproduction/Genome, eligibility, population caps, independent offspring and automatic requests |
| [simworld/pathfinding.py](../simworld/pathfinding.py) | Grid costs, deterministic A*, statistics and bounded route/failure caching |
| [simworld/events.py](../simworld/events.py) | Event payloads, handler metadata/context registration, FIFO emission and bounded dispatch |
| [examples/demo_water_mud.py](../examples/demo_water_mud.py) | Ecosystem builder, measured metrics and headless PNG CLI |
| [examples/plugin_demo.py](../examples/plugin_demo.py) | Toxin plugin loading, victim populations and measured survivor CLI |
| [examples/config_demo.py](../examples/config_demo.py) | Data-only JSON recipe runner with optional final PNG |
| [examples/viewer_pygame.py](../examples/viewer_pygame.py) | Optional live display over the public renderer; graphics imports stay local |
| [benchmarks/bench.py](../benchmarks/bench.py) | Fresh seeded benchmark repeats, warmup exclusion, medians and optional profiles |
| [simworld/editor/fields.py](../simworld/editor/fields.py) | Headless widget descriptions and shared value validation |
| [simworld/editor/state.py](../simworld/editor/state.py) | Detached world fingerprints, component-store ordering and in-place play snapshots |
| [simworld/editor/commands.py](../simworld/editor/commands.py) | Command protocol, undo history, merging, transactions and restoration primitives |
| [simworld/editor/hierarchy.py](../simworld/editor/hierarchy.py) | Parent/child maps, cycle-safe traversals, filtered trees and unique names |
| [simworld/editor/commands_world.py](../simworld/editor/commands_world.py) | Brushes, grid/terrain/settings/schedule/prefab commands |
| [simworld/editor/schema.py](../simworld/editor/schema.py) | Validated user schemas, generated classes, persistence and migration commands |
| [simworld/editor/log.py](../simworld/editor/log.py) | Bounded structured diagnostics and subscribers |
| [simworld/editor/scenes.py](../simworld/editor/scenes.py) | Versioned scenes, migrations, schemas/plugins, layer sidecars, gzip/journaled saves and recent paths |
| [simworld/editor/project.py](../simworld/editor/project.py) | Project metadata, ordered schema/plugin/scene loading, prefab files and plugin updates |
| [simworld/editor/viewport.py](../simworld/editor/viewport.py) | Camera transforms, picking, drag commands and RGBA terrain/entity/overlay rendering |
| [simworld/editor/inspector.py](../simworld/editor/inspector.py) | Detached entity/world/prefab panel models and validated command factories |
| [simworld/editor/session.py](../simworld/editor/session.py) | History, selection, painting/input, reversible simulation, scene/project workflows and reload |
| [simworld/editor/gui_model.py](../simworld/editor/gui_model.py) | Pure value adapters, layout, panel invalidation, hierarchy rows and frame/resize gates |
| [simworld/editor/gui_dpg.py](../simworld/editor/gui_dpg.py) | Optional Dear PyGui lifecycle, texture/frame loop, controls/dialogs, pointer/keyboard routing, console/status and launch parsing |
| [simworld/editor/gui_panels.py](../simworld/editor/gui_panels.py) | Native inspector/world/prefab views, focused-input synchronization and component schema dialog |
| [simworld/editor/desktop.py](../simworld/editor/desktop.py) | GUI-independent desktop controller, batched notifications, target epochs and separate native launcher |
| [simworld/editor/desktop_model.py](../simworld/editor/desktop_model.py) | Headless value parsing, action availability and conservative schema migration preflight |
| [simworld/editor/gui_qt.py](../simworld/editor/gui_qt.py) | Optional Qt desktop windows, shared viewport/input, detached drafts, document decisions and layout preferences |
| [simworld/editor/hierarchy_model.py](../simworld/editor/hierarchy_model.py) | Complete immutable hierarchy/filter/context/collapse model with full generational IDs |
| [simworld/editor/hierarchy_window.py](../simworld/editor/hierarchy_window.py) | Pure bounded row ranges over that complete model |
| [simworld/editor/gui_keyboard.py](../simworld/editor/gui_keyboard.py) | Optional Qt field Enter/Escape, explicit dialog defaults and focus paths |
| [simworld/editor/help_content.py](../simworld/editor/help_content.py) | Headless explanations of editor fields, formats, units, defaults, choices and button effects |
| [simworld/editor/gui_help.py](../simworld/editor/gui_help.py) | Qt tooltips, escaped F1/Shift+F1 help, table-cell help and accessible descriptions |
| [simworld/editor/gui_appearance.py](../simworld/editor/gui_appearance.py) | Optional Qt theme/font preferences, staged dialog and shared application ownership |
| [simworld/editor/gui_layout.py](../simworld/editor/gui_layout.py) | Retained scrollable content and focused-input visibility after layout |
| [simworld/editor/system_templates.py](../simworld/editor/system_templates.py) | Reviewed, no-overwrite project plugin creation and publication receipts |
| [simworld/editor/source_activation.py](../simworld/editor/source_activation.py) | Frozen saved-code activation reviews and fresh binding/digest validation |
| [simworld/editor/system_observations.py](../simworld/editor/system_observations.py) | Pure version-bound views of actual scheduler outcomes and timings |
| [simworld/editor/editor_actions.py](../simworld/editor/editor_actions.py) | Headless command catalog, availability reasons and action search |
| [simworld/editor/gui_action_search.py](../simworld/editor/gui_action_search.py) | Native searchable action dialog using the shared catalog |
| [simworld/editor/gui_tools.py](../simworld/editor/gui_tools.py) | Contextual tool controls and stable preview feedback |
| [simworld/editor/gui_brush.py](../simworld/editor/gui_brush.py) | Shared live brush preferences, synchronization and validation |
| [simworld/editor/painting_tools.py](../simworld/editor/painting_tools.py) | Detached brush/rectangle/line previews and scalar/vector cell sampling |
| [simworld/editor/commands_authoring.py](../simworld/editor/commands_authoring.py) | Atomic group moves, prefab batches and generated terrain Apply |
| [simworld/editor/placement_tools.py](../simworld/editor/placement_tools.py) | Pure placement/snapping calculations and metadata-only prefab ghosts |
| [simworld/editor/entity_creation.py](../simworld/editor/entity_creation.py) | Guided creation specifications, metadata reflection and validated creation |
| [simworld/editor/gui_entity_creator.py](../simworld/editor/gui_entity_creator.py) | Optional native presets/advanced component creator dialog |
| [simworld/editor/terrain_tools.py](../simworld/editor/terrain_tools.py) | Detached seeded noise/blob terrain candidates and definition freshness signatures |
| [simworld/editor/gui_terrain_generator.py](../simworld/editor/gui_terrain_generator.py) | Native explicit seeded terrain preview controls and owned preview images |
| [simworld/editor/documents.py](../simworld/editor/documents.py) | Detached scene/project/world preparation, registration isolation and explicit adoption |
| [simworld/editor/recovery.py](../simworld/editor/recovery.py) | Capture coverage, immutable storage, discovery, restore preparation and debounced scheduling |
| [simworld/editor/recovery_retention.py](../simworld/editor/recovery_retention.py) | Validated owned-generation retention and successful-save cleanup |
| [simworld/editor/gui_workspace.py](../simworld/editor/gui_workspace.py) | Welcome/recent projects and validated new-world controls |
| [simworld/editor/project_browser.py](../simworld/editor/project_browser.py) | Headless project file index without source execution |
| [simworld/editor/gui_project_browser.py](../simworld/editor/gui_project_browser.py) | Modeless project navigation through the shared document workflow |
| [simworld/editor/__main__.py](../simworld/editor/__main__.py) | Explicit optional launcher for python -m simworld.editor |
| [examples/projects/build_demo_project.py](../examples/projects/build_demo_project.py) | Reproducible headless editor demo project generator |
| [tests](../tests) | Executable behavior contracts |
| [plans](../plans/README.md) | Sequential implementation plan and progress evidence |

`simworld/modules/` contains extension definitions and all six built-ins.
`simworld/editor/` contains headless editing commands, schemas, snapshots and logs.
Scenes and projects provide file workflows. The headless viewport supplies camera,
picking and rendering services; inspector models describe editable rows. EditorSession
connects these models to history, selection, pointer tools, simulation controls
and session file operations. Pure GUI helpers describe layout and refresh needs;
the optional Dear PyGui application creates the native shell and viewport plus
simulation/history, hierarchy, palette and property controls. File/schema dialogs
and plugin/help menus are available, along with viewport pointer tools,
keyboard shortcuts, console/status content and command-line launching.
The separate Qt frontend reuses that session and renderer across independent OS
windows; see [its workflow and ownership rules](#optional-native-desktop-application).
Its acceptance is recorded separately from the existing DPG checks.
A Python module is an importable file such as simworld.ecs;
a simulation extension module is a named definition loaded into a World.

The package root exports the stable engine surface listed in
simworld.__all__: World/WorldSettings and world_from_config; component, system,
event, action, brain and module APIs; Layer, Terrain and SpatialHash; builtin
components, policies and pathfinding; render/PNG helpers and worldgen; definition
helpers, entity-id decoding, all engine errors and __version__="0.1.0".
Custom and BRAIN_FUNCTIONS remain available for compatibility.

Parent stays registered but is imported from simworld.components rather than the
root wildcard API. EntityAllocator and CommandBuffer live in simworld.ecs;
SystemDef/Scheduler in simworld.systems; LayerStore in simworld.layers;
HandlerDef/EventBus in simworld.events. Reflection, component serialization and
registration contexts remain available from simworld.registry. World-file
functions live in simworld.serialization.

## Components and their metadata

A component instance describes one aspect of an entity. The built-in types are:

| Component | Fields and defaults | Current meaning |
| --- | --- | --- |
| Position | `x=0.0`, `y=0.0` | Coordinates; no automatic movement or bounds enforcement |
| Appearance | `color=(255, 255, 255)`, `size=1` | Color and marker size used by renderers, including the editor viewport |
| Parent | `entity=0` | Raw optional parent reference; editor commands validate cycles and provide hierarchy deletion |

### What the component decorator does

`@component` runs when Python defines the class. It selects a registered name,
checks for collisions, converts an ordinary class into a dataclass with slots,
examines its fields, and registers a ComponentInfo record. It attaches the
registered name to the class as `__component_name__` and returns the class.

A dataclass supplies generated methods such as initialization, representation,
and equality. Slots give its instances declared storage locations and normally
prevent adding arbitrary new attributes. If the supplied class has its own dataclass
definition, the decorator preserves it; existing frozen or non-slotted behavior
stays in effect. A subclass that only inherits dataclass metadata is processed
so its new fields, defaults and factories are included. Frozen inheritance must
still follow Python dataclass rules; explicitly decorate such subclasses with
the appropriate options before applying @component.

Both `@component` and `@component(name="CustomName", category="example")` work.
A name already owned by a different logical class raises DuplicateNameError.
The same pair of `__module__` and `__qualname__` may register again, supporting
replacement of metadata when a class is redefined. Existing instances are not
migrated to the replacement class.

### Why prop exists

`prop()` wraps `dataclasses.field()`. It describes a field's default and carries
metadata that other tools can inspect. The instantiated component still contains
an ordinary value such as a number or list.

```python
from simworld import COMPONENTS, component, prop

@component(category="example")
class Health:
    value: float = prop(100.0, min=0, max=100, tooltip="Remaining health.")
    tags: list[str] = prop(default_factory=list)
    cache: object = prop(None, serialize=False, init=False)

first, second = Health(), Health()
first.tags.append("injured")
assert second.tags == []

info = COMPONENTS.get("Health")
assert info.cls is Health
assert info.fields[0].name == "value"
assert info.fields[0].min == 0
assert info.fields[2].serialize is False

# Metadata describes a limit; it does not enforce the limit.
first.value = -10
assert first.value == -10
```

| prop argument | Effect |
| --- | --- |
| `default` | Value used when the constructor argument is omitted |
| `default_factory` | Callable invoked to create a default value for each instance |
| `min`, `max` | Recorded range hints; no runtime clamping or validation |
| `tooltip` | Recorded explanatory text |
| `serialize` | Whether component_to_dict includes this field |
| `init` | Whether the generated constructor accepts this field |
| Extra keywords | Arbitrary metadata, such as `widget="color"` |

Use `default_factory=list` or `default_factory=dict` for mutable containers.
Passing `list` passes the function; passing `list()` creates a list immediately.
Defaults and factories cannot both be specified. Reflection also invokes a
factory once during component registration to obtain a sample default for
FieldInfo, so factories should be inexpensive and avoid external side effects.

Type annotations describe intended types; ordinary dataclasses do not enforce
them. `Position(1, 2)` retains integer values. A required field remains required
by its constructor even though its reflected FieldInfo.default is recorded as
None. That metadata value alone cannot distinguish a required field from a field
whose actual default is None.

## Registries and component serialization

A Registry is an ordered dictionary with explicit duplicate handling and useful
errors. `Registry[T]` describes the type of its stored values to type checkers;
it does not validate those values at runtime.

`register(name, item)` returns the stored item and rejects duplicates unless
`replace=True`. `get(name)` raises the configured unknown-name exception on a
miss. `unregister(name)` returns the removed item or None. `names()` returns a new
list, while `items()` exposes a live view of the dictionary. Iterating a registry
produces its names in insertion order.

COMPONENTS stores ComponentInfo records. Each record contains a name, class,
category, documentation string, and a list of FieldInfo records. FieldInfo stores
the field name, a textual type description, default, range hints, tooltip,
serialization flag, and metadata dictionary. This is reflection: the engine
examines a class so that tools can work with components without hardcoding their
individual fields.

`component_name()` resolves a registered string, class, or instance to its
registered name. Supplying an unknown string raises UnknownComponentError;
supplying an unregistered object raises NotAComponentError.

### Converting component data

```python
from simworld import Appearance
from simworld.registry import component_from_dict, component_to_dict

original = Appearance(color=(20, 40, 60), size=3)
data = component_to_dict(original)
assert data == {"color": [20, 40, 60], "size": 3}
restored = component_from_dict("Appearance", data)
assert restored == original
assert isinstance(restored.color, tuple)
assert component_from_dict("Appearance").size == 1
```

`component_to_dict()` requires a component instance; registered names and classes
are rejected with NotAComponentError. It returns field data without a component-name wrapper. It
omits fields marked `serialize=False`, converts tuples to lists, converts NumPy
scalars to native values, converts dictionary keys to strings, and recursively
handles supported containers and dataclass instances. It calls a component's
`_check_serializable()` hook first if present. Unsupported values, such as ordinary
opaque objects or NumPy arrays, raise SerializationError.

The result is data suitable for ordinary JSON workflows, not a JSON string.
Nested dataclass conversion includes their fields directly; it does not apply a
second component metadata policy to those nested objects. Non-finite floats are
not rejected here, so strict JSON interoperability may require extra validation.

`component_from_dict()` rejects unknown fields and invokes the registered class
constructor. Missing fields use constructor defaults. A list becomes a tuple
when that field's reflected default is a tuple. There is no general recursive
reconstruction of nested classes or annotation-driven type validation. Constructor
TypeError exceptions are wrapped as SerializationError.

A nonserialized field needs a suitable default if omitted data must reconstruct
successfully. An `init=False` field is not a constructor parameter; serializing
and then passing it back can fail, so runtime-only fields commonly use both
`init=False` and `serialize=False`. Input containers are not generally deep-copied
by component_from_dict; prefab construction provides its own copying boundary.

## Entity identity and allocation

An Entity is an integer, not an object containing components. Its lower 32 bits
hold the **slot index**, and its remaining higher bits hold the **generation**:

```text
entity = (generation << 32) | index
index = entity & ((1 << 32) - 1)
generation = entity >> 32
```

`INDEX_BITS` is 32. `INDEX_MASK` is `4294967295`, a binary value with its lowest
32 bits set. Masking extracts the index; shifting right extracts the generation.
Python integers are not restricted here to a fixed 64-bit storage type.

The allocator maintains three lists:

| List | Example | Purpose |
| --- | --- | --- |
| `generations` | `[1, 2, 1]` | Current generation for each allocated slot |
| `alive` | `[True, False, True]` | Whether each slot currently has a live entity |
| `free` | `[1]` | Released slot indices available for reuse |

The same index addresses corresponding entries in generations and alive. The
free list is a stack: the last released slot is reused first. New slots start
with generation 1. Releasing a slot marks it dead, increases its generation, and
pushes its index onto free.

```python
from simworld import World, entity_generation, entity_index

world = World()
old = world.spawn()
assert old == 4294967296
assert entity_index(old) == 0 and entity_generation(old) == 1

world.despawn(old)
new = world.spawn()
assert new == 8589934592
assert entity_index(new) == 0 and entity_generation(new) == 2
assert not world.is_alive(old)
assert world.is_alive(new)
```

The generation stops an old reference from silently referring to a new entity
that reused the same slot. Zero is invalid. `is_alive()` also rejects booleans,
non-integers, negative values, out-of-range slots, and mismatched generations.
The bit-decoding helpers themselves simply perform bit operations; they do not
validate liveness.

Ids are local to a world. Two worlds can produce the same integer id for unrelated
entities. Keep the world and its ids together; passing an id from another world
cannot reliably be detected by the id alone.

### Allocation undo and snapshots

EntityAllocator has low-level methods intended for later editor work.
`revive(e)` reverses the most recent compatible release, restoring the old
generation. `rollback_alloc(e)` reverses an allocation without incrementing its
generation. Both require correct last-in-first-out use; their checks are not a
complete history of every world operation.

These methods only change allocation state. They do not restore components,
names, or pending commands. Calling them directly during ordinary world mutation
can leave those structures inconsistent.

`to_dict()` copies generations, alive, and free into a dictionary. `from_dict()`
restores those lists without sharing them with the input. It assumes valid
allocator data; it is neither a full world snapshot nor an untrusted-data schema
validator.

## Typed grid allocation

A layer stores one grid of values over a rectangular area. Components describe
individual entities; a layer describes cells, such as a numeric value at every
position. Layer and LayerStore work directly through `simworld.layers`, including coordinate
reads/writes and raw NumPy indexing.
World owns a LayerStore and provides define_layer/define_field to allocate grids
with its dimensions; the World grid APIs section explains those convenience methods.

```python
import numpy as np
from simworld.layers import Layer, LayerStore

heat = Layer("heat", width=5, height=2, dtype=np.float32, default=1.5,
             min=0, max=10, color=(255, 80, 20), kind="field")
assert heat.data.shape == (2, 5)
assert heat.data.dtype == np.dtype(np.float32)
assert heat.is_float
assert heat.data[1, 4] == 1.5  # Row y=1, column x=4.

velocity = Layer("velocity", 5, 2, dtype=np.float32, default=(1, -1), shape=(2,))
assert velocity.data.shape == (2, 5, 2)
np.testing.assert_array_equal(velocity.data[0, 0], [1, -1])
layers = LayerStore(heat=heat, velocity=velocity)
assert layers["heat"] is heat
```

A scalar layer has data shape `(height, width)`. The shape option gives extra
cell dimensions: shape=(2,) stores a pair per cell, while shape=(2, 3) gives
array shape `(height, width, 2, 3)`. NumPy broadcasts the default into all cells
and applies the requested dtype through np.full. Invalid shapes, dtypes or
incompatible defaults raise NumPy's normal errors. Array allocation is independent
between layers, and numeric cells occupy separate locations in each array.

Metadata includes name, width, height, dtype, default, shape, min/max, decay_rate,
diffusion_rate, color, tooltip, kind and props. The constructor uses decay and
diffusion arguments to populate the corresponding rate attributes. Dtype is
normalized to np.dtype; shape and a supplied color are stored as tuples. Props
receives a shallow dictionary copy, so its top-level keys are independent while
nested mutable values may remain shared. The default attribute retains the
supplied value; numeric grid data is allocated separately. is_float tests whether
the dtype is a real floating-point type; integer and boolean layers return False.

Initial allocation does not clamp or evolve the array. Cell set now uses the
configured min/max on float layers, as do add, fill and explicit clamp.
Bounded arithmetic, masked diffusion and exponential decay are implemented.
Field evolution is explicit: call diffuse/decay yourself until field-update
systems are introduced in the modules phase.

### Reading and writing cells

Coordinate APIs take `(x, y)` and floor each coordinate to a cell index. Cell
(i, j) covers positions `[i, i+1)` by `[j, j+1)`. A slightly negative coordinate
therefore lies outside the grid; it does not truncate to zero or wrap around.
`in_bounds(x, y)` tests the half-open world bounds, from zero up to width/height.

```python
from simworld import OutOfBoundsError, Position
from simworld.layers import Layer

food = Layer("food", width=5, height=2, min=0, max=10)
food.set(4.8, 1.3, 20)          # Floors to x=4, y=1, then clamps to 10.
assert food.get(4, 1) == 10
food.set(Position(2.5, 0.1), 3)
assert food.get((2, 0)) == 3
assert food.in_bounds(4.999, 1.999)
assert not food.in_bounds(-0.01, 0)
assert food.get(-0.01, 0, default=None) is None
try:
    food.get(5, 0)
except OutOfBoundsError:
    pass
else:
    raise AssertionError("The right edge is outside the grid.")

food[1, 4] = 20               # Raw [y, x] assignment bypasses clamping.
assert food.get(4, 1) == 20
assert food[-1, -1] == 20     # NumPy negative indexing still works here.
```

Get accepts separate coordinates, a two-item pair, or an object with x/y
attributes. Set accepts `set(x, y, value)`, `set(pair, value)` or
`set(position, value)`. It returns None. Out-of-bounds reads and writes raise
OutOfBoundsError with the layer name, cell indices and dimensions. Passing an
explicit keyword default to get returns that exact object outside the bounds,
including None or zero. It does not substitute for malformed or non-finite
coordinates: coordinate unpacking and flooring retain their normal Python errors.

Scalar get returns the stored value through NumPy's item operation, normally a
native Python number or boolean. Vector/matrix get returns the cell array as a
view; editing it changes the stored data. Float set clamps each value to any
configured lower/upper limit before assignment. Integer and boolean layers use
NumPy assignment conversion without range clamping. Neither get nor allocation
repairs values already written outside limits through raw indexing.

Brackets delegate directly to data: `layer[y, x]`, slices, trailing cell dimensions,
views, broadcasting and negative indices follow NumPy semantics. Bracket access
performs no coordinate flooring or layer-level bounds/clamp policy; invalid array
indices raise NumPy's IndexError. World-facing coordinates and raw array indexing
therefore have distinct conventions.

### Bounded arithmetic and grid summaries

Add and take operate on scalar quantities and accept the same coordinate forms
as set: `(x, y, amount)`, `(pair, amount)` or `(position, amount)`. They return
Python floats describing the actual stored change, including dtype conversion
and rounding. Vector/matrix cells raise SimWorldError before mutation; their
individual values can be changed through set or raw indexing.

Add returns a signed delta. A negative amount subtracts; a positive amount adds.
Float-layer min/max limits apply through set, so an addition can be only partly
applied. Integer and boolean layers retain NumPy conversion without those float
limits. A change too small for the storage dtype can produce a zero delta.

Take rejects negative requests with SimWorldError. It removes at most what is
available above min, or above zero when min is None. Its return value describes
what the caller actually received, rather than what it requested. Integer cells
remove whole units: fractional requests and available amounts are rounded down
to avoid exceeding the request or crossing the floor. Floating-point results
reflect the stored dtype's precision and should be compared with a tolerance.

```python
from simworld.layers import Layer

food = Layer("food", 2, 1, default=2, min=0, max=5)
assert food.take(0, 0, 10) == 2.0
assert food.take(0, 0, 10) == 0.0
assert food.add((1, 0), 10) == 3.0  # The other cell grows from 2 to its cap of 5.
assert food.add(1, 0, -10) == -5.0
assert food.total() == 0.0

food.fill(3)
assert food.total() == 6.0 and food.mean() == 3.0
food[0, 0] = 9                   # Raw writes may exceed limits.
food.clamp()
assert food.get(0, 0) == 5
assert food.total() == 8.0
```

Take enforces only its removal floor. It does not repair a cell already below
that floor, and it does not apply max to a raw value above the cap. That avoids
creating resources or removing more than requested while correcting unrelated
state. Use clamp explicitly to repair out-of-range float data.

Fill broadcasts its value into the existing array, then calls clamp. Clamp applies
configured float min/max limits in place, including vector/matrix elements;
it does nothing when there are no limits or the dtype is not floating-point.
Both preserve the array object and existing views, and return None. Fill does not
change default metadata. Total and mean reduce every array dimension, including
trailing cell dimensions, and return Python floats. They use NumPy's normal
reduction behavior, including overflow rules and empty-array warnings/results.

### Diffusion and exponential decay

`diffuse(rate, mask=None)` redistributes values between horizontal and vertical
neighbors. Each pair exchanges `(neighbor_value - value) * rate`. Both sets of
pairwise exchanges are calculated from the original data before updating the
array, so this is one simultaneous numerical step. Every addition has a matching
subtraction: mass is conserved within floating-point tolerance, and values do not
wrap around or leak through the grid border.

The rate must be between 0 and 0.25 inclusive; negative, larger or non-finite
values raise SimWorldError before mutation. This is the explicit scheme's
stability limit for four neighbors. Diffuse requires an explicit rate argument;
the diffusion_rate attribute is used by the resources update system. A
caller modeling a larger diffusion interval must split it into stable substeps;
the resources module performs this splitting for field layers.

An optional mask has shape `(height, width)` and is converted to a boolean array.
Exchange occurs only when both cells in a pair are True. False cells are unchanged,
and no quantity crosses the boundary between True and False cells. Incorrect mask
shapes raise SimWorldError before changing data. Vector/matrix fields use the same
spatial mask for every cell component, with no diffusion between components.

`decay(rate=None, dt=1.0)` multiplies every value by `exp(-rate * dt)`. When rate
is omitted, it uses decay_rate; an explicit rate overrides it for that call without
changing metadata. Rate and dt must be finite and non-negative; zero rate or zero
time leaves data unchanged. Over the same total elapsed time, one call and several
shorter calls agree within storage precision. Decay reduces quantity rather than
redistributing it.

```python
from math import log
import numpy as np
from simworld.layers import Layer

field = Layer("chemical", 3, 3, decay=log(2))
field[1, 1] = 4
field.diffuse(0.25)
np.testing.assert_array_equal(field.data, [[0, 1, 0], [1, 0, 1], [0, 1, 0]])
assert field.total() == 4.0
field.decay(dt=1)  # Its configured rate halves the quantity in one time unit.
assert field.total() == 2.0

blocked = Layer("blocked", 3, 1)
blocked[0] = [4, 0, 0]
blocked.diffuse(0.25, mask=[[True, False, True]])
np.testing.assert_array_equal(blocked.data, [[4, 0, 0]])
```

Both methods require floating-point storage and raise SimWorldError for integer
or boolean layers. They update the existing array, preserve its dtype and views,
and return None. They support trailing vector/matrix dimensions. Neither method
calls clamp: decay can reduce values below min, and later clamping may change mass
or the equality between split time intervals. Call clamp separately when the
application requires range limits. Metadata and world time are not modified, and
World.step runs them for field layers only when the resources module is loaded
and enabled. Direct Layer calls remain explicit.

### Sampling and neighborhoods

`sample(x, y)` bilinearly blends the four surrounding cell-center values. Cell
(0, 0) has its center at world position (0.5, 0.5), so sampling there returns
that cell's value. Between centers, interpolation varies continuously along x and
y. Sample clamps each coordinate to the nearest center at the grid boundary;
positions beyond the grid extend the nearest edge value rather than raising the
out-of-bounds error used by get. An empty layer raises OutOfBoundsError because
there is no value to extend.

`gradient(x, y)` returns `(gx, gy)` using unit-distance centered differences:
`gx = (sample(x+1, y) - sample(x-1, y)) / 2`, with the analogous expression for y.
This estimates how quickly values rise toward increasing x and y. Since sampling
extends edge values, the estimate becomes smaller near an edge and zero along
an axis of a constant or single-cell grid. It is an estimate using that stencil,
not a normalized direction or an exact analytic derivative of the interpolant.

```python
import numpy as np
from simworld.layers import Layer

field = Layer("slope", 3, 3)
y, x = np.indices((3, 3))
field.data[:] = 10 + 2 * x + 3 * y
assert field.sample(0.5, 0.5) == 10.0
assert field.sample(1, 1) == 12.5
assert field.gradient(1.5, 1.5) == (2.0, 3.0)
assert field.sample(-10, -10) == 10.0

patch, x0, y0 = field.window(0.5, 0.5, radius=1)
assert (x0, y0) == (0, 0)
np.testing.assert_array_equal(patch, [[10, 12], [13, 15]])
assert list(field.neighbours(0, 0, diagonal=False)) == [
    (1, 0, 12.0), (0, 1, 13.0),
]
```

Window floors its center to a cell and takes a square of radius cells on each
side, clipped to the array. The default radius is one; radius zero returns just
the center cell when it is in bounds. Radius must be an integer; negative values
raise SimWorldError. It returns `(array_view, x0, y0)`, where x0/y0 are the clipped
top-left cell indices. The returned view shares storage, retains trailing cell
dimensions and can be edited. A center outside the grid may produce a partial or
empty view; its clipped origin remains between zero and width/height. To map a
patch element back to the world, add its column to x0 and its row to y0.

Neighbours floors its center and lazily yields `(x, y, value)` triples from the
eight adjacent candidate cells, excluding the center and skipping out-of-bounds
cells. With diagonal=False it selects only the four orthogonal candidates. Order
is increasing row y, then column x. An outside center can still have in-bounds
adjacent cells. Values are read during iteration; vector-cell values are views,
as with get.

Samples are numeric blends: scalar results are Python floats, including when the
stored dtype is integer or boolean. Sampling does not change stored data or clamp
to min/max metadata. Vector/matrix samples are newly computed arrays, and gradient
returns a pair of arrays with the same cell dimensions. Single rows/columns work
by extending their only value along the missing direction.

LayerStore preserves ordinary dictionary insertion, lookup and replacement
behavior. A missing bracket lookup raises UnknownLayerError with known names and
close matches, without inserting the missing name. Like a normal dict, get returns
None or its supplied fallback for an absent name. It does not validate inserted
values or allocate layers automatically.

## Terrain identities

A terrain definition gives meaning to an integer stored in a terrain cell. For
example, id 1 might mean ground while id 5 means mud. Each Terrain record holds
name, id, move_cost (default 1.0), passable (default True), color (default gray
128, 128, 128), and an independent props dictionary. Custom properties such as
fertility belong in props. This metadata does not execute movement yet; later
movement logic divides speed by move_cost, so cost 2 means half the speed.

Import Terrain, TerrainRegistry and TERRAIN_LAYER from `simworld.terrain`.
TERRAIN_LAYER is the string "terrain". The registry keeps matching by_name and
by_id dictionaries, supports get by name or integer id, and returns names sorted
by id. Definitions are local to each registry rather than process-global.

Each World owns its terrain registry as world.terrains. TerrainRegistry can also
be used independently with an owner supplying width, height and a layers mapping.
A small owner object can exercise the registry directly:

```python
from types import SimpleNamespace
import numpy as np
from simworld.layers import LayerStore
from simworld.terrain import TERRAIN_LAYER, TerrainRegistry

owner = SimpleNamespace(width=4, height=3, layers=LayerStore())
terrains = TerrainRegistry(owner)
terrains.define("mud", 5, move_cost=2.5, color=(120, 90, 55), fertility=1.4)
terrains.define("ground", 1)
assert terrains.names() == ["ground", "mud"]
assert terrains.get("mud") is terrains.get(5)
assert terrains.id_of("ground") == 1
assert terrains.layer is None

layer = terrains.ensure_layer()
assert owner.layers[TERRAIN_LAYER] is layer
assert layer.kind == "terrain" and layer.data.dtype == np.dtype("int16")
np.testing.assert_array_equal(layer.data, np.ones((3, 4), dtype=np.int16))
layer.set(2, 1, 5)
terrains.define("mud", 5, move_cost=3, fertility=0.8)
assert terrains.ensure_layer() is layer and layer.get(2, 1) == 5
assert terrains.get("mud").props == {"fertility": 0.8}
```

Define validates before publishing either map. Names must be strings; ids must
be integers from 0 through 32767, fitting the signed int16 grid. NumPy integer
ids are normalized to Python ints; booleans and fractional ids are rejected.
Colors are three integer channels from 0 through 255, normalized to a tuple.
Movement costs must be finite, and passable terrains require a strictly positive
cost. A blocked terrain may have zero or negative finite cost because it cannot
be traversed. Invalid ids/colors/costs raise SimWorldError.

Reusing a name with a different id, or an id belonging to another name, raises
DuplicateNameError. Reusing the same name/id replaces its Terrain record in both
maps, including replacing the entire props dictionary. Existing references to the
old record retain their previous values. Missing lookups raise UnknownTerrainError
with known names and suggestions. Use define/undefine for registry mutations so
both maps stay synchronized.

`undefine(name)` removes both mappings and returns the removed record. It does
not repaint cells containing that id. Definitions alone never create a layer;
ensure_layer lazily creates a scalar int16 Layer of the owner's dimensions,
with kind="terrain" and initial/default id equal to the smallest defined id,
or zero when no definitions exist. The layer property returns None before
creation. Once a layer exists, ensure_layer returns it without replacing its data
or metadata, even after definitions change or disappear.

Terrain.to_dict produces the fields name, id, move_cost, passable, color and props.
Color is a list in that dictionary, matching the planned world-save format; props
and nested mutable metadata are copied independently. Constructing a Terrain
dataclass directly does not validate it; define is the registry's validation
boundary. Property values still need suitable types when later JSON persistence
is used.

The registry can now translate the ids in those cells into useful values:

| Method | Result |
| --- | --- |
| `at(x, y)` | The Terrain record for the cell |
| `move_cost_at(x, y)` | A Python float movement cost |
| `passable_at(x, y)` | A Python bool |
| `move_cost_grid()` | A float array of costs for all cells |
| `passable_grid(region=None)` | A fresh boolean array for all cells, or just the `(row_slice, column_slice)` region |
| `prop_grid(prop, default=0.0)` | A float array of a numeric custom property |
| `mask(names)` | A boolean array selecting a name or iterable of names |

These methods call ensure_layer, so reading can create the terrain plane if it
does not yet exist. Point lookups use Layer.get: coordinates are floored, the
arguments are `(x, y)`, and out-of-bounds coordinates raise OutOfBoundsError.
Returned grids are indexed `[y, x]` and are fresh arrays; editing a result does
not edit terrain cells or registry metadata.

A lookup table (LUT) is a short array whose index is a terrain id. If mud has id
3 and cost 2.5, move_cost_lut[3] holds 2.5. Gathering those entries for the terrain
plane converts every id into its cost without a Python loop over cells. The
registry exposes move_cost_lut and passable_lut, plus internal list equivalents
_mc and _pass. Tables extend through the largest defined id, with at least one
entry for an empty registry. Gaps use cost 1 and passability True.

Undefined ids can remain in cells after undefine. At raises UnknownTerrainError
for them because no record exists. Cost and passability lookups instead use 1.0
and True, including for ids beyond the tables. Negative ids written through raw
array access receive the same fallback rather than wrapping to the last table
entry. Property grids use their supplied default for undefined ids and for
defined terrains lacking that property. Named masks raise UnknownTerrainError
for unknown requested names; an empty selection produces all False.

```python
from types import SimpleNamespace
import numpy as np
from simworld.layers import LayerStore
from simworld.terrain import TerrainRegistry
from simworld.errors import UnknownTerrainError

owner = SimpleNamespace(width=4, height=1, layers=LayerStore())
terrains = TerrainRegistry(owner)
terrains.define("ground", 1, fertility=0.5)
terrains.define("mud", 3, move_cost=2.5, fertility=1.5)
terrains.define("rock", 5, move_cost=0, passable=False)
terrains.ensure_layer().data[:] = [[1, 3, 5, 99]]

np.testing.assert_array_equal(terrains.move_cost_grid(), [[1, 2.5, 0, 1]])
np.testing.assert_array_equal(terrains.passable_grid(), [[True, True, False, True]])
np.testing.assert_array_equal(terrains.prop_grid("fertility"), [[0.5, 1.5, 0, 0]])
np.testing.assert_array_equal(terrains.mask(["ground", "mud"]), [[True, True, False, False]])
assert terrains.at(1.8, 0.2).name == "mud"

terrains.define("mud", 3, move_cost=3, fertility=2)
assert terrains.prop_grid("fertility")[0, 1] == 2
terrains.undefine("mud")
assert terrains.move_cost_at(1, 0) == 1.0
try:
    terrains.at(1, 0)
except UnknownTerrainError:
    pass
else:
    raise AssertionError("Removed terrain must have no record")
```

Prop_grid caches a property LUT per `(property, default)`, rather than caching
the entire cell grid. Each call gathers from current cell ids, so direct cell
edits and layer replacement appear on the next call. It converts property
values to floats; nonnumeric metadata, such as char="#", can still be stored
but cannot be requested as a numeric grid. Conversion failure does not cache a
partially built table.

Every successful define or undefine calls _rebuild. This rebuilds cost/passability
tables, clears all property LUTs and then calls the owner's _paths_changed hook
if present. Failed definition validation, identity conflicts and missing-name
removal leave tables and caches intact and send no notification. Use define to
change metadata: directly mutating records, props or exposed maps/tables bypasses
this refresh. The underscore members are implementation details.

World supplies _paths_changed and the terrain mutation wrappers described below.
Standalone owners can omit that hook. The registry still creates its terrain
plane lazily; constructing a World allocates no terrain grid.

## World grid APIs

Each World starts with an empty `layers` LayerStore and a TerrainRegistry bound
to that world as `terrains`. Their definitions and arrays belong to that world.
A world without simulation modules can use these services immediately.

`define_layer(name, dtype=float, default=0, *, shape=(), min=None, max=None,
decay=0.0, diffusion=0.0, color=None, tooltip="", kind="layer", replace=False,
**props)` creates a Layer using world.width and world.height, stores it in
world.layers and returns it. Options retain their Layer meanings: shape describes
the trailing cell dimensions, while props stores extra metadata. Dtype and default
are also accepted positionally.

An existing name raises DuplicateNameError unless replace=True. Replacement
allocates a new Layer and array filled from the new default; painted values are
discarded from the world's mapping. Old references still point to the old object.
The name retains its dictionary position. Allocation completes before the mapping
changes, so failed construction preserves an existing layer. This applies to both
ordinary layers and fields. During plugin reload, compatible arrays instead keep
their painted data while receiving fresh metadata; see the [plugin guide](plugin-guide.md#keeping-live-data).

`define_field(name, *, initial=0.0, min=0.0, max=None, decay=0.0, diffusion=0.0,
regrow=0.0, regrow_by=None, diffuse_on=None, color=None, tooltip="",
replace=False, **props)` creates a float layer with kind="field". Initial supplies
the allocation default. Regrow, regrow_by and diffuse_on are retained in props,
along with application metadata. Diffusion may exceed 0.25 here because it is an
update-rate setting; explicit Layer.diffuse calls still enforce their per-call
stability limit.

Field definitions validate these prerequisites before allocating or replacing:

- Nonzero regrow requires max to be supplied; max=0 is a supplied maximum.
- A supplied regrow_by must name a property on at least one defined terrain,
  including when regrow is zero. A property with value zero counts as present.

Missing prerequisites raise ConfigError. Define terrains before defining fields
that reference their properties. This checks property presence, not numeric type;
prop_grid performs numeric conversion when used. Diffuse_on is stored for the
field-update system and its terrain names are resolved when a mask is used.

Field construction retains the initial value even if it exceeds min/max, matching
Layer allocation. Call clamp explicitly if needed. Setting decay/diffusion/regrowth
metadata does not schedule updates: world.step leaves these arrays unchanged
unless a registered system edits them. Load resources to schedule those updates.

```python
import numpy as np
from simworld import World

world = World(4, 3)
world.define_terrain("ground", 1, fertility=0.5)
world.define_terrain("mud", 3, move_cost=2.5, fertility=1.5)
world.fill_terrain("ground")
world.set_terrain(2.8, 1.2, "mud")
assert world.terrain_at(2, 1).name == "mud"

heat = world.define_layer("heat", np.float32, 1.5)
food = world.define_field("food", initial=2, max=10, regrow=0.2,
                          regrow_by="fertility", diffuse_on=["ground", "mud"])
assert heat.data.shape == food.data.shape == (3, 4)
assert food.kind == "field" and food.props["regrow_by"] == "fertility"
np.testing.assert_array_equal(world.terrains.prop_grid("fertility"),
                              [[0.5, 0.5, 0.5, 0.5], [0.5, 0.5, 1.5, 0.5],
                               [0.5, 0.5, 0.5, 0.5]])
world.step()
assert food.get(2, 1) == 2.0  # Stored rates do not yet install an update system.
replacement = world.define_layer("heat", default=0, replace=True)
assert replacement is not heat and heat.get(0, 0) == 1.5
```

World.define_terrain has the registry's definition signature and returns its
Terrain record. Definition alone does not allocate or repaint the terrain plane.
Terrain_at returns a record at `(x, y)`. Set_terrain paints one floored cell and
fill_terrain paints the whole plane; both resolve the terrain name before creating
the layer and return None. Unknown names raise UnknownTerrainError. Set_terrain
preserves Layer's OutOfBoundsError for outside coordinates. Undefinition is
available through world.terrains.undefine(name).

Successful set/fill calls, definition changes and explicit creation/replacement
of the named terrain layer invoke world._paths_changed after the change. Failed
validation or painting sends no notification. The hook calls invalidate_paths
to clear all existing finders for this world immediately, including custom
instances. It does not create an unused service. Repainting the same value still
sends a notification. Direct array writes bypass the hook and are detected on
the first path request in the next tick. Replacing the terrain layer object is
detected on the next request even within the same tick.

Layer, Terrain and SpatialHash are exported from simworld as direct aliases of
their defining-module classes. World methods return those same real objects.

## Spatial indexing

A spatial index answers “which entities are close to this point?” Components
remain the source of their actual coordinates. SpatialHash stores only bucket
membership, grouping entities by location so a radius query can skip distant
buckets. Import it from `simworld.spatial`; every World owns an instance as
world.spatial, configured from the constructor's cell_size.

`SpatialHash(cell_size=8.0)` divides the coordinate plane into squares. A position
maps to `(int(x // cell_size), int(y // cell_size))`. With size 4, x=3.9 is in
column 0, x=4 is in column 1, and x=-0.1 is in column -1. Buckets cover the whole
plane, including negative coordinates, independently of any World's bounds.
Construction requires a finite, strictly positive size and otherwise raises
ValueError. Cell size controls search granularity; it does not change positions
or the units of query distances.

Two internal maps maintain membership: _cells maps bucket coordinates to sets of
entity ids, and _where maps each entity to its bucket. Position objects remain
in the caller's mapping. The index assumes the caller supplies suitable entity
keys and finite numeric coordinates; it does not check allocator liveness.

| Method | Behavior |
| --- | --- |
| `insert(e, x, y)` | Insert or relocate an entity; the same bucket is a no-op |
| `remove(e)` | Remove membership; missing ids are harmless; empty buckets disappear |
| `clear()` | Empty both maps, retaining cell_size |
| `sync(positions)` | Reconcile all memberships with an entity-to-Position mapping |
| `query(x, y, radius, positions)` | Return a fresh sorted list of `(distance, entity)` pairs |

Sync expects the complete Position mapping, rather than only changed entities.
It inserts new entities, relocates bucket crossings and removes every indexed
entity absent from that mapping. Removal works even if another entity was added
at the same time and the mapping length stayed unchanged.

Query visits the buckets overlapping the radius's bounding box, then uses current
Position values to calculate squared Euclidean distance. It includes points on
the circle boundary and rejects box corners outside the circle. Radius zero
selects exact matches. Negative or non-finite radii raise ValueError.

Results sort by distance, then numeric entity id. This final sort makes the output
deterministic despite bucket sets having arbitrary iteration order. The query
does not exclude the center entity or filter components; World.nearby provides
those conveniences.

```python
from simworld import Position, World
from simworld.spatial import SpatialHash

world = World(20, 20)
center = world.spawn(Position(2, 3))
edge = world.spawn(Position(5, 7))
world.spawn(Position(18, 18))
positions = {entity: position for entity, position in world.query(Position)}
spatial = SpatialHash(cell_size=4)
spatial.sync(positions)
assert spatial.query(2, 3, 5, positions) == [(0.0, center), (5.0, edge)]

positions[edge].x, positions[edge].y = 12, 3
assert spatial.query(12, 3, 0, positions) == []  # Still indexed in its old bucket.
spatial.sync(positions)
assert spatial.query(12, 3, 0, positions) == [(0.0, edge)]

world.remove(center, Position)
positions = {entity: position for entity, position in world.query(Position)}
spatial.sync(positions)
assert spatial.query(2, 3, 0, positions) == []
```

Queries read current coordinates in visited buckets. Movement inside the same
bucket therefore appears immediately, while a bucket crossing can miss a result
until insert or sync updates membership. An indexed id missing from the supplied
mapping is skipped safely; query does not remove that stale membership. Use sync
to clean it up. A mapping assembled from World.query contains component references
but does not automatically gain or lose keys when World entities change.

Each index owns independent maps. If cell_size is changed directly, use a positive
finite value, clear the index and sync again to rebuild every membership.

### Spatial queries through World

`world.nearby(pos, radius, *, with_=(), exclude=None, distances=False)` uses the
World's actual Position store, so callers do not need to construct a mapping.
Pos can be a coordinate pair, an object with x/y attributes, or a Python integer
entity id. Entity-id queries use that entity's Position and always exclude the
source entity. Point/object queries can include every entity at that location.
An explicit exclude removes one additional entity id.

The default result is a list of entity ids. With distances=True it returns
`(distance, entity)` pairs, retaining SpatialHash's distance/id ordering and
inclusive circle boundary. With_ is an iterable of component classes, registered
names or instances; every requested component must be present. Unknown component
filters raise UnknownComponentError even when the spatial result is empty.

An entity-id center must be live and have Position: otherwise get raises
StaleEntityError or MissingComponentError respectively. Bool ids are rejected
through the allocator's checks. Radius validation comes from SpatialHash.

```python
from simworld import Appearance, Position, World

world = World(cell_size=4)
observer = world.spawn(Position(2, 3))
target = world.spawn(Position(5, 7), Appearance())
world.spawn(Position(18, 18))

assert world.nearby(observer, 5) == [target]
assert world.nearby(Position(2, 3), 5) == [observer, target]
assert world.nearby((2, 3), 5, with_=(Appearance,), distances=True) == [(5.0, target)]
assert world.nearby(observer, 5, exclude=target) == []

world.get(target, Position).x, world.get(target, Position).y = 12, 3
assert world.nearby((12, 3), 0) == []
world.sync_spatial()
assert world.nearby((12, 3), 0) == [target]
world.remove(target, Position)
assert world.nearby((12, 3), 0) == []
```

Spawn/spawn_prefab insert Position membership immediately. Add inserts or
relocates it when attaching/replacing Position, remove discards it when removing
Position, and despawn removes membership before releasing the entity id. Deferred
spawns join the index when their components attach during commands.apply; queued
add/remove/despawn operations use the same World lifecycle methods. A reserved
id with no attached Position is absent from radius results. Validation failures
for component registration leave existing membership unchanged.

`world.sync_spatial()` reconciles the whole Position store and returns None.
Nearby does not sync implicitly. After direct coordinate mutation, call sync
before queries that need the new bucket membership. Within-bucket changes are
already visible because queries read the stored Position objects.

Every World installs two enabled spatial synchronization systems: spatial_sync
at sense/order -100 and spatial_sync_late at late/order 100, both tagged
module="core". They refresh
membership for sense behavior and after normal update/late behavior. The numeric
priorities still apply: a sense system at -101 runs before the first sync, and a
late system at 101 runs after the last one. A later coordinate edit can therefore
require explicit synchronization. Systems can be disabled through the normal
enable/disable API, and profiling includes their execution and command flushes.
The other two core systems are brain_system at decide/order 0, which submits
policy decisions, and action_system at act/order 0, which processes requests.

## Seeded value noise

Value noise creates a grid of numbers with broad variations and smaller details.
It is a building block for procedural maps: a later operation can classify low
values as water and high values as land. The function itself returns numbers and
does not paint terrain or modify layers.

Import `value_noise` from `simworld.worldgen`. Its signature is
`value_noise(rng, height, width, scale=32.0, octaves=4, persistence=0.5)`.
It returns a fresh float64 NumPy array indexed `[y, x]`, with shape
`(height, width)` and values in `[0, 1]`.

| Argument | Meaning |
| --- | --- |
| rng | Explicit generator, normally world.rng or np.random.default_rng(seed) |
| height, width | Output rows and columns; nonnegative integers |
| scale | Initial spacing between random lattice points, in grid cells |
| octaves | Positive integer number of detail layers to combine |
| persistence | Nonnegative multiplier for each successive octave's amplitude |

For each octave, the function draws a rectangular lattice through rng.random.
It interpolates each output position between four surrounding lattice values,
first across x and then across y. Each successive octave halves the spacing,
down to a minimum of one cell, and receives weight persistence times the previous
one. Scale below one is treated as one to avoid generating unused subpixel grids.
At persistence=0, only the first octave affects the result; the function still
draws a lattice for each requested octave. Values greater than one emphasize
finer octaves; accumulation rescales the running sum to keep amplitudes finite.

After combining octaves, it subtracts the minimum and divides by the resulting
span. Nonconstant outputs therefore have minimum zero and maximum one. Constant
outputs become all zero, including a 1x1 result. Empty grids retain their requested
shape and consume no randomness. Validation occurs before any draw: negative
dimensions, nonpositive octaves, nonfinite/nonpositive scale and nonfinite/negative
persistence raise ValueError; fractional dimensions/octaves raise TypeError.

```python
import numpy as np
from simworld import World
from simworld.worldgen import value_noise

world = World(13, 7, seed=73)
noise = value_noise(world.rng, world.height, world.width, scale=4, octaves=3)
repeat = value_noise(np.random.default_rng(73), 7, 13, scale=4, octaves=3)
np.testing.assert_array_equal(noise, repeat)
assert noise.shape == (7, 13)
assert noise.min() == 0 and noise.max() == 1
assert world.layers == {}  # Generation returns data; it does not install a layer.
```

No generator is created inside this module and importing it performs no random
draws. Using world.rng advances that world's random sequence, so reproducibility
requires the same parameters, call order and compatible NumPy environment.
The blueprint leaves sampling placement/normalization details unspecified; the
implementation samples at output integer coordinates divided by octave spacing
and uses the final min/max normalization above. Terrain bands and blob painting
use it as described below; random_positions samples spawn locations on that terrain.

## Procedural terrain painting

Two helpers in `simworld.worldgen` paint defined terrain ids into the World's
terrain plane. Both use world.rng, keep an existing layer and its array/metadata,
and notify world._paths_changed after a painting operation. Property grids read
current cell ids, so they reflect these edits without a definition rebuild.

`terrain_from_noise(world, bands, scale=40.0, octaves=4)` generates value noise,
paints the whole terrain plane and returns the noise array. Bands is a nonempty
sequence of `(terrain_name, upper_threshold)` pairs. Each cell receives the first
band in the supplied order whose threshold is at least its noise value. Exact
thresholds, including zero, are included. A cell matching no band receives the
last band's terrain, even when its noise is above the final threshold.

Normally bands have increasing thresholds, such as water through 0.3, mud through
0.5 and ground through 1.0. The helper preserves the supplied order rather than
sorting; an earlier broad band can shadow later bands. All names resolve before
generation, and thresholds must be finite. They need not span [0,1] because the
last-band fallback covers unmatched cells. Invalid bands raise ValueError, or
UnknownTerrainError for missing names, before RNG consumption or painting.
Noise parameter validation is inherited from value_noise.

An existing terrain plane is completely overwritten; a missing plane is created
lazily. This includes empty and single-cell grids. A single-cell noise value is
zero and therefore matches the first band with a nonnegative threshold. The
helper calls the path-change hook once after the array assignment, then returns
the generated noise as a separate float array.

`paint_blobs(world, terrain, count, radius=(5, 15))` overlays ellipses on existing
terrain and returns None. Terrain accepts a registered name or integer id. For
each blob, world.rng.uniform draws the center x within [0,width), center y within
[0,height), then independent horizontal and vertical radii from the supplied
radius interval. Count is a nonnegative integer. Radius must contain two finite
bounds satisfying `0 < low <= high`; equal bounds give fixed radii.

The ellipse test uses cell centers `(x+0.5, y+0.5)` and includes its boundary:
`((x+0.5-cx)/rx)**2 + ((y+0.5-cy)/ry)**2 <= 1`. Only matching cells change.
Ellipses at world edges are clipped without wrapping. A very small ellipse may
hit no cell centers; it still consumes its four draws. The batch sends one
path-change notification after all blobs, including when it painted identical
values. Invalid arguments fail before allocation/draws. Zero count or a zero-size
world is a no-op after validation: no layer allocation, draws or notification.

```python
import numpy as np
from simworld import World
from simworld.worldgen import terrain_from_noise, paint_blobs

world = World(20, 12, seed=73)
world.define_terrain("water", 0, move_cost=4)
world.define_terrain("mud", 1, move_cost=2)
world.define_terrain("ground", 2, fertility=1)
noise = terrain_from_noise(world, [("water", 0.3), ("ground", 1.0)], scale=5)
assert noise.shape == (12, 20)
assert set(np.unique(world.layers["terrain"].data)) <= {0, 2}
paint_blobs(world, "mud", count=4, radius=(1, 3))
assert set(np.unique(world.layers["terrain"].data)) <= {0, 1, 2}
assert 1 in world.layers["terrain"].data
```

Repeating the same calls with equal seeds and parameters reproduces the noise,
terrain ids and subsequent RNG state. Each positive blob on a nonempty grid uses
four uniform draws in the order above. Terrain/Position data and the spatial
index remain separate: painting terrain changes cell metadata used by future
movement/pathfinding behavior; it does not move entities.

## Sampling spawn positions

`random_positions(world, n, *, passable_only=True, area=None)` in
simworld.worldgen returns a list of n `(x, y)` pairs. Both coordinates are Python
floats, suitable for Position and later serialization. The helper uses world.rng;
each candidate draws x and then y uniformly in the chosen rectangle. Count must
be a nonnegative integer; NumPy integers are supported. Zero returns an empty
list immediately, without inspecting area, allocating layers or drawing values.

Area defaults to `(0, 0, world.width, world.height)`. An explicit area is
`(x_min, y_min, x_max, y_max)`, with lower bounds included and upper bounds excluded.
Bounds must be finite, increasing and entirely inside the world; invalid bounds
raise ValueError before randomness or terrain allocation. Positive requests in
an empty world also fail this validation. This explicit rectangle convention
resolves a detail left unspecified by the blueprint.

Passable_only defaults to True. Each in-bounds candidate is accepted only if
world.terrains.passable_at reports True. This read can lazily allocate the
default terrain plane, using the smallest defined terrain id or zero with no
definitions. Undefined cell ids follow the registry's passable=True fallback.
Set passable_only=False to sample without terrain queries or allocation.
An unlikely draw rounded to an upper bound is rejected before terrain lookup,
so every returned point is strictly inside the requested half-open rectangle.

The request shares a budget of `1000 * max(n, 1)` candidate pairs. Accepted and
rejected candidates both count. If too few positions are found after that many
attempts, RuntimeError reports the requested count, attempts and accepted count.
The RNG retains all consumed draws and the partial list is not returned. This
keeps fully blocked or nearly blocked regions from looping indefinitely.

```python
from simworld import Position, World
from simworld.worldgen import random_positions

world = World(8, 4, seed=73)
world.define_terrain("ground", 1)
world.define_terrain("rock", 3, passable=False)
world.fill_terrain("ground")
world.set_terrain(2, 1, "rock")
positions = random_positions(world, 5, area=(1.0, 0.5, 6.0, 3.5))
assert len(positions) == 5
for x, y in positions:
    assert type(x) is float and type(y) is float
    assert 1.0 <= x < 6.0 and 0.5 <= y < 3.5
    assert world.terrains.passable_at(x, y)
    world.spawn(Position(x, y))
assert world.count(Position) == 5
```

Sampling returns locations; spawn creates the entities as shown above. Sampling
allows repeated locations and cells and does not reserve space or avoid existing
entities. It preserves existing terrain data. Equal seeds and identical terrain,
parameters and prior RNG calls reproduce both the positions and subsequent RNG
state. Occupancy avoidance and spacing constraints are application behavior.

## Headless RGB and ASCII rendering

Import render_rgb and render_ascii from `simworld.render`. They render the current
World using NumPy and ordinary Python, without a window or optional graphics
library. They do not advance time, draw randomness, allocate missing terrain or
modify grid/component data. RGB output is a new array; changing it does not edit
the World. PNG helpers save these pixels as described below.

`render_rgb(world, *, fields=None, scale=1, entities=True, entity_color=None,
field_alpha=0.6)` returns uint8 data with shape `(height*scale, width*scale, 3)`.
The last axis is red, green, blue. It composes in this order:

1. Terrain colors: ids index a color lookup table. Missing terrain planes and
   undefined ids, including negative raw ids, use dark gray `(40,40,40)`.
2. Colored scalar field layers: every kind="field" layer with color metadata is
   blended over the current image. Other layers are ignored.
3. Visible Position entities: each covers one cell using an entity callback,
   Appearance.color, or white `(255,255,255)` if Appearance is absent.
4. Channels are clipped to [0,255], converted to uint8 by truncation, and each
   cell is repeated scale times along both axes.

For a field, alpha is `clip(value / (layer.max or layer.data.max()), 0, 1)`
multiplied by field_alpha. The blend is `old*(1-alpha) + color*alpha`. A zero
denominator or empty grid is transparent, avoiding division by zero. A zero
metadata max falls back to the data maximum. Field metadata minima do not affect
normalization. Colored vector/matrix fields raise ValueError because this engine
view expects scalar overlays; the editor viewport has its own rendering.

Fields=None selects layers in their insertion order, so later overlays appear
on top. An explicit iterable of layer names selects and orders the overlays;
a single name string is supported and an empty iterable hides all fields.
Explicit names still require colored field layers to contribute; missing names
raise UnknownLayerError. Scale must be a positive integer and field_alpha finite
in [0,1], otherwise TypeError/ValueError reports invalid arguments.

Entity coordinates are floored into cells; outside entities are skipped. An
entity_color callback receives `(world, entity)` and overrides Appearance colors.
It runs only for visible entities while entities=True. Position-store insertion
order determines overlap: the last entity drawn at a cell wins. Markers occupy
exactly scale-by-scale pixels, independent of Appearance.size. Entities=False
hides them. Rendering reads current Positions directly and requires no spatial
sync after manual movement.

`render_ascii(world, max_width=100, entities=True)` returns a newline-separated
string without a trailing newline. Defined terrain uses the first character of
its nonempty char property, otherwise the first letter of its name (case
preserved). An empty name falls back to "?". Missing terrain planes use ".";
undefined ids use "?". Entities appear as "o" over the terrain.

Max_width is a positive integer. The renderer samples terrain every
`ceil(world.width / max_width)` cells along both axes, with minimum stride one,
keeping the output width within the limit and preserving square-cell proportions.
Each visible entity marks its corresponding output bin even if its original cell
was not sampled. Fields are represented only by RGB overlays. A world with either
dimension zero produces an empty ASCII string and a correctly shaped empty RGB
array.

```python
import numpy as np
from simworld import Appearance, Position, World
from simworld.render import render_rgb, render_ascii

world = World(3, 2)
world.define_terrain("ground", 1, color=(80, 120, 60), char=".")
world.define_terrain("water", 2, color=(20, 60, 140), char="~")
world.fill_terrain("ground")
world.set_terrain(2, 0, "water")
world.define_field("food", max=10, color=(200, 180, 40)).set(0, 1, 5)
world.spawn(Position(1.2, 1.2), Appearance(color=(250, 240, 120)))

rgb = render_rgb(world, scale=2)
assert rgb.shape == (4, 6, 3) and rgb.dtype == np.uint8
assert rgb[0, 4].tolist() == [20, 60, 140]
assert rgb[2, 2].tolist() == [250, 240, 120]
assert render_ascii(world) == "..~\n.o."
```

These fallback, downsampling and scalar-overlay rules resolve details left terse
in §5.19. The headless engine renderer is separate from the editor
viewport. Root exports are consolidated in the later public-API delivery work;
the module imports above are available now.

## PNG encoding and saving

The PNG helpers are available from `simworld.render` and use the Python standard
library's struct, zlib and pathlib alongside the existing NumPy pixel arrays.
They do not require Pillow, pygame or Dear PyGui.

| Function | Result |
| --- | --- |
| `encode_png(rgb)` | Return PNG bytes without writing a file |
| `save_png(path, rgb)` | Encode pixels, write the file and return its Path |
| `save_frame(world, path, **render_options)` | Call render_rgb, then save_png, returning the Path |

Encode_png accepts an array with dtype uint8 and shape `(height,width,3)`.
It preserves the exact RGB bytes, including for read-only, strided, reversed and
transposed views; it does not cast float/integer types into uint8 implicitly.
Wrong shape raises ValueError and wrong dtype raises TypeError. PNG dimensions
must each be in [1,2147483647], so a zero-size RGB result from an empty World
cannot be encoded and raises ValueError.

The encoder writes the eight-byte PNG signature followed by three chunks:

- IHDR stores width/height, 8-bit depth and RGB color type 2, with standard
  compression/filter methods and no interlacing.
- IDAT contains the zlib-compressed rows. Each row starts with a zero filter
  byte, followed by that row's RGB bytes in logical left-to-right order.
- IEND marks the end with an empty payload.

Each chunk contains its big-endian payload length and a CRC32 over the type and
payload. These choices provide a simple RGB encoder without a palette, alpha,
adaptive filtering or metadata. Tests independently parse framing, verify every
CRC and decompress the scanlines to compare all pixels with the original array.

Save_png accepts a string or Path-compatible destination. It completes encoding
before opening the file, so invalid pixels do not truncate an existing target.
A valid write replaces the file contents. Parent directories must already exist;
ordinary filesystem errors propagate. Saving is not an atomic file-replacement
or recovery mechanism. The blueprint does not specify save-helper argument order
or return values; this implementation uses the signatures and Path returns above.

Save_frame forwards all render_options directly to render_rgb, including fields,
scale, entities, entity_color and field_alpha. It neither steps the simulation nor
changes RNG state. The returned Path identifies the written file, rather than
the image array or encoded bytes.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import Appearance, Position, World
from simworld.render import encode_png, render_rgb, save_frame, save_png

world = World(20, 20)
world.define_terrain("ground", 1, color=(90, 140, 70))
world.fill_terrain("ground")
world.spawn(Position(3, 5), Appearance(color=(255, 240, 120)))
rgb = render_rgb(world)
png = encode_png(rgb)
assert png.startswith(b"\x89PNG\r\n\x1a\n")
with TemporaryDirectory() as directory:
    direct = save_png(Path(directory) / "pixels.png", rgb)
    assert direct.read_bytes() == png
    frame = save_frame(world, Path(directory) / "frame.png", scale=2)
    assert frame.is_file()
assert world.tick == 0
```

This validates encoding and file output independently of a GUI. Step 042 verifies
rendered pixels after layer replacement alongside other grid integrations. The
Phase 2 image milestone passed in Step 043, including a saved and inspected
[20×20 PNG](artifacts/phase-2-grid.png). Its complete reproduction example and
coordinate/pathfinding boundaries are in the grid contracts.

## World state and ownership

World is the object that connects the engine's services. Its constructor validates
setting names, creates WorldSettings and resources, initializes empty entity
stores and name maps, owns its layer store, terrain registry and spatial index,
and creates its scheduler, command buffer, event bus and action service. The
scheduler receives the two sync systems, brain_system at decide/0 and
action_system at act/0; event
queues and handler lists start empty. Action definitions include the available
core handlers, including GoTo. Reproduce is installed by the reproduction module.

| Setting | Default | Current use |
| --- | --- | --- |
| width, height | 64, 64 | Dimensions used when allocating World layers and the terrain plane |
| seed | 0 | Initializes the world's NumPy generator |
| dt | 1.0 | Initial simulation time increment stored in resources |
| cell_size | 8.0 | Spatial bucket size; must be finite and greater than zero |
| energy_component | `"Energy"` | Component name used by energy helpers and action affordability/payment |
| default_speed | 1.0 | Movement speed when the entity has no Mover component |
| shuffle_actions | True | Use one seeded permutation for action batches with more than one request |
| extra | New empty dictionary | Application configuration |

Unknown setting names raise TypeError. The constructor does not generally check
ranges or enforce annotations. Constructor modules load in the supplied order,
after core initialization. Entries may be names, classes, instances or
(module, options_dict) pairs. SpatialHash validates cell_size during construction.

Resources hold values shared across systems: time starts at `0.0`, tick at `0`,
dt at the supplied value, rng is `np.random.default_rng(seed)`, and settings
references `world.settings`. Applications can add their own resource keys.

`world.width` and `world.height` read settings. `world.dt`, `world.time`,
`world.tick`, and `world.rng` read resources. Changing `world.settings.dt` after
construction does not update `world.resources["dt"]`; runtime code reads the
latter through `world.dt`. Similarly, changing the stored seed does not recreate
the generator. The `extra` dictionary receives a shallow copy at construction,
so nested mutable objects can remain shared with the caller.

Changing settings.width/height does not resize existing arrays. New layers use
the current dimensions; coordinated world resizing belongs to later editor work.
Changing settings.cell_size alone does not reconfigure the existing index. To
change it manually, assign a valid world.spatial.cell_size, clear that index and
call world.sync_spatial.

Use `world.rng` for simulation randomness. Repeating the same sequence of calls
with the same seed and compatible versions supports reproducible results.
The seed alone cannot compensate for changing execution order or the number of
random draws.

### How components are stored

Conceptually, `_stores` looks like this:

```text
"Position"   -> {entity_a: Position(...), entity_b: Position(...)}
"Appearance" -> {entity_a: Appearance(...)}
```

This layout groups instances by component type. A query can iterate a relevant
store instead of scanning every entity. An empty entity exists only in the
allocator until components are attached.

Spawn and add retain the exact component instances supplied by the caller.
Get and query return those same objects. Mutating `world.get(e, Position).x`
therefore changes stored data immediately. Passing the same mutable component
instance to two entities deliberately shares that object; create a fresh instance
when independent values are needed.

`components_of(e)` creates a new dictionary but its values remain references to
the original components. In contrast, `world.prefabs` returns a deep copy of its
template data. Leading underscores identify internal state; use public mutation
methods to preserve relationships between allocation, stores, and names.

## Entity and component operations

| Operation | Behavior |
| --- | --- |
| `spawn(*components, name=None)` | Validate, allocate a new entity, attach data and optional name; return id |
| `despawn(e)` | Remove all stored components and the name, then release the slot |
| `add(e, *components)` | Attach or replace component instances on an existing live entity |
| `remove(e, *components)` | Remove specified registered component types; absence is harmless |
| `get(e, component)` | Return the instance or raise a lookup-related error |
| `try_get(e, component)` | Return None for a dead entity or absent component |
| `has(e, *components)` | Test whether a live entity has every requested type |
| `components_of(e)` | Return a new name-to-instance mapping |
| `entities()` | Return live ids in allocator slot order |
| `count()` | Count all live entities, including empty and reserved ones |

Spawn creates identity; add changes the data attached to an existing identity.
Spawn/add require instances, such as `Position(2, 3)`. Lookup and removal accept
registered names, classes, or instances as type selectors.

Spawn rejects duplicate component types and duplicate names before allocating.
Add validates its full argument list before attaching anything; if the same type
appears multiple times in a valid call, the last instance wins. Remove validates
all requested type names before removing anything.

Get distinguishes a live entity missing a component (MissingComponentError) from
an invalid or stale id (StaleEntityError). It resolves the component first, so an
unknown component name can fail before entity validation. Non-integer keys are
rejected before the store lookup, even if they compare equal to a live id.
Try_get and has check
liveness first: dead ids return None or False even if the requested component is
unknown. On live entities, unknown component names still raise errors.

```python
from simworld import Appearance, Position, World

world = World()
entity = world.spawn(Position(1, 2))
world.add(entity, Appearance(size=4))
world.add(entity, Position(8, 9))  # Replace the existing Position.
assert world.get(entity, "Position") == Position(8, 9)
assert world.has(entity, Position, Appearance)
world.remove(entity, Appearance)
assert world.try_get(entity, Appearance) is None
world.remove(entity, Appearance)  # Already absent; harmless.
world.despawn(entity)
assert world.try_get(entity, Position) is None
```

## Queries and iteration

`query(Position, Appearance)` yields tuples of
`(entity_id, position_instance, appearance_instance)`. Every requested component
must be present. Tuple layout follows argument order, even when the engine chooses
a different component store as its iteration source.

`without=(Appearance,)` excludes any entity having Appearance. Multiple exclusions
exclude an entity if it has any of those types. Query requires at least one
included component. `entities()` is the way to list all live entities.

```python
from simworld import Appearance, Position, World

world = World()
first = world.spawn(Position(1, 1))
second = world.spawn(Position(2, 2), Appearance())
third = world.spawn(Position(3, 3), Appearance())

assert [e for e, p in world.query(Position, without=(Appearance,))] == [first]
assert world.count(Position, Appearance) == 2

rows = world.query(Position)  # Capture the base store now.
world.spawn(Position(4, 4))   # Not part of that captured base store.
world.despawn(third)         # Removed before its row is yielded.
assert [e for e, p in rows] == [first, second]
```

### How query chooses its work

Query resolves all requested type names, chooses the smallest included store,
and copies its `(entity, component)` pairs into a list at the time of the query
call. Equal store sizes choose the first argument. It then checks each candidate
against the other stores and the exclusions while iterating. Before yielding, it
checks that the entity still belongs to the base store.

Iteration order is the chosen store's dictionary insertion order. It is not a
sort by numeric id and may change when the smallest store changes. `entities()`
has a separate order: allocator slot order.

The copied pairs protect against dictionary-size changes during iteration, but
this is not a full state snapshot. Component objects remain mutable references.
Other stores and exclusions are consulted during iteration. Replacing a base
component after creating the query can leave the query holding the old instance;
replacing a component in another store can be observed when that row is examined.
Use deferred structural commands when code benefits from a clear mutation boundary.

With a base store of size B and K requested component types, the main work is
roughly B times K membership/value checks plus exclusions; the base snapshot also
uses memory proportional to B. This describes the algorithm, not a performance
benchmark. Query can create empty internal stores for known requested types.

`count(*components, without=...)` counts query matches. With no included component
arguments, count returns the allocator's live count and currently ignores without.
`has(e)` with no component arguments returns True for a live entity.

## Names and prefabs

### Entity names

Names are optional strings unique within a world. Empty strings are valid names;
None means unnamed. `_names` maps names to ids, while `_entity_names` maps ids back
to names. The public APIs keep both directions consistent.

`set_name(e, name)` assigns or changes a name. Passing None removes it. Assigning
the existing name is a no-op; trying to use another entity's name fails before
changing either map. `entity(name)` resolves a name or raises UnknownNameError
with known names and suggestions. `name_of(e)` returns None for an unnamed live
entity and raises for a stale id. Despawn releases the name for reuse.

### Prefab templates

A prefab is a named recipe for components. It lets several entities start with
similar values while giving each its own component data.

```python
from simworld import Appearance, Position, World

world = World()
world.define_prefab("walker", {
    Position: {"x": 1, "y": 2},
    Appearance: {"color": (20, 150, 50), "size": 2},
})

first = world.spawn_prefab("walker", entity_name="first")
second = world.spawn_prefab(
    "walker", entity_name="second",
    Position={"x": 9},
    **{"Appearance.size": 4},
)
assert world.get(first, Position) == Position(1, 2)
assert world.get(second, Position) == Position(9, 2)
assert world.get(second, Appearance).size == 4
assert world.get(first, Position) is not world.get(second, Position)

invisible = world.spawn_prefab("walker", Appearance=None)
assert not world.has(invisible, Appearance)
```

Define_prefab accepts a mapping from registered component selectors to mappings
of field values. It copies the input and constructs components to validate each
entry before publishing the template. Redefining a prefab replaces the old one
only after successful validation.

Spawning deep-copies the template, applies overrides in supplied order, constructs
the resulting components, and calls spawn. An override mapping merges fields at
the component level. A dotted key such as `"Position.x"` updates one field. A
matching component instance replaces that component after being deep-copied.
None removes a component from the recipe. An override can introduce a registered
component that was absent from the original template.

Dotted paths support `Component.field`; they do not traverse arbitrary nested
objects. Merging fields replaces supplied field values; it does not recursively
merge dictionaries inside a field. Construction and override errors occur before
ordinary prefab spawning allocates an id. Missing template names raise
UnknownPrefabError.

## System registration

A system is a callable taking a World. It can query entities, mutate component
values, use resources, and queue changes. The `@system` decorator creates a
SystemDef and attaches it to the function as `__sim_system__`. It returns the
original function, so calling that function directly remains possible.

| SystemDef field | Meaning |
| --- | --- |
| name, fn | Registered name and callable |
| stage, order | Stage membership and ordering within that stage |
| reads, writes | Descriptive tuples; no access enforcement or dependency solver |
| module | Origin tag used by module enablement gates |
| enabled | Whether execution is permitted |
| every | Tick interval; default 1 |
| doc | Stripped function documentation |
| seq | Sequence assigned on scheduler registration |
| base_stage, base_order, base_every | Effective source registration defaults for this world, after explicit add_system overrides |

Outside an active loading context, decoration alone does not place a system in a
world. `world.register(*objects)` accepts @system/@on/@action objects and
SystemDef, HandlerDef or ActionDef values, registers them, and returns the world.
When one object has multiple kinds of decorator metadata, each is registered.
Batch registration proceeds in
argument order and does not roll back earlier registrations if a later one
fails. Undecorated functions are still rejected by register.
`world.add_system(value, **overrides)` also
accepts plain functions and returns the registered SystemDef.

Add_system makes a dataclass copy before registration, so changing one world's
enabled/stage/order/every metadata does not alter another world's copy or the decorator's
original definition. The function itself remains shared; state captured by its
closure can therefore still be shared. Overrides adjust fields on the copy.
The world then records those effective stage/order/every values as its source
baselines. Editor configuration edits do not change the baselines.
The scheduler assigns seq, and an active `_current_module` supplies module origin.
Use `@world.system(...)` to decorate and register directly into a particular
world; this bound form requires parentheses and accepts the same scheduling
options as @system. It temporarily routes registration into that world even
inside another loading context, then restores the outer context.
`world.enable_system(name, enabled=True)` and `world.disable_system(name)` delegate
to the scheduler and raise UnknownSystemError for an unknown system.
Duplicate system names are rejected. Multi-object register calls are sequential,
not transactional: earlier registrations remain if a later one fails.

### Active loading contexts

```python
from simworld import World, system
from simworld.registry import active_world, loading_into

world = World()
assert active_world() is None
with loading_into(world):
    assert active_world() is world

    @system(stage="input")
    def mark_input(world):
        world.resources["input_seen"] = True

assert active_world() is None
assert world.scheduler.get("mark_input").fn is mark_input
world.scheduler.run_step()
assert world.resources["input_seen"] is True
```

`loading_into(world)` pushes the world onto a shared stack. A system decorator
checks `active_world()` and registers into the topmost world if one exists.
Nested contexts temporarily change the destination; the finally block pops the
stack even on exceptions. Exiting a failed context restores the destination but
does not undo registrations that already succeeded. The stack is process-global,
not isolated by thread or asynchronous task.

## Queued events and handler registration

An event records something that happened, such as an entity consuming food.
`Event(name, data)` holds a topic name and a payload dictionary. `event.amount`
reads the same value as `event.data["amount"]`. A missing attribute raises
AttributeError naming the event and the available fields, sorted by name; an
empty payload reports `(none)`. Repr includes the topic and payload.

The supplied dictionary is retained rather than copied. Payload keys that
collide with existing Event attributes, such as name or data, remain accessible
through event.data. Attribute lookup exposes payload values but does not validate
their types or attach meaning to a topic name.

Each World creates `world.events`, an EventBus. Its public state is:

| Member | Meaning |
| --- | --- |
| `queue` | A deque of Event objects in emission order |
| `handlers` | Topic name to ordered HandlerDef list; `"*"` is the wildcard group |
| `dispatched` | Cumulative count of events whose dispatch completed, including unhandled events |
| `emit(name, **data)` | Append a payload without invoking handlers; returns None |
| `add_handler(definition)` | Register a world-owned HandlerDef copy; returns None |
| `has_handlers(name)` | True if a specific or wildcard registration exists |
| `dispatch(max_events=100_000)` | Drain the FIFO queue, including handler emissions; return the completed event count for this call |

Emitting always queues an event, including when no handler matches. Each emit
call receives its own payload dictionary, while nested mutable values retain
their references. Registrations and queues in different worlds are independent.
An additional standalone bus can be constructed with `EventBus(world)`.

HandlerDef has fields event, fn, name="", order=0, module=None and seq=0. The
function's calling convention is `fn(world, event)`. Add_handler copies
the definition, assigns a sequence from the bus-wide registration counter and
sorts that topic's list by `(order, seq)`. Smaller priorities come first, and
ties retain registration order. Wildcard handlers have their own sorted list.
Names are descriptive; multiple registrations may use the same handler name.

The stored copy uses the world's current module origin when one is set;
otherwise it retains the definition's module tag. The source definition and
function metadata are not changed, so reusing them across worlds does not mix
their sequences or registration settings. Directly editing a stored priority
does not automatically re-sort the list; normal registration establishes order.

`@on(event, *, order=0, name=None)` leaves the function callable and adds a
HandlerDef to its `__sim_handlers__` list. Its name defaults to the function name;
an explicit empty name is preserved. Stacked decorators retain all definitions
in application order, from the innermost decorator outward. As with @system,
an active loading context registers immediately into its innermost World.
Outside a context, only metadata is attached.

```python
from simworld import Event, World, on
from simworld.registry import loading_into

world = World()
seen = []
with loading_into(world):
    @on("*")
    @on("consumed", order=-1)
    def record(world, event):
        seen.append(event.name)

world.emit("consumed", entity=12, amount=2.5)
event = world.events.queue[0]
assert isinstance(event, Event) and event.name == "consumed"
assert event.entity == 12 and event.amount == 2.5
assert world.events.has_handlers("consumed")
assert world.events.has_handlers("another_topic")  # The wildcard matches.
assert seen == []  # Emission does not execute the handler.

@on("born")
def note_birth(world, event):
    pass

world.register(note_birth)
assert world.events.handlers["born"][0].fn is note_birth
world.step()
assert seen == ["consumed", "consumed"]  # One specific and one wildcard registration.
assert world.events.dispatched == 1 and world.tick == 1
```

World.register attaches every handler definition on a function; it also accepts
HandlerDef objects directly. `@world.on(event, *, order=0)` decorates and registers
into that particular world, even inside another world's loading context, then
restores the outer context. This bound form uses the function name. Use global
@on with its name option when an explicit handler name is needed. World.emit
delegates to the bus and returns None without calling handlers immediately.

### Delivery at stage boundaries

After all eligible systems in each stage have run, the scheduler calls
world.events.dispatch and then world.commands.apply. This happens for empty and
custom stages as well. The existing command flush after each system is retained.
Consequently, later systems in the same stage see applied system commands, while
events wait until that stage ends. Handler commands become visible after the
entire dispatch, before systems in the next stage.

For each event, dispatch snapshots the matching specific handlers followed by
the wildcard handlers. Priorities sort within each group, so even a wildcard
with a very low order runs after the specific group. A literal `"*"` event visits
each wildcard registration once. Membership changes during callbacks affect the
next event, including one emitted during the current dispatch, but not the
snapshot already being delivered. Definitions themselves remain live references.

A handler can emit another event; it joins the queue behind events already
waiting. Dispatch continues until the queue empties or its budget is exhausted.
Module-tagged handlers are skipped when world.module_enabled rejects their tag.
Untagged handlers and tags without loaded state remain enabled. The gate is checked
before each callback, so earlier callbacks can change eligibility for later ones.

An event with no eligible handlers is consumed and counted too. The return value
counts completed events, rather than handler calls. The cumulative dispatched
counter is updated after each event's callbacks complete; an empty call returns
zero. Manual dispatch neither advances time nor flushes the command buffer.
When calling it directly, follow it with world.commands.apply if handlers queued
structural changes that should become visible immediately.

Events emitted by commands during the boundary flush wait for the next dispatch.
At the late boundary, this means the following step's first stage. There is no
second dispatch after that boundary's command application.

### Dispatch limits and failures

The budget is per dispatch call, with a default of 100,000 events. Exactly that
many events can finish successfully if the queue then empties. If more remain,
RuntimeError reports the limit and a possible endless re-emit; the first event
beyond the budget stays queued. A smaller nonnegative integer budget can be
passed explicitly. Zero permits an empty dispatch but raises with pending work;
negative and non-integer budgets fail before consuming anything.

Handler exceptions propagate without rollback. Earlier callbacks and completed
events keep their effects and counts. The failing event has already been popped,
its remaining callbacks are skipped, and it is not counted as completed. Later
events remain queued. A failed stage dispatch prevents its boundary command
flush; any handler commands still pending need an explicit recovery decision.
World.step restores a temporary dt and does not advance time/tick when dispatch
or the following command application fails.

## Action and brain development

The [behavior guide](behavior-guide.md) follows the implemented action and brain
APIs step by step, with runnable examples and explicit integration boundaries.
World.actions owns the action definitions. Action request classes are available
from simworld and implementation helpers from simworld.actions.

## Extension modules

Modules group optional behavior. A definition is registered globally; loading it
creates options and enablement state in one World. The core module is installed
automatically. Other worlds retain their own loaded states and options.

| API | Behavior |
| --- | --- |
| `@module(name, requires=(), description="")` | Register a setup function and preserve it as a function |
| `Module` subclass | Define name, requires, description and setup(world, **options) |
| `world.use(spec, **options)` | Resolve a name/class/instance, load dependencies, run setup once, return the World |
| `world.module_options(name)` | Return the live loaded options dictionary |
| `world.enable_module(name, enabled=True)` / `disable_module(name)` | Gate owned systems, event handlers and actions |
| `world.module_enabled(name)` | Read enablement; tags without loaded state remain enabled |

Dependencies load first and cycles raise ConfigError. Repeated use keeps the
first options and current enabled flag. Setup runs in loading_into(world), so
decorated or explicitly registered systems, handlers and actions receive the
module name. Dependencies are independent: disabling a module does not disable
its dependencies or dependents. Entity/component/layer data remains available.

Options are copied from the caller; module_options returns the world's editable
copy. Editing it does not rerun setup or change values already captured by a
closure. A system that needs live options should read module_options itself.
Module definitions and functions can be shared across worlds; keep simulation
state on the World or in a fresh setup-local closure rather than on the shared
definition instance.

```python
from simworld import World, module, system

@module("counter_example", requires=("terrain",), description="Count elapsed work.")
def setup(world, rate=1):
    world.resources["work"] = 0

    @system(stage="update")
    def count_work(world):
        rate = world.module_options("counter_example")["rate"]
        world.resources["work"] += rate * world.dt

world = World(modules=(("counter_example", {"rate": 2}),))
world.step()
assert world.resources["work"] == 2
world.module_options("counter_example")["rate"] = 3
world.step()
assert world.resources["work"] == 5
world.disable_module("counter_example")
world.step()
assert world.resources["work"] == 5
```

Setup failure removes its ModuleState and restores both loading contexts.
Already-loaded dependencies and other setup side effects remain; this API is
not a general transaction. A retry can rerun setup, so setup code should account
for its earlier side effects. Unknown names and attempts to edit an unloaded
module's options/enablement raise UnknownModuleError.

Available built-ins are listed by BUILTIN_MODULES in the stable order terrain,
resources, movement, metabolism, reproduction, ageing. Terrain declares grids;
movement and resources require terrain. The other three have no dependencies.
Resources applies decay → regrow → diffuse
→ clamp to every field layer, including fields defined by another extension.
Disabling that extension therefore does not pause field evolution; disable
resources to pause the field update system. See the behavior guide for formulas.
Loading a module once registers its systems/handlers/actions in that world;
importing the package only registers definitions and component types globally.

## Life cycles and inheritance

The core action layer reports facts and charges success-only costs. Optional
modules interpret those facts and advance entity state:

| Component | Defaults | Behavior when its module is loaded |
| --- | --- | --- |
| Energy | value=50, max=100 | Configured energy storage; additions cap at max |
| Metabolism | basal=0.1, independent diet={} | Energy use and resource-to-energy conversion |
| Age | value=0, lifespan=0 | Accumulation by dt; zero lifespan is immortal |
| Reproduction | threshold=80, cost=10, offspring_energy=30, cooldown=10, mutation_rate=0.05, spawn_radius=1, auto=True, timer=0 | Eligibility, automatic requests and offspring investment |
| Genome | independent genes={} | Values keyed by Component.field for inherited mutation |

Metabolism receives consumed during stage-boundary dispatch and adds
actual_amount × diet.get(field, 0) through World.add_energy. basal_burn runs at
update/0 and subtracts basal × dt; energy at or below zero queues starvation
death. The handlers use settings.energy_component, support an optional maximum,
and skip entities without configured energy. A diet entry cannot gain energy
from food that was requested but absent.

apply_attack receives attacked facts. It subtracts nonnegative damage and adds
actual available energy removed × positive steal to the attacker, capped at its
maximum. Fatal damage queues killed with killer metadata; already-dying targets
are ignored by later attack events. Core range rejection emits no attack fact.
Disabling metabolism pauses both its systems and its event effects.

ageing runs at update/10 and adds dt. A positive lifespan reached or exceeded
queues old_age death. Commands apply between systems, so a starvation death is
removed before ageing visits entities; World.kill also prevents duplicate death
notifications within a successful step.

Reproduction separates eligibility from affordability. Eligibility requires a
live entity with Reproduction, enough configured energy for threshold, a ready
cooldown, and room below optional max_population. The cap counts entities with
Reproduction plus pending offspring; None means unlimited and zero forbids
births. The action then checks cost + offspring_energy independently. Pending
reservations prevent multiple requests from exceeding the cap before their
deferred spawns attach components.

The successful handler deep-copies every component, including cached stateful
policies and mutable dictionaries. It initializes child energy/maximum, resets
Age.value and timer, then applies genes. Each gene draws normal(0, mutation_rate)
in dictionary order and computes value × (1 + draw), clamps to reflected field
limits, and updates both the field and copied gene. Invalid target names fail
before mutation randomness, payment or spawning. Position draws one two-value
uniform jitter even at radius zero, clamps to world bounds and retains the
proposal only when passable. A blocked proposal keeps the copied position.

```python
from simworld import Energy, Position, Reproduce, Reproduction, World

world = World(5, 5, modules=(("reproduction", {"max_population": 2}),))
parent = world.spawn(Position(2, 2), Energy(100),
                     Reproduction(cooldown=0, auto=False, spawn_radius=0))
children = []
world.on("born")(lambda w, event: children.append(event.child))
world.act(parent, Reproduce())
world.step()
child = children[0]
assert world.get_energy(parent) == 60  # Cost 10 plus child investment 30.
assert world.get_energy(child) == 30
assert world.get(child, Position) == Position(2, 2)
assert world.get(child, Reproduction).timer == 0
```

reproduction_timers at sense/0 resets pending reservations and advances timers,
including on the first tick. auto_reproduce at decide/50 submits eligible
automatic requests. The act stage rechecks eligibility against live state and
resets the parent's timer only after creating a deferred child. born carries
parent and child ids; the child is attached before act-boundary dispatch. If
metabolism/ageing are also enabled, the newborn participates in their later
update systems during that same step.

## Grid pathfinding

Import PathFinder and get_pathfinder from simworld, and astar, terrain_grids, path_cost and PathStats
from simworld.pathfinding. Cell routes use integer (x,y); arrays use [y,x]. Costs
average the endpoints and multiply by orthogonal or diagonal distance. A blocked
start may escape, goals must be passable, and diagonals cannot cross blocked
corners. A* uses a cheapest-cell-scaled heuristic and deterministic ties.

The independent Dijkstra oracle verifies 384 seeded queries plus two hand-built
cases, checking returned costs and legal steps independently. PathFinder adds
per-goal suffix reuse, LRU routes, bounded failed pairs, statistics and weak
ownership. Treat returned routes as read-only. get_pathfinder(world) returns a
shared finder from a WeakKeyDictionary; neither that service nor separately
constructed finders keep the world alive. Custom instances are tracked weakly
so they also receive terrain API notifications.

Each finder checks the tick and terrain layer identity before using its cache.
On the first request in a tick, it fingerprints the array shape and Adler-32
checksum, movement-cost/passability tables and world dimensions. An unchanged
fingerprint preserves grids and cached routes; a change clears grids, route
indexes and failed pairs. Subsequent requests in the same tick skip the checksum
unless the layer object changes or the finder is explicitly invalidated.
This makes raw array edits visible next tick. finder.invalidate() refreshes one
finder immediately; invalidate_paths(world), imported from simworld.pathfinding,
clears every existing finder for that world. Statistics remain cumulative.
World.find_path uses the shared service. GoTo actions follow cell centers and then
the exact goal; GoToBrain adds arrival tolerance, state and retry timing. The
[pathfinding guide](pathfinding-guide.md) includes runnable examples and detailed
search/cache contracts.

## Definition helpers for loading worlds

The package exports define_terrain, define_layer, define_field and define_prefab.
They accept the same arguments as the corresponding World methods and return
the same values. Import current_world from simworld.plugin to inspect the world
receiving those definitions.

These helpers use the existing loading_into context. World.use establishes that
context while module setup runs, so setup functions can define data without
passing a world to each helper:

```python
import numpy as np
from simworld import Module, Position, World
from simworld import define_field, define_layer, define_prefab, define_terrain
from simworld.plugin import current_world

class Garden(Module):
    name = "documentation_garden"

    def setup(self, world):
        assert current_world() is world
        define_terrain("land", 0, fertility=1.0)
        define_layer("heat", np.float32, 1.5)
        define_field("food", initial=1, max=3, regrow=0.02, regrow_by="fertility")
        define_prefab("walker", {"Position": {"x": 1.5, "y": 0.5}})

world = World(4, 3)
world.use(Garden)
entity = world.spawn_prefab("walker")
assert world.get(entity, Position) == Position(1.5, 0.5)
assert world.layers["food"].kind == "field"
assert world.layers["heat"].data.dtype == np.float32
```

Outside a loading context, all five helpers raise PluginError with advice to use
world.define_* methods directly. Each call resolves the current world anew.
Nested loading contexts route definitions to the innermost world and restore the
outer world on exit, including after exceptions. Context cleanup does not undo
definitions already made. World validation exceptions, such as ConfigError for
invalid field regrowth or DuplicateNameError for a layer collision, propagate
unchanged. Source-file discovery and execution are available through World.load_plugins.

## Loading plugin source files

World.load_plugins(directory) executes direct `.py` files in filename order,
skipping underscore-prefixed files, subdirectories and non-Python files. It
returns ordered module names such as ["plugin:signal"]. An empty directory returns
an empty list; a missing path or ordinary file raises PluginError with the path.
Loading a directory executes its Python code.

Each file executes in a fresh namespace named simworld_plugin_<stem>, with its
resolved __file__ available. That namespace is temporarily registered in
sys.modules so dataclasses and decorators can resolve their declaring module.
Both top-level statements and an optional setup(world) function run inside the
world's loading context and inherit the plugin's registration ownership.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import World

source = """from simworld import define_field, system

define_field("signal", initial=0, max=5)

@system(stage="update")
def add_signal(world):
    world.layers["signal"].add(0, 0, 0.25)

def setup(world):
    world.resources["plugin_ready"] = True
"""

world = World(3, 2)
with TemporaryDirectory() as directory:
    Path(directory, "signal.py").write_text(source, encoding="utf-8")
    assert world.load_plugins(directory) == ["plugin:signal"]
assert world.resources["plugin_ready"]
assert world.scheduler.get("add_signal").module == "plugin:signal"
world.step()
assert world.layers["signal"].get(0, 0) == 0.25
```

The loader compiles UTF-8 source directly and ignores cached bytecode, including
when a file's size and modification time match an old `.pyc`. An already loaded
module name is returned without running it again; loading a directory is not a
reload operation. Use world.reload_plugin("signal") or the qualified
world.reload_plugin("plugin:signal") to execute replacement source.

Previous ownership, active-world context and Python module entries are restored
on exit, including failures. A failed initial load removes its new ModuleState;
completed registrations/data are not rolled back. Execution exceptions raise PluginError with the source path and original exception
as __cause__. world.plugin_names() lists qualified names; world.plugin_dirs records
canonical absolute directories once; module descriptions use the first docstring line.
Registrations/layers/flags are world-local; component definitions remain global.
Reload backs up registration mappings before removing the plugin's systems,
handlers and actions. Success removes obsolete owned registrations; failure
restores the previous systems, handlers, actions, layers, component registry,
module state and sequence counters. It invalidates cached scheduler ordering in
either case. This transaction covers registration replacement: arbitrary
in-place changes to world data made by plugin code are outside its boundary.
Reload preserves matching module/system flags. Stage/order/every overrides
carry forward only when each overridden property keeps the same source default
and owner. A missing overridden system or changed default rejects the reload
before component migration; nonoverridden properties adopt new source defaults.
The stage list is restored in place on failure. Arbitrary in-place plugin changes
to unrelated old definitions/data retain the transaction limits above.
Compatible layers keep their arrays with new metadata;
redefined component classes receive shared live fields and new defaults.
All component constructors succeed before any store replacements are installed.
The [plugin guide](plugin-guide.md) gives a standalone example and explains the
transaction boundary in detail.

## World persistence

For new starting conditions, use [configuration recipes](config-guide.md).
They construct definitions in a fixed dependency order and differ from saves,
which capture an existing world's runtime data.

World.to_dict/from_dict and World.save/load delegate to simworld.serialization.
Saves use the fixed v1 marker, preserve layer bytes and metadata, and retain
allocator generations/free order, component-store insertion order, names,
prefabs, module/system flags, clock, supported user resources and full RNG state.
Restoration sets up definitions before data, then assigns saved RNG state and
flags. Removed terrain and layers stay removed even if module setup creates them.

Python definitions must already be registered. Components are saved by name;
Brain.policy and pending action/event/command queues are omitted. Anonymous
callable brains raise SerializationError. Saved plugin file paths never execute
implicitly. Explicit plugin directories are forwarded to World.load_plugins
before ordinary module and component restoration. Without them, already
registered component data can load but plugin behavior is not recreated.
The [persistence guide](persistence-guide.md) explains each field,
restore ordering, executable examples and format limits.

## Scheduler execution

The default stage order is:

```text
input -> sense -> decide -> act -> update -> late
```

Stage order takes precedence over numeric order. Within one stage, smaller order
values run first. Equal values use registration sequence. For example, an input
system with order 100 runs before an update system with order -100.

A new World already contains spatial_sync (sense/-100), brain_system (decide/0),
action_system (act/0) and spatial_sync_late (late/100). Each definition belongs
to that World and carries module="core". Brain decisions are queued in decide;
the action system processes them alongside requests submitted by user code.
The Scheduler class itself starts empty; constructing Scheduler(world) directly
does not install World services.

| Scheduler method | Behavior |
| --- | --- |
| `add_stage(name, after=None, before=None)` | Append a stage or insert it beside an existing stage; anchors are keyword-only |
| `add(definition, replace=False)` | Register a SystemDef; assign a fresh sequence |
| `get(name)` | Retrieve the stored definition |
| `remove(name)` | Remove a definition and invalidate ordering |
| `set_enabled(name, enabled)` | Change enabled state using bool conversion |
| `ordered()` | Return all definitions in stage/order/sequence order, including disabled ones |
| `run_step()` | Run eligible definitions and flush commands at the current tick without advancing it |

Add_stage rejects duplicate stage names, unknown anchors, and supplying both
before and after. Add rejects unknown stages and duplicate names unless explicit
replacement is requested. Replacement receives a new registration sequence.
Direct Scheduler.add stores the supplied definition itself; use World.add_system
when you want its copying behavior.

### Ordering cache and execution gates

The scheduler caches sorted lists for each stage in `_sorted`. Add, replace,
remove, and add_stage clear that cache. Direct changes to a definition's order or
stage require explicit cache invalidation. Directly editing the stages list or
systems dictionary also bypasses normal management, so prefer scheduler methods.

```python
from simworld import World

world = World()
calls = []
world.add_system(lambda w: calls.append("first"), name="first", order=1)
world.add_system(lambda w: calls.append("second"), name="second", order=2)
world.scheduler.run_step()
assert calls == ["first", "second"]

world.scheduler.get("second").order = 0
world.scheduler._sorted = None  # Required for this direct metadata edit.
world.scheduler.set_enabled("first", False)
calls.clear()
world.scheduler.run_step()
assert calls == ["second"]
```

For each ordered system, run_step checks enabled, an optional module-enabled
callback, and every. When `every > 1`, execution requires
`world.tick % every == 0`. Thus every=2 runs at ticks 0, 2, 4, and so on. The code
does not validate a positive interval; values at or below 1 bypass this gate.
Use positive integer intervals in application code.

Module gating consults world.module_enabled. Disabling a loaded module skips
its tagged systems, handlers and action execution; registrations remain present.
Tags without a loaded ModuleState remain enabled.

Ordered builds a list for the pass. Registering another system during execution
does not add it to the already-created list; removing a system likewise does not
remove its existing reference from that list. Changes to enabled can still affect
a referenced definition before its turn. Schedule structural edits between passes
when predictable membership is needed.

### Timing and failure behavior

Set `scheduler.profile = True` to accumulate execution duration in seconds under
`scheduler.timings[name]`. The timer uses perf_counter and measures the system
function and its following command-buffer application. A finally block records
duration even if the function or its command application raises. Timings
accumulate across passes and can be cleared with `scheduler.timings.clear()`.
Event dispatch, its following stage-boundary command application and manual
command application are outside those per-system timers.

A system or command-application exception propagates and stops the pass; prior
mutations are not rolled back. After each eligible system returns, run_step
applies its commands before invoking the next system. It also flushes at the end
of every stage after event dispatch, including empty stages, so pending commands
are applied even with no systems registered. Direct field edits and applied
structural changes are visible to later systems. Run_step dispatches stage events
but leaves time/tick advancement to World.step.

### World steps and run loops

`world.step(dt=None)` executes one scheduler pass. All systems in that pass see
its current tick and time; after successful completion, time increases by the
selected dt and tick increases by one. A supplied dt overrides the resource only
for that step. The prior value is restored in finally, including when a system or
command raises. A zero override is valid: the tick advances while time stays fixed.
WorldSettings.dt remains unchanged.

`world.run(steps, dt=None, callback=None)` calls step repeatedly and returns the
same World. If supplied, callback receives that world after each completed step,
with its clock advanced and the ordinary dt restored. Returning the literal False
stops the loop; other values, including None and 0, continue. Zero or negative
steps execute no passes, following Python range behavior.

```python
from simworld import Position, World

world = World(dt=0.5)
entity = world.spawn(Position())

@world.system(stage="act")
def move(w):
    w.get(entity, Position).x += w.dt

def stop_at_three(w):
    return w.tick < 3

assert world.run(10, dt=0.25, callback=stop_at_three) is world
assert world.tick == 3 and world.time == 0.75
assert world.get(entity, Position).x == 0.75
assert world.dt == world.settings.dt == 0.5
world.disable_system("move")
world.step()
assert world.tick == 4 and world.time == 1.25
assert world.get(entity, Position).x == 0.75
```

A failed scheduler pass leaves time and tick unchanged but retains earlier
mutations. It is not an atomic transaction. A callback failure happens after a
successful step, so that step's clock advancement remains and later steps do not
run. Exceptions propagate to the caller. The clock increment uses the dt selected
at entry; changing the dt resource inside a system does not change that increment,
and the original resource value is restored on exit. Nested step/run calls on the
same world are not a supported simulation pattern.

## Deferred commands

A structural change creates or deletes an entity, or changes which component types
are attached to it. The command buffer records these operations so application
code can choose when to apply them. Changing `position.x` is an immediate field
edit and needs no buffer.

| Command | What happens when queued |
| --- | --- |
| `spawn(*components, name=None)` | Reserve a live id now; queue component/name attachment; return id |
| `spawn_prefab(prefab, entity_name=None, **overrides)` | Build independent prefab components now, then reserve/queue spawn; entity_name is keyword-only |
| `despawn(e)` | Queue deletion |
| `add(e, *components)` | Queue attachment/replacement |
| `remove(e, *components)` | Queue removal |
| `defer(fn)` | Queue a callback receiving the world |
| `apply(world=None, max_rounds=100)` | Execute queued operations and return the number successfully applied, excluding stale skips |

Apply defaults to the buffer's owning world. The explicit world argument is an
integration hook; pass the same owning world. Reservations always use the owning
allocator, and applying them to another world can target unrelated matching ids.

### A reserved entity is already alive

```python
from simworld import Appearance, Position, World

world = World()
entity = world.commands.spawn(Position(5, 6), name="pending")
world.commands.add(entity, Appearance(size=2))

assert world.is_alive(entity)
assert entity in world.entities()
assert world.count() == 1
assert world.components_of(entity) == {}
assert world.name_of(entity) is None
assert list(world.query(Position)) == []

assert world.commands.apply() == 2
assert world.get(entity, Position) == Position(5, 6)
assert world.get(entity, Appearance).size == 2
assert world.entity("pending") == entity
assert world.commands.apply() == 0
```

Reservation lets subsequent commands reference the id without waiting for spawn
application. An untouched reservation has no components, so component queries do
not find it. Since it is alive, direct world operations can still affect it before
application; keeping related changes in the buffer makes the ordering explicit.

Ordinary queued spawn retains the supplied component references. Mutating those
objects before apply changes what will be attached. Queued prefab spawn instead
builds copied components immediately; later template edits do not change that
queued spawn. Prefab construction errors occur before its reservation.

Queued names are assigned at apply time and are not separately reserved. Name
conflicts are therefore discovered during application. `_finish_spawn()` checks
the id and validates the complete component/name set before attaching data.

### Queue rounds

The buffer stores operation records in `_ops`. Apply takes the current list and
replaces `_ops` with a new empty list before executing the captured operations.
Callbacks that enqueue more commands put them in the new list. The current round
finishes first, then the next list becomes the next round.

```python
from simworld import World

world = World()
seen = []

def first(world):
    seen.append("first")
    world.commands.defer(lambda w: seen.append("third"))

world.commands.defer(first)
world.commands.defer(lambda w: seen.append("second"))
assert world.commands.apply() == 3
assert seen == ["first", "second", "third"]
```

This is queue order across rounds. It is not recursive execution of the new
callback at the moment it is enqueued. A callback can queue another spawn and
then further operations on its reserved id, all for the next round.

If work keeps generating more work, apply raises RuntimeError after max_rounds.
The limit counts rounds, not individual commands. The default is 100. The next
unprocessed round remains pending when the round limit is reached.

### Exceptions and partial progress

By default, apply catches StaleEntityError for each operation, increments
`commands.skipped`, and continues to later operations and rounds. For example,
two systems may both request deletion of the same entity: the first deletion
succeeds, and the second is skipped. An old id cannot mutate a replacement entity
that reused its slot with a newer generation.

```python
from simworld import Position, World

world = World()
entity = world.spawn(Position())
world.commands.despawn(entity)
world.commands.despawn(entity)
assert world.commands.apply() == 1
assert world.commands.skipped == 1
assert not world.is_alive(entity)

# The return value counts successes in this call; skipped is cumulative.
assert world.commands.apply() == 0
assert world.commands.skipped == 1
```

Each buffer starts with `skipped=0` and `strict=False`. Skipped counts accumulate
across apply calls, including empty calls. Assign `commands.skipped = 0` when an
explicit reset is needed. Set `commands.strict = True` to re-raise the original
StaleEntityError and stop application; a strict-mode failure does not increment
skipped. Other buffers' settings and counters are independent.

```python
from simworld import StaleEntityError, World

world = World()
entity = world.spawn()
world.despawn(entity)
world.commands.strict = True
world.commands.despawn(entity)
try:
    world.commands.apply()
except StaleEntityError:
    pass
else:
    raise AssertionError("Strict mode must report the stale target.")
assert world.commands.skipped == 0
```

The same handling applies to StaleEntityError raised inside a deferred callback.
The callback's earlier side effects remain, and anything it already queued still
belongs to the next round. In default mode, that callback counts as one skipped
operation. MissingComponentError, DuplicateNameError, and other non-stale
exceptions propagate in both modes; they do not increment skipped.

Application is not transactional. Successful earlier operations remain applied.
Because the current round was detached from `_ops`, the unexecuted remainder of
that detached round is not retried after an exception. Operations already queued
into the next round remain pending. A failed spawn leaves its reservation alive;
the engine does not automatically release that id or undo earlier work.

These rules also apply to propagated exceptions from callbacks. A callback is
arbitrary code and can mutate state before it raises. Callers that catch application
errors must inspect the resulting state rather than assuming the buffer represents
a retryable transaction.

## Errors and debugging

Engine exceptions derive from SimWorldError. Several also derive from a useful
built-in category:

| Exception | Built-in category | Typical cause |
| --- | --- | --- |
| UnknownNameError and specialized subclasses | LookupError | Unregistered component, prefab, system, or missing entity name |
| StaleEntityError | LookupError | Released, invalid, or never-allocated id |
| MissingComponentError | LookupError | Live entity lacks a requested component |
| DuplicateNameError | ValueError | Conflicting entity/system name or registration |
| NotAComponentError | TypeError | An API expecting component data receives an invalid value |
| SerializationError | Exception through SimWorldError | Unsupported data or failed reconstruction |

UnknownNameError formats known names and up to three close matches. Subclasses
such as UnknownComponentError set a `kind` class attribute to change the wording.
Their short definitions reuse the base class's formatting behavior. Unknown
scheduler stages currently use UnknownSystemError with kind set to `"stage"`.
Some future subsystem errors are already defined; their existence does not imply
those subsystems are available. Ordinary TypeError, ValueError, RuntimeError, and
NotImplementedError are also used where appropriate.

When an entity is missing, first check is_alive. If it is alive, inspect
components_of and name_of. A reserved entity can be alive with no components;
check whether commands have been applied. If the id is stale, compare its index
and generation with a newly allocated id rather than treating the integer as a
permanent slot number.

When a system does not run, check that it is actually registered, that its enabled
flag is true, and that the current tick satisfies every. Inspect
`[definition.name for definition in world.scheduler.ordered()]` for order. If
ordering appears unchanged after a direct metadata edit, invalidate the cache.
If a component exists but a query excludes it, check all required types and the
without argument, then consider when the query snapshot was created.

## Testing and extending the engine

Run the existing suite from the repository root:

```bash
.venv/bin/python -m pytest tests -o addopts='' -q
```

Use a focused file when changing one subsystem:

```bash
.venv/bin/python -m pytest tests/test_commands.py -o addopts='' -q
```

| Test file | Contracts to read before changing related code |
| --- | --- |
| [test_ecs.py](../tests/test_ecs.py) | Error behavior, allocation, stale ids, undo, allocator serialization |
| [test_registry.py](../tests/test_registry.py) | Ordered registration, duplicates, lookup and removal |
| [test_components.py](../tests/test_components.py) | Component reflection, factories, redefinition and serialization |
| [test_terrain.py](../tests/test_terrain.py) | Terrain identity/validation, layer preservation, sparse/undefined-id lookups, numeric property caches, masks and invalidation notifications |
| [test_world_serialization.py](../tests/test_world_serialization.py) | V1 dictionary metadata, ordered stores, allocator/names, flags, RNG and malformed-data validation |
| [test_world_files.py](../tests/test_world_files.py) | Plain/gzip UTF-8 files, World delegates, contextual errors and preservation after encoding failures |
| [test_plugin_loading.py](../tests/test_plugin_loading.py) | Source discovery, ownership, stale-bytecode avoidance, temporary namespaces and context cleanup |
| [test_plugin_isolation.py](../tests/test_plugin_isolation.py) | Per-world registrations, global component classes, metadata and contextual load failures |
| [test_plugin_reload.py](../tests/test_plugin_reload.py) | Registration replacement, rollback, action mutation, control-flow failures and symlink identity |
| [test_plugin_reload_data.py](../tests/test_plugin_reload_data.py) | Shared fields, defaults/factories, frozen fields, staged migration failure, layer compatibility and flags/orders |
| [test_plugin_persistence.py](../tests/test_plugin_persistence.py) | Explicit directory loading, saved-path isolation, missing-class guidance and saved data/RNG restoration |
| [test_config.py](../tests/test_config.py) | Dictionary/path input, defaults, detached data, structural validation and contextual failures |
| [test_config_definitions.py](../tests/test_config_definitions.py) | Default versus empty modules, dependency order, plugin definitions, options and layer fills |
| [test_config_terrain.py](../tests/test_config_terrain.py) | Ordered terrain operations, RNG continuation, rectangle bounds/no-ops and path invalidation |
| [test_config_spawn.py](../tests/test_config_spawn.py) | Populations, pins/removal, areas/passability, copy/RNG behavior and the full example recipe |
| [test_public_api.py](../tests/test_public_api.py) | Stable exports, errors/version, fresh imports and a root-only config/render flow |
| [test_determinism.py](../tests/test_determinism.py) | Same/different seeds, full state/order/RNG, entity ids, action permutations and spatial ties |
| [test_plugin_helpers.py](../tests/test_plugin_helpers.py) | Active-world forwarding, module setup, outside-context errors and nested failure cleanup |
| [test_path_invalidation.py](../tests/test_path_invalidation.py) | Shared/custom finder lifetime, immediate API invalidation, next-tick checksums, layer replacement and complete cache refresh |
| [test_layers.py](../tests/test_layers.py) | Scalar/vector allocation, dtype/defaults, coordinate access, bounded arithmetic, reductions, interpolation/gradients, windows, diffusion/decay, terrain-masked field evolution and missing layer lookups |
| [test_core_components.py](../tests/test_core_components.py) | Built-in component defaults and metadata |
| [test_world.py](../tests/test_world.py) | Construction, lifecycle, ownership, queries and naming |
| [test_world_grid.py](../tests/test_world_grid.py) | World-owned grids, layer/field allocation and replacement, retained old views, regrowth prerequisites, terrain painting, lookup refresh after redefinition/removal and change hooks |
| [test_spatial.py](../tests/test_spatial.py) | Bucket moves/removal, Position synchronization, circle boundaries, deterministic ties and radius results against brute force |
| [test_world_spatial.py](../tests/test_world_spatial.py) | Immediate/deferred spatial lifecycle, nearby inputs/filters, sync priorities and results against full scans through scheduled edits in generated worlds |
| [test_worldgen.py](../tests/test_worldgen.py) | Seeded noise/painting, spawn-area and passability bounds, exact sampling budgets, RNG ownership, validation and notifications |
| [test_render.py](../tests/test_render.py) | RGB/ASCII composition, replacement-layer pixels, PNG framing/CRCs/decoded pixels, save-option forwarding, filesystem behavior and optional-library isolation |
| [test_prefabs.py](../tests/test_prefabs.py) | Validation, copies and override semantics |
| [test_systems.py](../tests/test_systems.py) | Registration context, ordering, cache, gating and profiling |
| [test_actions.py](../tests/test_actions.py) | Action request and execution contracts as each step becomes available |
| [test_movement_actions.py](../tests/test_movement_actions.py) | Pure movement planning, speed/cost limits, sliding, bounds, MoveTo arrival and affordability |
| [test_resource_actions.py](../tests/test_resource_actions.py) | Actual resource amounts, clamps, rejection cases and seeded consumption conflicts |
| [test_combat_actions.py](../tests/test_combat_actions.py) | Attack validation/events, configured energy and deferred single death notifications |
| [test_brains.py](../tests/test_brains.py) | Policy registration, lazy independent caches, constructor errors and callable serialization checks |
| [test_brain_execution.py](../tests/test_brain_execution.py) | Random-walk RNG budget, pure decisions and scheduled bounded movement |
| [test_seek_field.py](../tests/test_seek_field.py) | Hunger, masks, local targets, tie-breaking and fallback RNG order |
| [test_callable_brains.py](../tests/test_callable_brains.py) | Direct/named functions, execution and serializable configuration |
| [test_rule_conditions.py](../tests/test_rule_conditions.py) | Restricted condition grammar, aliases, missing data and construction errors |
| [test_rule_actions.py](../tests/test_rule_actions.py) | First-match actions, JSON parity, retained delegation and error handling |
| [test_behavior_milestone.py](../tests/test_behavior_milestone.py) | Exact Phase 3 contention outcome and RNG state |
| [test_module_definitions.py](../tests/test_module_definitions.py) | Module registration, resolution and function adaptation |
| [test_modules.py](../tests/test_modules.py) | Dependencies, options ownership, contexts, setup failure and enablement gates |
| [test_builtin_movement.py](../tests/test_builtin_movement.py) | Terrain/movement setup, Mover metadata and core movement integration |
| [test_resources_module.py](../tests/test_resources_module.py) | Field-update formulas, stable masked diffusion, clamps and module toggling |
| [test_metabolism.py](../tests/test_metabolism.py) | Actual consumed quantities, energy caps, basal use, custom energy and starvation |
| [test_attack_metabolism.py](../tests/test_attack_metabolism.py) | Damage, stealing, death causes and disabled effects |
| [test_ageing.py](../tests/test_ageing.py) | Lifespan, immortality, dt, disabling and death order |
| [test_reproduction_state.py](../tests/test_reproduction_state.py) | Threshold, cooldown, affordability and pending-cap prerequisites |
| [test_offspring.py](../tests/test_offspring.py) | Inheritance, independent policy state, mutation bounds, energy investment and placement |
| [test_builtin_modules.py](../tests/test_builtin_modules.py) | Automatic births, canonical stages/order and the complete world fixture |
| [test_path_costs.py](../tests/test_path_costs.py) | Coordinates, normalized grids and endpoint-averaged costs |
| [test_astar.py](../tests/test_astar.py) | Deterministic search, cheap terrain, corners and node limits |
| [test_path_optimality.py](../tests/test_path_optimality.py) | Independent exhaustive shortest-path oracle and route measurement |
| [test_path_cache.py](../tests/test_path_cache.py) | Suffix reuse, LRU/per-goal cleanup, bounded failures and weak ownership |
| [test_events.py](../tests/test_events.py) | Payloads/errors, FIFO delivery, specific/wildcard ordering, registration and snapshots, module gates, budgets, failures and World helpers |
| [test_commands.py](../tests/test_commands.py) | Reservations, ordered mutation, callback rounds and bounds, stale skips, strict mode and exception propagation |
| [test_run.py](../tests/test_run.py) | Bound registration, World clock/run loops, callbacks, temporary dt, stage event delivery/command visibility, event failures and profiling |
| [test_readme.py](../tests/test_readme.py) | Thirteen independent README programs and a minimum-eight guard |
| [test_plugin_save_reload.py](../tests/test_plugin_save_reload.py) | Supported post-reload continuation, flags/prefabs and explicit v1 omissions |
| [test_plugin_demo.py](../tests/test_plugin_demo.py) | Shipped toxin dose/timing, victim population and measured CLI reports |
| [test_config_demo.py](../tests/test_config_demo.py) | Default/custom JSON recipes, external cwd, output pixels and zero/invalid steps |
| [test_viewer_boundary.py](../tests/test_viewer_boundary.py) | Graphics-free imports, help, argument validation and dependency guidance |
| [test_benchmarks.py](../tests/test_benchmarks.py) | Scenario defaults/composition, fresh repeats, timing boundaries, unchanged RNG and profiles |

The clean_components fixture in [conftest.py](../tests/conftest.py) snapshots
COMPONENTS and restores registrations after a requesting test. Use it for tests
that register custom components, including tests that intentionally raise. World
instances alone do not isolate this process-global registry.

The README test runner covers the root README, not this guide. The guide's Python
examples are designed to run independently; validate them in separate processes
when editing examples so component registrations cannot contaminate other blocks.

### How the grid services work together

Step 042 adds five integration tests using worlds with `modules=()`. These worlds
run the spatial synchronization systems plus the core brain/action systems.
Without resources loaded, field evolution is explicit. The tests connect public APIs
in these scenarios:

- A field decays and diffuses across a ground mask separated by a rock barrier.
  Hand-calculated cell values check the result and mass conservation during
  diffusion. A subsequent World step leaves the field and its metadata intact.
- Replacing a field installs a fresh array and the new definition's metadata at
  the same layer name and insertion position. References and window views into
  the old layer remain usable, but changing them does not affect the replacement.
- Redefining or removing a terrain refreshes property, movement-cost and
  passability lookups without repainting stored terrain ids or changing the
  terrain layer's metadata. Reintroducing that id updates the lookups again.
- A seeded world with painted terrain and sampled entities runs three scheduled
  rounds of queued despawns, Position removals/replacements, prefab spawns and
  direct position edits. Across the initial state and those rounds, 24 filtered
  and unfiltered radius queries match an independent full scan in distances and
  ordering by distance and entity id. The terrain stays unchanged.
- Replacing terrain and field layers after warming a terrain property lookup
  changes the property grid, RGB image, ASCII map and decoded PNG pixels to the
  expected values. The retained old layers keep their original data.

Run this integration coverage with the surrounding subsystem contracts:

```bash
.venv/bin/python -m pytest tests/test_layers.py tests/test_world_grid.py tests/test_world_spatial.py tests/test_render.py -o addopts='' -q
```

These checks passed without runtime changes in Step 042. Step 043 completed the
Phase 2 gate with the accumulated suite and a saved PNG inspected at native and
enlarged sizes. The grid contracts record the coordinate convention and the
pathfinder integration completed in Steps 072–078. Actions, field scheduling
and automatic route execution are now connected.

### A practical extension workflow

For a new kind of data, define a component with a small set of fields and choose
factory defaults for mutable values. Check metadata through COMPONENTS if tools
will consume it. Add serialization coverage when the data needs to be encoded.

For behavior, write a function accepting World, query the required components,
and use world.rng for random choices. Choose a stage and order explicitly where
ordering matters. Register the function and verify it through the scheduler;
calling the function directly does not test registration or execution gates.

For structural mutation during behavior, queue commands and let the scheduler
apply them after the system returns. Test the state before and after application,
especially when later commands refer to a reserved entity. When calling a system
function directly outside the scheduler, apply commands explicitly.

For engine changes, follow the [plan execution rules](../plans/README.md): select
the next step, read its blueprint contract, write a meaningful failing test,
implement the scoped change, run relevant checks, and record evidence. Preserve
id encoding, component names/data formats, query ordering, and stage ordering
unless a deliberate contract change is requested. Do not advance a plan checkbox
just because related documentation has been written.

### Packaging files

[pyproject.toml](../pyproject.toml) declares the build backend, package metadata,
Python requirement, dependencies, optional extras, package list, entry point, and
pytest configuration. It uses TOML syntax. Its simworld-editor entry point calls
simworld.editor.gui_dpg:main; the editor extra supplies Dear PyGui. Both that
command and python -m simworld.editor enter the same launch parser.

`simworld.egg-info/` contains generated installation metadata such as PKG-INFO.
Make package metadata changes in pyproject.toml rather than editing generated
files. [requirements-dev.txt](../requirements-dev.txt) records installed development
versions; it does not lock the Python interpreter or every isolated-build dependency.

## Headless editor foundations

Steps 111–142 provide models, verification tools, entity/world commands, schemas,
play snapshots and logs. Import them from their modules or from simworld.editor.
They need no display, pygame or Dear PyGui. Importing the
engine never imports the editor. The Phase 7 headless gate passed. Steps 143–168 add scene/project persistence,
a headless viewport, inspector models and complete session workflows, described
below. The [progress log](../plans/progress.md) records the Phase 8 milestone
verification. The optional application launches through the Python API or the
two command-line entry points documented below.

The [command coverage audit](editor-command-coverage.md) maps every concrete
command to exact-state, failure, merge and no-op evidence.

### Field descriptions and validation

[fields.py](../simworld/editor/fields.py) turns a reflected FieldInfo into a widget
description; it does not construct GUI widgets. Selection follows explicit
`meta["widget"]`, choices, normalized type, then JSON for unknown types.
`normalize_type` handles classes, forward annotations, generic containers and
optional/unions, choosing the first non-None member. `register_field_widget`
maps custom types to one of the supported kinds.

| Kind | Accepted data and result |
| --- | --- |
| float | Finite real number; returns float; rejects bool |
| int / entity | Whole finite number; returns int; entity is nonnegative and large ids retain their bits |
| bool | True, False, 0 or 1; returns bool |
| text | String |
| color | Three finite channels in 0–255; Python round() then integer tuple |
| vec2 | Two finite numbers; float tuple |
| tuple | Numeric tuple; default tuple controls length and integer-item validation |
| choice | Listed value; known scalar types still enforce their type and bounds |
| list | List or tuple input; detached list output |
| json | JSON-compatible Python data; dict-typed fields require a dictionary |
| readonly | Rejects editing |

`coerce_value` takes parsed Python data; numeric strings and JSON text require
front-end parsing. Numeric bounds reject by default; `clamp=True` restricts
values while preserving type. Integer bounds round inward, so an impossible
integer range is an error. Mutable results are copied. Validation completes
before mutation; ValidationError includes the field name or supplied label.

```python
from simworld.registry import FieldInfo
from simworld.editor.fields import coerce_value, widget_kind

speed = FieldInfo("speed", "float", default=1.0, min=0, max=5)
assert widget_kind(speed) == "float"
assert coerce_value(speed, 9, clamp=True) == 5.0
color = FieldInfo("color", "tuple", meta={"widget": "color"})
assert coerce_value(color, [10.2, 20.8, 300], clamp=True) == (10, 21, 255)
```

[errors.py](../simworld/editor/errors.py) defines EditorError under SimWorldError,
plus ValidationError, EditorModeError, SceneError, ProjectError and SchemaError.
The latter names establish a vocabulary for workflows that are still planned.

### Comparing exact state

`world_fingerprint(world)` returns detached canonical data covering components,
alive ids, allocator/free-list, names, settings, layers/metadata, terrains,
prefabs, resources, RNG and module/system flags. Arrays include dtype, shape and
SHA1 of contents. Nonserialized dataclass fields such as Brain.policy are omitted,
so constructing a policy cache does not appear as an edit.

Fingerprints ignore dictionary and store iteration order. `store_order(world)`
records entity order separately for populated stores; that order affects
simulation execution. Empty stores are omitted because queries create them
and removals retain them. This example changes order while retaining values:

```python
from simworld import Position, World
from simworld.editor.state import store_order, world_fingerprint

world = World()
first = world.spawn(Position(1, 1))
world.spawn(Position(2, 2))
before, order = world_fingerprint(world), store_order(world)
position = world.get(first, Position)
world.remove(first, Position)
world.add(first, position)
assert world_fingerprint(world) == before
assert store_order(world) != order
```

This is a comparison oracle, not persistence or snapshot restoration. Executable
code, queues and derived caches are outside it. Opaque resources use type/repr;
their hidden state is not guaranteed to compare canonically.

### Commands, history and transactions

Editor CommandStack executes immediately and supports undo. The engine's
`world.commands` instead queues structural operations between systems without
undo history. A Command supplies do/undo, a label, optional merge_key and merge.
Its do must validate before mutation, be atomic on failure, and repeat exactly
after undo. Undo runs in strict reverse order. A failing operation is not recorded
as successful; the stack cannot repair partial mutations inside a faulty command.
Commands set noop=True when nothing changes, preserving history and redo.

CommandStack defaults to 200 entries and exposes labels, can_undo/can_redo,
undo_label/redo_label, revision and token. Labels are empty strings when unavailable.
New edits invalidate redo; old history drops at the limit. Revision increases for
successful execute (including no-ops), undo/redo, clear and transaction rollbacks.

Two edits merge only with the same exact class and non-None key, consent from the
older command, and an unsealed interaction. The older edit retains original undo
values and takes the latest redo values. Its version changes, so a merged slider
edit remains dirty. seal() ends the interaction; undo/redo also seal. merge must
be deterministic and mutate only its receiver.

Tokens are process-local history markers, not persistence identifiers or
fingerprints. Undo to an untruncated saved point restores its token. Because the
blueprint token includes undo length, truncating older entries can leave a
restored, still-reachable saved world marked dirty. This conservative false-dirty
case is tested. Empty-history base versions prevent truncation from falsely
claiming that the original clean world was restored.

Transactions execute edits immediately and record one Composite on success.
Nested scopes join the outer group. A failed scope reverses its completed edits;
a caught inner failure preserves earlier outer work. Composite.do likewise rolls
back completed children on failure. Cross-world edits and history operations
reject while a transaction is open.

```python
from simworld import World
from simworld.editor.commands import Command, CommandStack

class Increment(Command):
    label = "Increase demo counter"
    def do(self, world):
        self.old = world.resources["counter"]
        world.resources["counter"] = self.old + 1
    def undo(self, world):
        world.resources["counter"] = self.old

world, stack = World(), CommandStack()
world.resources["counter"] = 0
saved = stack.token
with stack.transaction(world, "Two increments"):
    stack.execute(world, Increment())
    stack.execute(world, Increment())
assert world.resources["counter"] == 2 and len(stack) == 1
stack.undo(world)
assert world.resources["counter"] == 0 and stack.token == saved
stack.redo(world)
assert world.resources["counter"] == 2
```

### Undoable entity operations

Use these classes from `simworld.editor.commands` with CommandStack. Each
successful edit supports do/undo/redo with exact allocator and store restoration.

| Operation | Behavior |
| --- | --- |
| CreateEntity(components=(), name=None) | Accepts a sequence of component instances or a mapping from name/class to field mappings; copies templates at construction and each do |
| DeleteEntity(entity) | Deletes that entity; undo restores its original component objects, name, generation and individual store positions |
| DuplicateEntity(entity, offset=(0, 0)) | Copies all components, offsets Position and chooses a unique name; copies Parent but does not duplicate children |
| RenameEntity(entity, name) | Assigns a unique name or removes it with None; consecutive unsealed edits of the same entity merge |
| ReparentEntity(entity, parent) | Adds/updates Parent, or removes it for None/0; rejects stale ids and cyclic parent chains |
| delete_entity_command(world, entity, recursive=False) | Returns one Composite: reparent direct children to the grandparent, then delete; recursive=True deletes descendants first |
| AddComponent(entity, comp, values=None) | Adds an independent instance from a name, class or instance; rejects an already-present component; undo removes it |
| RemoveComponent(entity, comp) | Removes a component identified by name, class or instance; rejects missing components; undo restores the original object at its original store position |
| SetFields(entity, comp, values, clamp=False) | Coerces all requested fields at construction, updates the existing instance and merges by entity/component/field set |
| SetField(entity, comp, field, value, clamp=False) | Single-field form of SetFields |
| MultiSetFields(world, entities, component, values) | Binds the ordered target set and base values; preflights all targets, rolls back a failing child and restores exact group values/cache state through one Undo/Redo |

Create undo returns the allocator to its prior state, so the next spawn gets
the same id/generation. Invalid tuple-pair sequences are rejected; use a mapping
for field specifications. Position coordinates are checked before spawning so
bad coordinates cannot leave a partially allocated entity. Mapping field names
are checked through the component registry; ordinary constructors still govern
the component data, as they do in the engine API. Deletion likewise checks that
Position can be indexed again during undo before recording the operation.

Duplicates use the first free suffix, such as `critter (2)`. An unnamed entity
uses `Entity #<slot>` as its base; an explicit empty name remains a valid base.
Mutable component data is independent. A successful duplicate freezes its
templates/name for redo, and its undo uses the same allocator rollback as Create.

```python
from simworld import Brain, Position, World
from simworld.editor.commands import CommandStack, CreateEntity, DuplicateEntity, RenameEntity
from simworld.editor.state import store_order, world_fingerprint

world, stack = World(20, 20), CommandStack()
before = world_fingerprint(world), store_order(world)
create = CreateEntity({Position: {"x": 2, "y": 3}, Brain: {}}, name="critter")
stack.execute(world, create)
stack.execute(world, RenameEntity(create.entity, "traveller"))
copy = DuplicateEntity(create.entity, offset=(2, 0))
stack.execute(world, copy)
assert world.name_of(copy.entity) == "traveller (2)"
after = world_fingerprint(world), store_order(world)
while stack.can_undo:
    stack.undo(world)
assert (world_fingerprint(world), store_order(world)) == before
while stack.can_redo:
    stack.redo(world)
assert (world_fingerprint(world), store_order(world)) == after
```

Bare DeleteEntity leaves child references untouched. Use the deletion factory
when you want hierarchy handling. Reparent undo distinguishes an absent Parent
from explicit Parent(0), and restores even raw dead/self parent values if they
existed before the edit. Updating an existing Parent retains that object;
removing and undoing it also restores the original object and store ordinal.

AddComponent follows the same template rules as CreateEntity: a registered name
or class accepts an optional field mapping; an instance must be supplied without
values. Mutable input is copied at construction, and each do copies the template
again. Registry construction checks field names and constructor arguments;
SetFields additionally applies reflected field coercion. Adding cannot replace an
existing component. RemoveComponent identifies the type from its argument and
removes the attached instance, even when the supplied instance is a different
object. Removing the last entry leaves its empty store available for reuse.

Both commands reject stale entity ids and leave the world and history unchanged
on validation failure. Position membership changes immediately, including during
undo/redo. Removal checks that Position can be indexed again before detaching it;
an invalid raw coordinate therefore fails before losing the ability to undo.
Ordinary component removal does not change entity allocation, names or other
components. Removing Parent changes the hierarchy read model through that data.

```python
from simworld import Appearance, Position, World
from simworld.editor.commands import AddComponent, CommandStack, RemoveComponent
from simworld.editor.state import store_order, world_fingerprint

world, stack = World(), CommandStack()
entity = world.spawn(Appearance(), name="marker")
before = world_fingerprint(world), store_order(world)
stack.execute(world, AddComponent(entity, Position, {"x": 4, "y": 2}))
assert world.nearby((4, 2), 0) == [entity]
original = world.get(entity, Position)
stack.execute(world, RemoveComponent(entity, "Position"))
assert world.nearby((4, 2), 0) == [] and world.is_alive(entity)
stack.undo(world)
assert world.get(entity, Position) is original
stack.undo(world)
assert (world_fingerprint(world), store_order(world)) == before
stack.redo(world)
stack.redo(world)
assert not world.has(entity, Position)
```

### Editing component fields

SetFields validates every name and coerces every new value before a world is
edited. It keeps detached old values for undo and copies new values on every do.
SetField is its single-field form. Equal values are no-ops; consecutive unsealed
edits merge only when entity, component and edited field set match. Undo retains
the oldest values and redo uses the latest values. Position updates immediately
move the entity between spatial buckets while retaining its component object.

Ordinary mutable dataclasses are supported. Frozen classes, descriptor setters and custom setters
are rejected before assignment: a setter could mutate another field and prevent
exact undo. Changing Brain.kind or Brain.params now invalidates Brain.policy;
the next get_policy()/decision constructs behavior for the new configuration.
Invalidation itself does not execute a policy or draw from the world's RNG.
Equal configuration and unrelated field edits preserve a valid cache.

Configuration undo restores the old values and detached captured policy state.
Redo restores the edited configuration and the runtime state captured at Undo;
merged commands keep the oldest before-state and latest after-state. Later
decisions cannot mutate the history's saved copy. A changed configuration starts
fresh runtime state rather than carrying incompatible counters or delegates into
the replacement policy. Brain.get_policy() also detects direct configuration
changes, including nested parameter edits. An explicitly installed policy is
accepted as current configuration on first use. The
[policy-cache contract](../plans/editor-v2/policy-cache-contract.md) records
behavioral examples and the supported restoration boundary.

```python
from simworld import Position, World
from simworld.editor.commands import CommandStack, SetField, SetFields

world, stack = World(), CommandStack()
entity = world.spawn(Position(1, 2))
stack.execute(world, SetFields(entity, Position, {"x": 4, "y": 5}))
stack.seal()
stack.execute(world, SetField(entity, Position, "x", 6))
stack.execute(world, SetField(entity, Position, "x", 8))
assert len(stack) == 2 and world.nearby((8, 5), 0) == [entity]
stack.undo(world)
assert world.nearby((4, 5), 0) == [entity]
stack.undo(world)
assert world.nearby((1, 2), 0) == [entity]
```

### World editing commands

Import these from [commands_world.py](../simworld/editor/commands_world.py).
Each command runs through the same CommandStack and transactions as entity edits.

| Commands | Behavior and undo |
| --- | --- |
| Brush / brush_cells | Circle or square, radius 0–512; row-major (x, y) cells whose centers are in range, always including the containing cell when inside the grid |
| PaintLayer | Set, add or erase; retains only changed elements; same layer/stroke id merges overlapping dabs using oldest old/latest new values |
| PaintCells | Detached strict integer coordinates, row-sorted and deduplicated; validates all targets before one sparse edit, applying Add once per unique cell |
| FillLayerRegion | Integer half-open rectangle, clipped to the grid; reversed or empty rectangles are no-ops |
| DefineLayer | Defines a layer or field; field regrowth prerequisites use engine validation; undo removes a new layer or restores the prior object when replace=True |
| SetLayerProperty | min/max, decay/diffusion, tooltip/color and props.&lt;key&gt;; mergeable; bounds metadata does not rewrite existing cells |
| DefineTerrain / EditTerrain | New or same-name/id definitions; edits support move_cost/passable/color/props; props updates retain unspecified keys; undo rebuilds lookup tables |
| SetWorldSetting | seed, dt, cell_size, energy_component, default_speed, shuffle_actions, extra.&lt;key&gt;; dimensions are fixed |
| SetResourceValue | Detached JSON-like values; rng/settings/time/tick/dt are protected; undo distinguishes missing keys from explicit None |
| SetModuleEnabled / SetSystemEnabled | Change existing flags, with no-op detection; existing engine gates apply to systems, handlers and actions |
| SetSystemOrder | Finite numeric priority; invalidates scheduler sorting immediately; merged undo restores original order |
| SetSystemStage / SetSystemEvery | Existing stage / positive Python int frequency; mutate the same definition and preserve registration ties; merge/no-op/exact Undo semantics match order edits |
| DefinePrefab / DefinePrefabFromEntity / DeletePrefab | Validated templates; capture omits Parent; undo restores the prior definition or absence |
| SpawnPrefab | Frozen lazy template, overrides and optional position; exact allocator rollback uses CreateEntity |

Painting supports scalar and vector real numeric layers. Erase uses the layer's
default, and min/max bounds apply before storage. Integer arithmetic preserves
large int64/uint64 values; fractional results are rounded and clipped to dtype
limits. Float overflow/nonfinite input rejects before any cell is written.
Terrain names resolve to ids, and terrain edits invalidate cached paths immediately.

World seed edits reseed the generator and undo restores its previous state.
dt updates both the setting and dt resource. cell_size preflights current
positions, rebuilds the existing spatial index and restores it on undo.
Changing a terrain definition does not repaint stored ids. DefineTerrain creates
the terrain layer after validating the definition, and undo drops that layer only
if this command created it.

```python
from simworld import World
from simworld.editor.commands import CommandStack
from simworld.editor.commands_world import Brush, DefineLayer, PaintLayer

world, stack = World(7, 3), CommandStack()
stack.execute(world, DefineLayer("heat", default=0, min=0, max=5))
stack.execute(world, PaintLayer("heat", 2.5, 1.5, Brush(radius=0, value=3), stroke=1))
stack.execute(world, PaintLayer("heat", 2.5, 1.5, Brush(radius=0, mode="add", value=4), stroke=1))
assert len(stack) == 2 and world.layers["heat"].get(2, 1) == 5
stack.undo(world)
assert world.layers["heat"].get(2, 1) == 0
stack.redo(world)
assert world.layers["heat"].get(2, 1) == 5
```

### User component schemas

[schema.py](../simworld/editor/schema.py) provides FieldSchema, ComponentSchema
and SchemaStore. The eight field types are float, int, bool, str, vec2, color,
entity and choice. Names are public non-keyword identifiers; component names
start with a capital letter. Non-NFKC-normalized spellings are rejected before
class generation. Fields are unique, choice strings are distinct and
nonempty, and only numeric types accept min/max. Invalid defaults and unknown
dictionary keys fail with SchemaError. Files use format simworld-component and
format_version 1, separate from each schema's positive definition version.

Generated classes are real slotted dataclasses with reflected field metadata,
under simworld_user_components. SchemaStore refuses Python-owned component names.
define keeps the version for identical definitions and increments it for changes.
load_list/load_dir validate the complete batch before publishing; save_dir writes
one Name.json and removes obsolete recognized schema files, retaining unrelated
JSON. These registrations are **process-global** and affect all worlds.

Use DefineComponentSchema and RemoveComponentSchema with a stack to edit live
data. Migration prepares every replacement before publishing: valid shared values
survive, removed fields disappear, and new or invalid shared fields get defaults.
Undo restores original schema/class metadata, original component objects and
store order. A world fingerprint excludes the schema store/global registry, so
schema-only tests must compare those explicitly as well.

```python
from simworld import World
from simworld.registry import COMPONENTS
from simworld.editor.commands import CommandStack
from simworld.editor.schema import ComponentSchema, DefineComponentSchema, FieldSchema, SchemaStore
from simworld.editor.commands import CreateEntity

world, stack, schemas = World(), CommandStack(), SchemaStore()
stack.execute(world, DefineComponentSchema(schemas, ComponentSchema(
    "Territory", [FieldSchema("radius", default=6, min=0), FieldSchema("home", "vec2")]
)))
cls = COMPONENTS.get("Territory").cls
create = stack.execute(world, CreateEntity({"Territory": {}}))
assert isinstance(world.get(create.entity, "Territory"), cls)
assert world.get(create.entity, "Territory").radius == 6
stack.undo(world)  # Undo the entity before undoing its schema definition.
stack.undo(world)
assert "Territory" not in COMPONENTS.names() and not schemas.schemas
```

### Play snapshots and restore

WorldSnapshot.capture copies ordered component stores, allocator, names, prefabs,
layer arrays/metadata, terrain records, settings, resources/RNG, enabled flags,
system stage/order/every and action counters. Capture does not mutate the world. restore rewinds into the same
World, preserving existing store dictionaries, settings and captured layer
objects. Compatible current arrays are filled in place. A play-created replacement
under a captured layer name is discarded in favor of the captured object.

Restoring removes extra layers/resources/entities, clears action/event/deferred
command queues and dying ids, restores counters, rebuilds terrain/spatial state,
and invalidates path caches. Saved values are copied afresh each time, so a
snapshot can restore repeatedly. The captured RNG object is retained and reset,
so existing systems holding its reference replay deterministically. Shared
structured resource values preserve their alias relationships. Code objects, module options and profiling counters are not captured. Schedule
values restore into the original SystemDef objects and invalidate cached order;
registrations/code must remain stable during preview. EditorSession rejects
editing commands outside Edit, captures once on Play/Step, and Stop restores
that captured Edit state.

Uncopyable resource values are retained by reference and named in shared_resources;
their internal changes cannot be rewound. Component instances, including cached
Brain.policy, must be copyable. Cached policy configuration and custom private
runtime state are deep-copied and restored afresh on every Stop; an uncopyable
policy fails capture before the session enters Preview. A custom __deepcopy__
must actually detach mutable state. External file/thread/socket effects cannot
be rewound. Snapshots are in-memory play state, separate from the versioned JSON
world-save format: saving/reopening preserves Brain configuration, not its live
counter, cached navigation state or policy instance. Fingerprints omit policy
caches, so behavioral checks supplement state/order/RNG comparisons.
Copyable opaque resources whose repr includes an address can acquire a different
fingerprint after deepcopy. Exact fingerprint comparisons are intended for
structured values (including JSON, arrays and dataclasses); arbitrary object
repr is a diagnostic fallback, not a stable identity guarantee.

```python
from simworld import Position, World
from simworld.editor.state import WorldSnapshot, store_order, world_fingerprint

world = World()
world.spawn(Position(1, 2))
layer = world.define_layer("heat", default=2)
data = layer.data
before = world_fingerprint(world), store_order(world)
snapshot = WorldSnapshot.capture(world)
world.spawn(Position(3, 4))
layer.fill(9)
world.step()
snapshot.restore(world)
assert (world_fingerprint(world), store_order(world)) == before
assert world.layers["heat"] is layer and layer.data is data
```

### Structured editor logs

[log.py](../simworld/editor/log.py) provides immutable LogEntry records and a
bounded LogModel (default 1,000 entries). Levels are debug/info/warning/error.
Entries include wall-clock timestamps, monotonic sequence numbers and a formatted
line. entries filters by minimum level and exact source; error_count counts
retained errors. clear empties the log without reusing sequence numbers.
subscribe returns an unsubscribe callback; subscribers receive each new entry
from a stable callback snapshot, and subscriber exceptions propagate to the caller.
Log timestamps never enter deterministic World state.

```python
from simworld.editor.log import LogModel

log, seen = LogModel(limit=2), []
unsubscribe = log.subscribe(seen.append)
log.info("Opened scene")
log.plugin_error("weather", ValueError("bad config"))
assert log.error_count == 1 and len(seen) == 2
assert log.entries(min_level="error")[0].source == "plugin:weather"
unsubscribe()
```

### Reading and filtering hierarchies

[hierarchy.py](../simworld/editor/hierarchy.py) provides read-only models. A Parent
that is absent, zero, dead or self-referential appears as a root. display_name
keeps explicit names, including empty strings, otherwise using Entity #<slot>.
parent_map includes every live entity; children_map includes None for natural
roots and an entry for each entity, including empty child lists. Children sort
by slot index, which differs from sorting encoded ids after slot reuse.

ancestors returns nearest parent first; descendants returns pre-order without
self. Both stop at cycles. roots returns natural roots. build_tree creates a
TreeNode forest; malformed closed cycles get a deterministic cycle member as a
display root, retaining attached branches. flatten_tree returns pre-order nodes.
These traversals are iterative and support chains beyond Python's recursion
limit. Tree construction never rewrites the world's Parent data.

The blueprint leaves tree-filter semantics open. Here filter accepts text:
case-insensitive display-name substrings or exact encoded entity ids. Results
retain matches and their ancestors, pruning unmatched branches. Matching a parent
does not automatically retain its descendants. This model is separate from the
GUI's flat search rows.

```python
from simworld import World
from simworld.components import Parent
from simworld.editor.commands import CommandStack, ReparentEntity, delete_entity_command
from simworld.editor.hierarchy import build_tree, flatten_tree, parent_of
from simworld.editor.state import store_order, world_fingerprint

world, stack = World(), CommandStack()
grand = world.spawn(name="grand")
branch = world.spawn(Parent(grand), name="branch")
leaf = world.spawn(Parent(branch), name="leaf")
before = world_fingerprint(world), store_order(world)
assert [n.label for n in flatten_tree(build_tree(world, filter="leaf"))] == ["grand", "branch", "leaf"]
stack.execute(world, ReparentEntity(leaf, grand))
assert parent_of(world, leaf) == grand
stack.undo(world)
stack.execute(world, delete_entity_command(world, branch))
assert parent_of(world, leaf) == grand and world.is_alive(leaf)
stack.undo(world)
assert (world_fingerprint(world), store_order(world)) == before
stack.execute(world, delete_entity_command(world, branch, recursive=True))
assert not world.is_alive(branch) and not world.is_alive(leaf)
stack.undo(world)
assert (world_fingerprint(world), store_order(world)) == before
```

### Exact restoration and tests

Private `_insert_at`/`_pop_with_index` retain store ordinals and dictionary
identity. `_put_component`/`_take_component` retain component instances and update
Position's spatial membership immediately. The entity commands use these private
primitives; they are not public editing commands themselves.

[tests/editor_helpers.py](../tests/editor_helpers.py) combines fingerprint and
store order in state(). Its roundtrip helper requires changed do, exact undo,
identical redo and a second exact undo. Every concrete editor command must use
these checks as it arrives. Its fixture builds six independent critters and a
landmark. Current tests also cover every implemented entity command, hierarchy
factory modes, mutable independence, spatial results and failure rollback.
[test_editor_components.py](../tests/test_editor_components.py) verifies component
addition/removal, exact object/store restoration and atomic validation failures.

## Scene and project persistence

Import file workflows from `simworld.editor.scenes` and
`simworld.editor.project`. They remain independent of graphics libraries.
Commands, viewport/inspector models and EditorSession are available from
`simworld.editor`. Merely importing that package does not load the scene/project
modules; constructing a default session loads scene helpers when needed.

### Scene envelopes and loading

A scene is a JSON object with format `simworld-scene`, scene_version 1, name,
editor metadata, embedded schema descriptions and a complete version 1 world
dictionary. The world-save format is unchanged. `scene_to_dict` detaches its
output and records only stage/order/every values differing from their source
registration baselines. Stale caller-supplied schedule metadata is replaced.
Camera and other editor
metadata are preserved independently of simulation state.

`new_world(width=64, height=64, seed=0, builtin=True, terrain=True)` enables all
built-ins and fills terrain with land id 0, color (90, 140, 70). Either optional
setup can be disabled. `migrate_scene` also wraps plain world dictionaries.
Newer, malformed and boolean scene versions fail with SceneError. Older versions
advance only through explicitly registered MIGRATIONS, exactly one version per
function; the version 1 implementation has no implicit migration guesses.

`scene_from_dict(data, schemas=None, plugins=(), base=None)` and
`load_scene(path, schemas=None, plugins=())` return `(world, editor_metadata)`.
Schemas are registered before component instances, then plugin code is loaded
before world data. Explicit plugin directories are resolved from the working
directory; saved editor.plugin_dirs are relative to the scene folder (`base` for
dictionary loading). Resolved locations are deduplicated. Opening a scene loads
the plugin code in these locations. New scene envelopes omit the redundant
plugin `modules[].options.file` value. Older scenes containing absolute file
paths still load through these supported directory lookups; those file values
never select executable source. The engine's separate `World.to_dict()` format
continues to record runtime plugin paths. Moving a project with its relative
plugin directory therefore does not depend on the original absolute source path.
Saved overrides validate as a complete batch after source registration. The
scene envelope stays version 1; `editor.system_schedule` has its own version 1:

```json
{
  "version": 1,
  "systems": {
    "pulse": {
      "source": {"module": "plugin:pulse", "python_module": "simworld_plugin_pulse", "qualname": "pulse"},
      "defaults": {"every": 1},
      "values": {"every": 3}
    }
  }
}
```

Only overridden properties appear in matching defaults/values mappings. Source
identity contains no absolute path. Unknown systems/stages, malformed values or
changed ownership/defaults reject without applying a prefix. The writer keeps
`editor.system_order` as a matching legacy view. Legacy-only scenes load; a scene
containing disagreeing legacy/versioned views rejects explicitly.
`simworld.system_overrides.collect_system_overrides`, `prepare_system_overrides`
and `apply_system_overrides` expose the same engine-only validation. Plain engine
world saves keep their existing source-registration behavior; editor schedule
metadata belongs to scenes.

Failed scene loading restores prior component registrations and the supplied
SchemaStore descriptions. Plugins can have external effects while executing;
schema rollback does not undo arbitrary plugin filesystem or application effects.
Malformed envelopes, plugin errors and damaged arrays are reported as SceneError.

### Arrays, gzip and recoverable saves

`save_scene(world, path, schemas=None, name=None, editor=None, layers="embedded", project=None)`
returns the saved Path. Embedded arrays use the engine's lossless zlib/base64
representation. `layers="sidecar"` writes compressed NumPy arrays next to the
scene. The normal archive for main.scene.json or main.scene.json.gz is main.layers.npz;
when another scene owns that name, the writer chooses a unique archive name.
Its keys are layer0, layer1, and so on in the world's saved layer order.
The scene refers to the archive name and key for each layer. Loading uses
allow_pickle=False and validates shape/dtype through the engine loader.

A .gz scene suffix enables UTF-8 gzip in both array modes. Unicode names are
preserved. Plugin directories are stored relative to the destination scene;
canonical tracking at plugin load time makes this independent of later chdir.
The scene envelope omits runtime plugin file paths, while legacy file metadata
remains accepted without execution. Keep the referenced plugin folders with the
scene when moving it; external dependencies are not copied automatically.

Scene saves use a recoverable root-local journal. Standalone saves lock the scene
directory; project saves lock the project root and include scene JSON, optional
NPZ, schema writes/deletions and affected project metadata in one commit. The
writer serializes every member before touching destinations, flushes immutable
before/after images and publishes a prepared manifest, then applies the files.
A durable committed manifest precedes publication of session path/clean state.

Loading recovers under the same OS lock. A prepared journal restores all
before-images; a committed journal verifies/completes all after-images. Recovery
is repeatable after process interruption. Corrupt or missing required images
block loading and retain evidence. Switching to embedded storage removes only
recognized sidecars exclusively owned by that scene; unrelated/shared archives
remain. Cleanup failure after commit is a diagnostic, not a failed save. The
[save protocol](../plans/editor-v2/save-protocol.md) defines the exact boundaries,
lock behavior and platform/filesystem limitations. Process-exit fault tests do
not certify physical power-loss behavior or untested filesystems.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import Position
from simworld.editor import ComponentSchema, FieldSchema, SchemaStore, store_order, world_fingerprint
from simworld.editor.scenes import load_scene, new_world, save_scene
from simworld.registry import COMPONENTS

schemas = SchemaStore()
schemas.define(ComponentSchema("SceneMarker", [FieldSchema("value", "int", 3)]))
world = new_world(7, 3, seed=9)
world.spawn(Position(2, 1), COMPONENTS.get("SceneMarker").cls())
before = world_fingerprint(world), store_order(world)
with TemporaryDirectory() as folder:
    path = Path(folder) / "example.scene.json.gz"
    save_scene(world, path, schemas, name="Example", layers="sidecar", editor={"camera": {"cx": 3}})
    loaded, metadata = load_scene(path, SchemaStore())
    assert (world_fingerprint(loaded), store_order(loaded)) == before
    assert metadata["camera"] == {"cx": 3}
    assert (Path(folder) / "example.layers.npz").exists()
```

### Recent file paths

RecentFiles defaults to ten newest-first unique absolute paths. add/remove update
memory and persist when possible; existing filters out paths that have disappeared.
Bad JSON, missing configuration and read/write errors are tolerated. The default
path is XDG_CONFIG_HOME/simworld-editor/recent.json, or
~/.config/simworld-editor/recent.json. Pass an explicit path for tools/tests so
examples do not alter actual user preferences.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    root = Path(folder)
    scene = root / "main.scene.json"
    scene.touch()
    recent = RecentFiles(root / "config" / "recent.json", limit=2)
    recent.add(scene)
    recent.add(scene)
    assert recent.existing() == [str(scene.resolve())]
    assert RecentFiles(recent.path).paths == recent.paths
```

### Project folders and prefab files

ProjectManager.create(root, name=None) creates project.json plus scenes, prefabs,
plugins and schemas directories. An existing project file is never overwritten.
open validates format `simworld-project`, project_version 1 and metadata;
newer/invalid versions raise ProjectError. Metadata saves use staged replacement.

scene_path accepts a safe basename and adds .scene.json unless the scene/gzip
suffix is already present. Empty, hidden, separator, parent-traversal, drive-like
and NUL names reject. main_scene is a relative scenes/&lt;filename&gt; metadata path;
without it, main_scene_path returns the first sorted scene or None. scenes returns
scene Paths in name order. Directory properties expose each of the four folders.

Prefab files contain format `simworld-prefab`, name and components, without a
format version. save_prefab/read_prefab validate component names, fields and
constructors through World.define_prefab. Returned dictionaries are detached.
prefab_names lists names, delete_prefab_file removes a file, and load_prefabs
validates the whole file batch before publishing. Existing scene templates win,
including an intentionally empty template. Capture an entity through
DefinePrefabFromEntity before saving when Parent should be omitted.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import World
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import load_scene, save_scene

with TemporaryDirectory() as folder:
    project = ProjectManager.create(Path(folder) / "experiment", name="Experiment")
    project.save_prefab("marker", {"Position": {"x": 2, "y": 1}})
    world = World(7, 3)
    assert project.load_prefabs(world) == ["marker"]
    world.spawn_prefab("marker")
    save_scene(world, project.scene_path("main"))
    project.meta["main_scene"] = "scenes/main.scene.json"
    project.save_meta()
    opened = ProjectManager.open(project.root)
    loaded, metadata = load_scene(opened.main_scene_path())
    assert loaded.count() == 1 and loaded.prefabs == world.prefabs
```

### Ordered project loading and plugin updates

ProjectManager coordinates definitions before data. `new_scene_world(store, w, h,
seed=1)` loads the project schema directory, builds the default world, loads plugin
source, then validates and adds project prefabs. `load_scene(name_or_path, store)`
loads project schemas before scene restoration; scene loading registers embedded
schemas and plugins before constructing saved components. Project prefab files
then fill names absent from the scene. This order lets a prefab refer to a class
provided by either a schema or a plugin. A project/scene name collision retains
the scene's template.

`save_schemas` and `load_schemas` use the schema store's directory format.
`save_scene(world, name, store, layers="embedded", editor=None)` includes schemas,
the scene, and first-save main_scene metadata in the recoverable commit. It
returns the scene Path. Passing `layers="sidecar"` uses the same NPZ machinery as
the lower-level scene API. Explicit prefab-file saves, Python source and direct
`save_schemas`/`save_meta` calls remain separate operations; the scene-save commit
does not claim to encompass every possible project write.

Plugin discovery returns sorted public .py files; names beginning with an
underscore are skipped. `new_plugin_file(name, template=None)` creates a new file
exclusively. Its default template declares an update-stage system with order 50.
A custom template is written as supplied. Existing files are never overwritten.
`load_plugins(world)` records each loaded plugin's modification time for that
world. `changed_plugins(world)` compares nanosecond timestamps for inequality,
so moving a timestamp backward is still a change. This is a caller-driven check,
not a background watcher or a content hash: an edit preserving the timestamp is
not detected automatically. `reload_plugin(world, name)` uses the engine's fresh
source loader and updates the tracked timestamp only after success. Equal-size
source edits therefore reload without stale bytecode when explicitly requested.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld.editor import ComponentSchema, FieldSchema, SchemaStore
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    root = Path(folder)
    project = ProjectManager.create(root / "project", name="Signals")
    schemas = SchemaStore()
    schemas.define(ComponentSchema("ProjectSignal", [FieldSchema("level", "float", 2.0)]))
    project.save_schemas(schemas)
    project.new_plugin_file("wind")
    project.save_prefab("beacon", {"Position": {"x": 2, "y": 1}, "ProjectSignal": {"level": 4}})

    loaded_schemas = SchemaStore()
    world = project.new_scene_world(loaded_schemas, 8, 4, seed=5)
    entity = world.spawn_prefab("beacon")
    assert world.get(entity, "ProjectSignal").level == 4
    assert world.plugin_names() == ["plugin:wind"]
    path = project.save_scene(world, "main", loaded_schemas, layers="sidecar")
    assert project.main_scene_path() == path
    restored, metadata = project.load_scene("main", SchemaStore())
    assert restored.count() == 1 and project.changed_plugins(restored) == []
    recent = RecentFiles(root / "config" / "recent.json")
    recent.add(path)
    assert recent.existing() == [str(path.resolve())]
```

## Viewport coordinates, picking and rendering

Camera describes the view independently of the world. Its center cx/cy is in
world units, zoom is pixels per world unit, and width/height are pixel dimensions.
World and screen y both increase downward. World-to-screen conversion subtracts
the camera center, multiplies by zoom, then adds half the viewport size. The
inverse divides by zoom. `pan(dx_px, dy_px)` moves the view opposite the supplied
pixel displacement, as when grabbing and moving a map. `fit(world_width,
world_height, margin=0.95)` centers the world and fits its rectangular bounds.
`visible_rect()` returns left, top, right, bottom in world units; it may extend
outside the world.

Zoom is bounded by MIN_ZOOM 0.05 and MAX_ZOOM 400. `zoom_at(sx, sy, factor)` adjusts
the center so the world point under the cursor stays fixed, including when a
limit clips the requested zoom. Resizing accepts nonnegative integer dimensions;
a zero-size view still has valid camera math and renders an empty RGBA array.
Changing camera or view settings does not mutate simulation state.

Viewport converts input into decisions. `cell_at` returns an in-bounds (x, y)
cell or None. `pick` synchronizes Position data with the spatial index, tests
marker radius plus a pixel tolerance, and returns the nearest hit, breaking equal
distances by entity id. `pick_rect` returns sorted ids whose Position centers lie
inside the clipped rectangle. Hidden entities cannot be picked. `begin_drag`
records the offset between the entity and the grabbed point; `drag_command`
returns a SetFields command rather than moving data itself. Execute that command
through history or a session. Positions are clamped just inside the world edges.
Successive drag edits can merge; callers should seal history at gesture boundaries
to keep separate gestures separate. `end_drag` clears the grab state.

`render(world, selection=())` returns a uint8 array shaped (height, width, 4), with
alpha 255. It composes terrain/overlay colors per world cell, gathers those colors
at pixel centers, darkens grid boundaries at zoom >= grid_min_px, then draws disk
markers and selection rings. Undefined terrain is purple (90, 0, 90); outside
pixels use the configured background. Appearance controls marker color/size;
radius is scaled with zoom and clamped by entity_min_px/entity_max_px. Selection
rings are drawn after all markers so nearby entities cannot cover them.

ViewportSettings owns visibility, grid/marker thresholds, colors and its overlay
dictionary. An Overlay selects a layer, one of viridis/heat/gray/coolwarm, opacity,
and optional vmin/vmax. Scalar values are used directly; vector cells use their
Euclidean magnitude. Each normalization bound comes from the overlay, then the
layer bound, then the finite data extrema. Equal bounds select the ramp's low
end; nonfinite cells retain their underlying color. Multiple visible overlays
blend in dictionary order. They affect world cells only, before grid and entity
rendering. `ramp_lut` returns an independent RGB lookup table. Render output can
be passed to the optional application's GUI texture; no graphics library is
required here.

```python
import numpy as np
from simworld import Appearance, Position, World
from simworld.editor import CommandStack, Overlay, Viewport, store_order, world_fingerprint

world = World(10, 6)
world.define_terrain("ground", 0, color=(70, 100, 50))
world.fill_terrain("ground")
world.define_field("heat", initial=0.2, min=0, max=1)
entity = world.spawn(Position(3, 2), Appearance(color=(250, 230, 100)))
view = Viewport(200, 120)
view.camera.fit(world.width, world.height)
anchor = view.camera.screen_to_world(100, 60)
view.camera.zoom_at(100, 60, 1.5)
assert np.allclose(view.camera.screen_to_world(100, 60), anchor)
sx, sy = view.camera.world_to_screen(3, 2)
assert view.pick(world, sx, sy) == entity

before = world_fingerprint(world), store_order(world)
history = CommandStack()
history.seal()
assert view.begin_drag(world, entity, sx + 2, sy + 1)
history.execute(world, view.drag_command(world, sx + 12, sy + 6))
history.execute(world, view.drag_command(world, sx + 22, sy + 11))
view.end_drag()
history.seal()
assert len(history) == 1
history.undo(world)
assert (world_fingerprint(world), store_order(world)) == before
view.settings.overlays["heat"] = Overlay("heat", ramp="heat", opacity=0.6)
rgba = view.render(world, selection=[entity])
assert rgba.shape == (120, 200, 4) and rgba.dtype == np.uint8
assert np.all(rgba[..., 3] == 255)
```

## Inspector models and command rows

The inspector module produces plain detached data for a front end to display.
`inspect_entity(world, entity)` returns its label, explicit name, parent id,
component panels and addable component names. Core components sort first, then
category and component name; field order follows dataclass reflection. Every
registered component can be inspected without writing a component-specific panel.
Fields with serialize=False, such as Brain.policy, are omitted. Tuple values are
exposed as lists, and mutable values/defaults/choices are copied, so changing a
model does not change the world. Build a fresh model after an edit to obtain the
current values.

A FieldWidget carries component/name/type, widget kind, value/default, bounds,
tooltip, choices, entity and readonly status. `make_command(value, clamp=False)`
creates a validated SetFields command; execute it through the same history as
other edits. `entity_choices` starts with (0, "(none)"), followed by sorted live
ids and display labels containing the allocator slot index. Parent choices omit
the inspected entity. Use reparent_entity for cycle-checked hierarchy changes;
generic field commands validate the field value rather than the parent chain.

`world_panel(world, viewport_settings)` provides ordinary layers, terrains,
settings, resources, modules and systems. The terrain plane is omitted from the
ordinary layer list. Width/height and reserved runtime resources are read-only;
non-JSON resources are shown diagnostically and cannot be edited through a row.
Systems follow actual stage/order/registration order, including disabled systems;
position reports that ordering. reads/writes are descriptive metadata, without
automatic dependency scheduling. `prefab_panel(world, project_prefabs=())` reports
available templates and whether their names also belong to the project.

Row methods translate controls into existing commands: layer property_command,
terrain edit_command, setting/resource make_command, module/system toggle_command,
system order_command, and prefab spawn_command. These factories do not execute
anything. A session can own execution and invalidation while the panel remains
independent of the GUI.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import Appearance, Position, World
from simworld.editor import EditorSession, inspect_entity, world_panel
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    world = World(8, 4)
    entity = world.spawn(Position(2, 1), Appearance(size=2), name="Beacon")
    world.define_field("heat", initial=0, max=1)
    session = EditorSession(world, recent=RecentFiles(Path(folder) / "recent.json"))
    model = inspect_entity(world, entity)
    appearance = next(panel for panel in model.components if panel.name == "Appearance")
    size = next(field for field in appearance.fields if field.name == "size")
    session.execute(size.make_command(4))
    assert world.get(entity, Appearance).size == 4
    assert size.value == 2  # The detached model remains the original snapshot.
    session.undo()
    assert world.get(entity, Appearance).size == 2

    panel = world_panel(world, session.viewport.settings)
    dt = next(row for row in panel.settings if row.name == "dt")
    session.execute(dt.make_command(0.5))
    assert world.dt == world.settings.dt == 0.5
    session.undo()
    assert world.dt == 1.0 and not session.dirty
```

## Editor sessions and editing workflows

EditorSession owns a world, schema store, CommandStack, LogModel, Viewport, recents
and optional ProjectManager. A missing world is created with default built-ins
and land. Construction fits the camera, starts in edit mode with empty selection,
and records the initial clean history token. Supplying a project establishes
ownership/title context; construction does not open its main scene automatically.
Pass an explicit RecentFiles path in tests and scripts that should isolate user
preferences.

`execute(cmd)` requires edit mode and propagates failures. `run(cmd)` provides the
UI-facing alternative: domain failures deriving from SimWorldError are logged and
return None. Programming errors still propagate, and constructing an invalid
command before calling run can already raise. `transaction(label)` groups commands
into one undo item and rolls the group back if an operation fails. undo/redo return
the command label, or None when unavailable, and log successful restorations.
Dirty state compares the current history token with the clean token, plus a
separate miscellaneous-change flag. Undoing to the initial token clears dirty;
merging does not lose change detection. title combines scene_name, an asterisk
when dirty, and the project name when present. A successful save seals the history
merge boundary and records its token as clean. Undoing later edits back to that
token makes the scene clean again. Reloaded code also sets miscellaneous dirty
state because code changes are outside undo history.

`subscribe(callback)` returns an unsubscribe function. Callbacks receive topic
strings after state changes. Current editing operations emit world; selection
changes emit selection, with deletion pruning selection before the world notice.
After changes the session also invalidates path caches. Transaction exit refreshes
views after either commit or rollback. Notifications are synchronous; subscribers
should finish their refresh successfully because callback exceptions propagate.
Simulation transitions emit mode; adopted scenes emit scene, world, selection,
mode and tool. Tool changes emit tool. These topics describe the changed view
state so a front-end can refresh the relevant panels.

Selection is ordered view state. `select(ids, additive=False)` drops dead ids and
duplicates while preserving requested order; sets are sorted. Additive selection
moves explicitly reselected ids to the end, and primary is the final selected id
or None. toggle_select and clear_selection update that state without adding
history or marking the world dirty. Undo restores world data, without restoring
previous selection. Transaction rollback also restores data without restoring UI
selection. Commands prune deleted entities automatically. External direct
world changes require a later session change/selection operation to refresh this
view state.

| Session workflow | Command behavior |
| --- | --- |
| create_entity | Copies supplied components; adds Position at the clamped camera center when absent, or uses an explicit position; selects the result by default |
| delete_entities | Uses selection when ids are omitted; groups branch deletions, avoiding duplicate work for selected ancestors/children; recursive=True by default |
| duplicate_entities | Groups duplicates with an offset and selects the copies |
| rename_entity / reparent_entity | Apply validated naming/hierarchy commands |
| add_component / remove_component / set_field | Preserve component validation, exact history restoration and Position indexing |
| define_prefab_from_selection / spawn_prefab / delete_prefab | Capture the primary entity without Parent, spawn at the view center or an explicit position, and edit templates |
| set_setting | Uses world-setting validation and synchronizes dt, RNG or spatial configuration as appropriate |
| set_module_enabled / set_system_enabled / set_system_order | Apply existing execution-control commands |
| define_terrain / edit_terrain | Apply terrain definition/metadata commands and path invalidation |

These wrappers require edit mode before doing work. Other commands, such as
SetResourceValue or layer edits, remain available through execute/run. Constructing
a session or calling its editing wrappers does not run the simulation; play,
step_once and advance control that separately. Pure GUI helpers and an optional
native application now consume the same session APIs.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import Appearance, Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    session = EditorSession(World(12, 8), recent=RecentFiles(Path(folder) / "recent.json"))
    topics = []
    unsubscribe = session.subscribe(topics.append)
    before = world_fingerprint(session.world), store_order(session.world)
    with session.transaction("Create beacon"):
        entity = session.create_entity(name="Beacon")
        session.add_component(entity, Appearance, {"size": 3})
    assert session.world.get(entity, Position) == Position(6, 4)
    assert session.primary == entity and session.dirty and len(session.history) == 1
    assert session.undo() == "Create beacon"
    assert (world_fingerprint(session.world), store_order(session.world)) == before
    assert session.selection == [] and not session.dirty
    session.redo()
    session.select(entity)
    session.define_prefab_from_selection("beacon")
    copy = session.spawn_prefab("beacon", position=(2, 1), name="Second")
    assert session.primary == copy and session.world.name_of(copy) == "Second"
    assert "world" in topics and "selection" in topics
    unsubscribe()
```

### Continuous painting and pointer tools

`set_active_layer(name, value=None)` validates the layer and activates paint.
`set_active_terrain(name)` chooses the terrain layer, switches the brush to set
mode and uses the registered terrain id. `brush` holds shape, radius, mode and
value. Layer/terrain/tool changes finish the previous gesture. `fill_region`
uses the active layer and defaults to the brush's value/mode.

For scripted strokes, call begin_stroke, paint_at in world coordinates, then
end_stroke. Consecutive points are interpolated at half-cell intervals, capped
at 400 dabs per move to bound work. Extremely long jumps can therefore exceed
half-cell spacing. Dabs merge into one undo item; ending a stroke seals history
so the next stroke is independently undoable. Brush cells are clipped to the
world. Radius zero still paints the cell containing the point.

The pointer facade accepts viewport-local screen coordinates. In select mode,
pointer_down picks an entity, Shift toggles it, and an empty click clears the
selection unless Shift is held. Dragging preserves the initial grab offset and
clamps Position inside the world. In paint mode, pointer_move continues the
stroke. In spawn mode, pointer_down requires an active_prefab and an inside-world
hit; an unset prefab produces a warning. Always finish a gesture with pointer_up.
Selection remains available during play, while dragging, painting and spawning
require edit mode.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import Position, World
from simworld.editor import EditorSession
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    world = World(20, 8)
    heat = world.define_layer("heat")
    session = EditorSession(world, recent=RecentFiles(Path(folder) / "config" / "recent.json"))
    session.set_active_layer("heat", 2)
    session.brush.radius = 0
    session.begin_stroke()
    session.paint_at(0.5, 2.5)
    session.paint_at(15.5, 2.5)
    session.end_stroke()
    assert (heat.data[2, :16] == 2).all() and len(session.history) == 1
    session.undo()
    assert not heat.data.any()
    entity = session.create_entity(position=(3, 4))
    session.set_tool("select")
    camera = session.viewport.camera
    session.pointer_down(*camera.world_to_screen(3, 4))
    session.pointer_move(*camera.world_to_screen(5, 6))
    session.pointer_up()
    assert world.get(entity, Position) == Position(5, 6)
```

### Play, pause, stop and bounded advancement

`play()` finishes gestures and captures a WorldSnapshot when leaving edit mode;
resuming paused play keeps that same snapshot. pause stops advancement without
restoring anything. stop restores the editable world in place, including store
order, settings, RNG and compatible layer arrays, then returns to edit. Existing
undo history survives. These guarantees have the snapshot boundaries described
above: external resources that cannot be copied can remain shared, and code or
module definitions are not part of the snapshot.

`step_once()` from edit captures the snapshot and enters paused play before
executing one tick. From play or paused it executes one tick and leaves the
session paused. Editing and saving require Stop first. Opening or creating a
scene/project stops an active simulation before replacing the world.

`set_speed` accepts 0.25, 0.5, 1, 2, 4 or 8. `advance(seconds)` accumulates
30 ticks per wall-clock second at speed 1, running at most 20 ticks per call.
Whole ticks beyond that cap are dropped; only the fractional remainder is kept,
so a delayed UI does not build an unbounded catch-up queue. This controls how
often world.step runs, independently of the world's dt. advance returns the
number of completed ticks and returns zero outside play mode. Simulation errors
pause execution and log the error plus a debug traceback; Stop can still restore
the original edit state.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    session = EditorSession(World(12, 8, seed=7),
                            recent=RecentFiles(Path(folder) / "config" / "recent.json"))
    entity = session.create_entity(name="Persistent edit")
    before = world_fingerprint(session.world), store_order(session.world)
    token = session.history.token
    session.play()
    assert session.advance(1.0) == 20
    session.pause()
    assert session.advance(1.0) == 0
    assert session.step_once() == 1 and session.world.tick == 21
    session.stop()
    assert (world_fingerprint(session.world), store_order(session.world)) == before
    assert session.history.token == token and session.world.is_alive(entity)
```

### Session files, schemas and reload

`save_scene(path=None, layers=None)` uses the current path after a first save,
and embedded or sidecar layer storage. It writes editor metadata alongside the
world: camera, view settings, brush/tool, active layer/prefab and storage mode.
The version-1 editor `overlays` field is a list of visible layer names;
`overlay_settings` stores each overlay's ramp, opacity, limits and visibility.
The loader also accepts the earlier development mapping representation. Current
viewport dimensions stay local to the receiving session.

`open_scene` validates the loaded world and editor metadata before adoption.
Successful adoption clears history/selection, records clean state and emits
refresh topics. Failed opens log and raise; component registrations are rolled
back. new_scene also resets the session; an attached project supplies its schemas,
plugins and prefab files. A standalone scene outside that project detaches it.
Recent scene paths are updated only after successful operations.

`new_project` creates the four project directories; `open_project` chooses its
main scene, or creates an empty project world if none exists. Loading registers
schemas/plugins before prefab/entity construction. A save inside the project
persists schemas, and the first save directly in scenes sets main_scene.
`save_prefab_to_project(name)` writes an existing world template; scene-local
templates keep precedence over project defaults. Schema changes, scene/NPZ and
affected metadata participate in the same journaled scene save. Session clean
state is updated only after its confirmed commit; a failed or interrupted write
recovers a complete previous or new version before loading. Scene Save leaves
prefab-file and Python-source saves as separate operations; Save project below
also synchronizes prefab files.

The Qt project workflow also exposes these session methods:

- `create_project(folder, name=None, width=64, height=64, seed=0, example=False)`
  prepares a new world and publishes a complete project with its first scene
  before adopting it. The older `new_project` scaffold API remains compatible.
- `save_project(path=None)` updates the active scene, schemas, recognized prefab
  files and project metadata as one recoverable transaction. A supplied scene
  path must be directly in `scenes/` with the scene suffix. With an unsaved
  project scene, a free `untitled` scene name is selected.
- `save_project_as(folder, name=None)` stages a new project or project copy in a
  sibling directory, then publishes it by rename. It preserves the live world,
  component instances, RNG and history and rebinds plugin source paths without
  executing Python. Owned scenes, schemas, prefabs and saved plugin files are
  copied; installed package dependencies remain external.
- `update_project_settings(name=..., main_scene=...)` atomically persists project
  identity/startup configuration, rejects stale disk metadata and leaves the
  current world and scene history unchanged. These settings are outside Undo.

Project copies require an unused destination outside existing projects. Failure
before publication removes the temporary copy and preserves the live document.
Scene Save/Save As/Save All retain their existing behavior and do not synchronize
prefab files. The save journal recognizes a `prefab` data role; executable Python
is still excluded from scene/project update transactions. Save project as copies
saved Python bytes without activating them; original source drafts stay bound to
their original project. See the [desktop project workflow](desktop-guide.md#create-save-and-update-projects).

`define_schema` and `remove_schema` run undoable migration commands. Plugin
reload is explicitly edit-only and never an undo command. A successful reload
preserves supported live data and marks miscellaneous dirty state. If component
class identities change, the session clears incompatible history and warns;
system-only reload can retain it. A failed reload logs a plugin-scoped error,
returns None and retains the previous working registrations/data.
reload_changed_plugins uses the project's explicit mtime change tracking and
acknowledges successful reloads. Schemas and component/plugin registries remain
process-global; independent sessions do not isolate conflicting names or code.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld.editor import ComponentSchema, DefineLayer, EditorSession, FieldSchema, Overlay
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    root = Path(folder)
    session = EditorSession(recent=RecentFiles(root / "config" / "recent.json"))
    project = session.new_project(root / "habitat", name="Habitat")
    session.new_scene(10, 6, seed=7)
    session.define_schema(ComponentSchema("GuideFlag", [FieldSchema("value", "int", 3)]))
    entity = session.create_entity({"GuideFlag": {}}, name="Beacon", position=(2, 1))
    session.define_prefab_from_selection("beacon")
    session.save_prefab_to_project("beacon")
    session.execute(DefineLayer("heat", default=0.5))
    session.viewport.settings.overlays["heat"] = Overlay("heat", ramp="heat", opacity=0.4)
    path = session.save_scene(project.scene_path("main"), layers="sidecar")
    assert not session.dirty and project.meta["main_scene"] == "scenes/main.scene.json"
    session.open_project(project.root)
    assert session.world.get(entity, "GuideFlag").value == 3
    assert session.viewport.settings.overlays["heat"].opacity == 0.4
    assert session.scene_path == path and session.selection == [] and not session.history.can_undo
```

### Reproducible editor demo project

The [generator](../examples/projects/build_demo_project.py) builds the included
[demo project](../examples/projects/demo_project/project.json) through editor
APIs. Run `.venv/bin/python examples/projects/build_demo_project.py`, or pass
`--out /tmp/my-demo-project` to generate a separate copy. It replaces its named
demo outputs and leaves unrelated files alone. The project is a 96×64 seed-seven
world with a Territory schema, toxin plugin, nutrients field and three prefabs:
forager, sensitive_forager and scout. Its 62 positioned entities include 55 with
Territory and five toxin-sensitive organisms. Open it with
`session.open_project("examples/projects/demo_project")` from the repository root.
The [demo tests](../tests/test_demo_project.py) check repeatable generation,
population composition, clean loading and exact play/stop restoration. This
project is usable headlessly and can be passed to the optional application below.
For a graphical view, run `.venv/bin/python -m simworld.editor examples/projects/demo_project`
after installing the editor extra.

### GUI field values and texture data

[gui_model.py](../simworld/editor/gui_model.py) converts model data into values
that GUI widgets can display. It imports no graphics toolkit.
format_value displays tuple/vector/color numbers separated by commas and
list/JSON values as JSON. parse_text_value accepts comma or semicolon sequences,
optionally enclosed in matching brackets or parentheses. It rejects malformed
or nonfinite data with ValidationError. Component-specific bounds still belong
to the field command.

dpg_color_to_rgb uses the first three 0–255 channels, clamps and rounds them,
and ignores alpha. It does not rescale numbers between zero and one.
rgba_to_texture copies an RGBA image into a flat C-contiguous float32 array,
dividing channels by 255. The returned array is independent of the source pixels.
These adapters prepare data; they do not create a window or widget.

```python
import numpy as np
from simworld.editor.gui_model import (
    format_value, parse_text_value, dpg_color_to_rgb, rgba_to_texture,
)

assert parse_text_value("vec2", "(1;2)") == (1, 2)
assert parse_text_value("json", format_value("json", {"a": [1, 2]})) == {"a": [1, 2]}
assert dpg_color_to_rgb([0.0, 1.0, 255.0, 100.0]) == (0, 1, 255)
texture = rgba_to_texture(np.array([[[0, 128, 255, 255]]], dtype=np.uint8))
assert texture.shape == (4,) and texture.dtype == np.float32
assert texture.flags.c_contiguous and texture[-1] == 1
```

## Optional Dear PyGui application

[gui_dpg.py](../simworld/editor/gui_dpg.py) owns native windows and textures.
It uses EditorSession for world changes, history, simulation and file operations.
The application is imported explicitly with
`from simworld.editor.gui_dpg import EditorApp`; EditorApp is deliberately absent
from the headless `simworld.editor` exports. A machine running scripts, tests or
a simulation server can continue using that package without a graphics toolkit.
Importing gui_dpg without Dear PyGui raises ImportError with
`pip install 'simworld[editor]'` advice.

### Launch and context ownership

From the repository root, install the editor extra and launch the included demo
on a desktop with an available display and OpenGL context:

```bash
.venv/bin/python -m pip install -e '.[editor]'
.venv/bin/python -m simworld.editor examples/projects/demo_project --size 1600x900 --font-size 15
```

The installed `.venv/bin/simworld-editor` command accepts the same arguments.
Both entry points call gui_dpg.main. The optional positional target is either a
project directory containing project.json or a scene/world file. With no target,
the launcher creates a new EditorSession. open_target expands a leading `~`,
resolves the path, then delegates to session.open_project or session.open_scene;
it returns the session. Missing targets and directories without project.json
produce actionable argument errors before creating a native context.

--size parses positive WIDTHxHEIGHT integers, accepting either x or X, and
defaults to 1600×900. EditorApp enforces its 900×560 minimum even when the
requested size is smaller. --font-size requires a positive finite number and
defaults to 15. Invalid syntax exits through argparse with status 2. --help
prints the options without opening a native window; the optional Dear PyGui
package is still required because it belongs to this explicit graphical import.

For an existing session or custom host loop, use the Python API:

```bash
.venv/bin/python - <<'PY'
from simworld.editor import EditorSession
from simworld.editor.gui_dpg import EditorApp

session = EditorSession()
session.open_project("examples/projects/demo_project")
app = EditorApp(session, width=1600, height=900, font_size=15)
app.run()
PY
```

EditorApp accepts an existing session or creates one. Constructor
arguments configure the initial window; native creation happens during setup,
so constructing an app does not create a DPG context. The minimum native window
size is 900×560. One app owns one context in its process; run native operations
on the application thread, and do not share that context with another app.

| Method | Responsibility |
| --- | --- |
| `setup()` | Create the context, configure manual callback management, build themes/fonts and window contents, show the viewport, and subscribe to session/log changes; repeated calls on a ready app return it |
| `frame()` | Drain callbacks, advance the session if playing, refresh dirty models and the viewport, then render one native frame; requires setup |
| `run(max_frames=None, on_frame=None)` | Set up, optionally call `on_frame(app, frame_number)` before each frame, and loop until the window closes or the frame limit is reached; always shut down in finally and return the frame count |
| `shutdown()` | Unsubscribe listeners and destroy the owned context; safe to call again after cleanup |

A host that drives frames itself should call setup once and put shutdown in its
own finally block. The run helper already provides that guarantee. A setup
failure also releases a partly created context. Dear PyGui 2.3.1 intermittently
crashed in its native frame renderer when a context/window was destroyed and
recreated in the same process during repeated lifecycle tests. The application
therefore permits one context lifecycle per process: setup while already ready
is idempotent, but reopening after shutdown raises a clear RuntimeError directing
the caller to start a new process. Native objects from the old context cannot
be reused.

The global theme supplies the dark background, button colors, rounded frames and
a 20×20 minimum for small panels. Toolbar/status themes reduce padding; the
viewport theme removes padding and borders so image coordinates match the pane.
Startup searches a short set of common Linux, Windows and macOS font paths,
binds the first existing font, and otherwise keeps the toolkit default. The
listed font paths do not establish platform certification.

Callbacks are processed explicitly by the frame loop rather than concurrently
on a toolkit worker. `act(fn)` adapts a zero-argument operation;
`cbv(fn)` forwards the callback's app_data value. Both call the same guarded
adapter: an operation error produces a readable error log entry plus a debug
traceback, and the UI can continue. Model commands remain responsible for
validation and atomic state changes.

### Layout and panel invalidation

`compute_layout(width, height)` is a pure helper returning `(x, y, width, height)`
rectangles. It reserves the menu, toolbar and status strips, puts hierarchy and
palette on the left, viewport and console in the center, and a tabbed properties
window on the right. The helper clamps its logical input to at least 640×420;
the actual application enforces the larger 900×560 native minimum. Width caps
on side panels keep the central view positive at smaller sizes.

The application applies those rectangles to these stable tags:

| Layout area | Native tag or child tags |
| --- | --- |
| Main menu | `main_menu`, with `menu_file`, `menu_edit`, `menu_sim`, `menu_view`, `menu_plugins`, `menu_help` |
| Toolbar | `win_toolbar`, `toolbar_body` |
| Hierarchy | `win_hier`, `hier_controls`, `hier_list` |
| Palette | `win_palette`, `pal_controls`, `pal_terrains` |
| Viewport image | `win_viewport`, `vp_body`, `vp_image` |
| Console | `win_console`, `console_controls`, `console_list` |
| Properties | `win_right`, `right_tabs`, with inspector/world/prefab tabs and body groups |
| Status | `win_status`, `status_msg`, `status_info` |

Windows have fixed placement rather than docking or user-resizable panels.
At 1600×900 the viewport pane begins at client coordinates `(270, 58)`.
The native viewport requests desktop position `(0, 0)`, but a desktop window
manager can add decoration offsets; client coordinates and desktop coordinates
must not be treated as interchangeable.

DirtyFlags starts with every panel pending. `on_topic(topic)` marks related
panels; `take(panel)` reads and clears just that flag. Changes can therefore
accumulate between refreshes without rebuilding every panel on every frame.
Session world changes invalidate hierarchy, inspector, world, prefabs, viewport,
toolbar and title. Selection affects hierarchy, inspector and viewport; mode
affects toolbar, title and viewport. Scene changes additionally invalidate the
palette; tool changes affect palette and toolbar. Unknown topics do nothing.
Log subscriptions mark the console separately.

`hierarchy_rows` provides at most 400 rows by default and reports the omitted
count. Unfiltered rows retain tree depth; a case-insensitive name filter produces
flat matching rows, and an exact entity-id string can find its row. clamp_int
provides bounded dialog integer parsing. SHORTCUTS is the mapping displayed by
Help; the application's key/wheel handlers and pointer poller implement those
gestures without importing a graphics toolkit into gui_model.

### Texture ownership and frame order

The native texture registry starts with a 16×16 placeholder. The first usable
viewport size replaces it immediately, resizes the headless viewport and fits
the camera to the world. Subsequent resize requests must remain unchanged for
0.15 seconds before allocating a new texture; requests below 16 pixels in either
dimension are ignored. During settling the image can stretch the existing
texture to the requested pane size. Later texture replacements preserve the
camera center and zoom rather than fitting repeatedly.

Each texture has a unique alias. The application creates the replacement,
retargets vp_image, and only then deletes the old texture. This releases the old
image reference before freeing its resource. Rendering calls the headless
Viewport.render, converts its uint8 RGBA image using rgba_to_texture, and uploads
the flat float32 channels. Terrain/entity composition stays independently
testable in the viewport module.

Each application frame performs these operations in order:

1. Run queued native callbacks, read the monotonic clock, and advance the playing
   session with elapsed time capped at 0.1 seconds.
2. Poll pointer input and update hover information, then refresh toolbar state.
3. Refresh dirty hierarchy/inspector/world panels. In play mode their rebuilds
   are limited to once every 0.25 seconds; pending flags survive that delay.
4. Refresh dirty prefab/palette/title state, settle texture dimensions, and
   transfer viewport invalidation into the render gate.
5. Render/upload if FrameGate allows it, replay dirty console content, update
   status, and submit the native frame.

FrameGate separates toolkit frames from NumPy world redraws. A static edit view
renders once and waits for another request. Playing views render at most 30
times per second by default, even if changes request more frames. Session
advance controls simulation ticks separately and still applies its 20-step cap.
Step 176 completed this scheduling. Steps 177–179 add the visible controls
described below without moving model behavior into the GUI.

### Simulation, hierarchy and palette controls

The toolbar and Sim menu call the existing session Play/Pause, Stop, Step and
speed APIs. The Play label changes to Pause while running. Stop restores the
captured edit state; Step runs a single tick and leaves the simulation paused.
The toolbar displays the current mode and tick, and speed choices are 0.25, 0.5,
1, 2, 4 and 8 times the normal rate. These values affect tick scheduling through
session.advance rather than changing World.dt.

Undo/Redo are available in the toolbar and Edit menu. Their enabled state follows
edit mode and available history; menu labels include the command label. A queued
callback can still arrive after a widget was disabled, so the session's edit
guard remains authoritative. Such an invalid action enters LogModel through the
callback guard and appears in the console when its severity passes the filter.

Select/Paint/Spawn buttons change the session tool, and Frame fits the camera to
the complete world. View menu items toggle terrain, entities and grid. Choosing
a tool configures the pointer behavior described below. The native application
forwards gestures to the same headless pointer methods used by session tests.

Hierarchy rows are native selectables backed by hierarchy_rows. Ordinary
activation selects the row; the callback checks Shift state to toggle selection.
Rows preserve their native item identities across ordinary refreshes and update
their labels, selected state, indentation and drag preview in place. Refresh
only removes rows and handler registries that leave the visible set. This avoids
destroying a row while a selection or drag callback refers to it. At most 400
rows are shown, with a separate omitted count; the filter accepts names without
case sensitivity or an exact entity-id string.

New, Duplicate and Delete use session entity workflows, so their edits enter
history. Rename is available by button, Edit menu or row double-click; its modal
dialog commits with Enter or Apply and closes without an edit on Cancel.
Unparent groups the selected entities into one transaction. Hierarchy rows carry
`simworld_entity` drag payloads. A drop reads its destination entity from the
target row's stored user_data and calls reparent_entity; DPG's callback user_data
argument is not a reliable destination. Cycles and stale rows stay inside the
callback guard and are logged. Reparenting and undo retain exact world state
and component-store ordering.

The palette separates three kinds of control:

| Control | Effect |
| --- | --- |
| Terrain buttons and active layer | Select the terrain layer/id or another named layer for session painting; terrain buttons select the paint tool |
| Brush shape, mode, radius and value | Configure circle/square, set/add/erase, radius from 0 to 24, and a scalar or vector value; changing the brush ends an existing stroke before replacing it |
| Overlay visibility, ramp and opacity | Change display settings for the active real numeric layer; supported ramps are viridis, heat, gray and coolwarm |

Press Enter to commit the brush Value text. Numbers use JSON syntax; vector
values use a JSON array, such as `[1, 2]`. A terrain name is also accepted when
terrain is active and resolves to its id. Values must be finite numeric data
that can broadcast to the layer's per-cell shape. Invalid text leaves the
previous brush intact and logs the validation error. NumPy scalar/vector values
are converted to ordinary Python data for display, and active Value input is
not overwritten during palette refresh.

Fill whole layer uses session.fill_region over the full world and records an
undoable command. Its button is enabled only for a real numeric layer in edit
mode; paused or playing sessions still reject a stale queued fill through the
session guard. Vector fills follow the same per-cell broadcasting rules as
painting. The viewport's Paint tool uses these settings for continuous strokes.

Overlay controls support Boolean, integer and real floating layer data; complex,
text and object layers do not offer those controls or numeric Fill. Existing
overlay limits, ramp and opacity survive visibility changes. Display changes
request a viewport redraw and leave simulation history unchanged. Palette
signatures track layer name, dtype and cell shape plus terrain definitions. A
same-name layer redefinition therefore refreshes available controls; if it makes
a visible overlay unsupported, the GUI disables that overlay and logs a warning
instead of allowing a render failure. A layer switch retains the current brush,
so choose a compatible value before the next edit.

### Inspector widgets and edit lifetimes

[gui_panels.py](../simworld/editor/gui_panels.py) turns detached inspector models
into Dear PyGui controls. InspectorView reads the session's primary selection,
shows its id and name, and creates one collapsible section per component. Rename,
parent selection and component Add/Remove controls call the existing session
workflows. An empty selection displays a prompt instead of stale component data.

All twelve FieldWidget kinds have native representations:

| Model kind | GUI representation |
| --- | --- |
| `float`, `int` | Double-precision numeric input or signed 32-bit integer input; wider integers use text |
| `bool`, `text` | Checkbox or text input |
| `color`, `vec2` | RGB color editor or two-number double-precision input |
| `choice`, `entity` | Labelled combo mapping back to the original value; large entity sets use integer text |
| `tuple`, `list`, `json` | Text parsed through the shared value adapter |
| `readonly` | Display text without an edit callback |

Dear PyGui's integer input cannot preserve a generational entity id outside its
signed 32-bit range. Wider integer fields therefore use decimal text. Entity
fields use named choices up to 600 live entities and text above that threshold;
parsing keeps all integer bits. A Parent.entity edit is routed through
reparent_entity so cycle checks and hierarchy commands still apply.

The view converts widget data before creating a field command: choice labels
resolve to their original values, colors discard alpha, vec2 values become
tuples, and sequence/JSON text uses parse_text_value. The model validates the
result and applies declared numeric bounds through its clamp option. Invalid
input leaves the world unchanged and enters LogModel through the callback guard,
where the console can display its error and optional debug traceback.

Ordinary value changes update existing widget identities. A change of entity,
component structure or required widget representation rebuilds the relevant
view. Refresh never overwrites an active or focused field: it retains the
displayed input and marks the panel dirty again, allowing synchronization after
focus leaves. Parent/component combos and the world/prefab views use the same
rule. Mode changes update enabled states promptly; edit-only commands also
reject callbacks queued before a control was disabled.

### World and prefab panels

WorldView groups detached command rows under Layers, Terrain, Settings,
Resources, Modules and Systems. It displays dimensions/tick and the scheduler's
actual execution order. Layer controls expose bounds, decay, diffusion,
tooltip/color and custom properties; terrain rows expose passability, move cost,
color and properties while retaining readonly ids. Settings and resources use
their model's readonly classification. Module/system enablement and system
priority changes use model-produced commands, so undo updates both the scheduler
and its displayed order.

New layer and New terrain open JSON definition prompts. Their Apply actions
construct DefineLayer or call session.define_terrain; the GUI does not duplicate
their validation. Existing controls are updated in place when possible and
reordered to match the model. World edits require edit mode. Layer overlay
visibility remains a display preference and can change during play.

PrefabView lists available templates, their component names and whether they
have project files. Choosing a prefab sets the active prefab and spawn tool.
Buttons spawn at the viewport center, capture the selected entity under a typed
name, delete a template, or save it to the open project. Spawn/capture/delete
route through session commands; project file saving uses its explicit file
workflow. With Spawn active, a viewport click delegates placement to the session
using the selected prefab and the cursor's world position.

### Scene and project dialogs

File provides New/Open scene, Save/Save as, New/Open project, existing recent
scene paths, a layer-sidecar toggle and Quit. These operations route through
EditorSession. New scene accepts width, height and seed text with the documented
integer clamps. Other file operations use a path text prompt: empty paths fail,
`~` expands, and relative paths resolve from the working directory. This build
does not implement the optional Browse picker.

Before a dirty scene is replaced or File → Quit exits, a confirmation offers
Save, Discard or Cancel. Save completes successfully before the pending action
continues; an unsaved scene first asks for its destination. Cancel preserves the
current world/history. Failed path operations are logged; a prompt whose Apply
fails directly remains available to correct. Save is disabled outside edit mode;
the confirmation then explains that Stop is needed to save, while Discard remains
available.
The native window-manager close button is not intercepted by this confirmation;
its dirty-close behavior has not been acceptance-tested.

The sidecar checkbox selects embedded scene arrays or a `.npz` sidecar for later
saves. Existing-path recents refresh from the session's RecentFiles store. These
controls reuse the journaled-save, schema/plugin loading and failure behavior
described in the scene/project section; the GUI does not implement a separate
file format or save transaction.

### Component schema dialog

Edit → Define component opens SchemaDialog. Choose a registered user schema or
create a new one, then edit its category, description and field rows. Each row
has a name, type, default and tooltip; numeric rows also accept min/max and choice
rows accept a JSON list of distinct nonempty strings. Supported schema types
are float, int, bool, str, vec2, color, entity and choice. String/choice defaults
are plain text, Boolean defaults use JSON `true`/`false`, and vector/color defaults
accept comma-separated numbers. Changing a row type resets its default and
enables the metadata relevant to that type.

Apply constructs FieldSchema/ComponentSchema and calls session.define_schema.
The model owns generated classes, validation and migration of live instances.
Existing schema names cannot be renamed in this dialog. Delete calls
session.remove_schema; both Apply and Delete enter history and can be undone in
edit mode, including restoration of migrated or removed component data. Failed
validation keeps the dialog open, displays the error beside its buttons and
also logs the callback failure. Cancel closes without changing the schema.

### Plugin and help menus

Plugins can reload all changed project plugins or an individual loaded plugin.
Reload commands require edit mode and preserve the session's transactional
rollback behavior if plugin execution fails. The menus refresh loaded names and
enabled states as the scene/project changes. Reload changed and New plugin file
require an open project; individual loaded plugins can also be reloaded outside
a project.

New plugin file asks for a Python module name and delegates to the project's
exclusive file creation method. Existing files are never overwritten. Creation
writes a starter file and logs its location; reopen the project to load that new
plugin. It does not execute the newly created source immediately.

Help → Keyboard shortcuts displays the implemented gesture mapping and explains
the viewport and text-focus guards. About displays package and Dear PyGui
versions. These dialogs use the same guarded callback path as editing actions.

The following distinction matters when extending the front-end:

| Existing session behavior | Visible GUI through Step 187 |
| --- | --- |
| Play/pause/stop, stepping, speed and history | Toolbar and Sim/Edit controls |
| Selection, entity creation/deletion/duplication, rename and hierarchy changes | Hierarchy rows, action buttons/menu items, rename dialog and drag payloads |
| Brush painting, interpolation, pointer picking/dragging, pan and cursor zoom | Brush/fill controls and frame-polled pointer capture, plus wheel/key handlers |
| Field/component edits and world/prefab command models | Inspector/world/prefab widgets and validated command callbacks |
| Scene/project I/O, schema edits and plugin reload | File prompts, recents/dirty confirmation, schema editor and plugin menus |
| Structured logs and session title | Filtered colored console, startup replay, dirty title and per-frame status |

The shared command and session tests remain the state oracle. GUI tests verify
that widgets reach those APIs and refresh their displayed state; they do not
replace exact do/undo/redo and failure checks in the model.

### Pointer coordinates and captured gestures

The image shown by Dear PyGui can temporarily have different dimensions from
the renderer's texture while a resize settles. _viewport_point first subtracts
the image's actual client-space origin, then scales its displayed coordinates
into the headless camera's width and height. Session picking therefore receives
camera pixels, even during that temporary stretch. Native desktop coordinates
and window-manager decorations never become world coordinates directly.

Each frame polls the left and middle mouse buttons and compares their state
with the preceding frame. A new press must begin over vp_image. Once a gesture
starts, the application retains its button and latest camera-space point until
release, including movement or release outside the image. Release calls
session.pointer_up for a session gesture, ending a stroke or entity drag as one
undoable operation. Opening a modal also ends the active gesture. Shutdown ends
it before destroying the native context.

Middle drag and Space+left drag pan the camera without changing simulation
history. Other left presses call session.pointer_down with the current Shift
state, followed by pointer_move while held. The session owns selection, drag
offsets, brush interpolation and prefab placement. Shift+click toggles an
entity's membership in the ordered selection. The native layer refuses a new
Paint or Spawn gesture outside edit mode and logs one warning for that press;
the session remains responsible for all other edit-mode validation.

The wheel handler zooms by `1.15 ** delta` around the cursor while the image is
hovered and no modal is open. Camera movement requests a render without changing
world state. Hover reporting uses the same coordinate conversion and reports
the cell and terrain name, or “outside the world.”

### Keyboard focus and shortcut dispatch

Key and wheel callbacks run through the guarded callback adapter when the
frame loop drains Dear PyGui's callback queue. Ctrl and Shift accept either
left or right modifier key. The key dispatcher implements these actions:

| Keys | Action |
| --- | --- |
| Ctrl+N / Ctrl+O | New/Open scene prompts |
| Ctrl+S / Ctrl+Shift+S | Save/Save as |
| Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z | Undo/Redo/Redo |
| Ctrl+D / Delete / F2 | Duplicate/Delete/Rename selection |
| F5 / Shift+F5 / F10 | Play or pause/Stop and restore/Step once |
| F | Fit the world, when the pointer is over the viewport |
| Q / B / P | Select/Paint/Spawn tool, when the pointer is over the viewport |

An open application modal suppresses every application shortcut. Otherwise,
_typing inspects the focused item's type and recognizes Input, Drag, Slider,
ColorEdit and Combo controls. Dear PyGui 2.3 can return a parent group from
get_focused_item even while a child input is active. The dispatcher therefore
also checks native active/focused state on value controls when a key arrives.
The real-input regression verifies that Delete and Ctrl+D cannot edit entities
while the hierarchy filter is being typed, and that blurring it restores
shortcuts. While a value control has focus, it retains Delete, letter
keys and Ctrl combinations for editing its value; only F5/F10 continue to the
simulation dispatcher. This also means Ctrl+S inside a focused text input does
not save the scene. Click outside that control or use the File menu to save.
The dispatcher still reaches the session's edit guard if a shortcut attempts a
world edit while playing or paused; a disabled button is not its only defense.

### Console replay and per-frame status

The console reads the session's existing LogModel, including entries recorded
before setup. Its initial dirty flag causes startup replay; subsequent log
notifications mark only the console for refresh. The severity choice is a
minimum: info shows info, warning and error, while debug also shows callback
tracebacks. The native text colors are gray for debug, pale for info, amber for
warning and red for error.

Two bounds apply independently. LogModel retains 1,000 entries by default;
the console formats matching entries, splits multiline messages and displays
only their newest 400 lines. A single long traceback therefore cannot create an
unbounded number of native widgets. Clear removes retained model entries and
marks the console dirty explicitly. Auto-scroll schedules movement to the
bottom over three following frames so native child-content measurements and
delayed scroll requests settle after rows grow. A native visibility assertion
checks the newest row, rather than only its existence. The controls stay outside
the scrolling child console_scroll; turning auto-scroll off preserves the user's
scroll position.

The title combines the application name with session.title: scene name, `*`
when dirty, and the project name when present. Per-frame status adds entity
count and the current hover cell/terrain, plus camera zoom and an estimated
frame rate. The estimate smooths reciprocal elapsed frame time using 90% of the
previous value and 10% of the newest sample. It measures toolkit frame cadence;
FrameGate may render the NumPy viewport less often, and the simulation has its
own fixed-step clock and advancement cap.

### What the real-window checks establish

[test_editor_gui_smoke.py](../tests/test_editor_gui_smoke.py) starts isolated
child processes through [editor_gui_runner.py](../tests/editor_gui_runner.py).
This prevents a native crash from terminating the pytest process while retaining
the child's diagnostics. Missing Dear PyGui, display access or a recognized
X/OpenGL setup failure is an explicit skip; an application assertion or an
unexpected native exit remains a failure. Each child has an isolated recent-file
location. The runner uses Xvfb when available, otherwise the current DISPLAY,
and requests software OpenGL.

Through Step 184, fifteen real-window scenarios passed on the available Linux
display with Dear PyGui 2.3.1. They covered a five-frame context probe,
lifecycle/failed-setup cleanup, guarded callback errors, actual shell positions
and minimum sizes, texture
upload and stable resizing, and frame ordering/dirty refresh throttling.
A 65-frame demo test invoked session Play/Stop programmatically, observed tick
advancement, and compared the restored world fingerprint and component-store
order. Later scenarios invoke toolbar/menu, hierarchy and palette callbacks,
check exact undo of reparent/rename/terrain edits and scalar/vector fills, and
verify rejection/logging of invalid actions. They also cover stable hierarchy
rows, the 400-row cap, filtering, overlay settings and layer redefinition.
Application framebuffer captures were inspected for terrain, organisms and
layout during Steps 175 and 179.

The five newer scenarios exercise all twelve inspector kinds, exact field and
component undo, focused-input preservation and edit-mode guards; world/prefab
commands and scheduler-order restoration; scene/project Save/Open, sidecars,
recents and canceled or failed dialogs; schema validation/migration/delete with
undo; and plugin reload rollback, exclusive file creation and Help/About.
The fifteen-scenario run passed in 14.66 seconds. Their interaction callbacks
remain programmatic rather than physical input.

Steps 185–187 add a native controlled-sensor scenario for frame-spanning pointer
capture, release outside the image, exact drag undo, Shift selection, both pan
gestures, cursor-anchored zoom and typing/modal shortcut guards. A console
scenario checks startup/error replay, severity colors/filtering, entry and
multiline bounds, disabled auto-scroll, Clear and title/status updates. Launch
tests check parsing without a native context; two isolated native scenarios
open a scene through python -m simworld.editor and a project through the installed
simworld-editor command for five frames each.

The widget scenarios call registered callbacks programmatically, including drop
and double-click callbacks; the routing scenario supplies controlled native
sensor values across frames. These establish native-window/model integration
without claiming physical held mouse/keyboard acceptance. The separate
[editor_capture.py](../examples/editor_capture.py) harness drives actual X11
buttons and hotkeys held across six rendered frames. Text characters are
submitted through xdotool between frames, avoiding lost repeated characters.
The Step 188 run passed **29/29** checks; its generated
[result file](../out/editor-capture/editor_verification.txt) names each outcome
and every unexercised path. Six application-only screenshots were inspected.
The harness exposed and led to fixes for native focused-group reporting and
stale console scroll maxima. It checks exact fingerprints and store order for
undo/redo and Play/Stop, native numeric inspector typing, menu/schema navigation
and the actual visibility of failed-Open console errors.

The final Step 184 regression run,
`.venv/bin/python -m pytest -o addopts='' tests -q`, passed **1,793 tests** in
24.79 seconds, including all fifteen native scenarios with display access and
software OpenGL; that run had no skips.

Display access restrictions or unavailable Xvfb/xdotool can prevent a particular
GUI check; a restricted process without X socket access reports an explicit
skip. Native Windows/macOS behavior, hardware OpenGL and other desktop
arrangements remain unverified. The Phase 9 gate passed with **1,806 tests in 33.75 seconds, no skips**,
plus the 29-check real-input run. Physical-input gaps remain: inspector widgets
other than Position.x, New terrain/layer and Save/project/recent dialogs,
schema Apply/Delete, plugin menus, prefab spawning, Shift selection and invalid
hierarchy drops. Callback/model tests cover many of those paths; they are not
claimed as physical-input acceptance.

## Optional native desktop application

The Qt frontend provides independent desktop windows for editing entities,
component definitions, systems and world data beside the Simulation viewport.
It reuses the existing engine, session, commands and scene formats. The
[desktop workflow contract](../plans/editor-v2/workflow-contract.md) specifies
shared ownership; the [progress log](../plans/editor-v2/progress.md) records the
current implementation and native acceptance work. The original 194-step gate
does not certify this newer frontend.

### Contextual field and action help

The five native windows and their dialogs expose hover tooltips, **F1** on the
focused control and Qt **Shift+F1** point-and-click help. Each window has a Help
menu with help mode and a format reference. The
[desktop guide](desktop-guide.md#input-help-and-formats) explains the user flow.

`help_content.py` holds presentation-only text and pure descriptions. Ordinary
instance rows combine the existing `FieldWidget` type, bounds, reflected default,
choices and tooltip with the field’s purpose. World rows describe the actual
setting/resource or layer/terrain property; layer help reads existing dtype and
per-cell shape metadata. Brain/action parameters use their existing typed
schemas. Required parameters do not advertise `null` as a usable default.
Factories, policies and handlers are never invoked to generate help.

`gui_help.set_help()` attaches tooltip, escaped rich-text WhatsThis content,
status text and an accessible description. Availability reasons remain alongside
the purpose when a control becomes disabled or stale. `set_item_help()` and
`set_table_help()` describe table values and column headers; F1 also resolves
the current table cell and its editing delegate. For a new control, supply
specific help with these helpers or add its real owner/attribute to
`CONTROL_HELP`; generic text-format hints are a fallback.

The existing application event filter decorates editor-owned widgets on Show,
refreshes explanations on tooltip/help requests, and routes F1 before the modal
shortcut barrier, allowing help inside dialogs.
It uses the key event’s receiver during window focus transfers. Help does not
publish a model event, rebuild forms, change focus, Apply text or alter scene
history. It does not give native file pickers new application-specific behavior.
The retained Dear PyGui frontend keeps its existing help system.

The [context-help verification record](../plans/editor-v2/context-help-verification.json)
records the focused regression suite and the private X11 checks for actual
hover, F1, Escape and Shift+F1/Apply behavior. This follow-up does not replace
the historical release/platform acceptance records.

### Installation and launch

From the checkout root, install the optional `desktop` extra:

```bash
.venv/bin/python -m pip install -e '.[desktop]'
.venv/bin/python -m simworld.editor.desktop examples/projects/demo_project
```

The equivalent installed command is:

```bash
.venv/bin/simworld-desktop examples/projects/demo_project
```

The optional target is a project directory or a scene/world file. For a scene,
use `examples/projects/demo_project/scenes/main.scene.json`; omit the target for
a new session. Both launchers support `--help`. They do not accept the DPG
frontend's `--size` or `--font-size` options. Use the desktop window controls to
resize the views.

The extra requests `PySide6-Essentials>=6.8,<7`. A graphical desktop and the
operating system's Qt platform libraries are required. Core engine, commands,
session and desktop-controller/model imports remain independent of Qt. Qt
widgets are imported explicitly from `simworld.editor.gui_qt`. No Qt/DPG event
loops run together: choose one frontend per editor process.

`python -m simworld.editor` and `simworld-editor` retain their existing Dear
PyGui launch behavior and `editor` extra. Installing `desktop` does not replace
those entry points.

### Welcome, document identity and project navigation

Without a target, startup offers recovery first and then Welcome for a blank
session. Welcome offers Create world, Open project, Recent projects and Try
example. Missing recent folders can be located or removed from preferences;
removing a recent entry never deletes project files. Keep working closes the
welcome screen without replacing the document. File → Welcome reopens it.

Create world uses `NewWorldDialog`: integer width/height from 1 through 1024,
an exact nonnegative decimal seed, and Empty world or Moving agents. Its summary
shows cell and agent counts before allocation. Moving agents creates at most
twelve named entities with Position, Appearance, Mover and a random-walk Brain.
Welcome creates a standalone document; File → New scene retains its project and
inherits project definitions. Cancel leaves drafts, selection and history alone.

File Open scene, Open project and Save As use Qt file/folder selectors. File →
Enter a path provides explicit text fallbacks, including home expansion.
Save As appends `.scene.json` when no supported JSON suffix is supplied;
`.json`, `.json.gz`, `.scene.json` and `.scene.json.gz` remain supported.
Selecting a path is not a successful open or save. `prepare_scene` and
`prepare_project` validate data, schemas, metadata and code on a detached
candidate while restoring the four global registration maps afterward. Only
`PreparedDocument.adopt` publishes registrations and replaces the session.
Invalid input preserves the current Preview/Paused world and its Stop snapshot.

Draft/unsaved decisions are collected before applying them. If Save changes the
scene or shared project inputs about to be opened, the candidate is prepared
again against the completed save. A project-bound New likewise refreshes its
inherited definitions using the wizard specification already accepted. This
prevents stale data or schemas from replacing just-saved work. Reopening creates
a fresh world and runtime caches, and uses current plugin source. Trusted Python
setup can run during validation and again after an overlapping save; external
side effects are outside rollback. A failure after a completed Save preserves
that save rather than pretending it never occurred.

`desktop_model.document_identity(session)` describes unsaved, standalone and
project sources. Shared titles show the dirty marker and project name; the
compact wrapped status shows the filename and last manual-save result. Hover for
full source/project paths. `session.last_successful_save` is initially `None`;
after a durable manual save it contains a Path under `path` and an aware UTC
datetime under `saved_at`. Failure, Cancel and autosave leave it unchanged.
Adopting another document resets it; opening a file does not claim it was saved
in this session. Save As outside the project detaches project association only
after successful commit. This receipt is transient UI state, not scene metadata.

File → Project browser opens one reusable modeless navigator. `project_entries`
indexes scene, prefab, schema and plugin files in their project directories;
it does not import Python or interpret definitions. Sidecar NPZ files and
private `_*.py` helpers are not independent documents. Escaping/broken links
are diagnostics. Refresh preserves a selected file and current authored work;
if that selected file vanishes, its missing row and full path remain visible.
Only available scene entries open, through the same `document_action('open')`
Save/Discard/Cancel and draft policy used by the File menu. Other types show
their locations and purpose. Opening/closing the browser adds no world, history
or simulation timer. Loaded owned project plugins can be drafted separately
through Systems; browsing a project entry itself executes no source.

Scene envelopes write plugin directory references relative to their destination
and omit redundant `plugin:...` module `options.file`. Moving the directory tree
therefore preserves loading and reload. Old scenes with absolute file metadata
still load through explicit/relative plugin directory lookup; that saved file
metadata is never executed. Engine `World.to_dict()` retains runtime file paths
for its existing inspection contract. The move/reload tests remove the original
directory and verify behavior from the moved source, including gzip/NPZ scenes.

### Windows and shared model ownership

**Ctrl+Shift+P** opens action search from any editor, including while a text field
has focus. Search by command, shortcut or help text. Unavailable commands stay
visible with an explanation. Enter runs the selected available action after the
search dialog closes; Escape leaves current work alone. Menus, history toolbars
and search use the same guarded commands. Typing in a field retains local text
Undo/Delete behavior. `editor_actions.ACTION_CATALOG`, `action_state` and
`search_actions` provide the metadata and search without importing Qt.

Each auxiliary editor has vertical section splitters and a View menu. Sections
have minimum sizes and the final visible section cannot be hidden. Hiding a
section preserves its input drafts and releases hidden keyboard focus. Window
geometry, section sizes and section visibility persist through QSettings and
never become scene content. Window → Reset workspace restores reachable geometry
and default sections when preferences or monitor arrangements change.

Window → Workspace presets offers Build (Simulation, Entities, World), Inspect
(Simulation, Entities, Components, World) and Code (Simulation, Components,
Systems). A preset keeps an omitted window visible when it owns pending drafts,
with a readable status notice. It never applies or discards form text. Presets
reuse the existing windows, history and simulation timer; restart restores their
saved visibility and layouts. Position restoration remains best effort under
the current compositor and available screens.

Window actions open or raise Entities, Components, Systems and World as genuine
top-level windows with separate OS handles. They are views of the same session;
moving a form to another monitor does not create another simulation. There is
one window per role. Closing a clean auxiliary window leaves the world and
other windows running; it can be reopened through any window's Window menu.

| Window | Supported operations and boundary |
| --- | --- |
| Simulation | Render the existing software RGBA viewport; select/drag, paint, pan/zoom and route spawning; shared Play/Pause/Step/Stop and history controls; scene New/Open/Save/Save As/Save All review/Quit |
| Entities | Search the hierarchy by name or complete generational ID; create/duplicate/rename/parent/delete; edit serialized instance fields and add/remove component instances |
| Components | Inspect registered field types/defaults/constraints, Python ownership and usage counts; view source; review affected usages and data loss before supported user-schema migration/deletion |
| Systems | Display execution rank/registration sequence, declared reads/writes and module gates; edit stage/order/frequency and system/module enablement; preview next-pass eligibility; inspect source, draft/save owned project plugins and explicitly reload saved Python |
| World | Edit supported settings and JSON resources, define/edit layers and terrain, configure brushes and choose numeric overlays; dimensions and reserved runtime resources remain read-only |

Entity selection is shared and uses full generational IDs. Selecting a type or
system changes that window's local choice. Editing an entity's Position changes
that instance, while a user-schema edit changes the type definition. Remove
component and Delete user type are separate operations. Hierarchy filters and
collapse state are presentation preferences over the complete entity model.

`DesktopController` owns the session-operation boundary. It seals independent
edits, batches synchronous session topics until the operation completes and
prevents reentrant mutations during publication. A document epoch and fresh
logical binding identity protect forms after replacement, Stop, undo, deletion,
schema changes and reload. The controller and all live-world reads/mutations run
on the GUI owner thread.

One QTimer drives bounded `session.advance()` calls. Window painting never steps
the world. Opening more windows cannot add another clock. `frame_image()` copies
renderer bytes into an owned QImage. Viewport coordinates use Qt logical pixels
for both image size and pointer mapping; monitor scaling still requires recorded
native testing. Releases outside, focus loss and Escape settle gestures and
clear capture. Existing freehand strokes retain already applied cells;
rectangle/line previews remain detached until a normal left-button release.

The [EV2-088 interaction baseline](../plans/editor-v2/interaction-baseline.md)
retains 27 fresh workers across 1,000/3,000/10,000 entities and one/five visible
windows. It separates callback work, painting, native input/IPC and whole-process
memory, with exact source and dependency provenance. The measured pre-hierarchy
runtime is archived. At 10,000 entities, all-five refresh plus pending paints had
median/p95 344.32/414.94 ms on the recorded machine; this is an inspection stress
case, not a realtime capacity promise. Later hierarchy ranges bound Qt row
materialization, while the complete model still traverses all relevant entities.
No performance gain is claimed without the planned EV2-095 comparison.

### Browsing the entity hierarchy

Entities searches names case-insensitively or matches one complete generational
ID. **Require all components** combines comma-separated registered names with
the text filter. An entity must have every requested component. Unknown names
show a diagnostic and zero matches; browsing creates no missing component store.
A matching parent does not automatically match its descendants. Unmatched
ancestors remain labeled **Ancestor context**, preserving the path to a match.
The count distinguishes direct matches, ancestor context, the total population
and rows hidden by collapsed branches.

Click **Expand/Collapse** in the Branch column without changing entity selection,
or use **Expand all/Collapse all**. Active filters temporarily reveal matching
paths and disable collapse controls. Clearing the filters restores the saved
collapse state. Hidden selected IDs and the primary entity remain selected;
instance drafts stay bound to that primary. Ctrl/Shift selection retains selected
entities hidden by the presentation. An ordinary deliberate selection can replace
the selection. Changing documents clears collapse state; dead generations cannot
redirect a branch action to a reused slot.

`hierarchy_model.build_hierarchy_model(world, text_filter='', components=(),
collapsed=())` returns immutable `HierarchyModel`/`HierarchyModelRow` objects
without importing Qt. The keyword-only filters produce all visible rows before
any GUI row window. Rows include full ID, label, depth, effective parent,
retained children/expansion and direct-match/context flags. Counts describe
total, matching, filtered, visible, context and collapsed rows; unknown component
names and filter activity are explicit. The cycle-safe slot-order forest cuts
malformed cycles deterministically. Ancestor retention uses one reverse pass,
including very deep paths, and never changes caller collapse sets, selection,
history, stores or RNG. The older Dear PyGui `gui_model.hierarchy_rows` keeps its
existing capped adapter; the Qt editor uses the new complete model.

Qt materializes at most **400 rows per range**. The range label shows its first
and last row within the complete filtered/expanded result. Use **Earlier rows**,
**Later rows**, **First row** (one-based), or the labeled range scrollbar to
choose another range. Ordinary tree scrolling stays inside that range. This is
an explicit range browser; its internal tree scrollbar does not represent every
entity in the world. **Reveal primary** scrolls within the current range or
opens a range containing that full ID. It does not clear filters, expand hidden
branches or change selection. Name/component filters position the range near
the first direct match, retaining nearby ancestor context.

Off-range selection and pending instance fields survive range changes. A
recycled row never supplies a new entity through its old index: branch and
selection handlers validate the document and full ID. Document replacement
rejects an old range request; deletion/reparenting and Undo rebuild from the
current complete model. A retained range anchor follows its same full ID where
possible. The pure `hierarchy_window.hierarchy_window(model, start=0, limit=400)`
returns immutable rows/start/exclusive-stop/total/limit/max-start. It clamps
starts, supports a short final tail and preserves exact source row identities.
It neither imposes a cap on the complete model nor mutates it.

### Native keyboard editing

The native desktop uses one shared shortcut dispatcher. Its scope follows the
focused control; opening another editor does not install another set of scene
actions. Tab/Shift+Tab move between controls without applying a draft. Input
labels have buddies and explicit accessible names where the core editing paths
need them. Passive refresh retains the input widget, focus, caret and local Undo.

| Focus or operation | Keyboard behavior |
| --- | --- |
| Instance/resource ValueRow input | Plain Enter or keypad Enter validates and applies that field once. Invalid text stays visible. Escape discards only that field's pending draft; other drafts remain. |
| Text, editable choice or spin input | Text Undo/Redo, Delete and normal editing remain local. F5/F10 do not start or step the world. |
| Viewport or entity hierarchy | Delete and Ctrl+D invoke the shared Delete/Duplicate actions. Other panels and unrelated buttons cannot trigger these actions. |
| Core editor, outside text input | Ctrl+Z/Ctrl+Y (or Ctrl+Shift+Z) use shared scene history. F5 controls Play/Pause, Shift+F5 Stop, and F10 Step when available. |
| Core editor | Ctrl+N for New, Ctrl+O for Open, Ctrl+S/Shift+Ctrl+S for scene Save/Save As, and Ctrl+Shift+P for shared action search. Modal and action-availability guards still apply. |
| Retained Python source buffer | Ctrl+S saves that source file. Enter inserts a newline and text Undo stays local. Scene Save and code Reload remain separate explicit operations. |
| Hierarchy tree | Up/Down, Home/End and Page Up/Down navigate the complete filtered model, crossing row ranges. Left collapses an expanded branch or moves to its effective parent; Right expands a branch or moves to its first child. Filters keep matching paths expanded. |
| Custom dialog | Escape follows the dialog's Cancel/reject behavior. Enter on a focused button activates it once; Space uses native button behavior. An unrelated first button does not become an accidental default. |

Custom dialogs retain only deliberately chosen defaults: Create in the entity
creator and Cancel in source conflict/activation reviews. A table-cell delegate
commits its cell on Enter without also running the dialog action. Explicit input
handlers, such as multi-field validation and action search, still run. Qt's own
file dialogs, input prompts and message boxes retain their native keyboard
behavior. Multiline source text is never treated as a single-field commit.

`gui_keyboard` contains the small Qt helpers for text-input classification,
explicit focus paths, marked dialog defaults and ValueRow Enter/Escape handling.
`DesktopShortcuts` remains the shared action router, and `HierarchyTree` delegates
plain navigation keys to document/full-ID checked full-model navigation. Modified
viewport tool keys do not fall through into plain painting or selection tools.
These are keyboard workflow checks, not a screen-reader certification.

### Desktop appearance and readable layouts

Choose **Edit → Display preferences…** from any native editor, or find it in
shared action search. Light and High contrast use light backgrounds so the
existing error, success and warning text remains readable. Text size ranges from
**8 to 22 points**. The dialog stages its controls; **Apply appearance** changes
presentation and saves the preference, while Close/Escape leaves unapplied
choices alone. Applying keeps the dialog open. Validation and disabled states
retain text labels and standard control states rather than relying on color.

Qt uses logical font sizes and its display scaling. Larger text may require
scrolling or resizing. Native editor content has an outer scroll area, retaining
the same splitter, panel and input objects. Instance forms keep their own field
scrolling; the hierarchy's explicit row-range controls remain separate from
these content scrollbars. After a font change, a deferred scroll reveals the
same focused input once layout has settled, without moving focus or resetting
its draft. Source-buffer actions occupy two columns inside
scrollable content. Tool feedback reserves two font-relative lines, so a font
change does not clip it to an old pixel height. These changes keep controls
reachable without resetting input text or reconstructing the document.

`gui_appearance.AppearanceSettings(theme='light', font_points=10)` is immutable
and validates the two theme keys (`light`, `high_contrast`) and whole-number
8–22 range. `AppearancePreferences(qt_app, settings)` reads the desktop
`QSettings`, exposing `current`, `apply(theme, font_points)`, `changed` and an
idempotent `close()`. Missing/invalid stored values use safe defaults; the
original application font supplies the default size where valid. The only
persisted keys are `appearance/theme` and `appearance/font_points`.
`AppearanceDialog` is the staged Qt form. These are optional Qt interfaces;
engine and headless editor imports do not require them.

Font, palette and application stylesheet belong to the shared QApplication.
The service captures their original values once and maintains ordered live
owners: the most recently created/applied desktop supplies the visible style.
Closing another owner leaves it alone; closing the active owner restores the
latest remaining owner's preferences; closing the last restores the original
values. Failed desktop construction releases its lease and partial subscriptions
so it cannot leave a prior live desktop styled by an unusable owner. Each desktop
still stores its own chosen preferences. Native fonts,
palettes and layouts change in place: the service does not call session edits,
refresh/rebinding, source Save or plugin Reload. Appearance changes preserve
pending fields, source documents, focus/caret/selection, local Undo, history,
world/store order, RNG and simulation time. No extra simulation timer is created;
queued, QObject-bound presentation callbacks reveal retained focus after layout.
Qt caches resolved fonts and palettes for stylesheet rules, including color-only
rules. When global presentation changes, the service refreshes existing style
caches so bold headings, validation text and source controls inherit the current
size. It does not assign individual fonts or replace text documents. An idle
viewport resize changes presentation without sealing unrelated scene history;
active gestures still finish under the normal resize boundary.

Palette checks cover actual active/inactive/disabled foreground/background
pairs, placeholders and selection, plus existing inline feedback colors. That
bounded contrast evidence and keyboard behavior do not establish complete
assistive-technology support. Available native scaling and accessibility probes
are recorded separately; untested physical monitor and platform combinations
remain explicit limitations.

### Native scaling and accessibility evidence

EV2-093 uses two isolated native X11 cases: DPR 1 with 1800×1000 logical pixels,
and **emulated uniform DPR 1.5** with 1200×667 logical pixels on the same
1800×1000 virtual screen. The latter is not physical mixed-DPI hardware. Qt and
external X11 observations verify logical/physical move and resize coordinates;
actual pointer positions are checked after converting global logical points.
A real external offscreen move is followed by the existing placement-recovery
API, explicitly labeled separately from native input.

Both cases use xdotool to focus separate windows, open/cancel a tool choice,
type a detached instance-field draft and cancel it with Escape. World values,
store order, RNG, selection, history and simulation time remain unchanged. The
single simulation timer is inactive, and controller advance calls stay zero.
After those input checks, a labeled presentation API phase applies High contrast
at 22 points and checks retained focus, styled heading/error font sizes and the
focused input's visibility. That phase is not a claim of native preferences-dialog
input; its staged dialog has separate Qt workflow coverage.

The probe queries Qt's accessible roles, names, descriptions, values, states,
action names and key bindings. A disposable private DBus session also exposes
the application to an **external gdbus/busctl client** through AT-SPI. Bounded
queries reach the editor window and named Position.x field, state words and
an action interface. No accessible action is invoked and no screen reader is
being driven. Exposing these objects does not establish reading order,
screen-reader usability, complete graph/viewport semantics, or accessibility
certification. The hierarchy exposes its currently materialized range; keyboard
navigation can reach the complete filtered model separately.

The wrapper clears inherited bus addresses, forces a native xcb child even when
the test parent uses offscreen Qt, and isolates the process group. Timeout cleanup
terminates its private bus and probe descendants; it does not use a host
accessibility bus. Reports retain source/helper and PNG hashes, screen geometry,
actual native coordinate targets, toolkit/client observations and test limits.
Widget captures show observed native outcomes; they are not photographs of
physical monitors.

**NOT RUN:** physical dual monitors, physical mixed-DPI/per-monitor transitions,
Orca or other screen-reader acceptance, full Wayland workflows, Windows and
macOS. At that gate, the configured runtime did not expose a usable Wayland socket, and Orca was
not installed. A later [WSLg startup follow-up](../plans/editor-v2/wslg-startup-verification.json)
found the compositor socket under `/mnt/wslg/runtime-dir/wayland-0` rather than
the selected user runtime directory. Explicitly selecting that socket verified
five-window startup, rendering and disposal; it does not establish full Wayland
native-input, physical-monitor or screen-reader acceptance. The
[desktop guide](desktop-guide.md#linux-display-startup) gives the tested command.
One-screen movement/recovery, contrast checks and emulated scaling cannot
establish those unavailable configurations. The [batch verification record](../plans/editor-v2/authoring-scale-batch-verification.json)
links the retained evidence and the fresh combined regression results.

The fresh batch completed on **7 December 2026**: **3,693 tests passed, zero failures/skips, in 607.66s**.
Nine native reports passed 102 assertion groups; counts include repeated
scale/earlier inspector assertions rather than that many unique workflows.
All 331 frozen code/config hashes match before and after the suite. Reviewed
captures show a [native field draft at DPR 1](artifacts/editor-v2-accessibility-dpr1-field-draft.png),
[the same input domain at emulated DPR 1.5](artifacts/editor-v2-accessibility-dpr150-field-draft.png),
[22-point High contrast with a retained focused field](artifacts/editor-v2-accessibility-dpr150-high-contrast.png)
and [the current source-buffer layout](artifacts/editor-v2-authoring-scale-source-buffer.png).
The earlier workspace fixture failure and its physical-scroll correction are
retained in the record; the completed combined rerun passed that workflow too.

### Instance fields, selection and behavior forms

Entities distinguishes instance values from type definitions. Identity includes
the complete generational ID. Position, Appearance, Brain, Energy and Mover lead
the field groups; field search changes presentation only. **Open type in
Components** selects the registered definition without applying an instance
draft. Constraints and validation errors sit beside the input. Invalid text
remains available for correction while the last valid value and history remain
unchanged.

**Reset field/component** uses the registered default snapshot, including the
registration-time example of a default factory. It does not call factories or
constructors while browsing/resetting. Each applied mutable default is an
independent copy. Required fields without defaults, readonly/runtime fields and
invalid defaults explain their exclusions. Component reset changes supported
fields only, as one undoable command; pending drafts must first be resolved.
`inspector_tools.reset_plan(world, entity, component, field=None)` describes
detached values/exclusions; `reset_command(...)` constructs the edit. Clearing a
Parent default follows `ReparentEntity` and removes Parent rather than leaving a
new dangling relationship.

Several selected entities replace the primary form with shared fields, **mixed**
markers and excluded-component counts. Equal `None` is distinct from mixed data.
`selection_tools.inspect_selection(world, entities)` returns ordered IDs and
detached values/metadata. **Edit all** captures every target/base, retains invalid
input in its dialog and applies a `MultiSetFields` command. Construction and Do
check the world, registered class, component/store identities, current values,
supported setters and entity references before mutation. A late failure restores
attributes, caches, Parent membership/store order, spatial maps and RNG. Mutable
values are independent per target. Undo/Redo restores exact old numeric types
and supported Brain policy state; independent Apply operations do not merge.

**Copy/Paste component data** operates on an existing component and reviews a
strict `simworld-component`, version 1 JSON envelope. Its members are `format`,
`version`, `component`, `fields` and `source_document_id`. The UTF-8 limit is
1 MiB. Duplicate/unknown keys, wrong component names/types, nonfinite numbers
and runtime/readonly fields reject before editing. Copy filters excluded fields
before serialization, so an opaque readonly cache does not prevent copying
supported data. `component_clipboard.copy_component_data`,
`parse_component_data` and `paste_component_command` expose this headlessly.
References default to explicit integer zero. Preserve requires a matching
controller UUID/document epoch and currently live full IDs; equal numeric IDs
from different documents never establish identity. Paste is one `MultiSetFields`
edit, with stale-target and pending-draft protection.

Reference fields retain a full decimal integer input and add a named target
search, Frame and Clear. `reference_tools.describe_reference` distinguishes
none/live/missing/invalid without resolving a reused slot to its new generation.
`reference_candidates` searches names and full IDs; `set_reference_command`
validates a declared Entity field and returns a bound command. IDs remain Python
integers or decimal text, including values beyond 64 bits. Frame changes the
camera only and requires a live finite Position. Missing references remain
visible until explicitly repaired. Parent cycle checks still apply. Repairing
an invalid `False` or `0.0` to integer zero creates a real edit; Undo restores
its exact previous value/type.

**Configure Brain** edits policy kind and parameters together through `SetFields`.
`policy_schemas.PolicySchema`/`PolicyParameter` are versioned form descriptions,
separate from user `ComponentSchema` definitions. `policy_schema(kind, world)`
describes a built-in only while its registry class matches the original class;
registered replacements/custom policies use a clearly marked Advanced JSON
fallback. `validate_policy_params` returns detached validated parameters/defaults.
It never constructs custom policies, runs decisions/delegates or draws world RNG.

RandomWalk's automatic step is `None` (speed × dt); explicit zero means no
movement. SeekField offers current scalar boolean/real numeric layers and typed
radius, thresholds and boolean switches. GoTo uses finite x/y coordinates,
arrival distance and whole retry ticks; outside/unreachable destinations retain
the engine's no-path/retry behavior. Callable uses registered function names,
without invoking a function while browsing. Built-in numeric parameters have
documented nonnegative editor bounds even where raw constructors permit more.
Custom Advanced JSON checks finite serializable data and registration, without
promising constructor-specific semantic validation. Rule validation compiles
existing conditions; action/delegate resolution still happens during execution.

Valid typed/Advanced switches retain parameter values. An unchanged form keeps
the exact original configuration, including omitted defaults, so its cached
policy remains intact. Changed configuration invalidates behavior lazily; Undo
restores the previous policy/private state, Redo retains captured edited state,
and Stop restores the pre-play configuration/cache snapshot. Obsolete document,
component, class, policy definition or base configuration rejects Apply.

For Rule policies, **Edit rule conditions** edits existing rules only. Operands
cover component fields, scalar layers, aliases, terrain, random, finite numbers
and quoted strings, with the existing six comparisons and ordered AND grammar.
Missing entity components still compare false; the editor creates no store while
browsing. There is no new OR/NOT/executable-node grammar. Unsupported expressions
remain readable in a read-only Advanced view. The child dialog preserves actions,
aliases, rule order, envelope shape and unrelated metadata; untouched `when`
strings/dictionaries/lists/None/absence retain their exact representation.
Accepting the child changes only the parent draft; outer Apply makes one scene
edit. `rule_conditions.condition_rows`, `validate_condition_rows`,
`condition_summary`, `rule_data` and `replace_rule_conditions` expose the same
parser-based detached workflow without Qt.
The child window's read-only pane shows the stored rule; the controls and summary
above it show the current condition draft until accepted.

The [inspector batch record](../plans/editor-v2/inspector-batch-verification.json)
records the EV2-064–073 checks separately from the authoring gate. That dated suite passed
**3,056 tests, zero skips, in 269.77s**; **57 native Qt workflow groups**, including seven new physical-input groups passed on authenticated
single-screen X11 at DPR 1. Physical dual-monitor, mixed-DPI, Wayland, Windows
and macOS configurations remain NOT RUN. Inspected native
captures show [field validation](artifacts/editor-v2-inspector-instance-inline-validation.png),
[component paste review](artifacts/editor-v2-inspector-component-paste-review.png),
[typed field seeking](artifacts/editor-v2-inspector-typed-brain-seek_field.png) and
[structured conditions](artifacts/editor-v2-inspector-structured-rule-conditions.png).


### Rule actions, migration review and source conflicts

**Edit rule actions / examples** opens a detached child of Configure Brain. A
rule supplies an ordered action list, or delegates to a supported built-in brain.
The dialog offers registered, recognized built-in request types with their typed
parameters; it does not execute an action to build its controls. It supports
adding, removing and reordering requests/rules. Idle, Move right and the available
field-seeking examples append rules explicitly. The first matching rule wins:
an earlier Always rule can hide a later example. The read-only Advanced pane
keeps unsupported requests visible; an untouched old request can be retained or
reordered without being revalidated as a newly authored request.

`rule_actions.action_choices`, `action_fields`, `rule_actions`,
`replace_rule_actions`, `rule_presets` and `append_preset` are the headless
interfaces. New or changed requests validate finite data, required parameters,
recognized action/policy definitions and live full-width entity references.
Unchanged requests preserve omitted defaults and even stale old targets;
editing that request requires a valid replacement. Browsing never constructs a
custom policy or draws RNG. Accepting this child edits only the parent Brain
draft. Cancel on the parent changes nothing; parent Apply commits one cache-aware
scene command. Existing conditions, aliases and unrelated rule metadata survive.

**Components → Edit user type** now requires a migration review. The first Apply
(or Preview migration) shows live instances, scene prefabs, changed/removed/added
fields, old/new values and default changes. Empty prefab mappings can inherit a
changed default, so they count as affected usages too. If a retained old value
cannot satisfy the new field definition, the preview names the replacement
default and reason. Review all losses before the second Apply. Editing the
candidate invalidates its review; changed classes, usages or bases require a
fresh review. Cancel has no mutation. Delete also reviews all affected scene
usages before confirmation.

`schema_migration.plan_schema_migration(session, schema)` and
`plan_schema_migration(session, delete=name)` return detached `MigrationPlan`
objects. `describe()` formats the review, `require_supported()` rejects an
unsupported operation and `validate_current(session)` checks the original
signature immediately before commit. Plans enumerate live entities, scene
prefabs and persisted project-prefab files separately. Nonzero entity-reference
type defaults and malformed/stale usages reject before publication. A persisted
project-prefab usage, including a shadowed file, rejects the migration: those
files have an independent save lifecycle and cannot be rewound by scene Undo.
No automatic file-template rewrite is supported.

Successful migration/deletion is one scene-history operation. Undo restores
original registry/class/instance identities, values and mapping/store/prefab
order; Redo restores the captured replacement identities. Redo revalidates its
bases rather than silently migrating newer data. This protection also applies
to headless session schema methods; constructing a fresh schema store is a
separate factory operation, not an interactive migration.

**View Python source** resolves the current registered definition and owner.
`source_ownership.component_source`, `system_source` and `source_location`
return a `SourceLocation` with owner, Python module, existing path, optional line,
engine plugin name and a readable reason. Generated user schemas route to
Components. Plugin classes are inspectable even after their temporary Python
module has left `sys.modules`; the loaded engine module's recorded file remains
authoritative. Unavailable lines/paths stay explicitly unavailable. Inspection
imports or executes no Python. The source window can route to the owning plugin
in Systems for diagnostics and an explicit Reload.

After class/system replacement, pending field and schema text stays retained.
**Conflicting drafts — Review** is available in every desktop window. Keep
preserves the text for copying; Discard listed conflicts removes those drafts
and permits rebinding to current data. Neither choice applies stale data.
Failed reload preserves valid live registrations and drafts and reports the
plugin error. Successful compatible reload refreshes clean controls; obsolete
instance/system/schema drafts cannot apply to replacement objects.

The [EV2-077 phase record](../plans/editor-v2/inspector-phase-verification.json)
records **3,161 tests, zero failures/skips, in 400.92s** and 74 native assertion
groups across six probes. Its 17-group inspector probe repeats the earlier seven
inspector flows and adds ten, with 27 hashed captures. Reviewed captures include
[rule actions](artifacts/editor-v2-inspector-phase-rule-actions-delegation-presets.png),
[migration review](artifacts/editor-v2-inspector-phase-migration-preview-cancel.png)
and [retained reload conflicts](artifacts/editor-v2-inspector-phase-plugin-instance-and-system-conflicts.png).
These results establish single-screen authenticated X11 at DPR1; physical dual
monitors, mixed DPI, Wayland, Windows and macOS remain NOT RUN. The earlier batch
record above remains a dated snapshot.


### Editing a system schedule

Systems offers enabled, order, an existing-stage picker and **Every (positive
whole ticks)**. Selecting a stage changes only its draft text; Apply commits a
`SetSystemStage` command. Frequency uses `SetSystemEvery` and a Python integer
input, so large intervals are not narrowed through a toolkit spin box. New
values must be positive whole numbers; legacy source intervals <=1 still run
each tick and can be restored by Undo. Both commands preserve the original
system/callable/module/registration sequence and invalidate cached ordering.
The headless session methods are `set_system_stage(name, stage)` and
`set_system_every(name, every)`; both require Edit mode.

The tree's **Execution rank** is the current position in ordered execution.
**Registration sequence** in details is the actual `SystemDef.seq`, which can
have gaps after reload. The notice is explicitly the **next pass at tick N**:
the scheduler runs at the current tick, then World.step increments it. A system
is eligible when enabled, its module is enabled and its interval is due. Tick
zero is due for every positive interval. Earlier systems can still raise or
change gates, so eligible does not promise that the call will occur.

`system_preview.system_execution(world, name)` reads those gates without running
code, warming scheduler order or drawing RNG. It reports system-disabled before
module-disabled before frequency-skipped. A changed control is not reflected in
the notice until Apply. Undo/Redo, Save/reopen, recovery and Stop restore the
committed schedule through the scene/snapshot interfaces described above.

### Actual execution and profiling

The second Systems notice describes the last **observed attempt**, separately
from the next-pass prediction. `Scheduler.last_pass` is `None` before a pass and
then holds an immutable `PassObservation`. Attempt IDs increase even when a pass
fails or direct calls repeat the same world tick. Each snapshot slot reports
**ran**, **skipped**, **failed** or **not reached**. Skip reasons come from the
actual enabled/module/frequency checks; an earlier system may change those gates
before a later system is visited. Records retain the pass tick and actual
decision tick. Failures distinguish system calls, their command flush, stage
event dispatch and stage command flushing. Later slots remain not reached.

`SystemObservation` stores primitive metadata and weak definition/function
identity checks. Removed or replaced code is displayed as historical or
unverifiable, rather than receiving credit for the old implementation's work.
Only the last completed/failed attempt is retained. Diagnostics do not call a
system again or consume world RNG. Exception details are bounded primitive
messages; recording them invokes no custom exception formatting hooks.

`simworld.editor.system_observations.system_observation(world, name)` returns a
frozen view with `last_pass`, `record`, `current`, `cumulative_seconds`,
`profiling_enabled` and a readable `description`. It performs no scheduling,
sorting, execution or cache warming. The UI bounds its summary and exposes the
complete recorded description through its tooltip/accessibility description.

**Profile system timing** toggles the existing `scheduler.profile` flag. A timed
attempt includes the function and its per-system command flush, including failed
attempts; stage events and stage command flushes are outside that interval.
`scheduler.timings[name]` is accumulated seconds by name and may include earlier
implementations. The panel does not infer an average or sample count. Last
duration is shown only when that matching record was measured. **Reset timing
totals** clears cumulative totals without inventing another pass or clearing the
last observation. Profiling adds overhead; both controls are runtime diagnostics,
outside scene commands and dirty state. Observations and timings remain after
Stop/Restore and are neither serialized nor rewound with the authored world.


### Drafting and saving project Python

In Systems, select a loaded project plugin and choose **Edit selected plugin
source**. This opens a modeless Python text window beside the core editor
windows. Package/built-in source and external plugins stay inspectable read-only.
The editable file must be the loaded module's authoritative regular `.py` file,
a direct child of the current project's real `plugins/` directory. Nested paths,
symlink files/directories, missing files and paths outside that project reject.
Browsing does not create a buffer. **Create custom system** also opens a buffer
for a file actually published by this document's reviewed template workflow,
before that plugin has been activated.

A buffer belongs to the opening document ID, project root and canonical path.
Selection changes, Hide, Escape and window close retain its text. Every desktop
window has a **Python buffers** indicator that reopens retained windows. New/Open
retains old buffers read-only under their original identities for copying or
explicit discard; it cannot redirect their Save to a new project or file. Preview
also makes source authoring read-only. File changes are polled by the existing
application timer rather than another simulation clock.

The window distinguishes buffer, disk and applied source versions. SHA-256
compares actual bytes, so equal size/mtime does not hide an external edit. The
loader's runtime-only `ModuleState.applied_source_digest` describes exactly the
UTF-8 bytes compiled, including when setup changes its own file afterward. A
reload stages that identity until setup, override reconciliation and component
migration all succeed. Failure restores the previous module/digest. These hashes
are not serialized module options or a claim that arbitrary Python side effects
can be undone.

**Check syntax** compiles the detached text using its filename and
`dont_inherit=True`; it executes no code. Syntax failures show file/line/column
and retain editable text. **Save source** (or Ctrl+S within this window) checks
syntax and ownership, then writes and fsyncs a same-directory temporary file,
preserves file mode and replaces this selected file atomically. Source Save
never reloads/registers code, adds/seals a scene-history command, or marks scene
changes clean. The applied code keeps running until an explicit plugin Reload.
Local text Undo after a file Save changes the buffer, not the saved file.

If disk content changed, Save opens a review of one captured disk version:
Cancel retains both versions; **Use reviewed disk** explicitly replaces buffer
text; **Overwrite reviewed file** saves the buffer over that reviewed version.
Both decisions recheck the exact displayed digest and current authority. A
changed review version rejects for another review. A deleted file is not silently
recreated. Unchanged saves retain original bytes, CRLF, inode and mtime. On Save
failure the old file and editable buffer remain; newer text arriving during a
successful write stays pending rather than becoming falsely clean. Temp cleanup
uses the original directory descriptor where supported, including a rejected
directory rename. Content/ownership checks are bounded checks before replacement,
not a cross-process compare-and-swap or multi-file source transaction.

Scene Save/Save All, Play and scene Apply exclude Python buffers. Quit separately
offers Save source files, Discard buffers, Keep open and Cancel. File saves run
individually: an earlier successful explicit save remains if a later member
fails. Requested buffer discard waits for the scene decision/save to succeed.
Any newer/unreviewed pending source text keeps Quit open. Actual final disposal
is separate from the interactive Quit decision.

The headless API is in `simworld.editor.source_drafts`:

| Interface | Purpose |
| --- | --- |
| `owned_plugin_path(session, plugin)` | Pure ownership/path check without creating a buffer |
| `SourceDraftStore.open(session, plugin)` | Open or reuse this document's owned buffer |
| `open_created(session, prepared_plan)` | Open the exact file published by a reviewed template; no activation |
| `values()`, `get(key)`, `discard(key)` | Enumerate, find or explicitly forget retained buffers; no file writes |
| `SourceDraft.text`, `pending`, `key`, `path`, `plugin` | Detached normalized text, dirtiness and stable opening identity |
| `status(session)` | Immutable snapshot of authority, current disk text/digest, baseline/buffer/applied identities and differences |
| `check_syntax()` | Syntax-only validation; no execution or write |
| `owned_path(session)` | Fresh original-document/ownership/Edit check for file actions, including created files |
| `save(session, overwrite_expected_digest=None)` | Validated atomic file Save, returning its Path; optional exact reviewed external version |
| `reload_disk(expected_review_digest=...)` | Explicitly adopt the reviewed disk bytes/text; no Python reload |

### Creating and activating project systems

**Systems → Create custom system** previews a small plugin using the public
`from simworld import system` API. Choose a unique public Python name and an
existing stage. The reviewed proposal captures the document/world, project and
directory identities. Cancel creates nothing. Create writes one complete file
with an exclusive no-overwrite publication; collisions, changed ownership and
write failures reject. The template opens in an editable retained buffer. Its
private publication receipt authorizes that created file without treating every
unloaded Python file as writable. This file operation executes no code, registers
no systems, adds no scene command and does not mark scene data saved.

**Reload** opens a review of the exact saved source and its SHA-256, alongside
unsaved buffer text where present. **Reload reviewed saved disk** retains the
buffer and activates only that reviewed saved version. **Save and Reload** saves
the reviewed buffer, checks that no newer text or live binding appeared, and
requires the resulting saved bytes to equal the reviewed text. Cancel retains
both versions. A changed disk, document, owner, live registration or schedule
requires a fresh review. Creating, typing and Save never imply activation.

Activation executes trusted module/setup Python. A new project file is activated
individually; other files in its directory do not execute as a side effect of
that action. The loader consumes the exact validated review bytes and publishes
their applied digest after successful setup, schedule reconciliation and
supported component migration. First activation records its directory for
portable scene/recovery prerequisites. Existing authoritative external plugins
can be explicitly reloaded, while their source remains read-only here.

The rollback boundary restores registrations, supported migrations, stages,
sequences and plugin directories on failure. It covers component, brain,
brain-function and module registry mappings as well as system/event/action
registrations. Arbitrary in-place mutations of unrelated world data and external
Python effects cannot be undone by this transaction. Failed activation keeps the
prior applied identity and retained source/scene drafts. Successful replacement
makes obsolete scene drafts visibly conflicted. Component-class changes or
removed systems clear incompatible scene history with a diagnostic; compatible
same-name code changes retain history. Source Save itself has no scene Undo.

The headless interfaces are:

| Interface | Purpose |
| --- | --- |
| `system_templates.suggest_system_name(session, base='custom_system')` | Find an available name without reserving it |
| `prepare_system_template(session, name, stage='update', order=50, every=1)` | Return an immutable reviewed `PreparedSystemTemplate` |
| `plan.validate_current(session)`, `plan.publish(session)` | Recheck the proposal, then explicitly publish one file |
| `plan.publication`, `plan.published_path(session)` | Inspect/validate an actual publication receipt |
| `source_activation.prepare_plugin_activation(session, plugin, path=None)` | Read a saved file and capture exact bytes plus current live bindings; no execution |
| `PluginActivationPlan.validate_binding(session)` | Recheck bindings while allowing only an explicit file Save |
| `validate_current(session)` | Also require the reviewed saved bytes/hash to remain current |
| `EditorSession.activate_plugin(plan)` or `plan.activate(session)` | Explicitly activate that review; failures log and return `None` |

This complete headless example creates and edits a file, activates it explicitly,
then restores the authored world after one preview tick:

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import World
from simworld.editor import EditorSession
from simworld.editor.project import ProjectManager
from simworld.editor.system_templates import prepare_system_template
from simworld.editor.source_drafts import SourceDraftStore
from simworld.editor.source_activation import prepare_plugin_activation

with TemporaryDirectory() as directory:
    project = ProjectManager.create(Path(directory) / "project")
    session = EditorSession(World(12, 10, seed=84), project=project)
    template = prepare_system_template(session, "count_updates")
    template.publish(session)
    draft = SourceDraftStore().open_created(session, template)
    draft.text = draft.text.replace(
        "    pass\n",
        '    world.resources["visits"] = world.resources.get("visits", 0) + 1\n',
    )
    draft.save(session)
    assert "count_updates" not in session.world._systems
    activation = prepare_plugin_activation(session, template.plugin)
    assert session.activate_plugin(activation) == ["count_updates"]
    session.step_once()
    assert session.world.resources["visits"] == 1
    session.stop()
    assert session.world.resources.get("visits", 0) == 0
```

The [EV2-087 native system-authoring gate](../plans/editor-v2/system-authoring-phase-verification.json)
passed **3,534 tests, zero failures/skips, in 483.06s**. Seven fresh native probes
passed 88 assertion groups, including fourteen new physical-input authoring groups
and seven repeated earlier inspector assertions. The new flows cover Create,
source typing/Save/conflicts, exact reviewed activation, stage/frequency edits,
actual execution/profiling, Restore, reload failures and portable scene reopening.
Reviewed captures show [saved source before activation](artifacts/editor-v2-system-authoring-saved-unapplied.png),
[retained unsaved source](artifacts/editor-v2-system-authoring-retained-source.png)
and [reopened execution](artifacts/editor-v2-system-authoring-reopened-execution.png).
These checks use one authenticated virtual X11 screen at 1800×1000/DPR1. Physical
dual monitors, mixed DPI, Wayland, Windows and macOS remain NOT RUN.

The [EV2-074–083 batch record](../plans/editor-v2/systems-batch-verification.json)
records **3,362 passed, zero failures/skips, in 410.01s**, rerunning the six native
probes and their 74 assertion groups. Focused source coverage includes 60 headless
cases and 31 Qt cases for syntax, conflicts, failures, history and Quit behavior.
The inspected [schedule](artifacts/editor-v2-system-schedule.png) and
[saved source buffer](artifacts/editor-v2-source-buffer.png) images are offscreen
Qt layout captures, not native input or monitor acceptance. The platform limits
of the earlier gates still apply.

### Viewport authoring tools

`ContextTools` beside the viewport shows the current tool and its applicable
controls. Tool shortcuts apply when the viewport has focus; typing R or L in a
text field continues to enter text. Search and the tool selector use the same
Edit-only availability checks.

| Key | Tool | Controls and behavior |
| --- | --- | --- |
| Q | Select | Click/Shift selection and detached single/group translation; release applies one edit |
| M | Box select | Drag a visible marquee; Shift adds visible entity centers to the shared selection |
| B | Paint | Layer, JSON value, radius, circle/square and Set/Add/Erase; hover previews exact clipped cells |
| P | Place prefab | Registered template and detached placement ghost; only a placement click allocates entities |
| I | Sample cell | Select a supported layer; click copies its value into a Set brush and returns to Paint |
| R | Paint rectangle | Layer/value/mode; drag a filled rectangle containing both floored endpoint cells |
| L | Paint line | Layer/value/mode/radius/shape; drag an interpolated union of brush footprints |
| G | Select fill region | Drag a persistent cell rectangle; Fill selected region applies the current value/mode |

`LiveBrushControls` (`gui_brush.py`) validates and updates brush preferences as
their inputs change in Simulation or World. There is no Apply brush step, and
changing preferences preserves the selected painting tool. Updates do not paint,
dirty the world, consume RNG or add history entries. Invalid or incomplete input
stays visible with a red outline; viewport painting, previews and region fills
are blocked until it is corrected. Signals are blocked during synchronization,
and valid text/caret positions survive refresh. The World window's **Paint in
Simulation** button only selects Paint. Values accept numbers or JSON numeric vectors;
terrain names also follow existing command resolution. Erase uses the layer's
default. Scalar/vector broadcasting, bounds, integer rounding/clipping and float
overflow rejection follow the same command rules as other layer edits.

Brush hover, shape previews and sampling execute no edit, allocate no entity,
advance no simulation and draw no RNG. A sample is a detached Python scalar or
list; changing it cannot modify its source array. Out-of-bounds, unsupported and
nonfinite values produce readable errors. Terrain feedback includes a known
terrain name/id or an explicit unknown-id description. Sampling keeps brush
shape/radius, changes mode to Set and replaces its value.

Rectangle/line gestures capture their layer, brush and first world point at
press. Moving draws translucent affected cells and reports their count and
half-open bounds. Release uses the actual release position, even if there was no
last motion event. It validates the complete footprint and executes one
`PaintCells`, whose sparse old/new values provide exact Undo/Redo. Add visits each
unique cell once. Identical-result edits add no history entry. Escape, focus loss,
hide, canvas resize, wheel zoom, tool/layer/brush change, a modal decision or
leaving Edit cancels the transient shape before it writes. Starting inside the
world and releasing outside clips the result to valid layer cells.

Rectangle geometry ignores brush shape and radius. Line geometry normalizes
endpoint direction, clips to a brush-expanded grid, then includes both endpoint
dabs and samples with Euclidean gaps of at most half a cell. It has no fixed dab
limit. The line implementation evaluates the closest discrete samples for each
candidate cell, avoiding repeated traversal of wide overlapping footprints. The
containing-cell exception from `brush_cells` still applies, including radius zero.
The retained freehand interpolation behavior is unchanged.

`DesktopApp.current_tool` identifies native sampling/rectangle/line/region/box
modes. Painting modes use `EditorSession.tool == 'paint'`; box selection uses
`'select'`. Scene metadata and the DPG tool enumeration keep their existing
format. Native ghosts draw over the owned
QImage without changing the headless RGBA renderer. Fixed preview-feedback
sizing prevents text from changing canvas geometry during a gesture.

The headless helpers in `painting_tools` can also be used independently:

```python
from simworld import World
from simworld.editor import Brush, EditorSession, PaintCells
from simworld.editor.painting_tools import line_preview, sample_cell

world = World(12, 8, seed=7)
world.define_layer("heat", dtype="float32")
session = EditorSession(world)
brush = Brush("circle", .75, "add", 2)
preview = line_preview(world, "heat", (1.5, 1.5), (9.5, 5.5), brush)
assert not session.history.can_undo
session.execute(PaintCells("heat", preview.cells, brush, label="Paint line"))
assert sample_cell(world, "heat", (1.5, 1.5)).value == 2
session.undo()
assert world.layers["heat"].total() == 0
```

`brush_preview`, `rectangle_preview` and `line_preview` return immutable
`PaintPreview(cells, bounds, description)` values; the bounds exclude their upper
edges, and an empty preview has `bounds=None`. `sample_cell` returns
`SampledCell(layer, cell, value, description)`. These modules import no GUI
toolkit. `EditorSession.set_active_prefab(name)` validates a registered prefab
and switches the existing placement tool without spawning it.

**Region fill** separates selection from mutation. G-drag stores a clipped,
half-open cell rectangle and leaves the world/history alone. Fill selected region
executes the existing `FillLayerRegion` command; Clear region only clears the
selection. A layer or document change clears obsolete bounds. Brush radius and
shape do not expand the selected region. Box selection uses the existing
`Viewport.pick_rect` model with inclusive marquee endpoints and half-open canvas
visibility; hidden entities and stale handles are excluded. It remains available
during Preview/Paused, like point selection.

Native Select now freezes the positioned selection when a drag begins. Its ghost
uses `commands_authoring.translation_preview`; normal release runs one
`TranslateEntities`. The same world-space delta moves every entity, and a world
edge constrains the whole group without changing its relative offsets. Every ID,
Position, setter and captured starting value validates before writing. Undo/Redo
preserve the component instances, populated store order, numeric values/types and
spatial membership. Failed writes restore the affected positions/index. Escape,
focus/hide/resize, tool/dialog/document changes or leaving Edit cancel the ghost;
no partial movement is committed. Headless/DPG pointer APIs retain their existing
behavior.

**Snap to cell centers** is an explicit native preference beside Select and Place
prefab, off by default and saved under `tools/snap` in QSettings. Placement snaps
an accepted point to its containing cell center; an outside point is rejected
before snapping. Group translation snaps the primary entity while preserving
fractional group offsets. It chooses a center that keeps the whole group inside
the world. A group with no feasible center receives an instruction to turn
snapping off. Preview and release use the same calculation. Toggling the
preference cancels a pending drag and never dirties the scene.

**Edit → Create entity** and Entities → Create open the guided creator. Marker
adds Position/Appearance; Organism also adds Brain/Mover/Energy; Advanced chooses
from registered component definitions. These presets create data, while enabled
world modules/systems supply behavior. Name is optional and position is explicit.
The field table describes init/serialized fields without instantiating a class.
Required values must be supplied; optional Override boxes distinguish edited
values from untouched defaults and factories. Invalid values remain inline and
allocate no entity. Browsing presets or Cancel executes no constructor/factory.
Confirming Create prepares components once, validates generated data, preserves
the simulation RNG, and executes one session creation command. Undo/Redo reuse
the captured templates. `entity_creation.creation_fields`, `creation_spec` and
`create_from_spec` expose these operations without Qt; ordinary engine component
construction keeps its existing RNG behavior.

**Place prefab** draws a detached ghost with the selected template name, color,
size and target coordinates. `placement_tools.prefab_preview` reads stored
template values and registered field metadata; it never constructs a component,
evaluates a default factory or allocates an entity. Omitted static appearance
defaults are safe to show. A factory-backed appearance needs an explicit template
value, since hovering cannot predict it without executing code. Invalid template
fields, missing registrations and outside positions produce feedback instead of
a ghost. The overlay changes neither the base rendered image nor authored data.

Count accepts **1–100** instances. For a batch, Spacing x/y specify the world-space
offset between successive instances; negative and fractional spacing are valid,
and zero deliberately overlaps them. Snapping applies once to the anchor, keeping
the requested spacing unchanged. Every position must fit before placement starts.
The complete ghost and actual command use `prefab_batch_positions`; a rejected
member rejects the whole batch. `SpawnPrefabBatch` prepares distinct component
templates before allocation, preserves simulation RNG during preparation and
placement, and creates one history entry. Undo restores allocator/order; redo
reuses captured values and IDs without running factories again. Existing engine
prefab APIs retain their ordinary construction behavior. Native count/spacing
controls are tool preferences, separate from saved scene data.

**World → Generate terrain** or **Edit → Generate terrain** opens a detached
generation dialog. Define the base and feature terrains first. Noise bands use
the existing normalized value-noise recipe, assigning base through 0.55 and
feature above it. Feature blobs fill base and overlay seeded feature ellipses.
Choose a nonnegative integer seed and the recipe's scale/octaves or blob
count/radius range, then click **Preview terrain**. The summary identifies the
world dimensions, recipe and seed; the image shows terrain colors without live
entities. Changing controls clears the candidate and requires another Preview.

`terrain_tools.terrain_preview` copies terrain definitions into a separate World
and invokes the existing worldgen functions there. It creates no live layer,
component or history entry and leaves live RNG, caches and entity references
untouched. The explicit generation seed does not change the world's simulation
seed. A `TerrainPreview` owns immutable controls and read-only int16 grid bytes;
`terrain_signature` detects definition changes, including nested properties.
Equal settings/seed reproduce equal bytes. The native QImage/Pixmap also own
their pixels; closing the dialog discards its detached candidate.

**Apply generated terrain** requires the current candidate and matching world,
document, dimensions and terrain definitions. It applies captured candidate bytes
through `ApplyGeneratedTerrain`; it does not run generation a second time. A
successful Apply closes the dialog and creates one Undo. Existing terrain Layer
and array objects keep their identity and metadata; entities, component instances,
unrelated layers, pending commands and live RNG are preserved. If terrain was
absent, Apply creates that layer and Undo removes it. Property/path caches are
invalidated after Apply/Undo so subsequent queries reflect the current grid.
Redo uses the captured candidate. A stale preview or unsupported target layer
produces an inline error before changing data or history.
Existing terrain min/max limits must admit every generated ID; Apply rejects a
violating candidate rather than clamping it into a result different from Preview.
An identical candidate is a no-op and adds no history entry.

Every window labels **Edit**, **Preview** or **Paused preview**. The shared mode
explanation says when authoring is disabled and what Restore will discard.
**Restore Edit state** restores the pre-Play/Step snapshot; opening additional
windows and drawing previews never add another simulation clock.

### Drafts, validation and history

Value fields commit on **Enter** or **Apply**. Until then their text is detached
draft data. **Discard** reloads current model data. Window switching and selection
changes preserve pending drafts rather than silently applying them to a new
target. A changed base value or obsolete target disables Apply with a conflict;
discard/reload it before creating a new edit.

User component forms are detached schema drafts. Typing publishes no class or
instance change. Apply reviews live instances, scene prefabs, field/default
changes and any replacement of an invalid carried value before committing a
reversible migration. Populated field removal requires that review too. Cancel
leaves registration unchanged. Persisted project-prefab usages, malformed/stale
source usages and unsupported nonzero entity-reference defaults reject before
mutation. Python-owned types remain inspectable and cannot be overwritten by
the user-schema form. See the migration review above for exact Undo/Redo and
file-template limits.

Scene Undo/Redo is shared across windows. A completed field edit or gesture is
separate from another deliberate commit; focused text controls retain their own
Undo/Delete behavior. Scene authoring is allowed only in Edit. Preview/Paused
are read-only, and starting Play or Step resolves pending scene drafts before
capturing the preview snapshot.

### Saving and closing

File → Save All review gathers pending drafts across windows and offers
Apply/Discard/Cancel before saving committed authored scene data. Apply is a
history edit; it is not a disk save. Failed validation retains editable text.
Failed scene saving prevents the pending Quit/replacement from completing and
preserves the last successful save point. Unsaved scene edits remain dirty;
successful Apply edits remain undoable if a later file write fails. Scene and
project saves now share a recoverable before/after-image journal, covering NPZ,
scene JSON, schema writes/deletions and affected project metadata. A prepared
journal rolls back; a committed journal completes forward. Root OS locks keep
readers from recovering an active writer. Corrupt/incomplete required images
block loading. Only a confirmed commit updates path/clean state. See the
[save protocol](../plans/editor-v2/save-protocol.md) for boundaries, cleanup
diagnostics, process-interruption checks and filesystem/platform limits.

Close an auxiliary window to resolve that editor's drafts. Close Simulation,
choose Quit or replace the scene to resolve all relevant drafts and unsaved
scene data. Cancel preserves the window/session. Global decisions suspend the
advance timer and conflicting actions; cancellation resumes the prior run/pause
behavior without discarding the preview snapshot.
Repeated local/schema/main close requests cannot open nested decisions or hide
another window while a shared decision is pending. Closing the final auxiliary
editor keeps the main document alive.

Use **Stop / Restore** before saving in Preview or Paused. It restores the
pre-play edit world and discards simulated changes. Saving never silently adopts
the simulated world as authored data. Supported cached Brain policies and custom
runtime state are restored through detached copies. Configuration edits invalidate
stale behavior, while undo/redo restores its captured runtime state under the
[policy-cache contract](../plans/editor-v2/policy-cache-contract.md). Uncopyable
policies reject preview capture; uncopyable general resources retain their
explicit shared-resource limit. Scene saving does not serialize runtime caches.

`simworld.editor.recovery.capture_recovery(session)` captures detached scene/NPZ
bytes and a versioned coverage manifest without executing plugins. Document UUIDs
change on adoption and stay stable across Save As. `RecoveryStore(root).write()`
flushes a complete immutable generation before atomically replacing its current
pointer; `current(document_id)` validates hashes/array metadata without adopting
the world. Opaque resources are listed as omitted; tuples, arrays and dataclass
resources are listed as JSON-normalized. External code and cached runtime policy
state are not promised recoverable.

`AutosaveScheduler(controller, store)` debounces completed Edit authoring for two
seconds. The existing Qt timer polls it; Preview/Paused, transactions, gestures,
modal decisions and controller operations defer writes. History tokens plus a
successful-reload serial distinguish authoring from preview refresh. Autosave
never calls manual Save or changes history/dirty tokens, paths, merge seals or
recents. Failures surface in status/logs with fifteen-second retry backoff.
`DesktopApp(recovery_root=...)` overrides the default `recovery/` directory beside
the Qt settings file. Writes currently run synchronously; large-scene latency is
not certified.

Startup and File → Recovery captures show each capture's identity, timestamp,
source/project paths and coverage limitations. Inspection does not execute code.
Keep for later leaves it available; Dismiss hides the selected generation while
retaining its bytes, and a newer generation appears again. Restore checks the
selected generation and prepares a detached world/schema candidate before
replacing the current document. Failure preserves the current world, history,
selection, mode and preview snapshot. Successful restoration receives a fresh
document identity, associates the original source when available and marks the
recovered data dirty. Manual files are never overwritten automatically.

Python prerequisites require explicit approval plus matching captured file
hashes and directory contents. Missing, changed or unlisted code blocks recovery.
Registration maps are isolated during preparation; arbitrary external effects of
trusted Python are outside rollback. Runtime policy caches, drafts, history and
unsupported resource types remain outside the persisted coverage.

Retention normally keeps at most five valid generations per document and thirty
days, while always retaining a valid current generation, including untitled work.
Corrupt pointers stop pruning that document. Unknown/corrupt/symlink entries and
interrupted staging are retained with diagnostics rather than swept. A confirmed
manual save dismisses that document's current recovery and prunes older copies;
the only usable copy stays on disk. Failed or canceled saves do not clean up
recovery. Saving a recovered document dismisses its source generation only if it
is still the exact current generation. Cleanup errors are reported without
misreporting a durable save as failed. The
[recovery format](../plans/editor-v2/recovery-format.md) records these rules and
the publication protocol.

Source viewing is read-only and does not execute Python. Owned project plugins
also offer a separate editable source buffer with syntax checks and explicit
file Save. Stage/frequency changes use scene commands; source Save uses no scene
history. **Reload plugin** is an explicit Edit-only request to activate saved
trusted code. Component-changing reload may clear incompatible history;
diagnostics explain failures and those boundaries. Saving a scene never implies
saving or reloading Python files. Custom-system templates and the integrated
Save/Reload workflow are available through the reviewed template and activation
interfaces described above.

### Layout preferences and evidence limits

Window size, visibility and geometry are editor preferences stored through
QSettings; they do not dirty the scene. Window → Reset workspace restores
reachable placements. Restoring positions against available screen rectangles
is best effort under the desktop compositor.

The native gate records actual commands, toolkit versions and results in the
progress log. Offscreen widget tests establish model integration, not physical
input or monitor behavior. Single-screen X11 checks cannot prove physical
dual-monitor or mixed-DPI behavior, nor Wayland, Windows or macOS support.
Unavailable configurations remain **NOT RUN**. The foundation gate passed 12
X11 workflow checks, and the full engine/DPG/Qt suite passed 1,864 tests with no
skips. The [verification record](../plans/editor-v2/native-verification.json)
preserves versions, command, source hashes and coverage limits. The
[window captures](artifacts/editor-v2-native.png) show individual native windows
in a contact sheet; that arrangement is not a physical monitor configuration.
Run `tests/desktop_native_runner.py out/editor-v2/native-gate` with the project
Python on a working X11 display with xdotool, or use xvfb-run when installed.
The pytest wrapper skips unavailable infrastructure before Qt starts; assertion
failures and native crashes after that preflight fail the gate.

The EV2-024–033 batch passed **1,925 tests, zero skips, in 75.94s**, including
**14 native workflow checks** with per-editor draft Cancel and repeated native
close requests during a shared decision. Its
[batch verification record](../plans/editor-v2/trust-verification.json) keeps
that batch's source hashes and explicit non-native recovery test coverage
separate from the foundation snapshot.

The subsequent EV2-037 reliability gate passed **1,965 tests, zero skips, in
92.66s**, with **18 native workflow checks**. Added physical-input checks cover
Brain configuration decisions and Undo/Redo, three stateful Step/Stop cycles,
failed Ctrl+S, and Keep/Dismiss/Restore of data from a writer process interrupted
between recovery-member writes. Restored supported data, RNG and store order
match the complete prior capture. Its
[reliability record](../plans/editor-v2/reliability-verification.json) preserves
the tested source and platform limits. These are dated milestone results;
subsequent workspace work needs its own verification.

The EV2-034–043 batch then passed **2,059 tests, zero skips, in 112.70s**,
including all eighteen native reliability checks after the workspace changes.
Its [verification record](../plans/editor-v2/workspace-verification.json)
separates those input checks from widget integration tests and five inspected
X11 captures: [compact source identity](artifacts/editor-v2-workspace-main.png),
[project browser](artifacts/editor-v2-workspace-browser.png),
[recovery details](artifacts/editor-v2-workspace-recovery.png),
[Welcome](artifacts/editor-v2-workspace-welcome.png) and
[New world](artifacts/editor-v2-workspace-new-world.png). The main window stayed
1000×760. The subsequent [EV2-048 workspace gate](../plans/editor-v2/workspace-phase-verification.json)
passed **2,097 tests, zero skips, in 150.41s**. Alongside eighteen reliability
groups, eight real native groups exercise world creation, picker Save As/Open
from different windows, Cancel, project relocation, reopen and plugin reload.
That dated source snapshot remains separate from later authoring changes.

The [EV2-044–053 batch record](../plans/editor-v2/authoring-batch-verification.json)
records the final combined suite, source hashes and seven supplemental physical
painting groups. The [rectangle](artifacts/editor-v2-rectangle-preview.png) and
[line](artifacts/editor-v2-line-preview.png) captures were inspected at 1000×760.
The probe exercises detached hover/sampling, preview/release, one-entry exact
Undo/Redo, retained redo on Escape and focus/resize cancellation. These remain
dated batch results.

The [EV2-054–063 authoring phase gate](../plans/editor-v2/authoring-phase-verification.json)
passed **2,640 tests, zero skips, in 200.77s**. Its **17 new physical X11 groups**
exercise region selection/fill/Escape, point/Shift-box selection, detached group
translation, snapping, outside release and focus/resize cancellation, guided
Marker/Advanced creation, prefab ghosts/batches and both terrain recipes with
explicit Preview/Apply. Exact comparisons include raw array bytes/dtypes,
allocator/free list, store order, RNG and history. The full suite also reruns the
prior eighteen reliability, eight workspace and seven painting groups: **50 native
Qt groups** overall. The gate records source hashes and six inspected captures:
[region](artifacts/editor-v2-region-selection.png),
[group move](artifacts/editor-v2-group-translation-preview.png),
[prefab batch](artifacts/editor-v2-prefab-batch-ghost.png),
[advanced creator](artifacts/editor-v2-entity-creator-advanced.png),
[noise](artifacts/editor-v2-generation-noise.png) and
[blobs](artifacts/editor-v2-generation-blobs.png).

With an available X11 display and `xdotool`, run the probe directly:

```bash
.venv/bin/python tests/authoring_phase_native_runner.py out/editor-v2/authoring-phase-gate
```

The recorded environment used a temporary authenticated X11 display at
1800×1000, DPR 1 and software OpenGL. Physical dual-monitor, mixed-DPI,
Wayland, Windows and macOS behavior remain NOT RUN; large-scene latency is not
certified by this small-scene gate.

## Python patterns used in this code

These patterns recur across the implementation. Understanding them makes the
engine easier to read without memorizing individual methods.

| Pattern | Meaning in this project |
| --- | --- |
| `import dataclasses as dc` | dc is a short alias for the standard dataclasses module |
| `@dc.dataclass` | Transform a class declaration into a class with generated data-oriented methods |
| `dc.field(...)` | Create a field configuration object; `dc.Field` is its type |
| `dc.MISSING` | Sentinel meaning no default or factory was supplied; distinct from an explicit None |
| `dc.field(default_factory=dict)` | Create a separate dictionary for each instance |
| `dc.replace(definition, **overrides)` | Create a shallow dataclass copy with selected fields changed |
| `t.TypeVar("T")` | A type-checking placeholder connecting a generic registry's stored and returned types |
| `t.Any` | A value whose static type is unconstrained |
| `from __future__ import annotations` | Postpone annotation evaluation, allowing forward references |
| `if t.TYPE_CHECKING:` | Imports visible to type checkers but skipped during normal runtime |
| `*components` in a parameter list | Collect positional arguments into a tuple |
| Bare `*` in a parameter list | Require later parameters to be supplied by keyword |
| `**overrides` | Collect extra keyword arguments into a dictionary |
| `*values` or `**mapping` in a call | Unpack positional values or keyword arguments |
| `@contextmanager` with yield/finally | Implement a with-block's setup and guaranteed cleanup |

A dictionary assigned at class scope, such as `a = {}`, is a class attribute and
is shared through instances unless shadowed. `self.a = {}` inside __init__ creates
an instance attribute. A dataclass default factory produces a new value during
each generated initialization; direct mutable list/dict defaults are rejected by
dataclasses.

`self._stores.setdefault(name, {})[entity] = comp` means: obtain the dictionary
already stored under name, or insert an empty one if absent, then assign comp
under the entity id in that dictionary.

Set subtraction, as in `settings.keys() - valid`, means keys that appear on the
left but not on the right. The constructor uses it to find unrecognized options.
The expression `_ACTIVE[-1] if _ACTIVE else None` returns the last active world
when the stack is nonempty and otherwise returns None.

`@system` and `@component` are functions applied to definitions. Their nested
`decorate` functions support both bare usage and usage with options. They return
a function or class for Python to bind to the original name; registration is an
additional effect of applying the decorator.

## Desktop release audit additions

EV2-094 stresses 30 close/reopen/raise/minimize/restore cycles for each auxiliary
role, eight project replacements and disposal with pending drafts/queued layout
work. A canceled Qt single-shot can retain its Python callable after context
destruction. `DesktopApp.appearance_changed()` therefore captures weak desktop
and input references; its callback checks the live desktop, closed flag and
current focus before revealing anything. It never owns the desktop or a dead
widget wrapper. The [49-check audit](../plans/editor-v2/lifetime-verification.json)
includes weak-reference collection and fixed timer/listener/action counts.

The [performance decision](../plans/editor-v2/performance-decision.md) records
nine fresh native workers at 1k/3k/10k populations, timing noise, process memory
and exact canvas/tree refresh image comparisons. No application performance
change was accepted. Full hierarchy inspection and synchronous filtering remain
stress limits; a reliable direct-mutation invalidation contract must precede
caching. The [354-check failure audit](../plans/editor-v2/failure-boundary-verification.json)
covers old supported files, recovery, migration reviews, source/save/override
failures and retained drafts across all five windows. Plain worlds and scene-v1
legacy order metadata reopen; scene-v0 requires an explicit registered migration
and future formats reject. Detached activation validators raise;
`EditorSession.activate_plugin()` logs validation/activation errors and returns
`None`, matching session reload semantics.

The [native release record](../plans/editor-v2/release-native-verification.json)
contains nine fresh reports and six visually inspected captures. At maximum
font/scale, scrolling is needed and compact status/header text can truncate.
Available Qt/AT-SPI observations do not establish screen-reader or physical
mixed-monitor acceptance. The [final regression gate](../plans/editor-v2/release-regression-verification.json)
passed 3,702 tests with no failures/skips in 624.51 s, with all 333 frozen
code/configuration hashes unchanged. A separate xcb lifetime run passed four
checks. [Fresh non-editable wheel installs](../plans/editor-v2/installation-verification.json)
verified core-only imports, Qt five-window launch/disposal and retained Dear
PyGui launch/disposal; all 97 package Python files exactly matched the checkout.
The installed Qt smoke used 6.12.0 and the main real-input suite used 6.12.1.
The [local release handoff](../plans/editor-v2/release-handoff.md) records the
complete 100-step ledger, scope, timings, image/state evidence and remaining limits.

## Current implementation boundary

The implementation contains the ECS foundations, World grid/spatial APIs,
generation helpers, headless rendering/PNG output, stage-boundary event delivery,
queued actions, policy registration, plugin reload and configuration through Step
194. This includes all six built-ins, independently checked pathfinding, headless
commands/schemas/snapshots/logs, scene/project orchestration, viewport rendering,
inspector models and full session editing, simulation and file workflows. Phases
0–10 have passed their gates. Pure GUI helpers and a native application shell,
texture handling, frame scheduling, toolbar/hierarchy/palette controls,
inspector/world/prefab views, file/schema/plugin/help dialogs, controlled pointer
routing, console/status and both command-line launchers are verified;
the Phase 9 real-input gate and Phase 10 measured/final verification have passed. The following boundaries
are part of the current API behavior:

| Area | Current state | Recorded milestone |
| --- | --- | --- |
| Command errors | Stale operations are skipped and counted by default; strict mode raises; other errors propagate | Implemented in Step 024 |
| Scheduler integration | World stepping/running, per-system flushing, stage event dispatch followed by command flushing, clock advancement | Steps 025 and 045 complete |
| ECS milestone | Phase 1 gate passed; contracts documented | Step 026 complete; Phase 2 starts at Step 027 |
| Grid milestone | Phase 2 gate passed; coordinates and deferred pathfinding documented; PNG saved and inspected | Step 043 complete; events start at Step 044 |
| Layers | Allocation, access, arithmetic, sampling, evolution and World layer/field definitions; scheduled field updates through resources | Step 065 complete |
| Terrain | Registry, lazy grid creation, lookups, property grids, masks and World mutation APIs | Steps 032–034 complete; path-cache hook connected in Step 076 |
| Spatial queries | World-owned SpatialHash, lifecycle updates, nearby filters and scheduled synchronization | Steps 035–036 complete |
| World generation | Seeded value_noise, terrain painting and bounded passable-position sampling | Steps 037–039 complete |
| Rendering | RGB/ASCII views and PNG encoding/file saving, including replacement-layer integration checks and the inspected milestone image | Steps 040–043 complete |
| Events | Payloads, world-local FIFO delivery, specific/wildcard handlers, bounded dispatch, snapshots, module gates and World convenience methods | Steps 044–045 complete |
| Actions and brains | Queued actions, automatic random walk/field seeking, callable adapters, declarative rules and lazy caches; Phase 3 gate passed | Through Step 078, including GoTo |
| Extension modules | All six built-ins, energy/diet/attack effects, age mortality, inherited mutation and capped automatic reproduction | Steps 062–081 complete, including introspection/demo/gate |
| Pathfinding | Grid costs, deterministic A*, independent Dijkstra agreement, bounded caches, weak shared service and automatic terrain invalidation | Steps 072–078 complete |
| World persistence | Version 1 dictionaries, JSON/gzip, validated arrays, allocator/order/RNG restoration | Steps 082–086 complete; tick-25 continuation verified through tick 100 |
| Plugins | Context-aware helpers, fresh-source loading, metadata, registration rollback, live migration and compatible painted arrays | Steps 087–100 complete, including supported post-reload continuation and documented v1 limits |
| Configuration recipes | Detached dictionary/JSON recipes, fixed definition/terrain/spawn order, position pins and bounded seeded placement | Steps 093–096 complete |
| Public API and determinism | Stable root exports/version; same-seed full-state/order/RNG equality, different seeds and action/spatial ordering | Steps 097–101 complete; Phase 5 gate passed |
| Engine delivery | Thirteen independent README examples; ecosystem/toxin/config demos; optional pygame viewer; repeatable benchmarks and fresh core/test installs | Steps 102–110 complete; Phase 6 gate passed |
| Headless editor | Validation, history, entity/world commands, hierarchy models, generated schemas/migration, play snapshots, logs and consolidated exports | Steps 111–142 complete; Phase 7 gate passed |
| Scene/project persistence | Versioned scenes, schema/plugin-first loading, NPZ sidecars, gzip/staged saves, recents, metadata/prefab files and plugin change/reload tools | Steps 143–150 complete |
| Viewport and inspector | Camera/picking/drag commands, RGBA terrain/entities/overlays and detached entity/world/prefab command rows | Steps 151–156 complete |
| Session workflows | History/dirty tokens, selection, continuous strokes/pointer tools, reversible play, bounded advancement, scene/project/schema/reload operations and reproducible demo | Steps 157–168 complete; Phase 8 gate passed |
| GUI model helpers | Field text parsing/formatting, color/texture conversion, fixed layout, dirty flags, bounded hierarchy rows and frame/resize gates | Steps 169–171 complete |
| GUI application foundation | Optional context lifecycle, native panel shell, viewport textures and frame refresh loop; real-window smoke scenarios | Steps 172–176 complete |
| GUI controls | Simulation/history toolbar and menus, stable hierarchy actions/rename/drop callbacks, numeric brush/fill/overlay palette and view toggles | Steps 177–179 complete |
| GUI property panels and dialogs | Inspector kinds/focus preservation, world/prefab command rows, scene/project prompts, schema migration editor and plugin/help menus | Steps 180–184 complete |
| GUI input, diagnostics and launching | Captured pointer polling, shortcut/focus guards, bounded console/status and both launch commands | Steps 185–187 complete |
| Real-input acceptance | Held mouse/keyboard interaction capture and screenshot inspection | Step 188 complete: 29/29 real-input checks |
| Final measured verification | Retained source/state baseline, small engine/viewport optimizations, exact comparisons, fresh installs and final checklist | Steps 189–194 complete; 1,834 tests and 29 physical checks passed |

The [final verification report](../out/final_verification.md), [Phase 10](../plans/10-final-verification.md) and
[plan index](../plans/README.md) record completion and remaining known limitations. [BLUEPRINT.md](../BLUEPRINT.md) describes the
intended complete engine; [progress.md](../plans/progress.md) records what has
actually been implemented and checked in this repository.


## Delivery examples and measurements

The README has thirteen marked programs, each executed with an independent
namespace and temporary working directory. Its engine imports use the stable
package-root API. The [ecosystem demo](../examples/demo_water_mud.py) reports
population, mean energy, speed genes and food and writes periodic PNGs. The
[toxin demo](../examples/plugin_demo.py) loads a real Python plugin; the
[config demo](../examples/config_demo.py) delegates its setup to JSON.

The [optional viewer](../examples/viewer_pygame.py) imports pygame only inside
main. Its local pygame 2.6.1 / SDL 2.28.4 check exercised an actual X11 window,
Space pause/resume and Escape exit, and captured only the viewer window. This
does not verify editor interactions, Windows/macOS or hardware OpenGL.

The [benchmark guide](benchmarks.md) records workload composition, timing
boundaries and actual local medians. Every repeat builds a fresh same-seed world;
construction and warmup are excluded. The default run and separate instrumented
sample are retained under out/. Fresh isolated core/test installs passed Step 109;
the installed-wheel suite passed 1,218 tests before editor work. Step 110 passed
the delivery gate and retained its actual benchmark in out/bench_step110.txt.


### Final verification and measured performance

The final all-extras installation was created in a fresh external virtual
environment. It passed **1,834 tests in 36.31 seconds with no skips**, including
20 native GUI subprocess scenarios. Its physical Xvfb/xdotool run passed **29/29
checks**, and all six application-only screenshots were inspected. The complete
23-line checklist, exact commands, versions, raw results and unverified paths
are in the [local handoff report](../out/final_verification.md). The core-only
fresh install also passed engine/headless-editor imports without graphics
packages. Fresh installs selected NumPy 2.5.5; the independent performance/state
comparison used NumPy 2.5.4 on both sides.

The Step 189 source snapshot and full three-seed state baselines were saved
before changing the hot loops. The engine profile identified repeated full-grid
passability gathers inside SeekField. TerrainRegistry.passable_grid(region=None)
now accepts a pair of NumPy row/column slices. It gathers just those current
cells, keeping the same unknown-ID defaults and observing terrain changes
between decisions. With the original default benchmark controls, demo median
throughput improved from 21.29 to 37.80 steps/s; walkers stayed at about 52 and
fields at about 843–857. Those are local observations, with raw repeats retained.

The viewport profile identified disk stamping. Fully contained disks now skip
clipping-mask allocations; clipped disks and rings retain their pixel behavior.
Marker-render median time at 990×628 with 1,000 entities changed from 41.44 to 25.74 ms,
and overlay+markers from 44.53 to 30.17 ms. Terrain-only time stayed at about 13.3 ms.
All three RGBA images and converted texture arrays matched the independently
retained baseline. Independent circle-mask tests cover rounding, empty-radius
rings and clipped/interior disks.

For seeds 7, 11 and 23, the final 200-step demo states matched the pre-change full
fingerprints, store orders and PCG64 state exactly. The raw before/after states,
source manifest, image arrays and comparison JSON remain under out/ as linked
from the report. Reproducibility remains scoped to matched versions.

That original report records the then-existing Brain cache gap, absolute saved
plugin path wart, manual reload/single-scene/fixed-layout limits and unexercised
physical-input/platform paths. It remains a historical snapshot. Subsequent
Editor v2 work adds independent desktop windows and the
[policy-cache contract](../plans/editor-v2/policy-cache-contract.md), recoverable
saves, edit recovery and portable scene plugin metadata. Its own progress and
checks establish those changes rather than altering old evidence.
