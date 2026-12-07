# Loading and reloading Python plugins

A plugin is a direct `.py` file in a directory passed to World.load_plugins.
Its definitions and optional setup function configure a particular world.
Plugin source executes as Python, with the same access as other code in the
process. Choose directories containing code you intend to run.

The [shipped toxin plugin](../examples/plugin_toxin/toxin.py) is a complete example
with a reflected Toxin component, a spreading field and an update-stage damage
system. Run [plugin_demo.py](../examples/plugin_demo.py) from the checkout to see
twenty moving victims and measured survivor counts. Poison subtracts energy at
order 5; metabolism at order 0 detects depletion on the following update, so its
death event reports starvation. The plugin itself does not kill entities.

## Loading a file

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import World

source = '''"""A signal field that grows each tick."""
from simworld import define_field, system

define_field("signal", initial=0, max=10)

@system(stage="update")
def grow_signal(world):
    world.layers["signal"].add(0, 0, 1)

def setup(world):
    world.resources["signal_ready"] = True
'''

with TemporaryDirectory() as directory:
    Path(directory, "signal.py").write_text(source, encoding="utf-8")
    world = World(3, 2)
    assert world.load_plugins(directory) == ["plugin:signal"]
    assert world.plugin_names() == ["plugin:signal"]
    assert world.plugin_dirs == [directory]
    assert world.modules["plugin:signal"].description == "A signal field that grows each tick."
    world.step()
    assert world.layers["signal"].get(0, 0) == 1
```

Files run in filename order. Names beginning with `_`, nested directories and
non-Python files are skipped. An empty directory is valid. Repeating load_plugins
returns already loaded names without executing their source again. Use
reload_plugin to replace a loaded file.

The engine compiles fresh UTF-8 source rather than importing cached bytecode.
During execution, the temporary module is named `simworld_plugin_<filename stem>`;
its file path is available through `__file__`. The prior sys.modules entry,
active-world context and registration owner are restored when execution exits.

## Ownership and definition helpers

The decorators system, on and action register with the active world while a
plugin executes. Their definitions carry the owner `plugin:<filename stem>`.
The optional setup(world) function runs in that same context. The definition
helpers define_terrain, define_layer, define_field and define_prefab forward to
the active world; outside a loading context, they raise PluginError with guidance.
Ordinary application code can call the corresponding World methods directly.

Systems, layers, handlers, actions and module flags belong to a world. COMPONENTS
is process-global: loading the same logical component class into another world
replaces the reflected class definition in that registry. Existing component
instances in other worlds do not automatically change. Use unique plugin and
component names to avoid unrelated registrations colliding.

The loaded ModuleState records the resolved source path in options["file"].
plugin_dirs records canonical absolute directories explicitly loaded by the caller,
once each. Resolving at load time preserves their meaning after a working-directory
change. Scene saves store these directories relative to the scene file. These
are discovery metadata; they do not embed plugin source.

## Replacing registrations

Call world.reload_plugin("signal") or world.reload_plugin("plugin:signal"). It
returns the names of the plugin's newly registered systems. The source must still
exist at the recorded path. Unknown plugin names raise UnknownModuleError.

Reload first saves registration mappings, removes the plugin's systems, handlers
and actions, then executes fresh source with the same identity. Successful reload
removes obsolete owned registrations and invalidates cached scheduler ordering.
Unrelated registrations retain their identities unless replacement code explicitly
overwrites their names. Old component and layer
definitions that the new source does not redeclare remain available.

### Keeping live data

Matching systems retain their enabled flags, and the module retains its flag.
Stage/order/every values edited away from their source baselines survive only
when the source owner and the corresponding source defaults remain unchanged.
A changed default or removed overridden system rejects reload before component
migration. Unedited properties adopt new defaults. Scheduler stage additions
are restored on failure. Each new registration baseline records the effective
source value, so later edits can still be distinguished from declarations.

A redeclared layer gets fresh metadata. If its actual array dtype and complete
shape match, it keeps the original ndarray and painted values, including existing
views. Narrower new min/max metadata does not clamp those preserved values during
reload. Incompatible arrays are freshly allocated using the new default. Normal
define_layer(..., replace=True) outside reload still allocates a fresh array.

If a registered component class changes, reload constructs replacement instances
for that world's affected stores. Shared fields come from each actual instance;
removed fields disappear and added fields use constructor defaults or factories.
Shared mutable values are copied before construction. Shared init=False values
are assigned after construction, including on frozen dataclasses. Entity ids and
store insertion order stay intact. Constructors for every affected store must
succeed before any replacements are installed; a new required field without a
default therefore fails the reload and preserves the old instances.

Other worlds keep their existing instances. COMPONENTS still points to the latest
global class definition, so incompatible schemas across worlds can also affect
reflection and serialization in those worlds. Coordinate schema changes when
several live worlds use the same plugin.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from simworld import COMPONENTS, World

source = '''from simworld import component, define_layer
@component
class GuideSignal:
    amount: int = 1
define_layer("paint", default=0)
'''

with TemporaryDirectory() as directory:
    path = Path(directory, "signal.py")
    path.write_text(source, encoding="utf-8")
    world = World(2, 1)
    world.load_plugins(directory)
    entity = world.spawn(COMPONENTS.get("GuideSignal").cls(amount=7))
    painted = world.layers["paint"].data
    painted[0, 1] = 4
    replacement = source.replace("amount: int = 1", 'amount: int = 99\n    note: str = "new"')
    path.write_text(replacement, encoding="utf-8")
    assert world.reload_plugin("signal") == []  # This plugin has no systems.
    assert world.get(entity, "GuideSignal").amount == 7
    assert world.get(entity, "GuideSignal").note == "new"
    assert world.layers["paint"].data is painted
    assert painted[0, 1] == 4
```

If execution fails, the engine restores systems, handler lists, actions, layer
mappings, COMPONENTS, module states and registration sequence counters. This also
restores an existing action modified through set_handler. Source errors raise
PluginError with the path and the original error as __cause__. Control-flow
exceptions, such as KeyboardInterrupt, roll back and propagate unchanged.

This transaction covers registrations and declared layer replacement. Plugin code
that changes existing arrays, resources, terrain definitions, prefab templates,
entities, files or external state can leave those effects behind after failure.
In particular, define_prefab is outside the backed-up mappings: a template
redeclared by failing setup can remain changed even though systems, component
classes and layers are restored. Initial load has a narrower
failure boundary: it removes the new module state and restores execution context,
but does not undo registrations completed before an error.
