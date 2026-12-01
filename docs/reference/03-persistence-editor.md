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
world save writes its target directly; the staged scene writer described below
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

`save_scene(world, path, schemas=None, *, name=None, editor=None,
layers="embedded") -> Path` supports compressed embedded arrays or a neighboring
`.layers.npz` sidecar. Gzip is selected by a final `.gz` suffix. Sidecars are read
with `allow_pickle=False`; the JSON references their filename and array keys.
Keep scene and sidecar together when moving them.

The writer prepares temporary files, replaces the sidecar, then commits the scene
with `os.replace`. If the scene replacement fails it attempts to restore the old
sidecar; a failed rollback reports a retained recovery-copy path. This is staged
replacement with handled-failure recovery, not a database transaction covering
all project files or every possible crash. Switching to embedded storage removes
an obsolete sidecar on a best-effort basis.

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
dataclasses; custom setters and descriptor setters are rejected. Current Brain
field edits do not automatically discard an already cached `Brain.policy`.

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
profiling remain live. Policy objects are copied as-is, rather than rebuilt.

Resources that cannot be deep-copied are retained by reference and listed in
`shared_resources`; their internal mutations cannot be rewound. External effects,
source edits and arbitrary native state also remain outside Stop. Deep copying
other required state, including an uncopyable policy object, can fail snapshot
capture. Stop is reversible simulation preview within these boundaries, not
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

## Current graphical front end and proposed work

Install the `editor` extra to obtain Dear PyGui, then launch either command:

```text
python -m pip install -e '.[editor]'
python -m simworld.editor examples/projects/demo_project
simworld-editor examples/projects/demo_project
```

The current application opens one Dear PyGui desktop viewport with internal
hierarchy, inspector, world, palette, viewport and console areas. It supports
scene/project workflows, command history, simulation controls, schema editing
and plugin reload. The native hierarchy display is bounded to 400 rows. File-menu
Quit has a dirty-state confirmation flow; the window-manager close path does not
provide the same guarantee. Headless APIs can expose operations beyond the
physical controls presently available in the GUI.

The separate Entities, Components, Systems, World and Simulation desktop windows
discussed for Editor v2 are a proposal. They are not current runtime interfaces,
and PySide6 is not a current dependency. A new front end should reuse the session,
commands, validation and panel models where appropriate, while addressing their
documented limitations deliberately rather than assuming the proposal is shipped.
