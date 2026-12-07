"""World settings and the shared state used by simulation services."""

from __future__ import annotations

import dataclasses as dc
from hashlib import sha256
import typing as t
from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
import sys
from types import ModuleType

import numpy as np

from .actions import ActionDef, ActionSystem, action_system, _energy_component, _add_energy
from .brains import brain_system

from .ecs import INDEX_BITS, CommandBuffer, Entity, EntityAllocator
from .events import EventBus, HandlerDef, on as on_decorator
from .errors import (
    ConfigError, DuplicateNameError, MissingComponentError, NotAComponentError,
    SerializationError, SimWorldError, UnknownNameError, UnknownPrefabError,
    UnknownModuleError, PluginError,
)
from .modules.base import ModuleState, resolve_module
from .registry import COMPONENTS, component_from_dict, component_name, loading_into
from .layers import Layer, LayerStore
from .spatial import SpatialHash
from .systems import Scheduler, SystemDef, system as system_decorator
from .terrain import TERRAIN_LAYER, Terrain, TerrainRegistry


__all__ = ["World", "WorldSettings"]


@dc.dataclass
class WorldSettings:
    """Configuration retained by a world and its eventual save data."""

    width: int = 64
    height: int = 64
    seed: int = 0
    dt: float = 1.0
    cell_size: float = 8.0
    energy_component: str = "Energy"
    default_speed: float = 1.0
    shuffle_actions: bool = True
    extra: dict = dc.field(default_factory=dict)


