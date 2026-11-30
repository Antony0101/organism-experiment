# Saving and restoring worlds

World persistence uses the version 1 format in BLUEPRINT.md §7.1. The current
implementation includes array payloads, world dictionaries, dependency-ordered
restoration and plain JSON/gzip files. Plugin loading and configuration recipes
remain later steps.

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
2. Restore module definitions and options. Saved plugin module entries are skipped.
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
never executed automatically. Explicit plugin loading is not available until the
later plugin steps; supplying plugin directories currently raises SerializationError.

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
