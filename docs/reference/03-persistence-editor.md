# Persistence, plugins and the editor

This chapter describes the current implementation. The engine can save world
data, construct a fresh world from a recipe, and load Python plugins. The editor
adds scene files, project folders, reversible editing and a graphical front end.
These are related interfaces, but they solve different problems. Choosing the
right one prevents surprises about what a file contains and what Undo can restore.

## Four ways to describe a simulation

| Interface | Purpose | Main entry points |
| --- | --- | --- |
| World save | Capture supported engine data at a particular tick | `world_to_dict`, `world_from_dict`, `World.save`, `World.load` |
| Configuration recipe | Construct a new world from definitions and spawn instructions | `world_from_config` |
| Editor scene | Save a world with user component schemas and editor metadata | `scene_to_dict`, `scene_from_dict`, `save_scene`, `load_scene` |
| Editor project | Organize scenes, plugins, schemas and reusable prefab files | `ProjectManager`, `EditorSession.open_project` |

A recipe is a set of construction instructions. A saved world is a data snapshot.
A scene wraps that snapshot with editor information. A project is a folder that
coordinates several files. None is a general serializer for arbitrary Python
objects, source code, open files, sockets or external services.

## World serialization

The functions in `simworld.serialization` implement format `"simworld"`, version
`1`. `world_to_dict(world) -> dict` returns a detached, JSON-compatible description.
`world_from_dict(data, plugins=())` constructs a new world from that description.
`save_world(world, path)` and `load_world(path, plugins=())` provide file I/O;
`World.save(path)` and `World.load(path, plugins=())` are convenient public wrappers.
Save functions return a `Path`; load functions return a new `World`.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from simworld import Energy, Position, World
from simworld.serialization import world_to_dict, world_from_dict

world = World(12, 8, seed=7)
entity = world.spawn(Position(2.5, 3.5), Energy())
world.run(3)

detached = world_from_dict(world_to_dict(world))
assert detached.tick == world.tick
assert detached.get(entity, Position).x == 2.5

with TemporaryDirectory() as folder:
    path = world.save(Path(folder) / "experiment.json.gz")
    restored = World.load(path)
    assert restored.tick == world.tick
    assert restored.is_alive(entity)
```

The payload includes settings, time, tick, `dt`, RNG state, module options and
enabled flags, disabled systems, terrain definitions, layers, prefabs, allocator
state, entity names, ordered component-store rows and supported user resources.
Preserving allocator generations matters: a previously deleted entity handle must
remain stale after loading. Preserving store insertion order matters because
systems and policies can depend on query order.

Each layer includes its dtype, cell shape, default, bounds, diffusion and decay
rates, display information, arbitrary properties and array bytes. Arrays use a
NumPy dtype string, full shape, zlib compression and base64 text. Their original
byte order and values are preserved; restored arrays own writable storage. Object
dtypes, structured dtypes and zero-sized element types are rejected. Invalid
base64, mismatched byte lengths, inconsistent world/cell shapes or inconsistent
dtype metadata raise `SerializationError`.

Component serialization honors reflected field metadata. A field declared with
`prop(..., serialize=False)` is omitted. In particular, `Brain.policy` is a runtime
cache; `Brain.kind` and `Brain.params` describe how a policy is rebuilt later.
User resources are converted when supported, with reserved runtime keys handled
separately. Unsupported resources are silently skipped by the world serializer.
Conversion may change representation: tuples become lists and NumPy values become
JSON-compatible data. A resource containing an array does not use the lossless
layer-array format.

### Continuation and failure boundaries

A world save does not include arbitrary Python definitions, event-handler code,
pending events, pending actions, deferred command queues, path caches, profiling
state or an instantiated policy's private state. Built-in module setup and
explicit plugin loading reconstruct executable registrations. Systems installed
only as ordinary local Python functions are not reconstructed from their names.
The engine format records disabled-system names, but edited system order overrides
are an editor-scene feature.

The same saved data, code and supported state can continue reproducibly. This is
not a promise that every custom stateful policy or resource resumes exactly.
For example, a policy that keeps an internal counter in `Brain.policy` loses that
counter across disk save/load. Save at a deliberate simulation boundary, and
define explicit persistence for custom state rather than assuming queues or caches
are included.

`World.load(path, plugins=[directory])` executes source in those explicitly supplied
directories. Pass a collection, even for one directory; a bare string or `Path`
is rejected. A plain world save's recorded plugin source paths do not authorize
execution by themselves. Required custom component definitions must already be
registered or supplied through plugins; missing definitions raise
`UnknownComponentError` rather than dropping entities silently.

File names ending in `.gz` select gzip; otherwise world files are compact UTF-8
JSON. The serializer creates parent folders. Malformed format/version tags,
allocator accounting, dead entity references and duplicate component rows are
rejected. File and encoding errors are wrapped in `SerializationError`. A plain
world save writes its target directly; the journaled scene writer described below
has stronger replacement behavior.

## Configuration recipes

`world_from_config(config: dict | str | Path) -> World` accepts a detached dictionary
or a UTF-8 JSON file. It creates a fresh world; it does not restore a previous
tick. Top-level keys are checked, and failures are wrapped in `ConfigError` with
locations such as `spawn[0]` or `terrain_init.noise`. Input dictionaries are copied
before construction.

```python
from simworld.config import world_from_config

