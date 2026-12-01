# Core engine: entities, components, worlds and execution

This chapter documents the implemented engine, using `simworld/ecs.py`,
`registry.py`, `components.py`, `world.py`, `systems.py` and `events.py` as its
primary sources. It explains the interfaces a developer uses to build a
simulation. Later chapters cover specialized services such as brains, actions,
grids, pathfinding, files, plugins and the editor. Proposed Editor v2 features
are not part of these runtime interfaces.

## 1. The architecture in ordinary language

ECS means **entity, component and system**. These three pieces divide identity,
data and behavior:

| Piece | What it represents | Example |
| --- | --- | --- |
| Entity | The identity of one simulated object | An integer returned by `world.spawn(...)` |
| Component | One group of data attached to an entity | `Position(x=2, y=3)` |
| System | A function that changes or observes the world | A movement function called every step |
| World | The owner that connects these pieces and their services | Entities, component stores, clock, RNG and scheduler |

A rabbit does not have to inherit from a large `Rabbit` class. Its entity might
have Position, Appearance, Energy, Brain and Age components. A rock can have
Position and Appearance without Energy or Brain. Systems select the components
they need, so the same movement system can operate on many kinds of entity.

The main ownership boundary is:

```text
Python process
  component definitions and reflected metadata: COMPONENTS
  registered brain and module definitions
  temporary decorator registration context

One World
  entity allocator, component instances, names and prefab templates
  settings, resources, clock and random generator
  layers, terrains and spatial index
  scheduler, command buffer, event bus and action processor
  loaded module state
```

Component definitions are process-wide. Entity data and execution services
belong to one world. Two worlds can use the same Position class while retaining
separate Position instances. Supplying the same mutable component instance to
both worlds explicitly shares that object; the engine does not copy it for you.

Core imports do not launch a window. A script can create and step a World without
Dear PyGui or Pygame. These optional interfaces sit above the engine.

## 2. A complete first simulation

This example defines a component, creates an entity, registers a system and
executes one step. Run it with the repository installed in your Python
environment.

```python
from simworld import Appearance, Position, World, component, prop

@component(category="example")
class Velocity:
    x: float = prop(1.0, tooltip="Distance per unit of simulation time.")
    y: float = 0.0

world = World(20, 20, seed=42, dt=0.5)
walker = world.spawn(Position(2, 3), Velocity(4, 0), name="walker")

@world.system(stage="act", reads=("Velocity",), writes=("Position",))
def move(w):
    for entity, position, velocity in w.query(Position, Velocity):
        position.x += velocity.x * w.dt
        position.y += velocity.y * w.dt
        if not w.has(entity, Appearance):
            w.commands.add(entity, Appearance(size=2))

world.step()
assert world.get(walker, Position).x == 4
assert world.has(walker, Appearance)
assert (world.tick, world.time) == (1, 0.5)
```

Position and Velocity are data. `move` is behavior. `world.query` selects entities
having both data types. Mutating a returned Position changes the live object.
The Appearance addition is queued and applied immediately after `move` returns.
The clock advances after the entire scheduled pass succeeds.

This custom system directly changes coordinates; it does not use the movement
action handler's terrain, speed or energy rules. Use the action interfaces when
those rules should govern movement. Direct Position edits also require the
spatial synchronization discipline explained below.

## 3. Entity identity and safe references

### Encoded identities

`Entity` in `simworld.ecs` is an alias for Python `int`. The allocator packs a
slot index and generation into that integer:

```text
entity = (generation << 32) | index
index = entity & ((1 << 32) - 1)
generation = entity >> 32
```

The index identifies an allocator slot. A generation identifies which lifetime
of that slot the reference belongs to. `INDEX_BITS` is 32; `INDEX_MASK` selects
the lower 32 bits. `entity_index(entity)` and `entity_generation(entity)` expose
these parts. These extraction helpers do not perform a liveness check.

Generations begin at one. The first entity in a new world is `4294967296`, which
means generation 1, index 0. Despawning it increments slot 0's generation. Reusing
that slot produces `8589934592`, meaning generation 2, index 0. The old integer
continues to identify the old lifetime and must fail rather than access the new
object accidentally.

```python
from simworld import World, entity_generation, entity_index

world = World()
old = world.spawn()
world.despawn(old)
new = world.spawn()
assert entity_index(old) == entity_index(new)
assert entity_generation(new) == entity_generation(old) + 1
assert not world.is_alive(old)
assert world.is_alive(new)
```

