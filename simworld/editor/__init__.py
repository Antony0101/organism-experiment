"""Headless editing API; importing this package needs no graphics libraries."""

from .errors import EditorError, ValidationError, EditorModeError, SceneError, ProjectError, SchemaError
from .fields import WIDGET_KINDS, normalize_type, register_field_widget, widget_kind, field_choices, coerce_value
from .state import world_fingerprint, store_order, WorldSnapshot
from .hierarchy import (TreeNode, display_name, parent_of, parent_map, children_map, children_of,
                        ancestors, descendants, would_cycle, roots, build_tree, flatten_tree, unique_name)
from .commands import (Command, Composite, CommandStack, CreateEntity, DeleteEntity, DuplicateEntity,
                       RenameEntity, ReparentEntity, delete_entity_command, AddComponent, RemoveComponent,
                       SetFields, SetField)
from .commands_world import (Brush, brush_cells, PaintLayer, PaintCells, FillLayerRegion, DefineLayer, SetLayerProperty,
                             DefineTerrain, EditTerrain, SetWorldSetting, SetResourceValue, SetModuleEnabled,
                             SetSystemEnabled, SetSystemOrder, SetSystemStage, SetSystemEvery, DefinePrefab, DefinePrefabFromEntity,
                             DeletePrefab, SpawnPrefab)
from .commands_authoring import TranslateEntities, SpawnPrefabBatch, ApplyGeneratedTerrain, translation_preview
from .commands_inspector import MultiSetFields
from .schema import (SCHEMA_FORMAT, SCHEMA_FORMAT_VERSION, SCHEMA_MODULE, FIELD_TYPES,
                     FieldSchema, ComponentSchema, SchemaStore, DefineComponentSchema, RemoveComponentSchema)
from .log import LEVELS, LogEntry, LogModel
from .viewport import MIN_ZOOM, MAX_ZOOM, Camera, ViewportSettings, Overlay, ramp_lut, Viewport
from .inspector import (FieldWidget, ComponentPanel, EntityInspector, inspect_entity, entity_choices,
                        LayerRow, TerrainRow, WorldSettingRow, ResourceRow, ModuleRow, SystemRow,
                        WorldPanel, PrefabRow, world_panel, prefab_panel)
from .session import EDIT, PLAY, PAUSED, SPEEDS, STEPS_PER_SECOND, MAX_STEPS_PER_ADVANCE, TOOLS, EditorSession

__all__ = [
    "EditorError", "ValidationError", "EditorModeError", "SceneError", "ProjectError", "SchemaError",
    "WIDGET_KINDS", "normalize_type", "register_field_widget", "widget_kind", "field_choices", "coerce_value",
    "world_fingerprint", "store_order", "WorldSnapshot",
    "TreeNode", "display_name", "parent_of", "parent_map", "children_map", "children_of", "ancestors",
    "descendants", "would_cycle", "roots", "build_tree", "flatten_tree", "unique_name",
    "Command", "Composite", "CommandStack", "TranslateEntities", "SpawnPrefabBatch", "ApplyGeneratedTerrain", "translation_preview", "CreateEntity", "DeleteEntity", "DuplicateEntity", "RenameEntity",
    "ReparentEntity", "delete_entity_command", "AddComponent", "RemoveComponent", "SetFields", "SetField", "MultiSetFields",
    "Brush", "brush_cells", "PaintLayer", "PaintCells", "FillLayerRegion", "DefineLayer", "SetLayerProperty", "DefineTerrain",
    "EditTerrain", "SetWorldSetting", "SetResourceValue", "SetModuleEnabled", "SetSystemEnabled", "SetSystemOrder", "SetSystemStage", "SetSystemEvery",
    "DefinePrefab", "DefinePrefabFromEntity", "DeletePrefab", "SpawnPrefab",
    "SCHEMA_FORMAT", "SCHEMA_FORMAT_VERSION", "SCHEMA_MODULE", "FIELD_TYPES", "FieldSchema", "ComponentSchema",
    "SchemaStore", "DefineComponentSchema", "RemoveComponentSchema", "LEVELS", "LogEntry", "LogModel",
    "MIN_ZOOM", "MAX_ZOOM", "Camera", "ViewportSettings", "Overlay", "ramp_lut", "Viewport",
    "FieldWidget", "ComponentPanel", "EntityInspector", "inspect_entity", "entity_choices",
    "LayerRow", "TerrainRow", "WorldSettingRow", "ResourceRow", "ModuleRow", "SystemRow",
    "WorldPanel", "PrefabRow", "world_panel", "prefab_panel",
    "EDIT", "PLAY", "PAUSED", "SPEEDS", "STEPS_PER_SECOND", "MAX_STEPS_PER_ADVANCE", "TOOLS", "EditorSession",
]
