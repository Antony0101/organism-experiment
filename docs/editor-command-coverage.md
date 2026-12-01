# Headless editor command coverage

Step 141 audits the 27 public concrete command classes available at Step 140.
`tests/test_editor_command_audit.py` checks that its failure matrix contains every
exported concrete Command, preserves world fingerprint/store order/registry and
existing redo on failure, and verifies supported no-ops. Composite rollback is
included. The factory `delete_entity_command` is covered in hierarchy tests.

| Commands | Exact do/undo/redo evidence | Additional checks |
| --- | --- | --- |
| CreateEntity, DeleteEntity, DuplicateEntity, RenameEntity | test_editor_entities.py | Allocator/free list, names, instance identity, spatial queries, copying and rename merging |
| ReparentEntity, delete_entity_command | test_editor_hierarchy_commands.py | Parent store positions, cycles, recursive/nonrecursive branches and rollback |
| AddComponent, RemoveComponent | test_editor_components.py | Same-instance restoration, store identity/order, missing/existing components and immediate indexing |
| SetFields, SetField | test_editor_set_fields.py | Atomic coercion, oldest-old/latest-new merging, clamping, copies and no-ops |
| PaintLayer, FillLayerRegion | test_editor_layer_commands.py | Sparse overlapping stroke merge, defaults, bounds, vector cells and exact large integers |
| DefineLayer, SetLayerProperty | test_editor_layer_commands.py | New/replaced layer data/metadata, every supported property, absent props and merged edits |
| DefineTerrain, EditTerrain | test_editor_world_commands.py | Created-layer cleanup, LUTs, props, cached paths and merged definitions |
| SetWorldSetting, SetResourceValue | test_editor_world_commands.py | RNG state, dt alias, spatial rebuild, protected keys and missing-versus-None |
| SetModuleEnabled, SetSystemEnabled, SetSystemOrder | test_editor_world_commands.py | Engine gates, no-ops, actual execution order and merged order undo |
| DefinePrefab, DefinePrefabFromEntity, DeletePrefab, SpawnPrefab | test_editor_prefabs.py | Parent omission, replacement, validation, positioned overrides and allocator restoration |
| DefineComponentSchema, RemoveComponentSchema | test_editor_schema.py | Original class/ComponentInfo/instance/order restoration, migration defaults and explicit registry/schema-only redo |
| Composite | test_editor_commands.py | Exact transactions, partial rollback, nested failure and compatible child merging |

Snapshot tests in `test_editor_snapshots.py` verify repeated in-place restoration,
held layer/array/store identities, terrain maps/caches, settings/resources/RNG,
queues/counters and simulation-created data removal. Review regressions preserve
retained RNG references and shared structured resource aliases, reject descriptor
setters before assignment, invalidate named terrain layers and reject nonnormalized
Unicode schema identifiers. `test_world_position_atomicity.py` covers public and
deferred lifecycle Position validation before mutation.

Intentional limits remain: editing Brain.kind/params does not rebuild its cached
policy; snapshots retain uncopyable resources by reference, copy component caches
as captured, and assume code/module options/schedule definitions stay unchanged
during play. Opaque address-based repr values are diagnostic fingerprints.
The bounded-history token length caveat remains documented in the developer guide.

This audit does not claim GUI or scene/session workflow coverage. Those APIs
are introduced in later plan steps.
