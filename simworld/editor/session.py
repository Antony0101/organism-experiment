"""Headless editor ownership, command history and change notifications."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
from datetime import datetime, timezone
from math import ceil, floor, hypot, isfinite
from pathlib import Path
import traceback
from uuid import uuid4

from ..errors import SimWorldError
from ..components import Position
from ..registry import COMPONENTS, FieldInfo, component_name
from .commands import (CommandStack, CreateEntity, DuplicateEntity, RenameEntity, ReparentEntity,
                       SetField, AddComponent, RemoveComponent, delete_entity_command)
from .commands_world import (Brush, DefinePrefabFromEntity, SpawnPrefab, DeletePrefab, SetWorldSetting,
                             SetModuleEnabled, SetSystemEnabled, SetSystemOrder, SetSystemStage, SetSystemEvery, DefineTerrain, EditTerrain,
                             PaintLayer, FillLayerRegion)
from .errors import EditorModeError, ValidationError, SceneError, ProjectError
from .fields import coerce_value
from .log import LogModel
from .schema import SchemaStore, DefineComponentSchema, RemoveComponentSchema
from .state import WorldSnapshot
from .viewport import Viewport, Camera, Overlay, ViewportSettings

EDIT, PLAY, PAUSED = "edit", "play", "paused"
SPEEDS = (0.25, 0.5, 1, 2, 4, 8)
STEPS_PER_SECOND = 30.0
MAX_STEPS_PER_ADVANCE = 20
TOOLS = ("select", "paint", "spawn")
__all__ = ["EDIT", "PLAY", "PAUSED", "SPEEDS", "STEPS_PER_SECOND", "MAX_STEPS_PER_ADVANCE", "TOOLS", "EditorSession"]
_KEEP_PROJECT = object()


class EditorSession:
    """Own an editable world; all mutations go through validated commands.

    Editing, scene/project I/O and reversible play share one session lifecycle.
    Subscribe to topic strings to refresh a view after a command or restoration.
    """

    def __init__(self, world=None, *, schemas=None, history_limit=200, recent=None,
                 project=None, viewport_size=(640, 480)):
        from .scenes import new_world, RecentFiles
        self.schemas = SchemaStore() if schemas is None else schemas
        self.world = new_world() if world is None else world
        self.history = CommandStack(history_limit)
        self.log = LogModel()
        self.viewport = Viewport(*viewport_size)
        self.viewport.camera.fit(self.world.width, self.world.height)
        self.recent = RecentFiles() if recent is None else recent
        self.project = project
        self.scene_path = None
        self.scene_name = "untitled"
        self.document_id = uuid4().hex
        self.recovery_origin = None
        self._reload_serial = 0
        self.mode = EDIT
        self.speed = 1
        self.selection = []
        self.active_layer = "terrain" if "terrain" in self.world.layers else next(iter(self.world.layers), None)
        self.brush = Brush()
        self.tool = "select"
        self.active_prefab = None
        self.layers_mode = "embedded"
        self.save_outcome = {"state": "idle", "path": None, "message": "No save yet."}
        self.last_successful_save = None
        self._snapshot = None
        self._misc_dirty = False
        self._clean_token = self.history.token
        self._listeners = []
        self._stroke = None
        self._stroke_counter = 0
        self._last_paint = None
        self._pointer_active = False
        self._accumulator = 0.0

    def subscribe(self, fn):
        if not callable(fn):
            raise TypeError("A session subscriber must be callable.")
        self._listeners.append(fn)
        def unsubscribe():
            if fn in self._listeners:
                self._listeners.remove(fn)
        return unsubscribe

    def _emit(self, topic):
        for fn in tuple(self._listeners):
            try:
                fn(topic)
            except Exception as error:
                self.log.error(f"Editor view notification failed after {topic}: {error}")

    def restore_recovery(self, store, document_id, *, allow_plugins=False):
        from .recovery import prepare_recovery
        self.history._outside_transaction()
        prepared = prepare_recovery(store.current(document_id), self, allow_plugins=allow_plugins)
        return prepared.adopt(self, recovered=True)

    @property
    def dirty(self):
        return self._misc_dirty or self.history.token != self._clean_token

    @property
    def title(self):
        return self.scene_name + ("*" if self.dirty else "") + (f" - {self.project.name}" if self.project else "")

    @property
    def save_feedback(self):
        return f"{self.save_outcome['message']} | {'Unsaved changes' if self.dirty else 'Clean'}"

    def report_save(self, state, message, path=None):
        """Shared save feedback; UI cancellation never changes document identity."""
        self.save_outcome = {"state": state, "path": path, "message": message}
        self._emit("save")

    def _require_edit(self, what):
        if self.mode != EDIT:
            raise EditorModeError(f"Cannot {what} while the simulation is {self.mode}; press Stop first.")

    def _prune_selection(self):
        live = [e for e in self.selection if self.world.is_alive(e)]
        if live != self.selection:
            self.selection[:] = live
            self._emit("selection")

    def _after_change(self):
        self.world._paths_changed()
        self._prune_selection()
        self._emit("world")

    def select(self, entities, additive=False):
        """Preserve ordered input, sort sets, ignore dead ids, and select once.

        An explicitly reselected entity becomes primary during additive selection.
        Repeated ids in one request retain their first occurrence.
        """
        if isinstance(entities, int):
            entities = [entities]
        elif isinstance(entities, (set, frozenset)):
            entities = sorted(entities)
        requested = []
        for entity in entities:
            if self.world.is_alive(entity) and entity not in requested:
                requested.append(entity)
        selected = ([e for e in self.selection if self.world.is_alive(e) and e not in requested]
                    if additive else []) + requested
        if selected != self.selection:
            self.selection[:] = selected
            self._emit("selection")
        return list(self.selection)

    def toggle_select(self, entity):
        if entity in self.selection:
            return self.select([e for e in self.selection if e != entity])
        return self.select([entity], additive=True)

    def clear_selection(self):
        return self.select([])

    @property
    def primary(self):
        return self.selection[-1] if self.selection else None

    def execute(self, cmd):
        self._require_edit("edit")
        result = self.history.execute(self.world, cmd)
        self._after_change()
        return result

    def run(self, cmd):
        try:
            return self.execute(cmd)
        except SimWorldError as exc:
            self.log.error(f"{type(exc).__name__}: {exc}")
            return None

    @contextmanager
    def transaction(self, label):
        self._require_edit("edit")
        try:
            with self.history.transaction(self.world, label):
                yield self
        finally:
            # A group may have been committed or rolled back by CommandStack.
            self._after_change()

    def undo(self):
        self._require_edit("undo")
        cmd = self.history.undo(self.world)
        if cmd is not None:
            self._after_change()
            self.log.info(f"Undo: {cmd.label}")
            return cmd.label
        return None

    def redo(self):
        self._require_edit("redo")
        cmd = self.history.redo(self.world)
        if cmd is not None:
            self._after_change()
            self.log.info(f"Redo: {cmd.label}")
            return cmd.label
        return None

    def _view_center(self):
        camera = self.viewport.camera
        return (max(0, min(self.world.width - 1e-6, camera.cx)),
                max(0, min(self.world.height - 1e-6, camera.cy)))

    @staticmethod
    def _position(position):
        if hasattr(position, "x") and hasattr(position, "y"):
            position = position.x, position.y
        return coerce_value(FieldInfo("position", "tuple", meta={"widget": "vec2"}), position)

    def create_entity(self, components=(), name=None, position=None, *, select=True):
        self._require_edit("create entities")
        cmd = CreateEntity(components, name=name)
        pos = next((c for c in cmd.components if component_name(c) == "Position"), None)
        if pos is None:
            pos = Position()
            cmd.components.append(pos)
            pos.x, pos.y = self._view_center() if position is None else self._position(position)
        elif position is not None:
            pos.x, pos.y = self._position(position)
        self.execute(cmd)
        if select:
            self.select(cmd.entity)
        return cmd.entity

    def _entity_ids(self, entities):
        entities = list(self.selection) if entities is None else entities
        if isinstance(entities, int):
            entities = [entities]
        elif isinstance(entities, (set, frozenset)):
            entities = sorted(entities)
        result = []
        for entity in entities:
            self.world._alloc.check(entity)
            if entity not in result:
                result.append(entity)
        return result

    def delete_entities(self, entities=None, *, recursive=True):
        self._require_edit("delete entities")
        targets = self._entity_ids(entities)
        before = self.world.entities()
        with self.transaction("Delete entities"):
            for entity in targets:
                # An earlier selected ancestor may already have removed this id.
                if self.world.is_alive(entity):
                    self.execute(delete_entity_command(self.world, entity, recursive=recursive))
        return [entity for entity in before if not self.world.is_alive(entity)]

    def duplicate_entities(self, entities=None, offset=(1, 1)):
        self._require_edit("duplicate entities")
        targets = self._entity_ids(entities)
        copies = []
        with self.transaction("Duplicate entities"):
            for entity in targets:
                cmd = self.execute(DuplicateEntity(entity, offset))
                copies.append(cmd.entity)
        self.select(copies)
        return copies

    def rename_entity(self, entity, name):
        self._require_edit("rename entities")
        return self.execute(RenameEntity(entity, name))

    def reparent_entity(self, entity, parent=None):
        self._require_edit("reparent entities")
        return self.execute(ReparentEntity(entity, parent))

    def set_field(self, entity, component, field, value, *, clamp=False):
        self._require_edit("edit fields")
        return self.execute(SetField(entity, component, field, value, clamp=clamp))

    def add_component(self, entity, component, values=None):
        self._require_edit("add components")
        return self.execute(AddComponent(entity, component, values))

    def remove_component(self, entity, component):
        self._require_edit("remove components")
        return self.execute(RemoveComponent(entity, component))

    def define_prefab_from_selection(self, name):
        self._require_edit("define prefabs")
        if self.primary is None:
            raise ValidationError("Select an entity to capture a prefab.")
        return self.execute(DefinePrefabFromEntity(self.world, self.primary, name))

    def spawn_prefab(self, prefab, position=None, overrides=None, name=None, *, select=True):
        self._require_edit("spawn prefabs")
        cmd = self.execute(SpawnPrefab(prefab, self._view_center() if position is None else self._position(position),
                                       overrides=overrides, name=name))
        if select:
            self.select(cmd.entity)
        return cmd.entity

    def delete_prefab(self, name):
        self._require_edit("delete prefabs")
        return self.execute(DeletePrefab(name))

    def set_setting(self, name, value):
        self._require_edit("edit world settings")
        return self.execute(SetWorldSetting(name, value))

    def set_module_enabled(self, name, enabled):
        self._require_edit("toggle modules")
        return self.execute(SetModuleEnabled(name, enabled))

    def set_system_enabled(self, name, enabled):
        self._require_edit("toggle systems")
        return self.execute(SetSystemEnabled(name, enabled))

    def set_system_order(self, name, order):
        self._require_edit("reorder systems")
        return self.execute(SetSystemOrder(name, order))

    def set_system_stage(self, name, stage):
        self._require_edit("change system stages")
        return self.execute(SetSystemStage(name, stage))

    def set_system_every(self, name, every):
        self._require_edit("change system frequency")
        return self.execute(SetSystemEvery(name, every))

    def define_terrain(self, name, id, move_cost=1., passable=True, color=(128, 128, 128), **props):
        self._require_edit("define terrain")
        return self.execute(DefineTerrain(name, id, move_cost, passable, color, **props))

    def edit_terrain(self, name, **changes):
        self._require_edit("edit terrain")
        return self.execute(EditTerrain(name, **changes))

    def set_tool(self, tool):
        if tool not in TOOLS:
            raise ValidationError(f"Unknown tool {tool!r}; expected one of {TOOLS}.")
        self.end_stroke()
        self.viewport.end_drag()
        self.history.seal()
        self._pointer_active = False
        self.tool = tool
        self._emit("tool")

    def set_active_layer(self, layer, value=None):
        if layer not in self.world.layers:
            raise ValidationError(f"Unknown paint layer {layer!r}.")
        self.end_stroke()
        self.active_layer = layer
        if value is not None:
            self.brush.value = value
        self.set_tool("paint")

    def set_active_terrain(self, name):
        terrain = self.world.terrains.get(name)
        if "terrain" not in self.world.layers:
            raise ValidationError("The world has no terrain layer to paint.")
        self.brush.mode = "set"
        self.set_active_layer("terrain", terrain.id)

    def set_active_prefab(self, name):
        if name not in self.world.prefabs:
            raise ValidationError(f'Unknown prefab {name!r}.')
        self.pointer_up()
        self.active_prefab = name
        self.set_tool('spawn')

    def begin_stroke(self):
        self._require_edit("paint")
        if self.active_layer not in self.world.layers:
            raise ValidationError("Select an existing layer to paint.")
        self.end_stroke()
        self.history.seal()
        self._stroke_counter += 1
        self._stroke = self._stroke_counter
        self._last_paint = None

    def paint_at(self, wx, wy):
        self._require_edit("paint")
        point = self._position((wx, wy))
        if self._stroke is None:
            self.begin_stroke()
        previous = self._last_paint
        distance = 0 if previous is None else hypot(point[0] - previous[0], point[1] - previous[1])
        count = max(1, ceil(min(200, distance) * 2))
        start = point if previous is None else previous
        for i in range(1, count + 1):
            x, y = (start[j] * (1 - i / count) + point[j] * (i / count) for j in (0, 1))
            self.execute(PaintLayer(self.active_layer, x, y, self.brush, stroke=self._stroke))
        self._last_paint = point

    def end_stroke(self):
        self._stroke = None
        self._last_paint = None
        self.history.seal()

    def fill_region(self, x0, y0, x1, y1, value=None, mode=None):
        self._require_edit("fill regions")
        if self.active_layer not in self.world.layers:
            raise ValidationError("Select an existing layer to fill.")
        self.end_stroke()
        return self.execute(FillLayerRegion(self.active_layer, x0, y0, x1, y1,
                                            self.brush.value if value is None else value,
                                            self.brush.mode if mode is None else mode))

    def pointer_down(self, sx, sy, *, shift=False):
        self.pointer_up()
        if self.tool == "select":
            entity = self.viewport.pick(self.world, sx, sy)
            if entity is None:
                if not shift:
                    self.clear_selection()
            else:
                if shift:
                    self.toggle_select(entity)
                elif entity not in self.selection:
                    self.select(entity)
                if self.mode == EDIT and entity in self.selection:
                    self._pointer_active = self.viewport.begin_drag(self.world, entity, sx, sy)
            return entity
        self._require_edit(self.tool)
        if self.viewport.cell_at(self.world, sx, sy) is None:
            return None
        point = self.viewport.camera.screen_to_world(sx, sy)
        if self.tool == "paint":
            self.begin_stroke()
            self.paint_at(*point)
            self._pointer_active = True
        elif self.tool == "spawn":
            if self.active_prefab is None:
                self.log.warning("Choose a prefab before spawning.")
            else:
                return self.spawn_prefab(self.active_prefab, point)
        return None

    def pointer_move(self, sx, sy):
        if not self._pointer_active:
            return None
        self._require_edit("edit with the pointer")
        if self.tool == "paint":
            return self.paint_at(*self.viewport.camera.screen_to_world(sx, sy))
        cmd = self.viewport.drag_command(self.world, sx, sy)
        return self.execute(cmd) if cmd is not None else None

    def pointer_up(self):
        self._pointer_active = False
        self.end_stroke()
        self.viewport.end_drag()
        self.history.seal()

    def _begin_play(self):
        self.history._outside_transaction()
        self.pointer_up()
        self._snapshot = WorldSnapshot.capture(self.world)
        self._play_tick = self.world.tick
        self._accumulator = 0.0
        self.log.info(f"Play: snapshot captured at tick {self.world.tick}")

    def play(self):
        if self.mode == EDIT:
            self._begin_play()
        self.mode = PLAY
        self._emit("mode")

    def pause(self):
        if self.mode == PLAY:
            self.mode = PAUSED
            self._emit("mode")

    def stop(self):
        if self._snapshot is None:
            return
        discarded = self.world.tick - self._play_tick
        self._snapshot.restore(self.world)
        self._snapshot = None
        self.mode = EDIT
        self._accumulator = 0.0
        self.log.info(f"Stop: world restored to tick {self.world.tick} (discarded {discarded} simulated steps)")
        self._emit("mode")
        self._after_change()

    def step_once(self):
        if self.mode == EDIT:
            self._begin_play()
        self.mode = PAUSED
        self._emit("mode")
        return self._run_steps(1)

    def set_speed(self, speed):
        speed = coerce_value(FieldInfo("speed", "float"), speed)
        if speed not in SPEEDS:
            raise ValidationError(f"Unsupported speed {speed!r}; expected one of {SPEEDS}.")
        self.speed = speed
        self._emit("mode")

    def _run_steps(self, count):
        completed = 0
        try:
            for _ in range(count):
                self.world.step()
                completed += 1
        except Exception as exc:
            self.mode = PAUSED
            self._accumulator = 0.0
            self.log.error(f"Simulation error at tick {self.world.tick}: {type(exc).__name__}: {exc}")
            self.log.debug(traceback.format_exc())
            self._emit("mode")
        finally:
            if count:
                self._after_change()
        return completed

    def advance(self, seconds):
        seconds = coerce_value(FieldInfo("seconds", "float", min=0), seconds)
        if self.mode != PLAY:
            return 0
        total = self._accumulator + seconds * self.speed * STEPS_PER_SECOND
        if isfinite(total):
            whole = floor(total + 1e-12)
            self._accumulator = max(0., total - whole)
            count = min(MAX_STEPS_PER_ADVANCE, whole)
        else:
            count, self._accumulator = MAX_STEPS_PER_ADVANCE, 0.0
        return self._run_steps(count)

    def editor_meta(self):
        camera = self.viewport.camera
        view = asdict(self.viewport.settings)
        overlays = view.pop("overlays")
        return {"camera": {key: getattr(camera, key) for key in ("cx", "cy", "zoom")},
                "view": view, "overlays": [name for name, spec in overlays.items() if spec["visible"]],
                "overlay_settings": overlays, "active_layer": self.active_layer,
                "brush": asdict(self.brush), "tool": self.tool, "active_prefab": self.active_prefab,
                "layers_mode": self.layers_mode}

    def _apply_meta(self, meta, *, world=None):
        """Validate all saved view state before publishing any of it."""
        world = self.world if world is None else world
        try:
            if not isinstance(meta, dict):
                raise ValueError("Editor metadata must be a dictionary.")
            current = self.viewport.camera
            camera = Camera(world.width / 2, world.height / 2, width=current.width, height=current.height)
            camera.fit(world.width, world.height)
            saved = meta.get("camera", {})
            camera = Camera(saved.get("cx", camera.cx), saved.get("cy", camera.cy), saved.get("zoom", camera.zoom),
                            current.width, current.height)
            settings = ViewportSettings(**meta.get("view", {}))
            for key in ("show_terrain", "show_entities", "show_grid"):
                if type(getattr(settings, key)) is not bool:
                    raise ValueError(f"{key} must be a boolean.")
            for key in ("background", "selection_color"):
                setattr(settings, key, coerce_value(FieldInfo(key, "tuple", meta={"widget": "color"}), getattr(settings, key)))
            settings.grid_min_px = coerce_value(FieldInfo("grid_min_px", "float", min=0), settings.grid_min_px)
            for key in ("entity_min_px", "entity_max_px"):
                setattr(settings, key, coerce_value(FieldInfo(key, "int", min=1, max=400), getattr(settings, key)))
            if settings.entity_min_px > settings.entity_max_px:
                raise ValueError("Entity minimum radius exceeds maximum.")
            saved_overlays = meta.get("overlays", [])
            if isinstance(saved_overlays, list):
                if any(not isinstance(name, str) for name in saved_overlays):
                    raise ValueError("Overlay names must be text.")
                specs = deepcopy(meta.get("overlay_settings", {}))
                for name in saved_overlays:
                    specs.setdefault(name, {"layer": name})["visible"] = True
            else:
                specs = saved_overlays  # Earlier development saves used a mapping.
            settings.overlays = {name: Overlay(**spec) for name, spec in specs.items()
                                 if name in world.layers}
            brush = Brush(**meta.get("brush", {}))
            tool = meta.get("tool", "select")
            layers_mode = meta.get("layers_mode", "embedded")
            if tool not in TOOLS or layers_mode not in ("embedded", "sidecar"):
                raise ValueError("Invalid saved tool or layer storage mode.")
            layer = meta.get("active_layer")
            if layer not in world.layers:
                layer = "terrain" if "terrain" in world.layers else next(iter(world.layers), None)
            prefab = meta.get("active_prefab")
            if prefab not in world.prefabs:
                prefab = None
        except (SimWorldError, TypeError, ValueError, AttributeError, OverflowError) as exc:
            raise SceneError(f"Invalid editor metadata: {exc}") from exc
        self.viewport.camera, self.viewport.settings = camera, settings
        self.brush, self.tool, self.active_layer, self.active_prefab = brush, tool, layer, prefab
        self.layers_mode = layers_mode

    def _adopt(self, world, meta=None, *, path=None, name="untitled", schemas=None, project=_KEEP_PROJECT):
        self.history._outside_transaction()
        self._apply_meta({} if meta is None else meta, world=world)
        self.pointer_up()
        self.world = world
        if project is not _KEEP_PROJECT:
            self.project = project
        if schemas is not None:
            self.schemas.schemas.clear()
            self.schemas.schemas.update(schemas.schemas)
        self.history.clear()
        self.selection.clear()
        self._snapshot = None
        self._accumulator = 0.0
        self.mode = EDIT
        self.scene_path, self.scene_name = path, name
        self.document_id = uuid4().hex
        self.recovery_origin = None
        self._reload_serial = 0
        self.save_outcome = {"state": "idle", "path": path,
                             "message": f"Opened {path.name}" if path is not None else "No save yet."}
        self.last_successful_save = None
        self._clean_token, self._misc_dirty = self.history.token, False
        for topic in ("scene", "world", "selection", "mode", "tool"):
            self._emit(topic)

    @staticmethod
    def _scene_name(path):
        return path.name.removesuffix(".gz").removesuffix(".scene.json")

    def new_scene(self, width=64, height=64, *, seed=0):
        from .scenes import new_world
        self.history._outside_transaction()
        self.stop()
        schemas = SchemaStore()
        registry = dict(COMPONENTS.items())
        try:
            world = (new_world(width, height, seed=seed) if self.project is None
                     else self.project.new_scene_world(schemas, width, height, seed))
            self._adopt(world, schemas=schemas)
        except Exception:
            COMPONENTS._items.clear()
            COMPONENTS._items.update(registry)
            raise
        return self.world

    def open_scene(self, path):
        from .documents import prepare_scene
        self.history._outside_transaction()
        try:
            prepared = prepare_scene(self, path)
            prepared.adopt(self)
        except (SimWorldError, OSError, ValueError) as exc:
            self.log.error(f"Cannot open scene: {exc}")
            if isinstance(exc, SceneError):
                raise
            raise SceneError(f"Cannot open scene: {exc}") from exc
        self.recent.add(prepared.path)
        return self.world

    def save_scene(self, path=None, *, layers=None):
        from .scenes import save_scene
        self._require_edit("save scenes")
        self.history._outside_transaction()
        self.pointer_up()
        self.report_save("saving", "Saving scene…", path)
        try:
            path = self.scene_path if path is None else Path(path).resolve()
            if path is None:
                raise SceneError("Choose a path for the scene's first save.")
            layers = self.layers_mode if layers is None else layers
            meta = self.editor_meta()
            meta["layers_mode"] = layers
            inside_project = self.project is not None and path.is_relative_to(self.project.root)
            save_scene(self.world, path, self.schemas, name=self._scene_name(path), editor=meta, layers=layers,
                       project=self.project if inside_project else None)
        except (SimWorldError, OSError, ValueError) as exc:
            self.report_save("failed", f"Save failed: {exc}. Any retained save journal must recover before loading.", path)
            self.log.error(f"Cannot save scene: {exc}")
            if isinstance(exc, SceneError):
                raise
            raise SceneError(f"Cannot save scene: {exc}") from exc
        self.scene_path, self.scene_name, self.layers_mode = path, self._scene_name(path), layers
        if self.project is not None and not inside_project:
            self.project = None
        self.history.seal()
        self._clean_token, self._misc_dirty = self.history.token, False
        self.last_successful_save = {"path": path, "saved_at": datetime.now(timezone.utc)}
        self.recent.add(path)
        self.report_save("saved", f"Saved {path.name}", path)
        self._emit("scene")
        return path

    def new_project(self, folder, name=None):
        from .project import ProjectManager
        self.history._outside_transaction()
        self.stop()
        project = ProjectManager.create(folder, name=name)
        schemas = SchemaStore()
        world = project.new_scene_world(schemas, 64, 64, 0)
        self._adopt(world, schemas=schemas, project=project)
        return project

    def create_project(self, folder, name=None, *, width=64, height=64, seed=0, example=False):
        """Create and save a fresh project, adopting it only after publication."""
        from .documents import prepare_new_world
        from .project_save import export_project, bind_project_sources
        self._require_edit("create projects")
        self.history._outside_transaction()
        self.report_save("saving", "Creating project…", folder)
        try:
            prepared = prepare_new_world(self, width=width, height=height, seed=seed, example=example)
            project, path = export_project(prepared.world, prepared.schemas, folder, name=name)
        except (SimWorldError, OSError, ValueError) as error:
            self.report_save("failed", f"Project creation failed: {error}", folder)
            raise
        bind_project_sources(prepared.world, project)
        prepared.project, prepared.path, prepared.name = project, path, self._scene_name(path)
        prepared.adopt(self)
        self._project_saved(path)
        return project

    def save_project(self, path=None):
        """Update the active scene, shared schemas and prefabs in one transaction."""
        from .scenes import save_scene
        from .save_transaction import read_guard
        self._require_edit("save projects")
        self.history._outside_transaction()
        if self.project is None:
            raise ProjectError("Use Save project as to create a project from this standalone scene.")
        project = self.project
        path = self.scene_path if path is None else Path(path).expanduser().resolve()
        if path is None:
            path = project.scene_path("untitled")
            index = 2
            while path.exists():
                path = project.scene_path(f"untitled-{index}")
                index += 1
        if path.parent != project.scenes_dir or not path.name.endswith((".scene.json", ".scene.json.gz")):
            raise ProjectError("Project scenes must be saved in scenes/ with a .scene.json or .scene.json.gz name.")
        self.pointer_up()
        self.report_save("saving", "Saving project…", path)
        try:
            with read_guard(project.root, directory=True):
                project.require_current()
                save_scene(self.world, path, self.schemas, editor=self.editor_meta(), layers=self.layers_mode,
                           project=project, project_prefabs=True)
        except (SimWorldError, OSError, ValueError) as error:
            self.report_save("failed", f"Project save failed: {error}", path)
            raise
        self._project_saved(path)
        return path

    def save_project_as(self, folder, name=None):
        """Create a project from this scene, or copy this project and keep editing."""
        from .project_save import export_project, bind_project_sources
        self._require_edit("save project copies")
        self.history._outside_transaction()
        self.pointer_up()
        self.report_save("saving", "Saving project copy…", folder)
        try:
            project, path = export_project(self.world, self.schemas, folder, name=name, source=self.project,
                                           scene_path=self.scene_path, editor=self.editor_meta(), layers=self.layers_mode)
        except (SimWorldError, OSError, ValueError) as error:
            self.report_save("failed", f"Project copy failed: {error}", folder)
            raise
        bind_project_sources(self.world, project)
        self.project = project
        self._project_saved(path)
        return project

    def _project_saved(self, path):
        self.scene_path, self.scene_name = path, self._scene_name(path)
        self.history.seal()
        self._clean_token, self._misc_dirty = self.history.token, False
        self.last_successful_save = {"path": path, "saved_at": datetime.now(timezone.utc)}
        self.recent.add(path)
        self.report_save("saved", f"Saved project {self.project.name}", path)
        self._emit("scene")

    def update_project_settings(self, *, name, main_scene):
        """Save a project name/startup-scene change separately from scene Undo."""
        self._require_edit("update project settings")
        if self.project is None:
            raise ProjectError("Open or create a project first.")
        self.project.update_settings(name=name, main_scene=main_scene)
        self.log.info("Updated project settings.")
        self._emit("scene")
        return self.project

    def open_project(self, folder):
        from .documents import prepare_project
        self.history._outside_transaction()
        try:
            prepared = prepare_project(self, folder)
            prepared.adopt(self)
        except (SimWorldError, OSError, ValueError) as exc:
            self.log.error(f"Cannot open project: {exc}")
            if isinstance(exc, SimWorldError):
                raise
            raise ProjectError(f"Cannot open project: {exc}") from exc
        if prepared.path is not None:
            self.recent.add(prepared.path)
        return prepared.project

    def save_prefab_to_project(self, name):
        self._require_edit("save project prefabs")
        if self.project is None:
            raise ProjectError("Open a project before saving prefab files.")
        from ..errors import UnknownPrefabError
        prefabs = self.world.prefabs
        if name not in prefabs:
            raise UnknownPrefabError(name, prefabs)
        path = self.project.save_prefab(name, prefabs[name])
        self.log.info(f"Saved project prefab {name!r}")
        self._emit("world")
        return path

    def define_schema(self, schema):
        self._require_edit("define component schemas")
        from .schema_migration import plan_schema_migration
        plan_schema_migration(self, schema).require_supported()
        return self.execute(DefineComponentSchema(self.schemas, schema, project=self.project))

    def remove_schema(self, name):
        self._require_edit("remove component schemas")
        from .schema_migration import plan_schema_migration
        plan_schema_migration(self, delete=name).require_supported()
        return self.execute(RemoveComponentSchema(self.schemas, name, project=self.project))

    def reload_plugin(self, name):
        return self._activate_plugin(name)

    def activate_plugin(self, plan):
        """Execute exactly the saved Python reviewed by a bound activation plan."""
        from .source_activation import PluginActivationPlan
        self._require_edit("activate plugins")
        self.history._outside_transaction()
        if not isinstance(plan, PluginActivationPlan):
            raise ValidationError("Review a plugin activation plan before executing Python.")
        try:
            source_bytes = plan._validated_source(self)
        except Exception as exc:
            self.log.plugin_error(plan.plugin, exc)
            return None
        return self._activate_plugin(plan.plugin, path=plan.path, _source_bytes=source_bytes)

    def _activate_plugin(self, name, *, path=None, _source_bytes=None):
        self._require_edit("reload plugins")
        self.history._outside_transaction()
        self.pointer_up()
        classes = {key: info.cls for key, info in COMPONENTS.items()}
        systems = set(self.world._systems)
        try:
            result = (self.world.reload_plugin(name, path=path, _source_bytes=_source_bytes) if self.project is None
                      else self.project.reload_plugin(self.world, name, path=path, _source_bytes=_source_bytes))
        except Exception as exc:
            self.log.plugin_error(name, exc)
            return None
        classes_changed = classes != {key: info.cls for key, info in COMPONENTS.items()}
        removed_systems = systems - self.world._systems.keys()
        if classes_changed or removed_systems:
            self.history.clear()
            if classes_changed:
                self.log.warning("Plugin component classes changed; incompatible undo history cleared.")
            if removed_systems:
                self.log.warning("Plugin systems were removed (" + ", ".join(sorted(removed_systems))
                                 + "); incompatible undo history cleared.")
        self._misc_dirty = True
        self._reload_serial += 1
        self.log.info(f"Reloaded plugin {name!r}")
        self._after_change()
        return result

    def reload_changed_plugins(self):
        self._require_edit("reload plugins")
        self.history._outside_transaction()
        if self.project is None:
            return []
        reloaded = []
        for name in self.project.changed_plugins(self.world):
            if self.reload_plugin(name) is not None:
                reloaded.append(name)
        return reloaded
