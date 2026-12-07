"""Migration previews describe the same bounded, atomic scene edit as commands."""
from copy import deepcopy

import pytest

from simworld import Appearance, World
from simworld.editor import EditorSession
from simworld.editor.commands import CommandStack, RenameEntity
from simworld.editor.desktop_model import schema_preflight
from simworld.editor.errors import SchemaError, ValidationError
from simworld.editor.schema import (ComponentSchema, DefineComponentSchema, FieldSchema,
                                   RemoveComponentSchema, SchemaStore)
from simworld.editor.schema_migration import plan_schema_migration, prepare_schema_migration
from simworld.registry import COMPONENTS
from tests.editor_helpers import state


def ordered(value):
    if isinstance(value, dict):
        return [(key, ordered(item)) for key, item in value.items()]
    if isinstance(value, (tuple, list)):
        return type(value).__name__, [ordered(item) for item in value]
    return value


def snapshot(session):
    world, history = session.world, session.history
    return (state(world), list(COMPONENTS.items()), list(session.schemas.schemas.items()),
            {name: list(store.items()) for name, store in world._stores.items() if store},
            ordered(deepcopy(world._prefabs)), history.token, history.revision,
            history.can_undo, history.can_redo, history.redo_label)


def fixture():
    store, world = SchemaStore(), World()
    store.define(ComponentSchema("MigrationBefore"))
    store.define(ComponentSchema("MigrationData", [FieldSchema("value", default=3),
                                                   FieldSchema("removed", "str", "old")]))
    store.define(ComponentSchema("MigrationAfter"))
    cls = COMPONENTS.get("MigrationData").cls
    entities = [world.spawn(cls(value=value), name=f"item-{index}") for index, value in enumerate((8, 2, 4))]
    live = world._stores["MigrationData"]
    items = list(live.items())
    live.clear()
    live.update(reversed(items))
    world.define_prefab("before", {"Appearance": {}})
    world.define_prefab("explicit", {"Appearance": {"size": 2},
                                      "MigrationData": {"removed": "prefab", "value": 9}})
    world.define_prefab("implicit", {"MigrationData": {}})
    world.define_prefab("after", {"Appearance": {"size": 4}})
    session = EditorSession(world)
    session.schemas = store
    return session, entities


def replacement():
    return ComponentSchema("MigrationData", [FieldSchema("value", default=1, max=5),
                                              FieldSchema("added", "int", 7)])


def test_preview_exhaustively_shows_loss_defaults_partial_prefabs_without_publication(clean_components):
    session, entities = fixture()
    before = snapshot(session)
    plan = plan_schema_migration(session, replacement())
    assert plan.supported and plan.entity_ids == tuple(reversed(entities))
    assert plan.prefab_names == ("explicit", "implicit") and plan.project_prefab_names == ()
    assert plan.added_fields == ("added",) and plan.removed_fields == ("removed",)
    assert plan.changed_fields == ("value",)
    changes = {usage.identifier: usage for usage in plan.entity_changes}
    assert changes[entities[0]].after == {"value": 1., "added": 7}
    assert any("replaced with default" in change.reason for change in changes[entities[0]].changes)
    explicit, implicit = plan.prefab_changes
    assert explicit.before == {"removed": "prefab", "value": 9}
    assert explicit.after == {"value": 1.}
    assert implicit.before == implicit.after == {}
    assert implicit.effective_before == {"value": 3., "removed": "old"}
    assert implicit.effective_after == {"value": 1., "added": 7}
    description = plan.describe()
    for text in ("Added fields: added", "Removed fields: removed", "replaced with default",
                 "Scene prefab explicit", "Scene prefab implicit", "Omitted fields", '"added": 7'):
        assert text in description
    assert snapshot(session) == before
    assert schema_preflight(session, replacement()) == 3
    assert snapshot(session) == before