Entity IDs are world-relative. An integer from world A can numerically equal an
unrelated entity ID in world B. Pass the owning world alongside references when
building application-level tools. Do not truncate IDs to 32 bits or store them
as floating-point values. The public liveness checks accept positive Python
integers and reject booleans, floats and NumPy integer scalars.

### The allocator's three lists

`EntityAllocator` keeps parallel `generations` and `alive` lists, plus a `free`
list of reusable indices. `alloc()` reuses the last free index or appends a new
slot. `release(entity)` checks the complete ID, marks the slot dead, increments
its generation and appends the index to `free`. Reuse is last in, first out.

| Allocator method | Meaning |
| --- | --- |
| `alloc() -> Entity` | Allocate a live ID without component data |
| `release(entity) -> None` | End the checked lifetime |
| `is_alive(entity) -> bool` | Return false for invalid, dead or stale IDs |
| `check(entity) -> None` | Raise `StaleEntityError` unless the ID is live |
| `count_alive() -> int` | Count live slots |
| `to_dict()` / `from_dict(data)` | Copy and restore allocator lists, including free-list order |
| `revive(entity)` / `rollback_alloc(entity)` | Low-level allocation undo for callers maintaining LIFO history |

Allocator restoration is not world restoration: component stores, spatial
membership and names must be restored consistently too. The undo helpers are
used by higher-level editing machinery; ordinary simulation code should create
and remove entities through World or its command buffer.

## 4. Components, dataclasses and reflected fields

### What `@component` does

The decorator signature is
`component(cls=None, *, name=None, category="general")`. It supports both
`@component` and `@component(...)`. It converts an undecorated class into a
slotted dataclass and registers a ComponentInfo record in global `COMPONENTS`.
An explicitly declared dataclass retains its own dataclass options.

A dataclass generates routine data-object methods such as a constructor,
representation and equality comparison. Type annotations define its fields;
they do not automatically check assignment types. Slotted components generally
cannot acquire arbitrary additional attributes at runtime.

The registry name defaults to the Python class name. An explicit
`name="Health"` can separate the public component identity from the class name.
The decorator permits replacement by the same logical class identity
(`__module__`, `__qualname__`) to support reloads. A different logical class using
an occupied name raises `DuplicateNameError`. Replacing registry metadata alone
does not migrate existing instances; plugin and editor migration workflows add
their own handling.

Built-in core data types are:

| Component | Fields and defaults | Purpose |
| --- | --- | --- |
| `Position` | `x: float = 0.0`, `y: float = 0.0` | Continuous 2D position |
| `Appearance` | `color: tuple = (255, 255, 255)`, `size: int = 1` | Display color and marker size |
| `Parent` | `entity: int = 0` | Optional parent reference; zero means none |

Position and Appearance are top-level imports. Parent is available from
`simworld.components`. A Parent field is data; it does not automatically make
simulation transforms relative to its parent or despawn a whole family.

### `prop`, `dc.field` and mutable defaults

`prop` is this project's convenience wrapper around `dataclasses.field`:

```text
prop(default=dc.MISSING, *, default_factory=dc.MISSING,
     min=None, max=None, tooltip="", serialize=True, init=True,
     **meta) -> dc.Field
```

`dc.MISSING` means no default was supplied; it differs from a default of None.
The `*` makes subsequent options keyword-only. `dc.Field` describes a field to
the dataclass machinery; it is not the value stored in every component instance.
For example, `size: int = prop(1, min=1)` results in an instance's `size` being an
integer, while reflection retains its minimum hint.

Use `default_factory` for a fresh mutable value for each instance:

```python
from simworld import component, prop

@component(category="example")
class Inventory:
    items: list = prop(default_factory=list, tooltip="Carried item names.")
    cached_total: float = prop(0.0, serialize=False)

first, second = Inventory(), Inventory()
first.items.append("seed")
assert second.items == []
```

A factory is a callable such as `list`, not the result `list()`. Supply either a
default or a factory. Component registration also invokes factories to obtain
reflected defaults, so avoid factories with external side effects or hidden
randomness.

The reflected FieldInfo contains `name`, a type description, `default`, `min`,
`max`, `tooltip`, `serialize` and a metadata dictionary. ComponentInfo contains
the registered name, class, category, documentation and reflected fields.
`COMPONENTS.get("Position")` returns that ComponentInfo.

