# How to use this reference

This book explains the implemented simworld package, version 0.1.0, as inspected
on 1 December 2026. It is written for someone learning the code as well as someone
who needs to look up a public interface. The package version alone does not
identify every change: the accompanying API inventory records the Python/NumPy
versions and SHA-256 hashes of the inspected source files.

Read the explanation chapters first when a concept is unfamiliar. Use the final
API catalog to find a constructor, method, property, field or import location.
The PDF has a clickable contents page and chapter/module bookmarks. Searching
for `World.query`, `Brain`, `PathFinder.find` or `EditorSession` finds the relevant
discussion and interface entry. Source paths and line numbers refer to the
snapshot used to build the book; they may move after edits.

## The package in one picture

simworld combines a small entity-component-system model with a grid-based
environment. A world owns both. Its scheduler runs Python functions against
that data, and its random generator supplies repeatable randomness.

```text
World
  +-- entities: generation-aware integer identities
  |     +-- Position, Appearance and other component instances
  |     +-- Brain: policy configuration + lazy runtime policy
  +-- environment: layers, terrain and spatial index
  +-- resources: clock, RNG, settings and shared simulation data
  +-- execution: staged systems, decisions, actions and queued events
  +-- persistence: world dictionaries / world files

EditorSession
  +-- one World + selected entities
  +-- validated edit commands + Undo/Redo history
  +-- scene/project/schema files
  +-- preview snapshot + viewport and presentation models
```

An entity is an ID, not a large object with every possible property. Components
attach independent data records to that ID. Systems find suitable combinations
of components with queries. A Brain is a component that chooses actions through
a policy. Actions request work; action processing validates and applies those
requests. Terrain and numerical layers represent the environment separately
from entities.

This separation lets the same engine represent an ecosystem, particles or a
different 2D simulation without making every entity an organism. Domain modules
provide movement, energy, reproduction and ageing when the world opts into them.

## A vocabulary for the interfaces

| Term | Meaning in this project | Example |
| --- | --- | --- |
| Function | A callable defined in a module | `find_path(world, start, goal)` |
| Class | A type used to construct an object | `World`, `Position`, `Brain` |
| Constructor | The call that creates an instance | `Position(2.5, 4.5)` |
| Method | A function accessed through an object or class | `world.spawn(...)` |
| Property | Attribute-style access backed by a method | `world.tick` |
| Component | Registered data attached to an entity | `Position`, `Energy` |
| System | A scheduled function receiving the world | `@system` function |
| Policy | Decision-making object used by a Brain | `RandomWalk`, `GoToBrain` |
| Action | A request processed through action validation | `Move`, `Consume`, `GoTo` |
| Resource | World-level shared data | `world.resources['tick']` |
| Module | An installable group of simulation services | `'movement'`, `'metabolism'` |
| Prefab | A reusable definition copied when spawning | A configured grazer template |
| Scene | An editor envelope containing world and editor metadata | A `.simworld.json` file |
| Project | A folder with scene, schema, prefab and plugin conventions | `examples/projects/demo_project` |

The word module has two related uses: a Python module is an importable file;
a simworld module is a registered setup unit installed with `world.use(...)`.
Neither means an operating-system process or an editor window.

## Reading signatures without guessing

Consider the public constructor:

```python-signature
World(width=64, height=64, *, seed=0, dt=1.0,
      modules=(), cell_size=8.0, extra=None, **settings)
```

`width=64` means the argument is optional and defaults to 64. The standalone
`*` means following arguments must be named, such as `seed=7`. `**settings`
collects additional named arguments, but World still validates which names it
accepts. It does not make arbitrary setting names valid.

In a method definition, `self` is the receiving object and is supplied by Python:
call `world.spawn(Position())`, not `world.spawn(world, Position())`.
`*components` accepts several positional components. A return annotation such as
`-> bool` describes the intended result type; ordinary Python annotations do
not automatically validate inputs. Runtime validation comes from the actual
method implementation or the editor validation layer.

`None` is an actual value. `dataclasses.MISSING` means no default was supplied.
A default factory creates a fresh mutable value per instance. In the API catalog,
`<factory>` and `<sentinel>` are display markers, not arguments to copy into code.
Constructors generated by dataclasses are inspected from their resulting classes.
Optional GUI signatures are read from source so generating documentation does
not need to create a graphics context.