world = world_from_config({
    "width": 16,
    "height": 12,
    "seed": 11,
    "dt": 0.5,
    "modules": ["terrain", "movement"],
    "terrains": [
        {"name": "grass", "id": 0, "color": [80, 150, 70]},
        {"name": "rock", "id": 1, "passable": False},
    ],
    "layers": {"food": {"dtype": "float32", "default": 0, "fill": 3}},
    "prefabs": {
        "walker": {
            "Position": {"x": 0, "y": 0},
            "Appearance": {"color": [240, 210, 80], "size": 1},
        },
    },
    "terrain_init": {
        "fill": "grass",
        "rects": [{"terrain": "rock", "x": 6, "y": 3, "w": 2, "h": 3}],
    },
    "spawn": [{"prefab": "walker", "count": 4, "passable_only": True}],
})
assert len(world.entities()) == 4
```

| Recipe section | Meaning |
| --- | --- |
| `width`, `height`, `seed`, `dt`, `cell_size`, `extra` | Explicit world constructor settings |
| `settings` | Additional `WorldSettings` fields, excluding the top-level settings above |
| `modules` | Module names or `{"name": ..., "options": {...}}` entries; omission enables all built-ins, while `[]` opts out |
| `plugins` | Directories to execute, in supplied order |
| `terrains` | Terrain-definition dictionaries requiring `name` and `id` |
| `layers`, `fields` | Name-to-definition mappings forwarded to layer/field construction; a layer's optional `fill` initializes its cells |
| `prefabs` | Name-to-component/field mappings |
| `terrain_init` | Fill, noise bands, blobs and rectangles, applied in that order |
| `spawn` | Prefab populations with count, area, passability filter and dotted-field overrides |

Construction order is settings, modules, plugins, terrains, layers, fields,
prefabs, terrain initialization and population spawning. This lets later entries
refer to earlier definitions. Spawn positions use the seeded world RNG when a
prefab has Position and no Position override pins it. An area contains four
coordinate bounds. Counts must be nonnegative integers, and booleans are not
accepted as counts. Terrain rectangles must lie entirely inside the world.
Plugin paths are used as passed; loading a recipe file does not automatically
make its parent folder the base for relative plugin paths.

## Python plugin loading and ownership

`world.load_plugins(directory) -> list[str]` executes direct `.py` files in sorted
filename order and skips names beginning with `_`. Each file gets a module name
such as `plugin:weather`. Repeated loading of an already loaded name skips its
execution. `world.plugin_names()` reports loaded plugin names in registration
order. The directory must exist and be a directory, or `PluginError` is raised.

A plugin can declare decorated systems, actions or event handlers at module
scope, and can expose `setup(world)` for explicit initialization. Execution runs
inside `loading_into(world)`. Decorators consult `active_world()` and register
against that world, with the plugin name attached as ownership metadata. Nested
loading contexts use the innermost world and restore the previous context on exit.

The package-level `define_terrain`, `define_layer`, `define_field` and
`define_prefab` helpers forward to the current loading world. Outside that context,
`current_world()` raises `PluginError`; ordinary application code should call the
corresponding `world.define_*` method directly. Global component and policy
registries still exist, so separate worlds are not isolated Python interpreter
sandboxes.

This complete example creates a plugin and verifies automatic system ownership:

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from simworld import World

with TemporaryDirectory() as folder:
    source = Path(folder) / "counter.py"
    source.write_text(
        "from simworld import system\n"
        "@system(stage='update')\n"
        "def counter(world):\n"
        "    world.resources['count'] = world.resources.get('count', 0) + 1\n",
        encoding="utf-8",
    )
    world = World(4, 4)
    assert world.load_plugins(folder) == ["plugin:counter"]
    world.step()
    assert world.resources["count"] == 1
    assert world.reload_plugin("counter") == ["counter"]
```