Minimum/maximum values and `widget="color"` are metadata for tooling. They do
not enforce runtime bounds. Assigning `Appearance(size=0)` is not rejected by
the component constructor solely because the reflected minimum is one.

### Component dictionaries and registry interfaces

`component_name(obj)` accepts a registered name, class or instance. Mutation
methods such as `spawn` and `add` specifically require instances because they
need data to attach.

`component_to_dict(instance)` emits only fields with `serialize=True`, without
an enclosing component name. Supported scalars, containers, NumPy scalars and
dataclass values become JSON-compatible values; tuples become lists and
dictionary keys become strings. Unsupported objects raise SerializationError.

`component_from_dict(name, data=None)` reconstructs the registered component,
uses constructor defaults for omitted fields and rejects unknown field names.
Lists are restored to tuples when the reflected default is a tuple. This is
limited structural restoration: annotations do not make it a general nested
type converter. Nonserialized required fields and `init=False` fields need
care because reconstruction calls the component constructor.

`Registry(kind, error=UnknownNameError)` is the reusable ordered lookup service.
Its important methods are `register(name, item, replace=False)`, `get(name)`,
`unregister(name)`, `names()` and `items()`. Registration returns the item;
unregister returns the removed item or None. Duplicate names require explicit
replacement. Missing lookups raise the configured error, listing available
names and close spelling matches.

## 5. World construction, settings and resources

The constructor is:

```text
World(width=64, height=64, *, seed=0, dt=1.0, modules=(),
      cell_size=8.0, extra=None, **settings)
```

`WorldSettings` retains width, height, seed, dt and spatial cell size, plus
`energy_component="Energy"`, `default_speed=1.0`, `shuffle_actions=True` and an
independent `extra` dictionary. Those three named settings can be supplied
through `**settings`; unknown setting names raise TypeError with valid names.
`extra` provides a namespace for application-specific settings rather than
accepting arbitrary constructor keywords.

The constructor initializes its services and installs four core systems:
spatial synchronization in sense and late, brain execution in decide, and
action processing in act. An empty World therefore has core services but no
entities or automatically populated terrain. The `modules` argument loads
requested optional simulation modules.

`world.resources` starts with `time=0.0`, `tick=0`, `dt`, the seeded NumPy random
Generator, and the same WorldSettings object exposed as `world.settings`.
Properties `world.time`, `tick`, `dt` and `rng` read the resources mapping;
`width` and `height` read settings. Store application-wide state such as counters
in resources. Store per-entity state in components.

Resources are a live mapping, not a universally serializable object store.
Arbitrary custom objects do not automatically gain save, reset or replay
support. Changing settings directly also does not rebuild already allocated
layers or spatial services. In particular, `resources["dt"]` can differ from
the original `settings.dt` during a step override.

Use `world.rng` for simulation randomness. Each world owns an independent
generator seeded by `seed`. Matching seeds reproduce a sequence only with
matching random call order and compatible code/dependency behavior. Queries,
system registration, action shuffling and custom policy decisions can all
influence that order. Do not draw from the simulation RNG merely to render a
preview or debug a value.

## 6. Creating and editing live entities

| Public interface | Result and important behavior |
| --- | --- |
| `spawn(*components, name=None) -> Entity` | Create one entity from component instances; an empty entity is valid |
| `despawn(entity) -> None` | Remove all components, spatial membership and name, then release the slot |
| `add(entity, *components) -> None` | Attach or replace instances on an existing live entity |
| `remove(entity, *components) -> None` | Remove registered types; an absent type is harmless |
| `get(entity, component)` | Return the live component instance; raise on a stale entity or missing component |
| `try_get(entity, component)` | Return the instance or None for dead/missing data |
| `has(entity, *components) -> bool` | True when the entity is live and has every requested registered type |
| `components_of(entity) -> dict` | Return a new name-to-instance mapping, retaining the live instances |
| `entities() -> list[Entity]` | List live IDs in allocator slot order, including empty and reserved entities |
| `count(*components, without=()) -> int` | Count matching entities, or every live entity when no types are supplied |

Spawn validates component registration, duplicate types, name uniqueness and
Position coordinates before consuming an ID. `add` validates its arguments
before attaching them; adding an existing type replaces its instance. It does
not create another entity. Unknown registered-name lookups remain errors even
where an absent component on a live entity is otherwise harmless.

Returned components are mutable references. `world.get(e, Position).x = 5`
changes live data. `components_of` copies the mapping, not the objects.
Reusing one component instance for multiple entities shares its mutable fields;
construct independent instances unless that sharing is intentional.