## A first complete program

Run this after installing the checkout, or with the repository on `PYTHONPATH`.
It uses a custom data component and a system without requiring a GUI or any
ecosystem module.

```python
from simworld import Position, World, component, system

@component(name="ReferenceVelocity")
class Velocity:
    x: float = 1.0
    y: float = 0.0

@system(name="reference_motion", stage="update")
def motion(world):
    for entity, position, velocity in world.query(Position, Velocity):
        position.x += velocity.x * world.dt
        position.y += velocity.y * world.dt

world = World(20, 20, seed=7, dt=0.5)
world.register(motion)
entity = world.spawn(Position(2.0, 3.0), Velocity(4.0, 0.0), name="walker")
world.step()
assert world.get(entity, Position).x == 4.0
assert world.tick == 1
assert world.time == 0.5
print(world.name_of(entity), world.get(entity, Position))
```

Here the entity has an identity and two component records. `query` yields the
ID and the requested instances. The system changes Position directly as part
of simulation execution. Editor authoring instead uses edit commands so the
change can be validated, recorded and undone. The distinction matters: not
every arbitrary Python mutation creates an editor history entry.

## Where to start for each job

| Your task | Read first | Main interfaces |
| --- | --- | --- |
| Create objects and custom data | Core chapter | `component`, `prop`, `World.spawn`, `World.query` |
| Control execution | Core chapter | `system`, `Scheduler`, `World.step`, `World.run` |
| Build terrain or numerical fields | Simulation chapter | `Layer`, `TerrainRegistry`, World grid APIs, `worldgen` |
| Add organism decisions | Simulation chapter | `Brain`, `Policy`, `brain`, `RuleBrain`, actions |
| Navigate to a target | Simulation pathfinding sections | `astar`, `PathFinder`, `find_path`, `GoToBrain` |
| Save or reconstruct a simulation | Persistence/editor chapter | World serialization, `world_from_config` |
| Extend with Python plugins | Persistence/editor chapter | `World.load_plugins`, `World.reload_plugin`, definition helpers |
| Build an editor integration | Persistence/editor chapter | `EditorSession`, commands/history, viewport, inspector models |
| Find an exact signature/default | Public API catalog | Module, class and method entries |

## Boundaries that affect everyday use

Coordinates passed to world APIs are `(x, y)`; NumPy grid data is indexed
`[y, x]`. Position cells use flooring. A stale entity ID is not made current by
reusing its slot: its generation must also match. Component registries live at
process scope, while each world owns its entity stores and runtime services.

Reproducibility depends on RNG state, action/system/store ordering, source and
runtime versions. A seed label alone is not a complete snapshot. Loading a saved
world restores saved RNG state; changing a stored seed field is not the same as
regenerating its terrain or entities.

Disk saves omit cached Brain policy objects and runtime queues. They also skip
unsupported resource values under the current implementation. In-memory editor
snapshots have broader coverage, but may share uncopyable resources and preserve
an already-built policy cache. The relevant chapters explain these differences
before describing continuation or restoration.

The implemented GUI uses one Dear PyGui OS viewport with internal panels.
Independent Entities, Components, Systems and World desktop windows are an
Editor v2 proposal in `plans/editor-v2/`; they are not available in this version.
This book documents current behavior, including limitations, rather than treating
the blueprint or proposal as proof that a feature exists.

## What the public catalog covers

The final chapter includes named public definitions in engine, domain-module,
persistence and editor source modules. It records constructors, public methods,
properties, dataclass fields, relevant metadata and source locations. Import
tables map package re-exports to their definitions. Entry-point wrapper files
with no owned public definitions are explained by the launch examples instead.

Inherited interfaces are described at their defining base class. Private helpers,
generated dataclass equality/repr implementations and imported third-party APIs
are outside the catalog. Public-by-convention module helpers are included even
when not re-exported from `simworld`. This broader inventory is useful for
understanding the code, but does not enlarge the package's advertised stability
contract. For a method without a source docstring, the catalog states that limit
and points to the class contract/source rather than inventing guarantees.
