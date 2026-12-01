import json

import pytest

from simworld.editor.errors import SchemaError


@pytest.mark.parametrize("kind,value", [("float", 1.5), ("int", 2), ("bool", True), ("str", "hi"), ("vec2", [1, 2]), ("color", [10, 20, 30]), ("entity", 4294967297), ("choice", "b")])
def test_schema_all_eight_types_json_roundtrip_and_lookup(kind, value):
    from simworld.editor.schema import ComponentSchema, FieldSchema
    field = FieldSchema("value", kind, value, choices=["a", "b"] if kind == "choice" else [])
    schema = ComponentSchema("UserData", [field], category="test", doc="Example")
    loaded = ComponentSchema.from_json(schema.to_json())
    assert loaded.same_definition(schema) and loaded.field("value") == field
    assert loaded.to_dict()["format"] == "simworld-component"


@pytest.mark.parametrize("kw", [
    {"name": "_hidden"}, {"name": "class"}, {"name": "a-b"}, {"type": "dict"},
    {"type": "bool", "min": 0}, {"min": 5, "max": 1}, {"default": float("nan")},
    {"type": "int", "default": 1.5}, {"type": "choice"},
    {"type": "choice", "choices": ["a", "a"]}, {"type": "color", "default": [0, 0, 300]},
])
def test_invalid_schema_fields_are_clear_errors(kw):
    from simworld.editor.schema import FieldSchema
    with pytest.raises(SchemaError):
        FieldSchema(**{"name": "value", **kw})


def test_schema_unknown_keys_duplicate_names_and_newer_formats_reject():
    from simworld.editor.schema import ComponentSchema, FieldSchema
    for data in [{"name": "low"}, {"name": "User", "unknown": 1}, {"name": "User", "format_version": 2}, {"name": "User", "fields": [{"name": "x", "unknown": 1}]}]:
        with pytest.raises(SchemaError):
            ComponentSchema.from_dict(data)
    with pytest.raises(SchemaError):
        ComponentSchema("User", [FieldSchema("x"), FieldSchema("x")])
    assert FieldSchema("x", min=2).default == 2


def test_schema_store_builds_slotted_reflected_classes_and_tracks_versions(clean_components):
    from simworld.editor.schema import ComponentSchema, FieldSchema, SCHEMA_MODULE, SchemaStore
    from simworld.registry import COMPONENTS, component_from_dict
    store = SchemaStore()
    first = store.define(ComponentSchema("UserData", [FieldSchema("point", "vec2")]))
    cls = COMPONENTS.get("UserData").cls
    assert cls.__module__ == SCHEMA_MODULE and not hasattr(cls(), "__dict__")
    assert component_from_dict("UserData", {"point": [1, 2]}).point == (1, 2)
    assert store.define(ComponentSchema("UserData", [FieldSchema("point", "vec2")])).version == first.version
    assert store.define(ComponentSchema("UserData", [FieldSchema("point", "vec2"), FieldSchema("age", "int")])).version == first.version + 1
    with pytest.raises(SchemaError):
        store.define(ComponentSchema("Position"))


def test_schema_directory_and_list_roundtrips_cleanup_and_atomic_load(tmp_path, clean_components):
    from simworld.editor.schema import ComponentSchema, FieldSchema, SchemaStore
    from simworld.registry import COMPONENTS
    store = SchemaStore()
    store.define(ComponentSchema("UserData", [FieldSchema("value")]))
    store.define(ComponentSchema("Unused"))
    store.save_dir(tmp_path)
    assert (tmp_path / "Unused.json").exists()
    store.remove("Unused")
    store.save_dir(tmp_path)
    assert not (tmp_path / "Unused.json").exists()
    other = SchemaStore()
    other.load_dir(tmp_path)
    assert other.to_list() == store.to_list()
    registry = dict(COMPONENTS.items())
    with pytest.raises(SchemaError):
        other.load_list([ComponentSchema("ValidNew").to_dict(), {"name": "bad"}])
    assert dict(COMPONENTS.items()) == registry and "ValidNew" not in other.schemas


def test_schema_commands_migrate_defaults_valid_values_and_restore_exact_classes(clean_components):
    from simworld import World
    from simworld.editor.commands import CommandStack
    from simworld.editor.schema import ComponentSchema, DefineComponentSchema, FieldSchema, RemoveComponentSchema, SchemaStore
    from simworld.registry import COMPONENTS
    from tests.editor_helpers import roundtrip, state
    store, w = SchemaStore(), World()
    original_schema = ComponentSchema("UserData", [FieldSchema("value"), FieldSchema("removed", "str")])
    store.define(original_schema)
    info = COMPONENTS.get("UserData")
    entities = [w.spawn(info.cls(value=v)) for v in (1, 8, 3)]
    original_instances = dict(w._stores["UserData"])
    store_ref = w._stores["UserData"]
    replacement = ComponentSchema("UserData", [FieldSchema("value", max=4), FieldSchema("added", "int", 7)])
    roundtrip(w, DefineComponentSchema(store, replacement))
    assert COMPONENTS.get("UserData") is info
    assert all(w.get(e, "UserData") is c for e, c in original_instances.items())
    stack, before = CommandStack(), state(w)
    stack.execute(w, DefineComponentSchema(store, replacement))
    assert [w.get(e, "UserData").value for e in entities] == [1, 0, 3]
    assert all(w.get(e, "UserData").added == 7 for e in entities)
    stack.undo(w)
    assert state(w) == before and w._stores["UserData"] is store_ref
    roundtrip(w, RemoveComponentSchema(store, "UserData"))
    assert COMPONENTS.get("UserData") is info and store.to_list() == [original_schema.to_dict()]


def test_new_schema_command_and_python_owned_failure_are_atomic(clean_components):
    from simworld import World
    from simworld.editor.commands import CommandStack
    from simworld.editor.schema import ComponentSchema, DefineComponentSchema, SchemaStore
    from simworld.registry import COMPONENTS
    store, w, stack = SchemaStore(), World(), CommandStack()
    registry = dict(COMPONENTS.items())
    cmd = DefineComponentSchema(store, ComponentSchema("NewData"))
    stack.execute(w, cmd)
    assert "NewData" in store.schemas
    stack.undo(w)
    assert dict(COMPONENTS.items()) == registry and not store.schemas
    stack.redo(w)
    assert store.schemas["NewData"].version == 1 and COMPONENTS.get("NewData").cls.__module__ == "simworld_user_components"
    stack.undo(w)
    assert dict(COMPONENTS.items()) == registry and not store.schemas
    with pytest.raises(SchemaError):
        stack.execute(w, DefineComponentSchema(store, ComponentSchema("Position")))
    assert dict(COMPONENTS.items()) == registry and not store.schemas


def test_schema_version_only_change_has_explicit_registry_store_redo_coverage(clean_components):
    from simworld import World
    from simworld.editor.commands import CommandStack
    from simworld.editor.schema import ComponentSchema, DefineComponentSchema, SchemaStore
    from simworld.registry import COMPONENTS
    store, world, stack = SchemaStore(), World(), CommandStack()
    store.define(ComponentSchema("Versioned", doc="old"))
    old_info, old_list = COMPONENTS.get("Versioned"), store.to_list()
    stack.execute(world, DefineComponentSchema(store, ComponentSchema("Versioned", doc="new")))
    new_list = store.to_list()
    assert store.schemas["Versioned"].version == 2
    for _ in range(2):
        stack.undo(world)
        assert store.to_list() == old_list and COMPONENTS.get("Versioned") is old_info
        stack.redo(world)
        assert store.to_list() == new_list