Spawning, adding/replacing and removing Position update spatial membership.
Directly changing `position.x` does not immediately update that index. Core
systems call `world.sync_spatial()` in sense and late; explicitly synchronize
before `world.nearby(...)` if an earlier same-stage coordinate edit must be
visible immediately. Spatial membership alone does not constrain coordinates
to the world bounds or enforce terrain passability.

### Query semantics

`query(*components, without=())` requires at least one component and returns an
iterator of `(entity, component, ...)`, with components in argument order:

```python
from simworld import Appearance, Position, World

world = World()
visible = world.spawn(Position(1, 2), Appearance(size=3))
plain = world.spawn(Position(4, 5))
rows = list(world.query(Position, Appearance))
assert rows[0][0] == visible
assert rows[0][1].x == 1
assert [e for e, p in world.query(Position, without=(Appearance,))] == [plain]
```

Having **any** excluded type removes an entity from the result. Internally,
query chooses the smallest included store and snapshots its items when query
is called. Ties choose the first requested store. Its insertion order determines
iteration order; results are not automatically sorted by ID. Other stores,
exclusions and continuing base membership are checked while iterating.

This permits despawning during iteration without a dictionary-size error. New
base-store entries do not join the existing iterator, and its captured component
references are not deep copies. For predictable structural changes between
systems, prefer deferred commands. Preserve ordering when writing persistence
or undo features: changing it can alter later behavior and RNG consumption.

### Names and prefabs

`set_name(entity, name)` assigns a world-unique string; None removes the name.
`entity(name)` returns the ID or raises UnknownNameError. `name_of(entity)`
returns its string or None after checking liveness. Names are conveniences,
not replacements for generation-aware identity.

A prefab is a reusable component-data template:

```python
from simworld import Position, World

world = World()
world.define_prefab("walker", {
    "Position": {"x": 1, "y": 2},
    "Appearance": {"size": 2},
})
first = world.spawn_prefab("walker", entity_name="first", Position={"x": 4})
second = world.spawn_prefab("walker", **{"Position.y": 8}, Appearance=None)
assert world.get(first, Position) == Position(4, 2)
assert world.get(second, Position) == Position(1, 8)
```

`define_prefab(name, components)` validates partial field mappings before
replacing the named template. `spawn_prefab` constructs independent instances;
omitted fields use defaults. Overrides can merge a component field mapping,
set a dotted `"Component.field"` key, replace a component instance, or remove a
component with None. Nested field values are replaced rather than recursively
merged. `world.prefabs` returns a deep copy. Changing a template does not update
entities already spawned from it; prefab inheritance is not implemented.

## 7. Systems, registration and the scheduler

A system function receives the World and normally returns None. The standalone
decorator is:

```text
system(fn=None, *, stage="update", order=0,
       reads=(), writes=(), name=None, every=1)
```

It attaches a SystemDef to the function and returns the function unchanged.
Outside a loading context, call `world.register(decorated_function)` explicitly.
`@world.system(...)` decorates and immediately registers into that world.
`world.add_system(function_or_SystemDef, **overrides)` also accepts an
undecorated function and returns a world-owned copy of its definition.

SystemDef stores name, callable, stage, numeric order, reads/writes, module
ownership, enabled flag, every-N interval, documentation, registration sequence
and base order. Reads/writes are descriptive metadata. They do not restrict what
the function can access and do not create parallel execution.

The default stage order is:

```text
input -> sense -> decide -> act -> update -> late
```

Systems within a stage sort by `(order, registration sequence)`. Lower order
runs earlier; equal priorities retain registration order. An enabled system with
`every=2` runs at ticks 0, 2, 4 and so on. The code applies interval gating when
`every > 1`; use positive integer intervals intentionally. Disabled systems or
systems owned by disabled loaded modules are skipped.

`scheduler.add_stage(name, after=None, before=None)` adds a stage at a specified
anchor or appends it. Supplying both anchors raises ValueError. Unknown stages
raise UnknownSystemError; duplicate stage/system names raise DuplicateNameError.
`scheduler.get`, `remove`, `set_enabled` and `ordered` provide direct inspection
and control. `world.enable_system` and `disable_system` are convenient wrappers.
Ordering is cached: editing a returned definition's `order` or `stage` directly
does not invalidate that cache automatically. Registration/removal operations
do; editor scheduling commands handle their own invalidation.