`reload_plugin(name) -> list[str]` accepts a short name or `plugin:` prefix. It
removes the old plugin's systems, handlers and actions, executes current source,
and returns names of its newly installed systems. It preserves the plugin's
enabled flag, matching system enabled flags and user order overrides. Reloaded
component classes are migrated by shared field names; added fields use new
defaults and removed fields disappear. All replacement instances are constructed
before stores are updated. Compatible layer redefinitions preserve painted data.

If reload fails, backed-up registrations, component-registry mappings, layer
mappings, module mappings and registration sequence numbers are restored.
This transaction does not undo arbitrary in-place mutation performed by plugin
source, restore changed source files, reverse external effects or remove every
possible registration in unrelated global registries. Initial plugin loading has
a narrower cleanup boundary than reload: already executed files and arbitrary
setup mutations can remain if a later file fails. Treat plugin code as trusted
Python and keep setup focused on definitions.

## Scenes and project folders

An editor scene has format `"simworld-scene"`, scene version `1`, a name, an
`editor` metadata dictionary, a list of user schemas and a nested world payload.
`scene_to_dict(world, schemas=None, *, name="", editor=None)` captures it.
`scene_from_dict(data, schemas=None, *, plugins=(), base=None)` and
`load_scene(path, schemas=None, *, plugins=())` return `(world, metadata)`.
The optional `SchemaStore` is populated before component data is loaded.

Scene metadata includes camera/view/tool state when saved through a session and
nondefault system order overrides. A plain world payload can also be opened as a
scene; it receives an empty editor envelope. `migrate_scene(data)` copies its input
and follows `MIGRATIONS` one version at a time. Unknown future versions or missing
migration functions raise `SceneError`.

Scene loading combines explicitly passed plugin directories with saved
`editor.plugin_dirs`. Saved relative paths resolve against the scene folder, or
the supplied `base` for an in-memory payload. Therefore a scene can cause plugin
source execution through its metadata, unlike a plain world load with no explicit
plugin directories. Failed scene restoration restores the backed-up component
registry and schema mappings for the handled validation and load errors.

New scene envelopes omit redundant plugin `modules[].options.file` values.
`save_scene` records plugin directories relative to the destination scene, so a
project moved with its plugin directory loads from its new location. Legacy
scenes containing absolute file metadata remain accepted, but those file values
never choose executable source. Explicit directory arguments and
`editor.plugin_dirs` are authoritative. The separate engine `World.to_dict()`
format still records runtime source paths; neither format bundles Python files
or repairs missing external dependencies.

`save_scene(world, path, schemas=None, *, name=None, editor=None,
layers="embedded", project=None) -> Path` supports compressed embedded arrays or a neighboring
`.layers.npz` sidecar. Gzip is selected by a final `.gz` suffix. Sidecars are read
with `allow_pickle=False`; the JSON references their filename and array keys.
Keep scene and sidecar together when moving them.

The writer uses a recoverable root-local journal. A standalone scene locks its
directory; a project scene save shares the project-root lock across scene/NPZ,
schema writes/deletions and affected metadata. Every member is serialized before
destinations change. Immutable before/after images and their hashes are flushed
before publishing a prepared manifest; a committed manifest is published only
after all replacements/deletions complete. Session path and clean state are
updated after that confirmed commit.

Readers recover under the same OS lock. A prepared transaction restores all
before-images; a committed transaction verifies/completes all after-images.
Recovery can resume after its own interruption. Missing/corrupt required images
block loading and retain evidence. Embedded resaves remove only recognized,
exclusively owned obsolete sidecars; shared or unrelated archives remain.
Cleanup failure after commit produces a diagnostic without changing the save to
failure. Explicit prefab-file saves, Python source and direct metadata/schema
writes are separate operations. See the
[save protocol](../../plans/editor-v2/save-protocol.md) for lock semantics,
fault-injection coverage and platform/filesystem limits. Process interruption is
tested; physical power loss and untested network filesystems are not certified.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from simworld.editor.scenes import new_world, save_scene, load_scene
from simworld.editor.schema import SchemaStore

with TemporaryDirectory() as folder:
    path = Path(folder) / "garden.scene.json"
    schemas = SchemaStore()
    world = new_world(10, 8, seed=3)
    save_scene(world, path, schemas, layers="sidecar")
    loaded, metadata = load_scene(path, SchemaStore())
    assert loaded.width == 10
    assert loaded.layers["terrain"].data.shape == (8, 10)
