"""Detached panel descriptions and command factories for any editor front end."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import dataclasses as dc
import json

from ..ecs import entity_index
from ..registry import COMPONENTS
from .commands import SetFields
from .errors import ValidationError
from .fields import widget_kind, field_choices
from .hierarchy import display_name, parent_of
from .commands_world import (SetLayerProperty, EditTerrain, SetWorldSetting, SetResourceValue,
                             SetModuleEnabled, SetSystemEnabled, SetSystemOrder, SpawnPrefab)

__all__ = ["FieldWidget", "ComponentPanel", "EntityInspector", "inspect_entity", "entity_choices"]
__all__ += ["LayerRow", "TerrainRow", "WorldSettingRow", "ResourceRow", "ModuleRow", "SystemRow",
            "WorldPanel", "PrefabRow", "world_panel", "prefab_panel"]


def _value(value):
    if isinstance(value, (tuple, list)):
        return [_value(item) for item in value]
    return deepcopy(value)


@dataclass
class FieldWidget:
    component: str
    name: str
    type: str
    kind: str
    value: object
    default: object
    min: float | None
    max: float | None
    tooltip: str
    choices: list
    entity: int
    readonly: bool = False

    @property
    def label(self):
        return self.name.replace("_", " ").capitalize()

    def make_command(self, value, *, clamp=False):
        if self.readonly:
            raise ValidationError(f"{self.component}.{self.name} is readonly.")
        return SetFields(self.entity, self.component, {self.name: value}, clamp=clamp)


@dataclass
class ComponentPanel:
    name: str
    category: str
    doc: str
    fields: list[FieldWidget]
    removable: bool = True


@dataclass
class EntityInspector:
    entity: int
    label: str
    name: str | None
    parent: int
    components: list[ComponentPanel]
    addable: list[str]


def entity_choices(world, exclude=None):
    return [(0, "(none)"), *[(e, f"{display_name(world, e)} [{entity_index(e)}]")
                            for e in sorted(world.entities()) if e != exclude]]


def _component_sort(info):
    return info.category != "core", info.category, info.name


def inspect_entity(world, entity):
    world._alloc.check(entity)
    present = world.components_of(entity)
    panels = []
    for info in sorted((COMPONENTS.get(name) for name in present), key=_component_sort):
        instance = world.get(entity, info.name)
        fields = []
        for fi in info.fields:
            if not fi.serialize:
                continue
            kind = widget_kind(fi)
            choices = (entity_choices(world, exclude=entity if info.name == "Parent" else None)
                       if kind == "entity" else list(deepcopy(field_choices(fi))))
            fields.append(FieldWidget(info.name, fi.name, fi.type, kind, _value(getattr(instance, fi.name)),
                                      _value(fi.default), fi.min, fi.max, fi.tooltip, choices,
                                      entity, kind == "readonly"))
        panels.append(ComponentPanel(info.name, info.category, info.doc, fields))
    addable = [info.name for info in sorted(COMPONENTS._items.values(), key=_component_sort) if info.name not in present]
    return EntityInspector(entity, display_name(world, entity), world.name_of(entity), parent_of(world, entity) or 0, panels, addable)


@dataclass
class LayerRow:
    name: str
    kind: str
    dtype: str
    shape: tuple
    min: float | None
    max: float | None
    decay: float
    diffusion: float
    color: object
    tooltip: str
    props: dict
    visible: bool

    def property_command(self, attr, value):
        return SetLayerProperty(self.name, attr, value)


@dataclass
class TerrainRow:
    name: str
    id: int
    move_cost: float
    passable: bool
    color: object
    props: dict

    def edit_command(self, **changes):
        return EditTerrain(self.name, **changes)


@dataclass
class WorldSettingRow:
    name: str
    value: object
    type: str
    readonly: bool = False

    def make_command(self, value):
        if self.readonly:
            raise ValidationError(f"World setting {self.name!r} is readonly.")
        return SetWorldSetting(self.name, value)


@dataclass
class ResourceRow:
    key: str
    value: object
    readonly: bool = False

    def make_command(self, value):
        if self.readonly:
            raise ValidationError(f"Resource {self.key!r} is readonly.")
        return SetResourceValue(self.key, value)


@dataclass
class ModuleRow:
    name: str
    enabled: bool
    builtin: bool
    description: str
    options: dict

    def toggle_command(self, enabled=None):
        return SetModuleEnabled(self.name, not self.enabled if enabled is None else enabled)


@dataclass
class SystemRow:
    name: str
    stage: str
    order: float
    module: str | None
    enabled: bool
    every: int
    reads: tuple
    writes: tuple
    doc: str
    position: int

    def toggle_command(self, enabled=None):
        return SetSystemEnabled(self.name, not self.enabled if enabled is None else enabled)

    def order_command(self, order):
        return SetSystemOrder(self.name, order)


@dataclass
class WorldPanel:
    width: int
    height: int
    tick: int
    layers: list[LayerRow]
    terrains: list[TerrainRow]
    settings: list[WorldSettingRow]
    resources: list[ResourceRow]
    modules: list[ModuleRow]
    systems: list[SystemRow]


@dataclass
class PrefabRow:
    name: str
    components: list[str]
    in_project: bool

    def spawn_command(self, position=None, overrides=None, name=None):
        return SpawnPrefab(self.name, position=position, overrides=overrides, name=name)


def world_panel(world, view_settings):
    """Report all systems in stage/order/registration order, including disabled ones.

    Reads and writes describe intent; they do not imply automatic dependencies.
    Reserved and non-JSON resources are displayed but cannot be edited here.
    """
    layers = []
    for name, layer in sorted(world.layers.items()):
        if name == "terrain" or layer.kind == "terrain":
            continue
        overlay = view_settings.overlays.get(name)
        layers.append(LayerRow(name, layer.kind, str(layer.dtype), layer.shape, layer.min, layer.max,
                               layer.decay_rate, layer.diffusion_rate, _value(layer.color), layer.tooltip,
                               deepcopy(layer.props), overlay is not None and overlay.visible))
    terrains = [TerrainRow(t.name, t.id, t.move_cost, t.passable, _value(t.color), deepcopy(t.props))
                for t in sorted(world.terrains.by_name.values(), key=lambda t: t.id)]
    settings = []
    for field in dc.fields(world.settings):
        value = getattr(world.settings, field.name)
        if field.name == "extra":
            settings.extend(WorldSettingRow("extra." + key, _value(item), type(item).__name__)
                            for key, item in sorted(value.items()))
        else:
            settings.append(WorldSettingRow(field.name, _value(value), type(value).__name__, field.name in ("width", "height")))
    resources = []
    for key, value in sorted(world.resources.items()):
        readonly = key in {"rng", "settings", "time", "tick", "dt"}
        try:
            json.dumps(value, allow_nan=False)
            display = _value(value)
        except (TypeError, ValueError, RecursionError):
            readonly, display = True, repr(value)
        resources.append(ResourceRow(key, display, readonly))
    modules = [ModuleRow(m.name, m.enabled, m.builtin, m.description, deepcopy(m.options)) for m in world.modules.values()]
    systems = [SystemRow(s.name, s.stage, s.order, s.module, s.enabled, s.every, s.reads, s.writes, s.doc, index)
               for index, s in enumerate(world.scheduler.ordered())]
    return WorldPanel(world.width, world.height, world.tick, layers, terrains, settings, resources, modules, systems)


def prefab_panel(world, project_prefabs=()):
    project_names = set(project_prefabs)
    return [PrefabRow(name, sorted(spec), name in project_names) for name, spec in sorted(world.prefabs.items())]