`loading_into(world)` temporarily routes standalone system, event and action
decorators to that world. `active_world()` returns the innermost destination.
Nested contexts restore the earlier destination even after an exception. This
is a process-global stack, not a concurrency isolation mechanism. Loading
definitions concurrently across threads is outside this contract.

`world.register(*objects)` accepts SystemDef, HandlerDef and ActionDef values,
or objects carrying their decorators' metadata, then returns the world. It can
register several metadata kinds attached to the same function. Registration
does not execute the function. Invalid objects raise TypeError.

## 8. What one simulation step actually does

`world.step(dt=None)` temporarily exposes the selected dt, asks the scheduler to
execute eligible systems, then increments time and tick on success. Within
each stage the execution boundary is:

```text
system A -> apply commands -> system B -> apply commands
end of stage -> dispatch events -> apply handler commands
next stage
```

Event/command boundaries run even for empty stages. Systems see the current
tick and time throughout the pass. Only after all stages succeed does tick
increase by one and time by the selected dt. The normal dt is restored in a
finally block, including on failure.

`world.run(steps, dt=None, callback=None) -> World` repeats this operation.
`callback(world)` runs after each completed step, when the normal dt is already
restored. Returning literal False stops the loop; returning None or numeric
zero does not. A zero dt override is permitted: tick advances while time does
not. Direct `scheduler.run_step()` executes services without advancing the clock.

An exception does not roll back a partially executed step. Earlier component
edits, events and applied commands may remain, while time/tick do not advance.
A callback exception occurs after its step has already succeeded. Callers that
need transactional play/restore behavior must use a suitable snapshot workflow.

Set `world.scheduler.profile = True` to accumulate elapsed seconds by system
name in `timings`. Measurements include each system's following command apply,
including a failing apply. Stage-boundary event dispatch is not a separate
per-system timing category. These are accumulated wall-clock observations, not
simulation time or a promise of stable benchmarking conditions.

## 9. Deferred structural commands

`world.commands` is a CommandBuffer. It queues mutations until `apply`; it is
different from the editor's undoable command history.

```python
from simworld import Appearance, Position, World

world = World()
entity = world.commands.spawn(Position(2, 3), name="queued")
assert world.is_alive(entity)
assert world.try_get(entity, Position) is None
world.commands.add(entity, Appearance(size=2))
assert world.commands.apply() == 2
assert world.entity("queued") == entity
assert world.has(entity, Position, Appearance)
```

`spawn(*components, name=None)` reserves a live ID immediately but attaches
neither components nor name until application. Consequently `count()` and
`entities()` include the reserved ID, while a component query does not yet find
it. Normal spawn validation occurs at apply time; a failed completion may leave
an empty reserved entity. `spawn_prefab(prefab, entity_name=None, **overrides)`
builds independent prefab components before queueing their attachment.

`add(entity, *components)`, `remove(entity, *types)` and `despawn(entity)` queue
their corresponding World operations. `defer(fn)` queues `fn(world)` for
application. Commands preserve insertion order. Work newly queued by a callback
runs in a subsequent round, after the current detached batch.

`apply(world=None, max_rounds=100) -> int` returns the count of successful
operations. Prefer its owning-world default. By default StaleEntityError is
skipped and counted cumulatively in `commands.skipped`; `commands.strict=True`
re-raises it. Other exceptions always propagate. More than the allowed rounds
raises RuntimeError to stop callbacks that continually enqueue work.

Application is not transactional. Earlier successful operations remain on an
exception, the unprocessed tail of the detached current batch is not replayed,
and already queued next-round work can remain pending. Validate first when
designing application operations that must be atomic.

## 10. Events and lifecycle notifications

Events communicate that something happened. They are separate from actions,
which request behavior, and commands, which schedule structural mutation.
`world.emit(name, **data)` queues an Event without invoking handlers immediately.
An Event has `.name`, `.data` and attribute access for payload fields. Missing
fields raise AttributeError listing available names. A directly constructed
`Event("topic", {"name": "payload", "data": 1})` keeps those payload keys
accessible through `.data`. Through `World.emit` or `EventBus.emit`, `name` is
already the event-name argument, so a payload keyword with that name raises
TypeError; choose a different payload key or construct the Event explicitly.