```

`ProjectManager.create(root, name=None)` creates `project.json` and `scenes/`,
`prefabs/`, `plugins/`, `schemas/`. `open(root)` validates format
`"simworld-project"`, project version `1`, the project name and optional main scene.
`scene_path(name)` adds `.scene.json` when needed. Main-scene paths are constrained
to `scenes/`; an unset main scene falls back to the first listed scene.

Project helpers list scenes, load/save schema directories, load plugins, detect
changed plugin mtimes and manage prefab files. Prefab files use
`"simworld-prefab"`, a matching name and a `components` dictionary. The complete
prefab batch is validated before new templates are published; existing scene
templates take precedence over same-named project templates. `new_plugin_file`
creates source exclusively and refuses overwriting. Saving source or prefab
files is a disk operation, not an undoable scene edit.

`RecentFiles(path=None, limit=10)` manages a bounded canonical-path list separately
from simulation state. It supports `add`, `remove`, `existing` and `load`. Its
default file is under `$XDG_CONFIG_HOME/simworld-editor` or `~/.config`; read/write
failures are best-effort. Pass a temporary path in tests to avoid modifying user
configuration.

## Recovery copies and interrupted editing

`capture_recovery(session)` in `simworld.editor.recovery` captures detached scene
and NPZ bytes plus a versioned coverage manifest. Each adopted document has a
fresh UUID, stable across Save As; captured generations have separate UUIDs and
timestamps. Capture is Edit-only and rejects active gestures/transactions. It
does not execute plugins, save manual files or change history/dirty state.

`RecoveryStore(root).write(capture)` flushes a new immutable generation before
atomically publishing its current pointer. `current(document_id)` validates
identity, hashes, array keys/shapes/dtypes and bundle-local scene references.
Interrupted publication leaves a complete previous or new current generation.
This bundle protocol is separate from the manual-save journal.

Coverage lists omitted opaque resources, JSON-normalized resources and
nonserialized fields. Runtime policy state, undo history, drafts, queues,
executable Python and external effects are not bundled. Plugin file hashes are
prerequisites, not proof that loaded code matched disk at capture time.

The native desktop polls `AutosaveScheduler` from its existing timer after two
quiet seconds following completed authoring. Preview/Paused, transactions,
gestures, modal decisions and active controller operations defer capture.
Autosave preserves manual paths, files, history, dirty tokens and recents. Failed
writes show diagnostics and retry after fifteen seconds. Writes are synchronous;
large-scene responsiveness is not certified. The default root is `recovery/`
beside Qt settings; `DesktopApp(recovery_root=...)` overrides it.

Startup and File → Recovery captures show valid captures and diagnostics for
partial/corrupt entries without executing Python. Keep for later preserves them;
Dismiss hides only the selected generation and keeps its bytes. Restore builds
and validates a detached candidate before adoption. Failure preserves the
current document, registrations, history, mode and Preview snapshot. Success
uses a fresh document identity and marks recovered data dirty; it never silently
overwrites the manual scene. Python prerequisites require explicit approval,
matching hashes and exact captured directory contents. Registration rollback
cannot undo arbitrary external Python effects.

Retention normally bounds valid completed generations to five per document and
thirty days, while always preserving the valid current generation. Untitled and
old current work therefore survives. Corrupt pointers prevent pruning that
document; unknown, corrupt, symlink and interrupted staging entries are retained
with diagnostics. A confirmed successful manual save dismisses its recovery and
prunes older generations while keeping the only usable copy. Failed/canceled
saves do not trigger cleanup. A recovered source is dismissed only if its exact
generation remains current. Cleanup errors do not turn a committed save into a
reported failure. The [recovery format](../../plans/editor-v2/recovery-format.md)
defines the full coverage and ownership rules.

## Headless editor ownership

Importing `simworld.editor` requires no GUI toolkit. Its public objects describe
edits, fields, panels, history and camera behavior. `EditorSession(world=None, *,
schemas=None, history_limit=200, recent=None, project=None,
viewport_size=(640, 480))` coordinates these objects. When world is omitted it
creates a built-in-module world with a land terrain layer.

A session owns `world`, `schemas`, `history`, `log`, `viewport`, ordered
`selection`, mode, tool, brush, active layer and active prefab. `primary` is the
last selected entity. Selection ignores dead handles and removes duplicates;
sets are sorted for deterministic ordering. `select(entities, additive=False)`,
`toggle_select(entity)` and `clear_selection()` return selection lists.
`subscribe(fn)` receives topic strings such as `world`, `selection`, `mode`,
`scene` and `tool`, and returns an unsubscribe function.

| Session family | Main public methods |
| --- | --- |
| Entity edits | `create_entity`, `delete_entities`, `duplicate_entities`, `rename_entity`, `reparent_entity` |
| Component edits | `set_field`, `add_component`, `remove_component`, `define_schema`, `remove_schema` |
| World edits | `set_setting`, `set_module_enabled`, `set_system_enabled`, `set_system_order`, `define_terrain`, `edit_terrain` |
| Prefabs | `define_prefab_from_selection`, `spawn_prefab`, `delete_prefab`, `save_prefab_to_project` |
| Input | `set_tool`, `set_active_layer`, `set_active_terrain`, `begin_stroke`, `paint_at`, `end_stroke`, `fill_region`, `pointer_down/move/up` |
| Lifecycle | `new_scene`, `open_scene`, `save_scene`, `new_project`, `open_project`, plugin reload methods |

Entity creation automatically adds Position when missing, using the viewport
center unless a position is supplied. It returns the entity handle. Duplication
returns handles, applies an offset and chooses independent names. Recursive
deletion is the default at session level; reparenting checks cycles. Prefab capture
uses the primary selected entity. Most individual edit helpers return their
executed command; spawning returns the created handle.

`dirty` compares the current history token with the last successful save point
and includes miscellaneous changes such as plugin reload. `title` adds an asterisk
when dirty. Undo can return to a saved point; direct world mutations are not
automatically detected. Session New/Open methods stop preview and replace the
current scene without asking about unsaved edits: confirmation belongs to the
front end. Saving requires a first-save path, marks clean only after success and
returns the saved path. Opening another scene clears history and selection.

## Commands, validation and Undo

All authoring mutations should pass through `session.execute(command)` or session
helpers. Direct writes to component attributes bypass history, dirty tracking and
change notifications. `execute` raises failures. `run(command)` catches
`SimWorldError`, logs it and returns `None`; it does not suppress every Python
exception. Editing while playing or paused raises `EditorModeError`.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from simworld import Position, World
from simworld.editor import EditorSession
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    session = EditorSession(
        World(8, 8), recent=RecentFiles(Path(folder) / "recent.json")
    )
    entity = session.create_entity([Position(1, 2)], name="Scout")
    with session.transaction("Move and rename"):
        session.set_field(entity, Position, "x", 4.0)
        session.rename_entity(entity, "Explorer")
    assert session.world.name_of(entity) == "Explorer"
    session.undo()
    assert session.world.name_of(entity) == "Scout"
    assert session.world.get(entity, Position).x == 1
    session.redo()
    session.save_scene(Path(folder) / "scout.scene.json")
    assert not session.dirty
```