@pytest.mark.parametrize("deletion", [False, True])
def test_commands_restore_exact_old_and_new_classes_instances_and_all_mapping_order(clean_components, deletion):
    session, entities = fixture()
    world, store, stack = session.world, session.schemas, CommandStack()
    registry, schemas, prefab_map, live = COMPONENTS._items, store.schemas, world._prefabs, world._stores["MigrationData"]
    before_info = COMPONENTS.get("MigrationData")
    before_instances, before_prefabs = dict(live), ordered(deepcopy(world._prefabs))
    before_registry, before_schemas, before = list(registry.items()), list(schemas.items()), state(world)
    command = RemoveComponentSchema(store, "MigrationData") if deletion else DefineComponentSchema(store, replacement())
    stack.execute(world, command)
    after, after_prefabs = state(world), ordered(deepcopy(world._prefabs))
    after_info, after_instances = COMPONENTS._items.get("MigrationData"), dict(live)
    after_registry, after_schemas = list(registry.items()), list(schemas.items())
    assert list(world._prefabs) == ["before", "explicit", "implicit", "after"]
    assert list(world._prefabs["explicit"]) == (["Appearance"] if deletion else ["Appearance", "MigrationData"])
    assert world._prefabs["implicit"] == ({} if deletion else {"MigrationData": {}})
    if not deletion:
        assert world.get(entities[0], "MigrationData").value == 1.
        assert world.get(entities[1], "MigrationData").value == 2.
        assert list(world._prefabs["explicit"]["MigrationData"]) == ["value"]
        spawned = world._prefab_components("implicit", {})[0]
        assert spawned.value == 1. and spawned.added == 7
    for _ in range(3):
        stack.undo(world)
        assert state(world) == before and ordered(world._prefabs) == before_prefabs
        assert list(registry.items()) == before_registry and list(schemas.items()) == before_schemas
        assert COMPONENTS.get("MigrationData") is before_info
        assert list(live) == list(before_instances)
        assert all(live[entity] is instance for entity, instance in before_instances.items())
        stack.redo(world)
        assert state(world) == after and ordered(world._prefabs) == after_prefabs
        assert list(registry.items()) == after_registry and list(schemas.items()) == after_schemas
        assert COMPONENTS._items.get("MigrationData") is after_info
        assert list(live) == list(after_instances)
        assert all(live[entity] is instance for entity, instance in after_instances.items())
        assert COMPONENTS._items is registry and store.schemas is schemas
        assert world._prefabs is prefab_map and world._stores["MigrationData"] is live


@pytest.mark.parametrize("deletion", [False, True])
def test_persisted_project_usages_including_shadowed_names_reject_session_before_mutation(tmp_path, clean_components, deletion):
    from simworld.editor.project import ProjectManager
    session, _ = fixture()
    session.project = ProjectManager.create(tmp_path / "project")
    session.project.save_prefab("disk-only", {"MigrationData": {"value": 2}})
    session.project.save_prefab("before", {"MigrationData": {}})  # Scene shadows this disk usage.
    paths = list(session.project.prefabs_dir.glob("*.json"))
    bytes_before = {path: path.read_bytes() for path in paths}
    before = snapshot(session)
    kwargs = {"delete": "MigrationData"} if deletion else {"schema": replacement()}
    plan = plan_schema_migration(session, **kwargs)
    assert not plan.supported and plan.project_prefab_names == ("before", "disk-only")
    assert "Persisted project prefab migration is unsupported" in plan.describe()
    with pytest.raises(ValidationError, match="Persisted project prefab"):
        schema_preflight(session, **kwargs)
    with pytest.raises(ValidationError, match="Persisted project prefab"):
        session.remove_schema("MigrationData") if deletion else session.define_schema(replacement())
    assert snapshot(session) == before
    assert {path: path.read_bytes() for path in paths} == bytes_before


@pytest.mark.parametrize("change", ["instance", "new_instance", "prefab", "new_prefab", "class", "default", "document", "disk"])
def test_review_guard_rejects_changed_usages_classes_defaults_document_and_project_files(tmp_path, clean_components, change):
    from simworld.editor.project import ProjectManager
    session, entities = fixture()
    session.project = ProjectManager.create(tmp_path / "project")
    plan = plan_schema_migration(session, replacement())
    if change == "instance":
        session.world.get(entities[0], "MigrationData").value = 4
    elif change == "new_instance":
        session.world.spawn(COMPONENTS.get("MigrationData").cls())
    elif change == "prefab":
        session.world._prefabs["implicit"]["MigrationData"]["value"] = 4
    elif change == "new_prefab":
        session.world.define_prefab("new", {"MigrationData": {}})
    elif change == "class":
        session.schemas.define(session.schemas.schemas["MigrationData"])
    elif change == "default":
        session.schemas.schemas["MigrationData"].field("value").default = 4
    elif change == "document":
        session.world = World()
    else:
        session.project.save_prefab("new-disk-usage", {"MigrationData": {}})
    before = snapshot(session)
    with pytest.raises(ValidationError, match="changed|replaced|unsupported"):
        plan.validate_current(session)
    assert snapshot(session) == before


def test_review_accepts_unchanged_inputs_and_unrelated_instance_edits(clean_components):
    session, _ = fixture()
    unrelated = session.world.spawn(Appearance())
    plan = plan_schema_migration(session, replacement())
    session.world.get(unrelated, Appearance).size = 11
    assert plan.validate_current(session) is plan


