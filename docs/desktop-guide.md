# Independent desktop editor guide

This guide describes the delivered Qt editor. All five windows share one world,
selection, project, command history and simulation clock. The deeper
[developer guide](developer-guide.md#optional-native-desktop-application) explains
the implementation; the [release evidence](../plans/editor-v2/release-native-verification.json)
records the configurations actually exercised.

## Install and launch

From the repository root, in a Python environment:

```bash
python -m pip install -e '.[desktop]'
simworld-desktop
```

Open an existing project directory or scene by passing its path:

```bash
simworld-desktop examples/projects/demo_project
python -m simworld.editor.desktop examples/projects/demo_project
```

For a checkout with `.venv`, use the [Bash launcher](../run_editor.sh):

```bash
./run_editor.sh
./run_editor.sh examples/projects/demo_project
```

It uses the checkout's Python environment and resolves relative target paths
from the repository root. When the WSLg Wayland socket is available and no
`QT_QPA_PLATFORM` is set, it applies the display settings described below to the
editor process. Explicit Qt platform choices are preserved.

Use a graphical desktop session for these commands. **Window** opens or raises
Entities, Components, Systems and World. Each is an independent desktop window;
opening another role keeps the same simulation. Closing an auxiliary window
hides it after any required draft decision. Closing Simulation starts application
Quit, including save decisions. Window → Reset layout brings editors back into
the available screen area. Build, Inspect and Code presets choose window sets.

`simworld-editor` and `python -m simworld.editor` launch the retained Dear PyGui
frontend, installed with `.[editor]`. That frontend uses panels inside one OS
viewport. Use `simworld-desktop` for independent windows.

## Linux display startup

On Ubuntu/X11, pip installs Qt but the native X11 libraries must also be
available. If startup reports a missing `xcb` plugin dependency, install:

```bash
sudo apt-get install libxcb-cursor0 libxcb-icccm4 libxcb-util1 libxcb-image0 libxcb-keysyms1 libxcb-render-util0 libxcb-shape0 libxcb-xkb1 libxkbcommon-x11-0
```

With a working `DISPLAY`, select X11 explicitly using:

```bash
QT_QPA_PLATFORM=xcb .venv/bin/python -m simworld.editor.desktop
```

For WSLg, `Failed to create wl_display` can mean that `WAYLAND_DISPLAY=wayland-0`
is resolved under an `XDG_RUNTIME_DIR` that lacks that socket. When the socket
exists at `/mnt/wslg/runtime-dir/wayland-0`, point this process directly to it:

```bash
QT_QPA_PLATFORM=wayland WAYLAND_DISPLAY=/mnt/wslg/runtime-dir/wayland-0 \
  .venv/bin/python -m simworld.editor.desktop
```

Append a project/scene path to open it. These variables affect this command only;
the workaround does not change your shell profile, global runtime directory or
system packages. A WSLg follow-up probe verified five-window startup, rendering,
unchanged model state and clean disposal on Qt 6.12.1. See the
[startup evidence](../plans/editor-v2/wslg-startup-verification.json).
That probe does not replace the release gate's deferred full Wayland/native-input
or physical-monitor validation. The
[WSL source](https://github.com/microsoft/WSL/blob/master/src/linux/init/init.cpp)
also documents the runtime socket links; the
[Qt Linux requirements](https://doc.qt.io/qt-6/linux-requirements.html) list the
X11 dependencies.

If launch produces no window and no error, use the diagnostic launcher:

```bash
./run_editor.sh --debug --reset-layout
```

`--debug` prints the Python/check-out locations, selected display variables,
startup stages and visible-window exposure after the event loop starts. If
startup blocks, it prints a Python traceback after 12 seconds without killing
the process. An `offscreen` or `minimal` backend creates no desktop window;
the diagnostic output calls this out. The terminal remains occupied during a
normal GUI run. Copy the diagnostic output when reporting a missing window.

`--reset-layout` starts a normal Simulation window without restoring old window
positions or reopening auxiliary windows for that launch. It preserves scenes,
project files, recovery captures and other preferences. Ordinary shutdown saves
the new main-window geometry. The same option is available with
`python -m simworld.editor.desktop --reset-layout`.

If debug output says the event loop is responsive and windows are exposed but
Windows still shows nothing, inspect the WSLg display bridge. During the
reported failure, a minimal Qt window also produced fresh
`rdp_allocate_shared_memory` errors ending in `Input/output error` in
`/mnt/wslg/weston.log`. Debug mode now reports these new failures explicitly;
Qt exposure alone does not establish that Windows displayed the window.
This pattern is also reported in the
[WSLg issue tracker](https://github.com/microsoft/wslg/issues/1456).

Save work in all WSL applications first, then run `wsl --shutdown` in **Windows
PowerShell** and reopen WSL before launching again. This stops all WSL sessions,
including WSL terminals and VS Code connections. If the failure recurs, follow
[Microsoft’s WSL GUI update/restart instructions](https://learn.microsoft.com/en-us/windows/wsl/tutorials/gui-apps#existing-wsl-install)
to update WSL and restart it. A successful Windows-side display after restarting
must still be confirmed by the user; the application cannot certify it from Qt
visibility flags.

## Choose the window for the job

| Window | Use it to | What it owns |
|---|---|---|
| Simulation | Pick/frame entities; paint fields/terrain; preview shapes, region selection, group movement, prefab batches or seeded generation; Play, Pause, Step and Stop / Restore | The shared viewport and the single simulation timer |
| Entities | Browse/filter the full hierarchy; create, name, duplicate, delete or parent entities; attach/remove components; edit instance values, references and Brain configuration | A view of the shared entity selection; field drafts |
| Components | Inspect registered types, defaults, metadata, ownership and usages; create/edit/delete supported user schemas with migration review | Type selection and detached schema drafts |
| Systems | Inspect effective execution order; edit enabled/order/existing stage/every-N frequency and module-enabled state; inspect source, create a custom system, open an owned Python buffer and review activation | System selection, schedule drafts and source inspection |
| World | Inspect dimensions; edit supported settings/resources, layers and terrain definitions; choose field/terrain painting context | World form drafts and presentation controls |

Entities searches names or an exact full generational ID; component filters
require all listed components. Unmatched parents remain as ancestor context.
Collapse changes presentation, not entity data. The complete result is retained,
but only **up to 400 rows** are materialized at once. Earlier/Later, First row and
Reveal primary navigate the result. Ordinary tree scrolling stays within the
current range. Hidden selection remains selected; it is never converted to a
different entity with the same slot index.

Brain forms support the delivered built-in policies and rule tools. Unsupported
custom policy structures remain advanced inspection/configuration cases; a form
does not invent a compatible constructor for arbitrary Python classes.

## Input help and formats

Hover over an input, button or table column/cell to read its purpose and accepted
values. **F1** explains the focused control. **Shift+F1**, or **Help → Explain a
field or button**, enters help mode: click a control to see its explanation,
including a disabled control. Escape leaves help mode or dismisses its popup.
**Help → Input formats and help…** provides a quick reference in every window.

Help covers Simulation tools, Entities, Components, Systems, World and their
configuration dialogs. It explains limits, choices, registered defaults, units
and whether an action changes a draft, commits a scene edit or writes a file.
Reading help does not Apply a draft, run a policy or advance the simulation.

| Value | Example and meaning |
|---|---|
| Number | `0.25` or `-2.5`; finite values only. Whole-number fields require integer text such as `3`. |
| Boolean text input | `true` or `false`, without quotes. Checkbox forms use checked/unchecked. |
| Text | Ordinary text without quotes, except inside JSON. |
| RGB color | `[255, 128, 0]`: three channels, each from 0 to 255. |
| JSON object / array | `{"amount": 5}` or `[1, 2]`. Quote keys and text with double quotes. |
| Optional layer bound/color | `null` means unspecified. Other fields permit it only where their help says so. |
| Entity reference | A full live generational ID, or `0` for no target. The picker avoids typing large IDs. |

In World → Layers, a label such as `heat.min (float32, ())` describes the
**layer’s storage**. `float32` stores decimal values using four bytes per item;
`()` means one value per cell. A shape such as `(2,)` means two values inside
each cell. These are separate from the world’s width and height. Enter a number
or `null` for `min`/`max`; do not enter `float32` or `()` into the value box.
Read-only resources such as `rng` and `settings` display runtime objects for
inspection. Change their supported setting rows instead.

## Instance values and component definitions

An entity's `Position.x` is an **instance value**. Editing it in Entities moves
that entity. Reset uses the registered field default for that instance. Adding
or removing a component changes whether that entity has that data.

A component **definition** describes fields, defaults, supported value types and
editor hints. Components edits user schemas. A changed definition can affect
many live instances and scene prefabs, so the first Apply prepares a review and
a subsequent Apply commits the reviewed migration. Review shows added/removed
fields, converted/clamped/defaulted values and affected usages. Changed data or
definitions require a fresh review. Deleting a type has a separate confirmation.
Both operations are shared undoable scene edits.

Persisted project-prefab usages currently block a migration affecting those
files. The schema form does not silently rewrite them. Built-in and plugin types
defined in Python are inspectable/source-linked; edit their owned source through
the Systems workflow instead of rewriting them as user schemas.

## Drafts, Apply and shared Undo

Brush settings in Simulation and World update automatically when their values
are valid. Changing value, radius, shape or mode keeps the current painting tool,
including rectangle and line tools. There is no Apply brush step. These are tool
preferences: changing them does not paint, dirty the scene or add an Undo entry.
The World window's **Paint in Simulation** button selects the Paint tool.

An incomplete or invalid brush value stays visible with a red outline and an
explanation. Painting and region filling pause until the input is corrected;
they never silently use an older value. Choose the matching layer for a numeric
vector such as `[1, 0]`. Switching layers or documents resets the displayed brush
inputs to the shared preferences and validates them for the new layer.

For scene properties, typing creates a draft. Apply validates and commits a scene command; invalid
text stays visible with an explanation. Apply does not save the scene file.
Changing selection or hiding a panel retains pending work. A draft remembers its
document, target object/type and baseline. After replacement, migration or code
reload, a stale draft cannot modify the new target. Review conflicts, copy text
if needed, then discard and reopen the current field/type.

Undo/Redo in any role uses the same history. Multi-field and supported batch
operations commit atomically as one edit. A focused text editor has its own
text Undo; typing Undo there does not undo another window's world command.

| Input | Behavior |
|---|---|
| Enter in an ordinary field | Apply that value once; invalid text remains |
| Escape in a pending field | Discard that field draft |
| Ctrl+Z / Ctrl+Shift+Z outside text editors | Shared scene Undo / Redo |
| Ctrl+N / Ctrl+O / Ctrl+S / Ctrl+Shift+S | New / Open / Save scene / Save scene as |
| Ctrl+Shift+P | Search actions and their availability explanations |
| Delete / Ctrl+D in the viewport or hierarchy | Delete / duplicate selected entities when editable |
| F5 / F10 outside protected text inputs | Play/pause / Step through the shared actions |

Text fields protect ordinary editing keys from world actions. Multiline source
Enter inserts a newline. Dialogs retain their explicit Apply/Cancel decisions;
Return does not silently accept the first destructive button.

## Preview, Restore and scene saving

Play or the first Step captures the authored Edit state. Pause stops advancement
while keeping the runtime preview. **Stop / Restore** returns to the captured
authoring state, including supported data, RNG and store order. Scene authoring
and saves require Edit mode. Simulation results are not implicitly baked into the
authored scene. Actual system observations/profiling remain available after
Restore; they are diagnostics outside scene Undo.

## Create, save and update projects

Use the **File** menu in the main Simulation window. Project commands are also
available through **Search editor actions**. A scene is one authored world; a
project groups scenes, component schemas, prefab files and Python plugins.

| Command | What it saves or changes |
|---|---|
| New project… | Choose a project name and new folder, then the world dimensions, seed and starting template. Review the current work before replacement. The new project immediately contains a saved `scenes/main.scene.json`. |
| Save project | Update the active scene, schemas, current prefab definitions and `project.json` together. Other scene files remain unchanged. For a standalone scene, this opens Save project as. |
| Save project as… | Turn the current standalone world into a project, or copy an existing project to a new folder and continue editing the copy. The current world, entity instances, RNG and compatible Undo history are retained. |
| Project settings… | Save the project name and select an existing startup scene. Changing startup does not switch the scene currently being edited. Settings changes write `project.json` and are separate from scene Undo. |

To keep the world you have already built, choose **Save project as…**. Enter a
new folder path, such as `/home/you/simulations/habitat`, and a project name, then
choose **Save project copy**. Use **Choose parent folder…** to browse for the
existing directory that will contain it. The destination itself must not already
exist. Subsequent **Save project** operations update that project in place.
See the [project destination dialog](artifacts/project-save-as.png) and
[project settings dialog](artifacts/project-settings.png).

The project contains `project.json` and `scenes/`, `schemas/`, `prefabs/` and
`plugins/`. Project copies retain the existing files in those four directories,
including other scenes, layer sidecars and saved plugin helpers. Generated
Python bytecode is excluded. Symbolic links and conflicting external plugin
filenames must be resolved before copying. Python packages and external files
referenced by arbitrary user code remain prerequisites; they are not bundled.
Copying does not execute or reload Python source.

**Save project** synchronizes current world prefabs to recognized project prefab
files, including removal of recognized files for deleted templates. Unrelated
JSON is not swept or overwritten. Another editor's changed `project.json` is
reported before updating it. Reopen the project to accept those external metadata
changes. Saves use the existing recoverable transaction; a failed write keeps
accepted edits dirty for retry. A copy is built in a temporary sibling directory
before the new project folder is published.

**Save scene**, **Save scene as…**, **Save All review…**, **Ctrl+S** and
**Ctrl+Shift+S** retain their scene-save behavior. They do not synchronize prefab
files or silently turn a standalone scene into a project. Scene saves inside a
project still coordinate its supported schemas and metadata as before.
All project authoring commands require Edit mode.

Python source buffers remain separate. Save source explicitly before copying if
the copy should contain those edits. If unsaved Python buffers exist, Save
project as asks before using saved files. Original text is retained and becomes
read-only after switching to a different project; it is not silently redirected
to the copy. A regular Save project leaves source buffers editable and unsaved.
Copying retains the currently applied Python functions; cached paths or other
runtime values inside user code stay as they were until an explicit reload or
project reopen.

## Save boundaries

Saving has distinct meanings:

| Action | Result |
|---|---|
| Apply field/type/schedule | Commit validated undoable scene data in memory |
| Save scene / Save All review | Resolve accepted scene drafts and save supported scene/project members; Python buffers remain separate and unsaved |
| Save project | Resolve accepted scene drafts and save the active scene, shared schemas, prefab files and project metadata together; Python buffers remain separate |
| Save source | Compile and write one selected owned Python file; no execution and no scene Undo entry |
| Reload plugin | Execute the explicitly reviewed saved Python version; report activation/registration/migration failures |

Canceled file selection or failed preparation preserves the current document.
Failed scene writing keeps accepted edits dirty and undoable for retry. Supported
project save members use the staged transaction/recovery contract. Saving several
unrelated Python files during Quit is separate: an earlier successful file write
remains if a later file fails. Cancel or Keep open aborts Quit.

## Python source: buffer, disk and applied code

Systems → Create custom system reviews a name and scheduler settings, then
creates one new project plugin file. Creation does not register or execute it.
The resulting buffer is editable before its first explicit activation.

For an existing loaded plugin, Edit source opens the authoritative regular `.py`
file directly under the current project's `plugins/` directory. Package,
external, nested and symlink files are read-only through this workflow. The buffer
shows its path and separate buffer, baseline, disk and applied-code digests.

1. Edit text. Check syntax compiles without running Python.
2. Save source, or Ctrl+S inside that buffer, writes the file. Step still uses
   applied code until activation. External changes require a digest-checked review.
3. Reload plugin reviews exact saved bytes. Choose Save and Reload, reload the
   reviewed saved version while retaining pending text, or Cancel.
4. Check diagnostics and the Systems schedule. Compatible overrides/history
   survive reload. Replaced component classes or removed systems clear
   incompatible scene history and retain conflicting drafts for review.

Hide/Close/Escape retains the buffer. The Python buffers indicator reopens it.
Opening another document retains old text read-only; it cannot save into the
replacement project. Activation executes trusted Python. Its supported
registration/data rollback does not reverse arbitrary external Python effects.
Source Save's final content check is bounded; it is not a cross-process file lock.

## Recovery and readable layouts

Recovery captures committed supported Edit data separately from manual saves.
Use File → Recovery to inspect, keep, dismiss or restore a capture. Restore
replaces the current document through the shared decision workflow and leaves
recovered data dirty until explicitly saved. Python prerequisites require an
explicit trusted-code decision. Recovery does **not** capture unapplied form
drafts, unsaved Python buffers, opaque resources or arbitrary runtime policy
caches. Those exclusions matter when deciding whether to discard work.

Edit → Display preferences… offers light/high-contrast themes and 8–22 point
fonts. These preferences change presentation only. Panels retain their controls,
drafts and focus. View menus hide/show panels; retained scroll areas make large
content reachable. At maximum font size, especially with emulated DPR 1.5, use
horizontal/vertical scrolling; narrow headers/status text can truncate.

Available release checks used one virtual Linux X11 screen, including uniform
emulated scale 1.5. Qt accessibility metadata and AT-SPI export were observed.
Physical mixed/dual monitors, screen-reader interaction, full Wayland workflow
acceptance, Windows and macOS remain **NOT RUN**. The later WSLg startup probe
above establishes its limited startup/render/disposal scope only. These
observations are not accessibility certification.
The [performance decision](../plans/editor-v2/performance-decision.md) records
1k/3k/10k inspection costs; 10k is a stress fixture, not a realtime promise.

General world resizing, arbitrary dtype/shape conversion of existing grids,
generic module reconfiguration, automatic project-prefab migration, arbitrary
Python type forms, seamless hierarchy virtualization, source debugging and
multi-document editing remain outside this release.

## Independently runnable model examples

These small programs illustrate the same model contracts without opening Qt.
Each is complete and can run on its own after installing the core package.

Instance editing, a type definition and shared history:

```python
from simworld import World
from simworld.editor import ComponentSchema, EditorSession, FieldSchema

session = EditorSession(World(16, 12, seed=7))
session.define_schema(ComponentSchema("GuideVitals", [FieldSchema("energy", "int", 10)]))
entity = session.create_entity({"GuideVitals": {"energy": 12}}, name="Agent", position=(3, 4))
session.set_field(entity, "GuideVitals", "energy", 8)
assert session.world.get(entity, "GuideVitals").energy == 8
session.undo()
assert session.world.get(entity, "GuideVitals").energy == 12
session.redo()
assert session.world.get(entity, "GuideVitals").energy == 8
```

Create a source file, save text, then activate it explicitly:

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import World
from simworld.editor import EditorSession
from simworld.editor.project import ProjectManager
from simworld.editor.source_activation import prepare_plugin_activation
from simworld.editor.source_drafts import SourceDraftStore
from simworld.editor.system_templates import prepare_system_template

with TemporaryDirectory() as folder:
    project = ProjectManager.create(Path(folder) / "example")
    session = EditorSession(World(4, 3), project=project)
    plan = prepare_system_template(session, "guide_weather")
    plan.publish(session)
    draft = SourceDraftStore().open_created(session, plan)
    draft.text = plan.source.replace("    pass", "    world.resources['weather'] = 3")
    draft.save(session)
    assert "guide_weather" not in session.world._systems
    reviewed = prepare_plugin_activation(session, plan.plugin, path=plan.path)
    assert reviewed.activate(session) is not None
    session.world.step()
    assert session.world.resources["weather"] == 3
```

Preview/Restore and recovery preserve supported authored data:

```python
from tempfile import TemporaryDirectory
from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.recovery import RecoveryStore, capture_recovery

session = EditorSession(World(8, 6, seed=11))
entity = session.create_entity(position=(2, 3))
before = world_fingerprint(session.world), store_order(session.world)
session.step_once()
session.world.get(entity, Position).x = 7
session.world.rng.random(5)
session.stop()
assert (world_fingerprint(session.world), store_order(session.world)) == before
with TemporaryDirectory() as folder:
    store = RecoveryStore(folder)
    store.write(capture_recovery(session))
    recovered = EditorSession(World(2, 2))
    recovered.restore_recovery(store, session.document_id)
    assert (world_fingerprint(recovered.world), store_order(recovered.world)) == before
    assert recovered.dirty and recovered.mode == "edit"
```