`Command` defines `do(world)`, `undo(world)` and optional `merge(newer)`. Commands
must validate before mutation and make a failing `do` atomic. The stack cannot
repair arbitrary partial mutations inside custom commands. `CommandStack(limit=200)`
keeps bounded LIFO history, discards redo after a successful new edit, ignores
commands marked `noop`, and can merge compatible consecutive edits. `seal()`
ends a merge opportunity; saving and finishing pointer gestures seal history.
`can_undo`, `can_redo`, labels and `token` support front-end state.

`session.transaction(label)` groups successful commands into one history entry.
On failure, completed edits in that scope are undone in reverse order. Nested
transactions support caught inner failures without discarding earlier outer edits.
Undo/redo/clear and scene lifecycle operations are unavailable inside a transaction.
Transactions group editor commands, not file writes or arbitrary user side effects.

Entity commands cover creation/deletion/duplication, naming, parenting and
component edits. World commands cover paint/fill, layer and terrain definitions,
supported settings/resources, system controls and prefabs. `SetFields` edits a
dictionary atomically and `SetField` edits one value. They support ordinary mutable
dataclasses; custom setters and descriptor setters are rejected. Changed
`Brain.kind` or `Brain.params` invalidate a cached `Brain.policy` immediately,
without running the new policy. Undo restores the previous configuration and its
captured runtime state; redo restores the edited configuration and policy state
captured at Undo. Equal configuration and unrelated edits preserve valid caches.

`coerce_value(FieldInfo, value, *, clamp=False, label=None)` returns detached,
validated Python data. Numeric strings must be parsed by the front end first.
Numbers must be finite; booleans are rejected as numeric edits. Integer edits
require whole numbers; `clamp=True` applies valid bounds. Entity handles retain
integer precision. Widget kinds include numeric, bool, text, color, vec2, tuple,
entity, choice, list, JSON and readonly. `register_field_widget` changes a type-to-
kind mapping; it does not construct toolkit widgets.

## User component schemas and migrations

`FieldSchema` describes a data field; `ComponentSchema` describes a named group
of fields. Supported schema types are float, int, bool, str, vec2, color, entity
and choice. Names are validated identifiers; component names start with uppercase.
Numeric bounds, defaults and choices are validated before registration. Schemas
generate slotted dataclasses without evaluating Python source.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