class World:
    """Own simulation settings, grid services, entities and scheduled systems."""

    def __init__(
        self, width=64, height=64, *, seed=0, dt=1.0, modules=(),
        cell_size=8.0, extra=None, **settings,
    ):
        explicit = {"width", "height", "seed", "dt", "cell_size", "extra"}
        valid = {field.name for field in dc.fields(WorldSettings)} - explicit
        unknown = settings.keys() - valid
        if unknown:
            raise TypeError(
                f"Unknown world settings: {', '.join(sorted(unknown))}. "
                f"Valid additional settings: {', '.join(sorted(valid))}."
            )
        self.settings = WorldSettings(
            width=width, height=height, seed=seed, dt=dt, cell_size=cell_size,
            extra={} if extra is None else dict(extra), **settings,
        )
        self.resources: dict[str, t.Any] = {
            "time": 0.0,
            "tick": 0,
            "dt": dt,
            "rng": np.random.default_rng(seed),
            "settings": self.settings,
        }
        self.layers = LayerStore()
        self.terrains = TerrainRegistry(self)
        self.spatial = SpatialHash(cell_size=cell_size)
        self._alloc = EntityAllocator()
        self._stores: dict[str, dict[Entity, t.Any]] = {}
        self._names: dict[str, Entity] = {}
        self._entity_names: dict[Entity, str] = {}
        self._prefabs: dict[str, dict] = {}
        self.commands = CommandBuffer(self)
        self.scheduler = Scheduler(self)
        self._systems = self.scheduler.systems
        self._current_module: str | None = None
        self._reload_layers = False
        self.modules: dict[str, ModuleState] = {}
        self.plugin_dirs: list[str] = []
        self._loading_modules: list[str] = []
        self.events = EventBus(self)
        self.actions = ActionSystem(self)
        self._dying: set[int] = set()
        self._install_core()
        for entry in modules:
            if isinstance(entry, tuple) and len(entry) == 2 and isinstance(entry[1], Mapping):
                self.use(entry[0], **entry[1])
            else:
                self.use(entry)

    def _install_core(self) -> None:
        """Install spatial synchronization, decisions and action processing."""
        self.modules["core"] = ModuleState("core", {}, description="Core simulation services.", builtin=True)
        def sync(world):
            world.sync_spatial()

        for name, stage, order in (
            ("spatial_sync", "sense", -100), ("spatial_sync_late", "late", 100),
        ):
            self.add_system(SystemDef(
                name, sync, stage=stage, order=order, module="core", reads=("Position",),
            ))
        self.add_system(SystemDef("brain_system", brain_system, stage="decide", module="core", reads=("Brain",)))
        self.add_system(SystemDef("action_system", action_system, stage="act", module="core"))

    def use(self, module, **options) -> World:
        """Load dependencies and setup once; repeated calls preserve loaded options."""
        definition = resolve_module(module)
        name = definition.name
        if name in self.modules:
            return self
        if name in self._loading_modules:
            chain = " -> ".join([*self._loading_modules, name])
            raise ConfigError(f"Module dependency cycle: {chain}.")
        self._loading_modules.append(name)
        try:
            for dependency in definition.requires:
                self.use(dependency)
            self.modules[name] = ModuleState(
                name, deepcopy(options), description=definition.description,
                builtin=definition.builtin,
            )
            previous = self._current_module
            self._current_module = name
            try:
                with loading_into(self):
                    definition.setup(self, **deepcopy(options))
            except BaseException:
                self.modules.pop(name, None)
                raise
            finally:
                self._current_module = previous
        finally:
            self._loading_modules.pop()
        return self

    def load_plugins(self, directory) -> list[str]:
        """Execute direct Python source files in filename order, skipping private files."""
        directory = Path(directory).resolve()
        if not directory.is_dir():
            raise PluginError(f"Plugin directory {directory} is not a directory.")
        if str(directory) not in self.plugin_dirs:
            self.plugin_dirs.append(str(directory))
        return [
            self._exec_plugin_file(path)
            for path in sorted(directory.glob("*.py"))
            if path.is_file() and not path.name.startswith("_")
        ]

    def plugin_names(self) -> list[str]:
        """Return loaded plugin module names in registration order."""
        return [name for name in self.modules if name.startswith("plugin:")]

    def reload_plugin(self, name, *, path=None, _source_bytes=None) -> list[str]:
        """Activate one plugin transactionally; ``path`` permits a first load.

        Registration mappings and layers are backed up; arbitrary in-place world
        data or external side effects performed by Python remain outside this
        transaction. Reviewed editor activation supplies exact private bytes.
        """
        name = name if name.startswith("plugin:") else f"plugin:{name}"
        if _source_bytes is not None:
            if not isinstance(_source_bytes, bytes):
                raise TypeError("Reviewed plugin source must be bytes.")
            if path is None or not Path(path).is_absolute() or Path(path).resolve() != Path(path):
                raise PluginError("The reviewed plugin path changed; review its canonical source file again.")
        state = self.modules.get(name)
        if state is None and path is None:
            raise UnknownModuleError(name, self.plugin_names(), "plugin")
        if state is not None:
            authoritative = Path(state.options["file"]).resolve()
            if path is not None and Path(path).resolve() != authoritative:
                raise PluginError(f"Plugin {name!r} is already owned by {authoritative}; it cannot activate another file.")
            path = authoritative
        else:
            path = Path(path).resolve()
        systems = dict(self.scheduler.systems)
        handlers = {event: list(definitions) for event, definitions in self.events.handlers.items()}
        actions = dict(self.actions.defs)
        action_values = {key: dc.replace(definition) for key, definition in actions.items()}
        layers = dict(self.layers)
        components = dict(COMPONENTS.items())
        from .brains import BRAINS, BRAIN_FUNCTIONS
        from .modules.base import MODULES
        extra_registrations = [(registry, dict(registry.items()))
                               for registry in (BRAINS, BRAIN_FUNCTIONS, MODULES)]
        modules = dict(self.modules)
        plugin_dirs = list(self.plugin_dirs)
        stages = list(self.scheduler.stages)
        scheduler_seq, event_seq = self.scheduler._seq, self.events._seq
        previous_reload_layers = self._reload_layers
        try:
            from .system_overrides import collect_system_overrides, apply_system_overrides
            try:
                overrides = collect_system_overrides(self, definitions={key: definition for key, definition in systems.items()
                                                                        if definition.module == name})
            except ValueError as exc:
                raise PluginError(f"Cannot reload {name!r}: {exc}") from exc
            for key, definition in systems.items():
                if definition.module == name:
                    self.scheduler.remove(key)
            for event, definitions in handlers.items():
                retained = [definition for definition in definitions if definition.module != name]
                if retained:
                    self.events.handlers[event] = retained
                else:
                    self.events.handlers.pop(event, None)
            for key, definition in actions.items():
                if definition.module == name:
                    del self.actions.defs[key]
            self.modules.pop(name, None)
            self._reload_layers = state is not None
            applied_digests = []
            self._exec_plugin_file(path, name=name, _applied_digests=applied_digests,
                                   _source_bytes=_source_bytes)
            if state is not None:
                self.modules[name].enabled = state.enabled
            for key, definition in self.scheduler.systems.items():
                previous = systems.get(key)
                if definition.module == name and previous is not None and previous.module == name:
                    definition.enabled = previous.enabled
            try:
                apply_system_overrides(self, overrides)
            except ValueError as exc:
                raise PluginError(f"Cannot reload {name!r}: {exc}") from exc
            self._migrate_reloaded_components(components, name)
            directory = str(Path(path).parent)
            if directory not in self.plugin_dirs:
                self.plugin_dirs.append(directory)
            # Component constructors may inspect module metadata while migration
            # runs. Publish only after every engine reload check has succeeded.
            self.modules[name].applied_source_digest = applied_digests[0]
        except BaseException:
            self.scheduler.systems.clear()
            self.scheduler.systems.update(systems)
            self.events.handlers.clear()
            self.events.handlers.update(handlers)
            # set_handler() mutates a registered ActionDef rather than replacing it.
            for key, definition in actions.items():
                for field in dc.fields(definition):
                    setattr(definition, field.name, getattr(action_values[key], field.name))
            self.actions.defs.clear()
            self.actions.defs.update(actions)
            self.layers.clear()
            self.layers.update(layers)
            COMPONENTS._items.clear()
            COMPONENTS._items.update(components)
            for registry, values in extra_registrations:
                registry._items.clear()
                registry._items.update(values)
            self.modules.clear()
            self.modules.update(modules)
            self.plugin_dirs[:] = plugin_dirs
            self.scheduler.stages[:] = stages
            self.scheduler._seq, self.events._seq = scheduler_seq, event_seq
            raise
        finally:
            self._reload_layers = previous_reload_layers
            self.scheduler._sorted = None
        return [key for key, definition in self.scheduler.systems.items() if definition.module == name]

    def _migrate_reloaded_components(self, previous_components, plugin_name) -> None:
        """Construct every replacement before updating any live component store."""
        migrations = []
        for name, store in self._stores.items():
            previous = previous_components.get(name)
            current = COMPONENTS._items.get(name)
            if previous is None or current is None or previous.cls is current.cls:
                continue
            fields = {field.name: field for field in dc.fields(current.cls)}
            replacements = {}
            for entity, instance in store.items():
                if type(instance) is current.cls:
                    continue
                try:
                    # Another world can have replaced the global metadata already.
                    # Inspect the actual instance, and isolate constructor mutations.
                    shared = deepcopy({
                        field.name: getattr(instance, field.name)
                        for field in dc.fields(instance) if field.name in fields
                    })
                    migrated = current.cls(**{
                        key: value for key, value in shared.items() if fields[key].init
                    })
                    for key, value in shared.items():
                        if not fields[key].init:
                            object.__setattr__(migrated, key, value)
                    replacements[entity] = migrated
                except Exception as exc:
                    raise PluginError(
                        f"Could not migrate component {name!r} for entity {entity} "
                        f"while reloading {plugin_name!r}: {exc}"
                    ) from exc
            migrations.append((store, replacements))
        for store, replacements in migrations:
            store.update(replacements)

    def _exec_plugin_file(self, path, *, name=None, _applied_digests=None, _source_bytes=None) -> str:
        """Run fresh source; a reload collector defers applied-digest publication."""
        stem = Path(path).stem if name is None else name.removeprefix("plugin:")
        # Reviewed bytes already carry an approved canonical identity. Resolving
        # the path again here could silently change __file__ during a symlink race.
        path = Path(path).resolve() if _source_bytes is None else Path(path)
        if _source_bytes is not None and (not path.is_absolute() or path.resolve() != path or not path.is_file()):
            raise PluginError("The reviewed plugin file changed ownership or disappeared before execution.")
        name = f"plugin:{stem}"
        if name in self.modules:
            return name
        python_name = f"simworld_plugin_{stem}"
        namespace = ModuleType(python_name)
        namespace.__file__ = str(path)
        absent = object()
        previous_python_module = sys.modules.get(python_name, absent)
        previous_owner = self._current_module
        self.modules[name] = ModuleState(name, {"file": str(path)})
        self._current_module = name
        sys.modules[python_name] = namespace
        try:
            with loading_into(self):
                source_bytes = path.read_bytes() if _source_bytes is None else _source_bytes
                source = source_bytes.decode("utf-8")
                exec(compile(source, str(path), "exec", dont_inherit=True), namespace.__dict__)
                doc = (namespace.__doc__ or "").strip()
                self.modules[name].description = doc.splitlines()[0] if doc else ""
                setup = namespace.__dict__.get("setup")
                if setup is not None:
                    setup(self)
                applied_digest = sha256(source_bytes).hexdigest()
                if _applied_digests is None:
                    self.modules[name].applied_source_digest = applied_digest
                else:
                    _applied_digests.append(applied_digest)
        except BaseException as exc:
            self.modules.pop(name, None)
            if isinstance(exc, Exception):
                raise PluginError(f"Could not load plugin {name!r} from {path}: {exc}") from exc
            raise
        finally:
            self._current_module = previous_owner
            if previous_python_module is absent:
                sys.modules.pop(python_name, None)
            else:
                sys.modules[python_name] = previous_python_module
        return name

    def module_enabled(self, name) -> bool:
        """Gate loaded modules; tags without loaded state remain enabled."""
        state = self.modules.get(name)
        return state is None or state.enabled

    def _module_state(self, name) -> ModuleState:
        try:
            return self.modules[name]
        except KeyError:
            raise UnknownModuleError(name, self.modules) from None

    def module_options(self, name) -> dict:
        """Return the loaded module's live, editable options mapping."""
        return self._module_state(name).options

    def enable_module(self, name, enabled=True) -> None:
        self._module_state(name).enabled = bool(enabled)

    def disable_module(self, name) -> None:
        self.enable_module(name, False)

    def describe_data(self) -> dict:
        """Return a detached inventory of data and ordered registrations."""
        return deepcopy({
            "size": [self.width, self.height], "tick": self.tick,
            "time": self.time, "entities": self.count(),
            "layers": [{"name": layer.name, "dtype": layer.dtype.str,
                        "shape": list(layer.data.shape), "kind": layer.kind,
                        "props": layer.props} for layer in self.layers.values()],
            "terrains": [terrain.to_dict() for terrain in self.terrains.by_id.values()],
            "components": [{"name": name, "count": len(self._stores.get(name, {})),
                            "category": info.category, "doc": info.doc,
                            "fields": [dc.asdict(field) for field in info.fields]}
                           for name, info in COMPONENTS.items()],
            "systems": [{key: getattr(sd, key) for key in
                         ("name", "stage", "order", "base_stage", "base_order", "base_every",
                          "reads", "writes", "module", "enabled", "every", "doc")}
                        for sd in self.scheduler.ordered()],
            "handlers": [{key: getattr(hd, key) for key in
                          ("event", "name", "order", "module")}
                         for handlers in self.events.handlers.values() for hd in handlers],
            "actions": [{"name": ad.name, "module": ad.module, "doc": ad.doc,
                         "handler": ad.handler is not None,
                         "cost": "callable" if callable(ad.cost) else ad.cost}
                        for ad in self.actions.defs.values()],
            "modules": [dc.asdict(state) for state in self.modules.values()],
            "prefabs": self._prefabs,
        })

    def describe(self) -> str:
        """Render the world inventory as readable, indented text."""
        import json

        return json.dumps(self.describe_data(), indent=2, default=str)

    def to_dict(self):
        """Capture the version 1 world data format."""
        from .serialization import world_to_dict
        return world_to_dict(self)

    @classmethod
    def from_dict(cls, data, plugins=()):
        """Restore registered definitions and ordered data from a world dictionary."""
        from .serialization import world_from_dict
        return world_from_dict(data, plugins=plugins)

    def save(self, path):
        """Save UTF-8 JSON, using gzip for a .gz suffix."""
        from .serialization import save_world
        return save_world(self, path)

    @classmethod
    def load(cls, path, plugins=()):
        """Load a saved world without executing saved plugin paths."""
        from .serialization import load_world
        return load_world(path, plugins=plugins)

    def sync_spatial(self) -> None:
        """Refresh bucket membership after direct Position-coordinate changes."""
        self.spatial.sync(self._stores.get("Position", {}))

    def nearby(self, pos, radius, *, with_=(), exclude=None, distances=False) -> list:
        """Find nearby ids, or (distance, id) pairs; entity centers exclude self."""
        source = None
        if isinstance(pos, int):
            source = pos
            pos = self.get(pos, "Position")
        if hasattr(pos, "x") and hasattr(pos, "y"):
            x, y = pos.x, pos.y
        else:
            x, y = pos
        required = [self._stores.get(component_name(comp), {}) for comp in with_]
        matches = [
            (distance, entity)
            for distance, entity in self.spatial.query(
                x, y, radius, self._stores.get("Position", {}),
            )
            if entity != source and entity != exclude
            and all(entity in store for store in required)
        ]
        return matches if distances else [entity for _, entity in matches]

    def define_layer(
        self, name, dtype=float, default=0, *, shape=(), min=None, max=None,
        decay=0.0, diffusion=0.0, color=None, tooltip="", kind="layer",
        replace=False, **props,
    ) -> Layer:
        """Allocate a named grid; replacing an existing name requires opt-in."""
        if name in self.layers and not (replace or self._reload_layers):
            raise DuplicateNameError(
                f"A layer named {name!r} already exists. Pass replace=True to replace it."
            )
        layer = Layer(
            name, self.width, self.height, dtype=dtype, default=default, shape=shape,
            min=min, max=max, decay=decay, diffusion=diffusion, color=color,
            tooltip=tooltip, kind=kind, props=props,
        )
        previous = self.layers.get(name)
        if (
            self._reload_layers and previous is not None
            and previous.data.dtype == layer.data.dtype
            and previous.data.shape == layer.data.shape
        ):
            layer.data = previous.data
        self.layers[name] = layer
        if name == TERRAIN_LAYER:
            self._paths_changed()
        return layer

    def define_field(
        self, name, *, initial=0.0, min=0.0, max=None, decay=0.0, diffusion=0.0,
        regrow=0.0, regrow_by=None, diffuse_on=None, color=None, tooltip="",
        replace=False, **props,
    ) -> Layer:
        """Define a float field and validate its future regrowth prerequisites."""
        if regrow and max is None:
            raise ConfigError(f"Field {name!r} needs max when regrow is nonzero.")
        if regrow_by is not None and not any(
            regrow_by in terrain.props for terrain in self.terrains.by_id.values()
        ):
            raise ConfigError(
                f"Field {name!r} regrow_by property {regrow_by!r} is not defined by any terrain."
            )
        return self.define_layer(
            name, dtype=float, default=initial, min=min, max=max, decay=decay,
            diffusion=diffusion, color=color, tooltip=tooltip, kind="field",
            replace=replace, regrow=regrow, regrow_by=regrow_by,
            diffuse_on=diffuse_on, **props,
        )

    def define_terrain(
        self, name, id, move_cost=1.0, passable=True, color=(128, 128, 128), **props,
    ) -> Terrain:
        """Define terrain metadata without allocating or repainting the grid."""
        return self.terrains.define(name, id, move_cost, passable, color, **props)

    def terrain_at(self, x, y) -> Terrain:
        return self.terrains.at(x, y)

    def set_terrain(self, x, y, name) -> None:
        """Paint one floored cell and notify the path-invalidation hook."""
        terrain_id = self.terrains.id_of(name)
        self.terrains.ensure_layer().set(x, y, terrain_id)
        self._paths_changed()

    def fill_terrain(self, name) -> None:
        """Paint the whole terrain plane and notify the path-invalidation hook."""
        terrain_id = self.terrains.id_of(name)
        self.terrains.ensure_layer().fill(terrain_id)
        self._paths_changed()

    def _paths_changed(self) -> None:
        """Discard cached paths after a terrain API or world-generation edit."""
        from .pathfinding import invalidate_paths

        invalidate_paths(self)

    def find_path(self, start, goal):
        """Return a cached grid route between coordinates or Position values."""
        from .pathfinding import get_pathfinder

        return get_pathfinder(self).find(start, goal)

    def add_system(self, fn_or_SystemDef, **overrides) -> SystemDef:
        """Register a world-owned copy of a definition or function's metadata."""
        if isinstance(fn_or_SystemDef, SystemDef):
            definition = fn_or_SystemDef
        elif callable(fn_or_SystemDef):
            definition = getattr(fn_or_SystemDef, "__sim_system__", None)
            if definition is None:
                definition = SystemDef(
                    name=fn_or_SystemDef.__name__, fn=fn_or_SystemDef,
                    doc=(fn_or_SystemDef.__doc__ or "").strip(),
                )
        else:
            raise TypeError("add_system() expects a function or SystemDef.")
        registered = dc.replace(definition, **overrides)
        if self._current_module is not None:
            registered.module = self._current_module
        # These are this world's source registration defaults, including
        # explicit registration options rather than an inherited decorator base.
        registered.base_stage = registered.stage
        registered.base_order = registered.order
        registered.base_every = registered.every
        self.scheduler.add(registered)
        return registered

    def register(self, *objs):
        """Register definitions or system/event/action objects decorated outside a context."""
        for obj in objs:
            if isinstance(obj, SystemDef):
                self.add_system(obj)
            elif isinstance(obj, HandlerDef):
                self.events.add_handler(obj)
            elif isinstance(obj, ActionDef):
                self.actions.register(obj)
            else:
                registered = False
                if hasattr(obj, "__sim_system__"):
                    self.add_system(obj)
                    registered = True
                for definition in getattr(obj, "__sim_handlers__", ()):
                    self.events.add_handler(definition)
                    registered = True
                definition = getattr(obj, "__sim_action__", None)
                if definition is not None:
                    self.actions.register(definition)
                    registered = True
                if not registered:
                    raise TypeError(
                        "register() expects @system/@on/@action objects or SystemDef/HandlerDef/ActionDef values."
                    )
        return self

    def emit(self, name, **data) -> None:
        """Queue an event for the next stage-boundary or explicit dispatch."""
        self.events.emit(name, **data)

    def act(self, entity, action) -> None:
        """Submit action requests without executing them immediately."""
        self.actions.submit(entity, action)

    def get_energy(self, entity):
        """Return the configured component's value, or None when absent."""
        energy = _energy_component(self, entity)
        return energy.value if energy is not None else None

    def add_energy(self, entity, amount) -> None:
        """Adjust configured energy, respecting an optional upper maximum."""
        _add_energy(self, entity, amount)

    def kill(self, entity, cause="unknown", **info) -> bool:
        """Queue one death notification and despawn for a live entity this step."""
        if not self.is_alive(entity) or entity in self._dying:
            return False
        self._dying.add(entity)
        position = self.try_get(entity, "Position")
        location = (position.x, position.y) if position is not None else None
        self.emit("died", entity=entity, cause=cause, position=location, **info)
        self.commands.despawn(entity)
        return True

    def on(self, event, *, order=0):
        """Decorate and register a handler directly into this world."""
        def decorate(fn):
            with loading_into(self):
                return on_decorator(event, order=order)(fn)
        return decorate

    def system(self, *, stage="update", order=0, reads=(), writes=(), name=None, every=1):
        """Decorate and immediately register a system into this world."""
        def decorate(fn):
            with loading_into(self):
                return system_decorator(
                    fn, stage=stage, order=order, reads=reads, writes=writes,
                    name=name, every=every,
                )
        return decorate

    def enable_system(self, name, enabled=True) -> None:
        self.scheduler.set_enabled(name, enabled)

    def disable_system(self, name) -> None:
        self.enable_system(name, False)

    def step(self, dt=None) -> None:
        """Run one scheduled pass, then advance the clock on success."""
        previous_dt = self.dt
        step_dt = previous_dt if dt is None else dt
        self.resources["dt"] = step_dt
        try:
            self.scheduler.run_step()
            self.resources["time"] += step_dt
            self.resources["tick"] += 1
            self._dying.clear()
        finally:
            self.resources["dt"] = previous_dt

    def run(self, steps, dt=None, callback=None) -> World:
        """Run up to steps passes; call callback(world) after each completed step."""
        for _ in range(steps):
            self.step(dt=dt)
            if callback is not None and callback(self) is False:
                break
        return self

    def spawn(self, *components, name=None) -> Entity:
        """Validate and attach component instances to a newly allocated entity."""
        prepared = self._prepare_spawn(components, name)
        entity = self._alloc.alloc()
        for registered_name, comp in prepared.items():
            self._stores.setdefault(registered_name, {})[entity] = comp
            if registered_name == "Position":
                self.spatial.insert(entity, comp.x, comp.y)
        if name is not None:
            self._names[name] = entity
            self._entity_names[entity] = name
        return entity

    def _prepare_spawn(self, components, name) -> dict:
        """Validate a complete spawn before changing stores or name maps."""
        prepared = {}
        for comp in components:
            registered_name = component_name(comp)
            if isinstance(comp, (str, type)):
                raise NotAComponentError("spawn() expects component instances, not names or classes.")
            if registered_name in prepared:
                raise SimWorldError(f"spawn() got two {registered_name!r} components.")
            prepared[registered_name] = comp
        if name is not None:
            if not isinstance(name, str):
                raise TypeError("Entity name must be a string or None.")
            if name in self._names:
                raise DuplicateNameError(f"An entity named {name!r} already exists.")
        position = prepared.get("Position")
        if position is not None:
            # Spatial insertion rejects invalid coordinates. Check them before
            # allocation so a failed spawn cannot consume a slot or attach data.
            self.spatial._cell(position.x, position.y)
        return prepared

    def _finish_spawn(self, e: Entity, components, name) -> None:
        """Attach a queued spawn to its already reserved entity id."""
        self._alloc.check(e)
        prepared = self._prepare_spawn(components, name)
        self.add(e, *prepared.values())
        self.set_name(e, name)

    def despawn(self, e: Entity) -> None:
        """Remove a live entity's components and name, then release its slot."""
        self._alloc.check(e)
        self.spatial.remove(e)
        for store in self._stores.values():
            store.pop(e, None)
        name = self._entity_names.pop(e, None)
        if name is not None:
            self._names.pop(name, None)
        self._alloc.release(e)

    def is_alive(self, e) -> bool:
        return self._alloc.is_alive(e)

    def set_name(self, e: Entity, name) -> None:
        """Assign a unique name to a live entity, or remove its name with None."""
        self._alloc.check(e)
        if name is not None:
            if not isinstance(name, str):
                raise TypeError("Entity name must be a string or None.")
            owner = self._names.get(name)
            if owner is not None and owner != e:
                raise DuplicateNameError(f"An entity named {name!r} already exists.")
        previous = self._entity_names.get(e)
        if previous == name:
            return
        if previous is not None:
            del self._names[previous]
            del self._entity_names[e]
        if name is not None:
            self._names[name] = e
            self._entity_names[e] = name

    def entity(self, name: str) -> Entity:
        """Look up an entity by name, suggesting known names on a miss."""
        if not isinstance(name, str):
            raise TypeError("Entity lookup name must be a string.")
        try:
            return self._names[name]
        except KeyError:
            raise UnknownNameError(name, self._names, kind="entity") from None

    def name_of(self, e: Entity) -> str | None:
        """Return a live entity's name, or None when it is unnamed."""
        self._alloc.check(e)
        return self._entity_names.get(e)

    def define_prefab(self, name, components: Mapping) -> None:
        """Validate a partial component template before storing an independent copy."""
        if not isinstance(name, str):
            raise TypeError("Prefab name must be a string.")
        if not isinstance(components, Mapping):
            raise TypeError("Prefab components must be a mapping.")
        prepared = {}
        for comp, data in components.items():
            registered_name = component_name(comp)
            if registered_name in prepared:
                raise SimWorldError(f"Prefab got two {registered_name!r} components.")
            if not isinstance(data, Mapping):
                raise SerializationError(f"Prefab data for {registered_name!r} must be a mapping.")
            copied = deepcopy(dict(data))
            component_from_dict(registered_name, copied)
            prepared[registered_name] = copied
        self._prefabs[name] = prepared

    @property
    def prefabs(self) -> dict:
        """Return an independent snapshot of this world's prefab templates."""
        return deepcopy(self._prefabs)

    def spawn_prefab(self, name, *, entity_name=None, **overrides) -> Entity:
        """Build independent components, apply overrides, then spawn an entity."""
        return self.spawn(*self._prefab_components(name, overrides), name=entity_name)

    def _prefab_components(self, name, overrides):
        try:
            spec = deepcopy(self._prefabs[name])
        except KeyError:
            raise UnknownPrefabError(name, self._prefabs) from None
        for key, value in overrides.items():
            comp, dot, field = key.partition(".")
            registered_name = component_name(comp)
            if dot:
                current = spec.get(registered_name, {})
                spec[registered_name] = self._merge_prefab_fields(current, {field: value})
            elif value is None:
                spec.pop(registered_name, None)
            elif isinstance(value, Mapping):
                current = spec.get(registered_name, {})
                spec[registered_name] = self._merge_prefab_fields(current, value)
            else:
                if isinstance(value, (str, type)) or component_name(value) != registered_name:
                    raise SimWorldError(f"Override for {registered_name!r} must be an instance of that component.")
                spec[registered_name] = deepcopy(value)
        return [component_from_dict(comp, data) if isinstance(data, dict) else data
                for comp, data in spec.items()]

    @staticmethod
    def _merge_prefab_fields(current, updates):
        """Merge field overrides into copied template data or a copied replacement instance."""
        if isinstance(current, dict):
            current.update(deepcopy(dict(updates)))
            return current
        fields = {field.name: field for field in dc.fields(current)}
        for name, value in updates.items():
            if name not in fields:
                raise SerializationError(
                    f"Unknown field {name!r}. Valid fields: {', '.join(fields)}."
                )
            copied = deepcopy(value)
            if isinstance(copied, list) and isinstance(fields[name].default, tuple):
                copied = tuple(copied)
            try:
                setattr(current, name, copied)
            except (AttributeError, TypeError) as exc:
                raise SerializationError(f"Could not override field {name!r}: {exc}") from exc
        return current

    def add(self, e: Entity, *components) -> None:
        """Attach or replace component instances after validating all arguments."""
        self._alloc.check(e)
        prepared = []
        for comp in components:
            name = component_name(comp)
            if isinstance(comp, (str, type)):
                raise NotAComponentError("add() expects component instances, not names or classes.")
            prepared.append((name, comp))
        # All arguments, including repeated Position replacements, must validate
        # before the first component or spatial membership is changed.
        for name, comp in prepared:
            if name == "Position":
                self.spatial._cell(comp.x, comp.y)
        for name, comp in prepared:
            self._stores.setdefault(name, {})[e] = comp
            if name == "Position":
                self.spatial.insert(e, comp.x, comp.y)

    def remove(self, e: Entity, *components) -> None:
        """Remove registered component types; absent components are harmless."""
        self._alloc.check(e)
        names = [component_name(comp) for comp in components]
        for name in names:
            store = self._stores.get(name)
            if store is not None:
                store.pop(e, None)
        if "Position" in names:
            self.spatial.remove(e)

    def get(self, e: Entity, comp):
        """Return a component, distinguishing a missing component from a stale id."""
        name = component_name(comp)
        # Numeric dictionary keys can compare equal even when their types differ.
        if not isinstance(e, int) or isinstance(e, bool):
            self._alloc.check(e)
        try:
            return self._stores.get(name, {})[e]
        except (KeyError, TypeError):
            self._alloc.check(e)
        known = ", ".join(self.components_of(e)) or "none"
        raise MissingComponentError(f"Entity {e} has no component {name!r} (it has: {known}).")

    def try_get(self, e: Entity, comp):
        """Return None for a dead entity or an absent registered component."""
        if not self.is_alive(e):
            return None
        name = component_name(comp)
        return self._stores.get(name, {}).get(e)

    def has(self, e: Entity, *comps) -> bool:
        """Whether a live entity has every requested registered component."""
        if not self.is_alive(e):
            return False
        names = [component_name(comp) for comp in comps]
        return all(e in self._stores.get(name, {}) for name in names)

    def components_of(self, e: Entity) -> dict:
        """Return a new name-to-instance mapping for a live entity."""
        self._alloc.check(e)
        return {name: store[e] for name, store in self._stores.items() if e in store}

    def entities(self) -> list[Entity]:
        """List live entity ids in allocator slot order, including empty entities."""
        return [
            (self._alloc.generations[index] << INDEX_BITS) | index
            for index, alive in enumerate(self._alloc.alive) if alive
        ]

    def _store(self, name: str) -> dict[Entity, t.Any]:
        return self._stores.setdefault(name, {})

    def query(self, *comps, without=()) -> t.Iterator[tuple]:
        """Snapshot the smallest store now and yield matching components in argument order."""
        if not comps:
            raise SimWorldError("query() needs at least one component.")
        stores = [self._store(component_name(comp)) for comp in comps]
        excluded = [self._store(component_name(comp)) for comp in without]
        base = min(range(len(stores)), key=lambda index: len(stores[index]))
        items = list(stores[base].items())
        return self._iter_query(stores, excluded, base, items)

    @staticmethod
    def _iter_query(stores, excluded, base, items):
        if len(stores) == 1 and not excluded:
            store = stores[0]
            for entity, comp in items:
                if entity in store:
                    yield (entity, comp)
            return
        for entity, comp in items:
            row = []
            for index, store in enumerate(stores):
                value = comp if index == base else store.get(entity)
                if value is None:
                    break
                row.append(value)
            else:
                if any(entity in store for store in excluded):
                    continue
                if entity in stores[base]:
                    yield (entity, *row)

    def count(self, *comps, without=()) -> int:
        """Count matching entities, or all live entities when no components are supplied."""
        if not comps:
            return self._alloc.count_alive()
        return sum(1 for _ in self.query(*comps, without=without))

    @property
    def width(self):
        return self.settings.width

    @property
    def height(self):
        return self.settings.height

    @property
    def dt(self):
        return self.resources["dt"]

    @property
    def time(self):
        return self.resources["time"]

    @property
    def tick(self):
        return self.resources["tick"]

    @property
    def rng(self):
        return self.resources["rng"]
