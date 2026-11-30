# Saving and restoring worlds

World persistence uses the version 1 format in BLUEPRINT.md §7.1. The current
implementation includes array payloads, world dictionaries, dependency-ordered
restoration and plain JSON/gzip files. Plugin source loading, transactional
reload and live-data migration are available. [Configuration recipes](config-guide.md)
create fresh starting conditions; saves preserve existing state. See the
[plugin guide](plugin-guide.md) for reload behavior.

## A complete save and continuation example

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import Brain, Position, World

original = World(8, 5, seed=7)
entity = original.spawn(Position(3.5, 2.5), Brain.of("random_walk"), name="walker")
original.run(5)

with TemporaryDirectory() as directory:
    path = original.save(Path(directory) / "saves" / "world.json.gz")
    restored = World.load(path)

assert restored.entity("walker") == entity
original.run(10)
restored.run(10)
assert original.to_dict() == restored.to_dict()
```

World.save creates parent directories and returns the saved Path. A `.gz` suffix
selects gzip; other suffixes use plain text. Both contain compact UTF-8 JSON.
Encoding happens before the destination is opened, so an unsupported component
or settings value does not overwrite an existing save. A subsequent filesystem
write failure is reported; file replacement is not transactional.

World.to_dict and World.from_dict provide the same conversion without files.
The module-level functions world_to_dict, world_from_dict, save_world and
load_world are available from simworld.serialization. Restored data is detached
from the input dictionary and layer arrays are writable independent copies.

## What the format records

The top-level keys appear in this order:

```text
format, version, settings, time, tick, dt, rng_state, modules,
disabled_systems, terrains, layers, prefabs, entities, components, resources
```

The marker is `format: "simworld"`, `version: 1`. A different marker or version
raises SerializationError rather than guessing how to interpret the file.

| Data | What survives |
| --- | --- |
| Settings | WorldSettings fields, including extra data and the original configured dt |
| Clock | Current time, tick and the separate runtime resource dt |
| Random generator | Full PCG64 state, with large integers preserved as integers |
| Modules | Names, options and enable flags for every loaded module except implicit core |
| Systems | Disabled system names; an omitted recreated system is enabled |
| Terrain | Name, id, cost, passability, color and props, sorted by id |
| Layers | Name, dtype, cell shape, default, bounds, decay/diffusion, color, tooltip, kind, props and full array |
| Prefabs | Component templates, including empty dictionaries that request defaults |
| Entities | Allocator generations, alive flags, free-slot order and name-to-id map |
| Components | Field data by registered name, preserving each store's insertion order |
| Resources | Supported JSON-compatible user entries; unsupported values are silently skipped |

The settings dt and runtime dt can differ. They have separate saved locations
and both are restored. Reserved resource names time, tick, dt, rng and settings
cannot also appear inside the user-resources mapping.

NumPy scalars and arrays in supported metadata/resources become JSON scalars and
lists. Tuples generally become lists in JSON. Registered component reconstruction
restores tuple defaults where its reflection metadata specifies them. Arbitrary
Python objects are not reconstructed from JSON.

### Conversion boundaries

NumPy resource/metadata arrays become nested lists; dtype and array shape metadata
are lost there. Dataclass resources become ordinary dictionaries and tuples become
lists. Component fields follow their separate component serializer: support for
resource arrays does not imply support for ndarray-valued component fields.

An unsupported or cyclic value anywhere inside a user resource causes that whole
resource entry to be skipped. Unsupported values in persisted settings, component
fields, module options, prefab data or layer metadata instead fail serialization.
Dictionary keys become strings; distinct keys such as 7 and "7" can collapse into
one key. Use string keys when their identity matters.

The current Python JSON encoder permits scalar NaN, Infinity and -Infinity tokens.
These are outside strict JSON syntax; strict external readers can reject them.
This differs from a layer's compressed raw-byte payload, which preserves its
floating-point bits without exposing nonfinite numbers as JSON tokens.

### Why entity and store order matter

An entity id combines a slot with a generation. Keeping the allocator preserves
stale-id detection and determines which id a future spawn receives. The loader
rejects duplicate free slots, live slots marked free, invalid generations and
inconsistent parallel lists. Empty entities remain valid even without component
rows.

Components are stored as ordered lists of `[entity_id, fields]`, rather than JSON
objects keyed by id. Loading inserts directly into those stores in saved order.
It does not spawn replacement entities. This preserves query traversal and the
order in which decisions enter the seeded action queue. Duplicate rows and rows
pointing at stale or unknown entities are rejected. Names must reference live
entities, with at most one name per entity.

### Exact layer bytes

Each array payload contains dtype.str, its complete shape and base64 text for
zlib level-three compressed C-order bytes. A vector layer's cell shape `[2]` in a
4-by-3 world has complete array shape `[3, 4, 2]`.

Bytes preserve floating-point signed zero, NaN representations and byte order.
Noncontiguous arrays are encoded in logical C order. Decoding checks base64,
compression, dimensions and byte count. The declared layer dtype and full shape
must agree with the decoded payload. Object, structured and zero-itemsize dtypes
are rejected because the version 1 dtype string cannot reproduce their layout.

## Restore order

The loader follows dependencies rather than restoring keys arbitrarily:

1. Validate the format/version and construct World from settings.
2. Load explicitly supplied plugin directories, then restore ordinary module
   definitions and options. Saved plugin module entries are skipped.
3. Replace setup-created terrain/layer definitions with the saved definitions.
   A layer or terrain deliberately removed before saving stays removed.
4. Restore prefab templates and allocator state.
5. Construct registered components and insert their saved rows in order.
6. Rebuild the spatial index and both entity-name maps.
7. Restore clock, user resources and RNG state after setup has finished.
8. Apply saved module flags and system flags. Unknown disabled system names are ignored.

Module setup can consume random numbers while definitions are rebuilt. Assigning
the saved RNG state afterward ensures those setup draws do not alter continuation.
Custom module definitions must already be registered before loading.

## Python code and runtime caches

A save contains data by name, not Python source. Import code that registers custom
components, modules and callable brains before loading. An unknown component raises
UnknownComponentError with plugin-directory guidance. Saved plugin file paths are
never executed automatically. Explicit directories supplied through plugins=[directory]
are forwarded to World.load_plugins before ordinary module setup and component
restoration. Pass a collection of paths, including for one directory. The loader
does not follow options["file"] from a save. Setup runs before entities are
restored; saved arrays and RNG state subsequently replace setup-created data.

If a component is already globally registered, its data can load without plugin
source, but that does not recreate the plugin's systems, handlers or actions.
Explicitly load the directories when those behaviors are needed. Class data alone
does not imply that a plugin's simulation logic has been restored.

Registered callable brains save their function name:

```python
from simworld import Brain, Move, Position, World, brain_function
from simworld.brains import BRAIN_FUNCTIONS