```python
from simworld import Position, World

world = World()
observed = []

@world.on("born")
def remember(w, event):
    observed.append(event.entity)
    w.commands.add(event.entity, Position(3, 4))

entity = world.spawn()
world.emit("born", entity=entity)
assert observed == []
assert world.events.dispatch() == 1
assert observed == [entity]
assert world.try_get(entity, Position) is None
world.commands.apply()
assert world.get(entity, Position) == Position(3, 4)
```

Standalone `@on(event, order=0, name=None)` attaches handler metadata; explicitly
register it outside a loading context. A HandlerDef records event, function,
name, order, module and sequence. `EventBus.add_handler` stores a world-owned
copy. Handlers for a topic run by priority and registration sequence, followed
by wildcard `"*"` handlers. A wildcard's priority does not move it ahead of
topic-specific handlers. Module enablement gates callbacks.

`events.dispatch(max_events=100_000) -> int` drains FIFO events, including new
events emitted by handlers, up to its budget. The count is events, not callback
invocations. Unhandled events are still consumed and counted. Nested mutable
payload values are shared references rather than frozen snapshots. Handler
membership is snapshotted for each event, so registrations added by a handler
can affect a subsequent event in that dispatch.

Explicit dispatch does not apply handler commands; the scheduler performs that
separate boundary. A follow-up event emitted during the same dispatch can
therefore run before a queued spawn has attached its components. Events emitted
by the final boundary's command callbacks may wait until the next step. An
exception propagates rather than replaying the popped event.

`world.kill(entity, cause="unknown", **info) -> bool` queues one `died` event and
one despawn for a live entity, suppressing repeat requests using a per-step
guard. It returns False for a dead/already-dying entity. The payload includes
the entity ID, cause and captured position. Because commands commonly apply
before stage-boundary dispatch, a death handler must not assume that entity is
still live; use captured payload data or check liveness. The guard clears after
a successful World step.

## 11. Other World services and error handling

World exposes grids through `define_layer`, `define_field`, `define_terrain`,
`terrain_at`, `set_terrain` and `fill_terrain`; `nearby` provides spatial radius
queries and `find_path` delegates to the pathfinder. Their coordinate, cost and
array contracts are covered in the grid/pathfinding chapter.

`act(entity, action)` submits a request for later action processing;
`get_energy(entity)` returns the configured energy value or None when absent;
`add_energy(entity, amount)` uses the configured energy component and respects
an optional upper maximum. Brain/action chapters explain their validation and
resource effects.

`use(module, **options)` loads dependencies and setup once; a repeated use of
the same name preserves already-loaded options. `module_options(name)` returns
a live mapping. `enable_module`/`disable_module` gate its registered services
without unregistering data. Changing options is not a universal rerun of setup.
Plugin loading, reload transactions and file trust are covered separately.

`describe_data()` returns a detached inventory of size, entities, definitions,
systems, handlers, actions, modules and prefabs. `describe()` formats that
inventory as text. This is useful inspection output, not a full world snapshot.
`to_dict`, `from_dict`, `save` and `load` delegate to the versioned serialization
service; its supported values and plugin reconstruction rules have their own
chapter.

All engine-specific exceptions inherit `SimWorldError`. Several also inherit a
familiar Python category, allowing either targeted or broader exception handling.

| Error | Common cause |
| --- | --- |
| `StaleEntityError` | Invalid, never-allocated, dead or reused-lifetime ID |
| `MissingComponentError` | A live entity lacks a requested component |
| `UnknownComponentError` and other `UnknownNameError` subclasses | Misspelled or unavailable registered name |
| `NotAComponentError` | An unregistered object, or a class/name supplied where an instance is required |
| `DuplicateNameError` | An occupied identity without supported replacement |
| `OutOfBoundsError` | Grid coordinate outside the layer |
| `SerializationError` | Unsupported serialized value or invalid component data |
| `ConfigError` / `PluginError` | Invalid configuration or plugin loading/execution |
| `ActionError` / `ActionRejected` | Invalid submission or a rejected action request |

For example, StaleEntityError and MissingComponentError are both LookupError
subclasses, but they describe different repairs: refresh the entity reference
versus attach/check the missing data. Unknown-name diagnostics include available
names and likely matches. Prefer catching the specific error at an interface
boundary; silently catching every exception can hide a partially executed step.

The concrete contracts in this chapter are exercised by `tests/test_ecs.py`,
`test_registry.py`, `test_components.py`, `test_world.py`, `test_prefabs.py`,
`test_systems.py`, `test_run.py`, `test_commands.py` and `test_events.py`.