@pytest.mark.parametrize("malformation", ["stale_reference", "nonzero_default", "wrong_class", "unknown_prefab_field", "nan", "invalid_old_type"])
def test_unsupported_usages_reject_before_mutation_and_preserve_redo(clean_components, malformation):
    session, entities = fixture()
    entity = entities[0]
    session.execute(RenameEntity(entity, "temporary"))
    session.undo()
    candidate = replacement()
    if malformation == "stale_reference":
        # Establish a valid full-width reference first; invalidate its target later.
        target = session.world.spawn()
        with_reference = ComponentSchema("MigrationData", [FieldSchema("value", default=3),
                                                           FieldSchema("removed", "str", "old"),
                                                           FieldSchema("target", "entity")])
        session.schemas.define(with_reference)
        cls = COMPONENTS.get("MigrationData").cls
        for eid in session.world._stores["MigrationData"]:
            session.world._stores["MigrationData"][eid] = cls(target=target)
        session.world.despawn(target)
    elif malformation == "nonzero_default":
        candidate.fields.append(FieldSchema("target", "entity", 1 << 40))
    elif malformation == "wrong_class":
        session.schemas.define(session.schemas.schemas["MigrationData"])
    elif malformation == "unknown_prefab_field":
        session.world._prefabs["implicit"]["MigrationData"]["missing"] = 1
    elif malformation == "nan":
        session.world.get(entity, "MigrationData").value = float("nan")
    else:
        session.world.get(entity, "MigrationData").value = "malformed"
    before = snapshot(session)
    plan = plan_schema_migration(session, candidate)
    assert not plan.supported and plan.diagnostics
    with pytest.raises(ValidationError):
        session.define_schema(candidate)
    assert snapshot(session) == before
    with pytest.raises(ValidationError):
        CommandStack().execute(session.world, DefineComponentSchema(session.schemas, candidate))
    assert snapshot(session) == before


def test_malformed_project_file_blocks_complete_usage_inventory_without_writes(tmp_path, clean_components):
    from simworld.editor.project import ProjectManager
    session, _ = fixture()
    session.project = ProjectManager.create(tmp_path / "project")
    path = session.project.prefabs_dir / "broken.json"
    path.write_text('{"format":"simworld-prefab","name":"broken","components":NaN}')
    session.project.save_prefab("later-valid-usage", {"MigrationData": {}})
    payload, before = path.read_bytes(), snapshot(session)
    plan = plan_schema_migration(session, replacement())
    assert not plan.supported and "Cannot inspect all project prefab usages" in plan.describe()
    assert plan.project_prefab_names == ("later-valid-usage",)
    with pytest.raises(ValidationError):
        session.remove_schema("MigrationData")
    assert snapshot(session) == before and path.read_bytes() == payload


def test_redo_rechecks_new_persisted_usages_before_changing_class_or_history(tmp_path, clean_components):
    from simworld.editor.project import ProjectManager
    session, _ = fixture()
    session.project = ProjectManager.create(tmp_path / "project")
    session.define_schema(replacement())
    session.undo()
    session.project.save_prefab("external-usage", {"MigrationData": {}})
    before = snapshot(session)
    with pytest.raises(ValidationError, match="Persisted project prefab"):
        session.redo()
    assert snapshot(session) == before


def test_redo_cannot_overwrite_an_unrelated_external_class_replacement(clean_components):
    session, _ = fixture()
    session.define_schema(replacement())
    session.undo()
    unrelated = session.schemas.schemas["MigrationAfter"]
    session.schemas.define(unrelated)
    replacement_info = COMPONENTS.get("MigrationAfter")
    before = snapshot(session)
    with pytest.raises(ValidationError, match="changed before redo"):
        session.redo()
    assert snapshot(session) == before and COMPONENTS.get("MigrationAfter") is replacement_info


def test_python_owned_types_and_missing_deletion_are_clear_prepublication_errors(clean_components):
    session = EditorSession(World())
    before = snapshot(session)
    with pytest.raises(SchemaError, match="Python"):
        plan_schema_migration(session, ComponentSchema("Position"))
    with pytest.raises(SchemaError, match="Unknown schema"):
        plan_schema_migration(session, delete="Absent")
    assert snapshot(session) == before


def test_signature_covers_instance_and_prefab_insertion_order(clean_components):
    session, _ = fixture()
    plan = prepare_schema_migration(session.schemas, session.world, replacement())
    live = session.world._stores["MigrationData"]
    items = list(live.items())
    live.clear()
    live.update(reversed(items))
    with pytest.raises(ValidationError, match="changed"):
        plan.validate_current(session)
    plan = plan_schema_migration(session, replacement())
    spec = session.world._prefabs["explicit"]
    items = list(spec.items())
    spec.clear()
    spec.update(reversed(items))
    with pytest.raises(ValidationError, match="changed"):
        plan.validate_current(session)