from simworld import World
from simworld.editor import EditorSession, ComponentSchema, FieldSchema
from simworld.editor.scenes import RecentFiles

with TemporaryDirectory() as folder:
    session = EditorSession(
        World(8, 8), recent=RecentFiles(Path(folder) / "recent.json")
    )
    session.define_schema(ComponentSchema("Mood", [
        FieldSchema("value", "float", default=0.5, min=0, max=1),
        FieldSchema("state", "choice", default="calm", choices=["calm", "alert"]),
    ]))
    entity = session.create_entity(name="Observer")
    session.add_component(entity, "Mood", {"value": 0.8})
    assert session.world.get(entity, "Mood").state == "calm"
```

`SchemaStore.register`, `define`, `remove`, `to_list`, `load_list`, `load_dir` and
`save_dir` manage descriptions and generated global component registrations.
Use session schema commands when editing a world with live instances. Redefinition
migrates matching valid values, substitutes defaults for values invalid under the
new schema, drops removed fields and defaults added fields. Changes increment the
schema's version; identical definitions retain it. Schema deletion removes those
components from this world's entities. Undo restores captured definitions and
instances. Python-owned component names cannot be replaced by data schemas.

Schemas are data definitions, not new executable systems. Loading or removing a
schema affects the process-global component registry; applications maintaining
several editor sessions must account for this shared namespace.

## Play, Pause, Step and Stop

The modes are `EDIT`, `PLAY` and `PAUSED`. `play()` captures a `WorldSnapshot` when
leaving Edit. `pause()` stops automatic advancement without restoring state.
`step_once()` captures a snapshot if needed, runs one world tick and leaves the
session paused. `stop()` restores the pre-play world and returns to Edit. Edit
commands and scene saves are prohibited in both Play and Paused modes.

`advance(seconds)` converts elapsed real time into world steps at
`STEPS_PER_SECOND = 30`, scaled by `speed`. Supported speeds are 0.25, 0.5, 1, 2,
4 and 8. Each call runs at most 20 steps and drops excess whole-step backlog,
keeping the fractional accumulator. `dt` still determines simulated time per tick.
Simulation exceptions pause the session, log an error plus debug traceback, and
return the number of completed steps.

`WorldSnapshot.capture(world)` copies editor-supported world state in memory.
`restore(world)` rewinds it into the same world, restores RNG state into the
original generator, preserves component-store order, restores terrain/layer data
and clears pending action/event/deferred-command queues. Captured layer objects
are restored, and compatible arrays are updated in place. Runtime code and
profiling remain live. Supported policy objects and their configuration stamps
are deeply copied, preserving private state instead of rebuilding valid caches.

Resources that cannot be deep-copied are retained by reference and listed in
`shared_resources`; their internal mutations cannot be rewound. External effects,
source edits and arbitrary native state also remain outside Stop. Deep copying
other required state, including an uncopyable policy object, fails snapshot
capture before Preview begins. A custom policy's `__deepcopy__` must detach its
mutable state. Stop is reversible simulation preview within these boundaries, not
process-wide time travel.

`world_fingerprint(world)` is a comparison description of supported data, while
`store_order(world)` records populated component-store iteration order separately.
Fingerprints intentionally exclude derived caches, queues, executable definitions,
profiling and nonserialized component fields such as `Brain.policy`. A matching
fingerprint alone does not prove private policy state was restored.

## Viewport, panels, hierarchy and diagnostics

`Camera` holds a world-space center, pixel dimensions and zoom in pixels per
world unit. World and screen Y axes point downward. `world_to_screen` and
`screen_to_world` are inverse mappings; `pan` accepts pixel deltas; `zoom_at`
keeps the world point under the cursor fixed; `fit` centers a world. Zoom is
clamped between 0.05 and 400.

`Viewport` combines a camera with `ViewportSettings`. `render(world, selection=())`
returns a NumPy RGBA image. Terrain, entity markers, selection rings, grids and
scalar-field overlays can be shown independently. `Overlay` controls ramp,
opacity and optional limits; built-in ramps are viridis, heat, gray and coolwarm.
`ramp_lut` returns independent RGB lookup data. Drawing is separate from world
simulation and does not require opening an OS window.

`pick` returns the nearest matching entity or `None`; `pick_rect` returns sorted
handles in a screen rectangle. `cell_at` returns `(x, y)` or `None` outside the
viewport/world. `begin_drag`, `drag_command` and `end_drag` describe a move without
owning history. Execute returned commands through the session. Session pointer
methods combine picking, Shift selection, primary dragging, painting and prefab
spawning; continuous paint strokes merge into a single undo operation.

`inspect_entity(world, entity)` returns detached `EntityInspector`,
`ComponentPanel` and `FieldWidget` data. Nonserialized fields are excluded;
`FieldWidget.make_command(value)` creates a validated edit. `world_panel(world,
view_settings)` returns layer, terrain, settings, resource, module and system rows.
Dimensions and reserved runtime resources are readonly. Non-JSON resources are
shown by representation and cannot be edited there. Rows expose command factories
for supported operations; `prefab_panel` similarly builds prefab rows.

Hierarchy helpers provide names, parents, roots, ancestors, descendants, tree
building and flattening. `would_cycle` supports safe reparent validation.
`build_tree(filter=...)` supports filtering while retaining matching context;
these are model utilities, separate from how many rows the GUI chooses to show.

`LogModel(limit=1000)` retains bounded `LogEntry` records independently of world
state. Use `debug`, `info`, `warning`, `error` or `plugin_error`. `entries` filters
by minimum level and exact source; `error_count` counts retained errors rather
than lifetime errors. `subscribe` returns an unsubscribe function. Logs include
human timestamps and sequence numbers; they are diagnostics, not deterministic
simulation events.

## Optional graphical front ends

Install the `editor` extra to obtain Dear PyGui, then launch either command:

```text
python -m pip install -e '.[editor]'
python -m simworld.editor examples/projects/demo_project
simworld-editor examples/projects/demo_project
```

The Dear PyGui application opens one desktop viewport with internal
hierarchy, inspector, world, palette, viewport and console areas. It supports
scene/project workflows, command history, simulation controls, schema editing
and plugin reload. The native hierarchy display is bounded to 400 rows. File-menu
Quit has a dirty-state confirmation flow; the window-manager close path does not
provide the same guarantee. Headless APIs can expose operations beyond the
physical controls presently available in the GUI.

The optional Qt frontend provides independent Entities, Components, Systems,
World and Simulation desktop windows sharing one session/controller and one
simulation timer. Install and launch it separately:

```text
python -m pip install -e '.[desktop]'
python -m simworld.editor.desktop examples/projects/demo_project
simworld-desktop examples/projects/demo_project
```

It supports instance and user-schema editing, system/world forms, shared history,
Play/Pause/Step/Stop, save review and recovery. Native main close, Quit and scene
replacement share draft/unsaved-work decisions; auxiliary close resolves local
drafts before hiding its window. Read-only source viewing and explicit plugin
reload are separate from Python source editing. The `desktop` extra supplies
PySide6-Essentials; importing headless editor models does not require Qt. Choose
one frontend per process rather than running both event loops together.

Welcome provides recent projects, standalone world creation and a moving-agent
example. File → New scene uses the same dimensions/seed/template wizard within
the current project. File/folder pickers have explicit typed-path fallbacks under
File → Enter a path. Failed/canceled opening preserves the current world,
Preview snapshot and drafts. Save-before-Open refreshes any candidate whose
inputs just changed; trusted Python setup can run again in this overlapping
workflow, and external Python effects are not reversible.

File → Project browser lists scenes, prefabs, schemas and plugins without
executing code. Available scenes open through the shared replacement policy;
other entries show source locations and purpose. Refresh preserves selection
and authored work, including pending form text. Missing selected files remain
readable diagnostics. Compact source status distinguishes project, standalone
and unsaved scenes. `EditorSession.last_successful_save` is a transient receipt
with `path` and an aware UTC `saved_at`; failures, Cancel and recovery captures
do not replace it. Adoption resets it. Save As outside the project detaches
association after successful commit. Full paths remain available in tooltips.
The [workspace developer guide](../developer-guide.md#welcome-document-identity-and-project-navigation)
explains preparation, adoption, portability and these interfaces in detail.

**Ctrl+Shift+P** searches the shared action catalog. Disabled commands retain a
reason, and invoking a command checks availability again. Each auxiliary window
has section splitters and a View menu; the last visible section stays reachable.
Window → Workspace presets offers Build, Inspect and Code. An omitted window
with pending drafts stays open. QSettings stores geometry, section sizes and
visibility independently of scenes; Reset workspace restores the default layout.

The contextual tool bar beside the viewport provides Select (Q), Paint (B),
Place prefab (P), Sample cell (I), Paint rectangle (R) and Paint line (L). Tool
keys apply with viewport focus. Apply brush validates the layer/value/mode and
applicable shape/radius before changing preferences. Hover draws a detached brush
footprint. Sampling copies a supported scalar/vector cell value into a Set brush,
keeps radius/shape and returns to Paint, without changing history or world data.

Rectangle and line previews stay detached until normal release, including the
actual release endpoint. Each committed shape is one `PaintCells` operation with
exact sparse Undo/Redo; Add applies once per unique cell. Both floored endpoint
cells belong to a rectangle, and rectangle geometry ignores brush radius/shape.
Lines clip before interpolation, include endpoint dabs and use at most half-cell
spacing with no fixed dab cap. Preview bounds exclude their upper edges. Escape,
focus/hide/resize, wheel zoom, tool/layer/brush changes, dialogs and leaving Edit
cancel unfinished shapes. Existing freehand strokes retain completed painting.
Native sampling/shape choices are transient frontend modes; saved session tools
remain the existing select/paint/spawn values.

`painting_tools.brush_preview`, `rectangle_preview` and `line_preview` expose
affected cells, bounds and feedback without GUI imports or world/RNG changes.
`sample_cell` returns a detached Python value and readable layer/type details.
`PaintCells(layer, cells, brush, *, label='Paint cells')` is exported by
`simworld.editor`; it requires strict integer pairs, deduplicates before Add and
validates every coordinate/value before writing. Use it through the session or
command stack, rather than editing arrays directly. See the
[authoring guide](../developer-guide.md#viewport-authoring-tools) for an example.

**Select fill region (G)** retains a clipped cell rectangle without painting;
**Fill selected region** then applies the brush value/mode as one edit. **Box
select entities (M)** draws a marquee over visible entity centers, with Shift
adding to the shared selection. Point/box selection remains available during
Preview. A native Q-drag previews translating the positioned selection together;
release executes one `TranslateEntities` while Escape, focus loss and resize
cancel without moving live components. One bounded delta preserves group offsets.

**Snap to cell centers** is an explicit native preference, off by default. It
snaps placement anchors and the primary entity in a group without rounding away
the other entities' offsets. Invalid outside placements remain rejected.
**Edit → Create entity** opens Marker/Organism presets or Advanced registered
component selection. The form reads metadata without invoking constructors or
default factories; required fields and explicit optional overrides validate
before creating one undoable entity. Cancel allocates nothing. Organism adds
data components; enabled world modules/systems provide simulation behavior.

Place prefab draws a metadata-only ghost with its template name and coordinates.
It reads static appearance defaults without allocating an entity or drawing RNG;
a generated appearance needs explicit template values to be previewed accurately.
See `placement_tools.prefab_preview` and the native authoring guide for details.
Count/spacing place 1–100 instances as one `SpawnPrefabBatch`. Every target
validates before allocation; only the anchor snaps, retaining exact signed or
fractional spacing. Preparation/placement preserve live RNG; Undo restores
allocator/store order, and redo reuses captured templates without factories.

**Generate terrain** in World or Edit opens explicit seeded Noise bands/Feature
blobs controls. Preview runs worldgen in a detached world with copied definitions,
returning immutable `TerrainPreview` bytes; equal controls/seed reproduce them.
It does not create a live layer, run entity code or draw live RNG. Changing a
control discards the candidate. Apply checks world/document/dimension/definition
freshness and executes one `ApplyGeneratedTerrain`. Existing terrain array and
Layer identity/metadata survive; entities and unrelated layers remain intact.
Undo restores the old grid or removes a newly created layer, with property/path
cache invalidation. Redo applies captured bytes without regenerating.

All native windows show the current Edit/Preview/Paused state. **Restore Edit
state** discards simulated changes and returns to the captured authored world.
The [workspace phase gate](../../plans/editor-v2/workspace-phase-verification.json)
and dated [044–053 authoring batch](../../plans/editor-v2/authoring-batch-verification.json)
record their checks separately from the older reliability snapshot below. The
[EV2-063 authoring phase gate](../../plans/editor-v2/authoring-phase-verification.json)
passes 2,640 tests without skips, with 50 native Qt workflow groups overall,
including 17 new region/group/creator/prefab/generation groups. It retains source
hashes, inspected captures and explicit single-screen X11 platform limits.

The EV2-037 reliability snapshot passed 1,965 tests without skips and 18 real X11
workflow checks, including Brain decisions/Undo/Redo, repeated stateful Stop,
failed saves and interrupted-writer recovery through native controls. Its
[verification record](../../plans/editor-v2/reliability-verification.json)
retains the tested source hashes and platform limits. This is a dated result,
not evidence for later workspace features. Physical dual-monitor, mixed-DPI,
Wayland, Windows and macOS behavior remain unverified by that gate.
