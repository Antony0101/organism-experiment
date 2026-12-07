# Headless editor command coverage

Step 141 audited the 27 public concrete command classes available at Step 140.
Editor v2 adds `PaintCells`, `TranslateEntities`, `SpawnPrefabBatch` and
`ApplyGeneratedTerrain`, `MultiSetFields`, `SetSystemStage` and `SetSystemEvery`;
the current matrix covers all 34 exported classes.
`tests/test_editor_command_audit.py` checks that its failure matrix contains every
exported concrete Command, preserves world fingerprint/store order/registry and
existing redo on failure, and verifies supported no-ops. Composite rollback is
included. The factory `delete_entity_command` is covered in hierarchy tests.

| Commands | Exact do/undo/redo evidence | Additional checks |
| --- | --- | --- |
| CreateEntity, DeleteEntity, DuplicateEntity, RenameEntity | test_editor_entities.py | Allocator/free list, names, instance identity, spatial queries, copying and rename merging |
| ReparentEntity, delete_entity_command | test_editor_hierarchy_commands.py | Parent store positions, cycles, recursive/nonrecursive branches and rollback |
| AddComponent, RemoveComponent | test_editor_components.py | Same-instance restoration, store identity/order, missing/existing components and immediate indexing |
| SetFields, SetField | test_editor_set_fields.py, test_policy_cache_contract.py | Atomic coercion, oldest-old/latest-new merging, clamping, copies, no-ops and Brain configuration/runtime-state undo |
| MultiSetFields | test_multi_fields.py, test_multi_fields_qt.py | Captured targets/base values, complete preflight, independent values, exact group undo/redo, Brain caches, hierarchy and late-failure rollback |
| TranslateEntities | test_group_translation.py | Ordered deduplication, shared bounds, gesture-origin checks, full preflight, late spatial-failure rollback, exact values/store identity/order/RNG and immediate nearby results on undo/redo |
| SpawnPrefabBatch | test_prefab_batch.py | Full position/name/template preflight, bounded count, snap-once spacing, detached distinct instances, factory/RNG neutrality, reverse allocator rollback, late callback failure and one-entry exact undo/redo |
| ApplyGeneratedTerrain | test_apply_generated_terrain.py | Captured candidate bytes, dimensions/definition/ID/limit checks, existing Layer/data identity and metadata, unrelated-state preservation, absent-layer undo, external-edit rejection and property/path invalidation |
| PaintLayer, FillLayerRegion | test_editor_layer_commands.py | Sparse overlapping stroke merge, defaults, bounds, vector cells and exact large integers |
| PaintCells | test_rectangle_paint.py, test_line_paint.py | Strict coordinates and whole-batch failure, detached/deduplicated cells, Add once, exact sparse values/order/RNG on undo/redo, numeric/vector/terrain rules |
| DefineLayer, SetLayerProperty | test_editor_layer_commands.py | New/replaced layer data/metadata, every supported property, absent props and merged edits |
| DefineTerrain, EditTerrain | test_editor_world_commands.py | Created-layer cleanup, LUTs, props, cached paths and merged definitions |
| SetWorldSetting, SetResourceValue | test_editor_world_commands.py | RNG state, dt alias, spatial rebuild, protected keys and missing-versus-None |
| SetModuleEnabled, SetSystemEnabled, SetSystemOrder | test_editor_world_commands.py | Engine gates, no-ops, actual execution order and merged order undo |
| SetSystemStage, SetSystemEvery | test_system_schedule_commands.py | Existing stages, strict positive integer edits, actual ticks/ties, registration identity, merged exact undo, no-ops/invalids preserving Redo, legacy source frequencies and Stop restoration |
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

`test_policy_cache_contract.py` checks decisions after Brain configuration edits,
detached stateful-policy undo/redo, merged edits and repeated Play/Stop. Changed
kind/params invalidate a stale policy; equal configuration and unrelated edits
preserve it. Fingerprints omit policy caches, so behavior checks are necessary.

Intentional limits remain: snapshots retain uncopyable resources by reference,
deep-copy supported component caches and reject an uncopyable policy before
Preview starts. They assume code/module options/schedule definitions stay
unchanged during play. Opaque address-based repr values are diagnostic fingerprints.
The bounded-history token length caveat remains documented in the developer guide.

This audit covers commands. Separate scene/session and native workflow suites
verify their integration with saving, dialogs and physical editor input.