@brain_function("documentation_walk_right")
def walk_right(world, entity):
    return Move(0.25, 0)

try:
    original = World(5, 2)
    entity = original.spawn(Position(0.5, 0.5), Brain.of(walk_right))
    original.step()
    restored = World.from_dict(original.to_dict())
    assert restored.get(entity, Brain).policy is None
    restored.step()
    assert restored.get(entity, Position).x == 1.0
finally:
    BRAIN_FUNCTIONS.unregister("documentation_walk_right")
```

An anonymous callable brain cannot be saved. Register it with @brain_function and
use that registered name. A cached Brain.policy is excluded and rebuilt lazily.
Internal policy state, such as a GoTo retry deadline or a custom callable's Python
state, is not part of this format. Continuation claims therefore apply to the
persisted simulation state and the verified policies; saving does not preserve
arbitrary state hidden in runtime policies.

Pending actions, events and structural commands are not saved. Save at a settled
tick boundary, normally after World.step returns. Path caches and their statistics
are not saved; they rebuild on demand. Spatial membership is rebuilt from Position.
Custom system functions, custom stages and edited system ordering are not encoded.
The implicit core module is omitted by the v1 contract, including its module flag;
disable individual core systems when their disabled state must survive loading.

### Continuation after plugin reload

The current plugin source must supply the saved component schemas and simulation
logic. A failed reload leaves the previous registered code running, but a save
does not embed that old source. Restore the last good file before explicitly
loading a save if the file on disk is still broken. Missing classes raise
UnknownComponentError; a broken explicit plugin load raises SerializationError
with PluginError and its source exception chained underneath.

Module inventory-list order can change on restoration because explicit plugins
load before ordinary modules. Their options and flags restore by name. Component
stores and rows, allocator and layer order are preserved. Supported continuation
tests use distinct declared system/handler priorities; equal-priority ordering
across independently restored definitions also depends on registration sequence.
Runtime-edited system orders are omitted from v1 and can change results after a
load even when RNG state matches. Scene-specific order persistence belongs to the
later editor format.

Reload rollback also excludes prefab templates, terrain definitions and arbitrary
setup effects. A failing plugin can therefore change a prefab declaration while
its systems and component classes roll back. See the [plugin guide](plugin-guide.md)
for the exact transaction boundary.

## Version 1 contract audit

Step 100 compared actual emitted dictionaries with BLUEPRINT.md §§7.1 and 7.6.
The 15 ordered world keys listed above match the specification. Nested objects
emit these keys:

| Object | Keys in emitted order |
| --- | --- |
| Settings | width, height, seed, dt, cell_size, energy_component, default_speed, shuffle_actions, extra |
| Module | name, options, enabled |
| Terrain | name, id, move_cost, passable, color, props |
| Layer | name, dtype, default, shape, min, max, decay, diffusion, color, tooltip, kind, props, array |
| Array | dtype, shape, data |
| Entities | allocator, names |
| Allocator | generations, alive, free |
| PCG64 | bit_generator, state, has_uint32, uinteger |
| Nested PCG64 state | state, inc |

The [complete generated world example](artifacts/world-v1-example.json) is a 4×3
world after one tick with real array payloads, two entities and deliberately
reinserted Position rows. It loads through World.load. Its Position ids occur as
4294967297 then 4294967296, preserving store order rather than sorting by id.
Large PCG64 and resource integers remain JSON integers with no float conversion.

BLUEPRINT.md §7.1 shortens array strings with an editorial ellipsis. That displayed
dump cannot be used as a runnable save: its array decoder correctly rejects the
truncated payload. The generated example above contains complete data. In
contrast, [config_world.json](../examples/config_world.json) matches the complete
§7.6 recipe exactly. A config has 15 allowed keys and no marker, version, entity
ids or clock state; there is no configuration serializer.

Queues, policy internals, path/spatial caches, profiling timings, event/action
counters, custom stages, Python source and edited system orders remain outside
v1. Changing the marker/version or expanding format semantics requires explicit
compatibility handling; the loader rejects unknown versions.

## Errors and verification

Missing/unreadable files, malformed JSON/gzip/UTF-8, invalid payloads and inconsistent
world data raise SerializationError with context. Unknown component names retain
UnknownComponentError so callers can distinguish missing definitions from corrupt
array or file data.

The focused tests cover exact array bytes, complete normalized dictionary roundtrips,
flags, names, query order, future allocator/RNG output, plain/gzip equivalence and
malformed payloads. The continuation suite compares worlds saved at tick 25 after
further simulation, using both a small snapshot and complete serialized state.
Reproducibility is verified on the recorded Python/NumPy environment; cross-platform
numerical identity and large-scale persistence performance have not been measured.
