"""Undoable component membership edits preserve instances, order and spatial queries."""

from copy import deepcopy

import pytest

from simworld import Appearance, Brain, MissingComponentError, Position, SimWorldError, StaleEntityError, World
from simworld.editor.commands import AddComponent, CommandStack, RemoveComponent, RenameEntity
from simworld.editor.errors import EditorError
from tests.editor_helpers import build_demo, roundtrip, state


@pytest.mark.parametrize("spec,values", [
    ("Appearance", None), (Appearance, {"size": 3, "color": [10, 20, 30]}),
    (Appearance(size=4), None), (Position, {"x": 2.5, "y": 3}),
])
def test_add_roundtrips_name_class_instance_and_field_mapping(spec, values):
    w = build_demo()
    entity = w.spawn(name="bare")
    roundtrip(w, AddComponent(entity, spec, values))


@pytest.mark.parametrize("existing_store", ["absent", "empty", "populated"])
def test_add_appends_without_replacing_the_store_and_undo_keeps_entity_alive(existing_store):
    w, stack = World(), CommandStack()
    entity = w.spawn(name="bare")
    if existing_store != "absent":
        other = w.spawn(Appearance())
        if existing_store == "empty":
            w.remove(other, Appearance)
    store = w._stores.get("Appearance")
    keys = list(store) if store is not None else []
    before = state(w)
    stack.execute(w, AddComponent(entity, Appearance(size=2)))
    attached_store = w._stores["Appearance"]
    assert list(attached_store) == [*keys, entity]
    assert store is None or attached_store is store
    stack.undo(w)
    assert state(w) == before and w.is_alive(entity) and w.name_of(entity) == "bare"
    assert w._stores["Appearance"] is attached_store
    stack.redo(w)
    assert list(attached_store) == [*keys, entity]


@pytest.mark.parametrize("mapping", [False, True])
def test_add_detaches_mutable_input_and_builds_a_fresh_instance_each_do(mapping):
    w, stack = World(), CommandStack()
    entity = w.spawn()
    brain = Brain("random_walk", {"notes": [1]})
    values = {"params": deepcopy(brain.params)}
    cmd = AddComponent(entity, Brain, values) if mapping else AddComponent(entity, brain)
    brain.params["notes"].append(9)
    values["params"]["notes"].append(9)
    stack.execute(w, cmd)
    instance = w.get(entity, Brain)
    assert instance.params["notes"] == [1] and instance is not brain
    after = state(w)
    instance.params["notes"].append(8)
    stack.undo(w)
    stack.redo(w)
    assert state(w) == after and w.get(entity, Brain) is not instance


@pytest.mark.parametrize("spec", ["Appearance", Appearance, Appearance()])
def test_remove_roundtrips_component_names_classes_and_instances(spec):
    w = build_demo()
    roundtrip(w, RemoveComponent(w.entities()[2], spec))


@pytest.mark.parametrize("name", ["Appearance", "Position", "Brain"])
def test_remove_restores_original_middle_instance_dict_and_store_ordinal(name):
    w, stack = build_demo(), CommandStack()
    entity = w.entities()[2]
    # Give this store an order distinct from allocator order and other stores.
    store = w._stores[name]
    items = list(store.items())
    store.clear()
    store.update(reversed(items))
    original = w.get(entity, name)
    before, nearby = state(w), w.nearby((6, 3), 20, distances=True)
    stack.execute(w, RemoveComponent(entity, name))
    after = state(w)
    assert not w.has(entity, name) and w.is_alive(entity)
    if name == "Position":
        assert entity not in w.spatial._where and entity not in w.nearby((6, 3), 20)
    for _ in range(2):
        stack.undo(w)
        assert state(w) == before and w.get(entity, name) is original
        assert w._stores[name] is store
        assert w.nearby((6, 3), 20, distances=True) == nearby
        stack.redo(w)
        assert state(w) == after
    stack.undo(w)
    assert state(w) == before


def test_add_position_updates_spatial_queries_immediately_on_do_undo_and_redo():
    w, stack = World(20, 10, cell_size=1), CommandStack()
    entity = w.spawn(Appearance())
    before = state(w)
    stack.execute(w, AddComponent(entity, Position(4.5, 2)))
    assert w.nearby((4.5, 2), 0) == [entity] and entity in w.spatial._where
    stack.undo(w)
    assert state(w) == before and w.nearby((4.5, 2), 0) == []
    assert entity not in w.spatial._where
    stack.redo(w)
    assert w.nearby((4.5, 2), 0) == [entity]


def test_remove_only_component_keeps_empty_store_and_restores_the_same_instance():
    w, stack = World(), CommandStack()
    entity = w.spawn(Appearance())
    store, original, before = w._stores["Appearance"], w.get(entity, Appearance), state(w)
    stack.execute(w, RemoveComponent(entity, Appearance))
    assert store == {} and w.components_of(entity) == {} and w.is_alive(entity)
    stack.undo(w)
    assert state(w) == before and w._stores["Appearance"] is store
    assert w.get(entity, Appearance) is original


def assert_rejected_without_changes(w, stack, make_command, error):
    before, nearby = state(w), w.nearby((5, 5), 20, distances=True)
    stores = {name: (store, list(store.items())) for name, store in w._stores.items()}
    history = (stack.token, stack.revision, stack.can_undo, stack.can_redo, stack.redo_label)
    spatial = deepcopy((w.spatial._where, w.spatial._cells))
    with pytest.raises(error):
        stack.execute(w, make_command())
    assert state(w) == before and w.nearby((5, 5), 20, distances=True) == nearby
    assert (w.spatial._where, w.spatial._cells) == spatial
    assert set(w._stores) == set(stores)
    for name, (store, items) in stores.items():
        assert w._stores[name] is store and list(store.items()) == items
        assert all(store[entity] is comp for entity, comp in items)
    assert (stack.token, stack.revision, stack.can_undo, stack.can_redo, stack.redo_label) == history


def test_already_present_and_missing_errors_preserve_existing_redo_and_instances():
    w, stack = build_demo(), CommandStack()
    entity = w.entities()[0]
    bare = w.spawn()
    stack.execute(w, RenameEntity(entity, "temporary"))
    stack.undo(w)
    assert_rejected_without_changes(w, stack, lambda: AddComponent(entity, Position(9, 9)), EditorError)
    assert_rejected_without_changes(w, stack, lambda: RemoveComponent(bare, Position), MissingComponentError)
    stack.redo(w)
    assert w.name_of(entity) == "temporary"


@pytest.mark.parametrize("entity", [0, -1, True, 42, 1 << 50, "entity"])
@pytest.mark.parametrize("command", [AddComponent, RemoveComponent])
def test_stale_and_invalid_ids_are_atomic(entity, command):
    w, stack = build_demo(), CommandStack()
    assert_rejected_without_changes(w, stack, lambda: command(entity, Appearance), StaleEntityError)


@pytest.mark.parametrize("command", [AddComponent, RemoveComponent])
def test_despawned_target_is_rejected_even_if_its_slot_is_reused(command):
    w, stack = build_demo(), CommandStack()
    entity = w.spawn(Appearance())
    w.despawn(entity)
    w.spawn(Appearance())
    assert_rejected_without_changes(w, stack, lambda: command(entity, Appearance), StaleEntityError)


@pytest.mark.parametrize("spec,values", [
    ("NotRegisteredEditorComponent", None), (object(), None),
    ("Appearance", {"unknown": 2}), (Appearance, []), (Appearance(), {}),
])
def test_invalid_add_specs_and_values_are_rejected_without_changes(spec, values):
    w, stack = build_demo(), CommandStack()
    entity = w.spawn()
    assert_rejected_without_changes(w, stack, lambda: AddComponent(entity, spec, values), SimWorldError)


@pytest.mark.parametrize("spec", ["NotRegisteredEditorComponent", object()])
def test_invalid_remove_specs_are_rejected_without_changes(spec):
    w, stack = build_demo(), CommandStack()
    assert_rejected_without_changes(w, stack, lambda: RemoveComponent(w.entities()[0], spec), SimWorldError)


@pytest.mark.parametrize("x", [float("nan"), float("inf"), None])
@pytest.mark.parametrize("existing_store", [False, True])
def test_invalid_added_position_cannot_partially_attach_or_enter_history(x, existing_store):
    w, stack = build_demo() if existing_store else World(), CommandStack()
    entity = w.spawn()
    assert_rejected_without_changes(w, stack, lambda: AddComponent(entity, Position(x, 2)), (TypeError, ValueError))


def test_remove_rejects_an_invalid_raw_position_before_losing_undoability():
    w, stack = build_demo(), CommandStack()
    entity = w.entities()[0]
    w.get(entity, Position).x = float("nan")
    assert_rejected_without_changes(w, stack, lambda: RemoveComponent(entity, Position), ValueError)


def test_component_transaction_rolls_back_prior_removal_when_add_fails():
    w, stack = build_demo(), CommandStack()
    entity = w.entities()[2]
    before, original = state(w), w.get(entity, Position)
    with pytest.raises(EditorError):
        with stack.transaction(w, "Change components"):
            stack.execute(w, RemoveComponent(entity, Position))
            stack.execute(w, AddComponent(entity, Appearance()))
    assert state(w) == before and w.get(entity, Position) is original and not stack.can_undo
    assert entity in w.nearby((original.x, original.y), 0)


def test_remove_then_add_same_type_is_one_exact_transaction_with_original_identity_on_undo():
    w, stack = build_demo(), CommandStack()
    entity = w.entities()[2]
    before, original = state(w), w.get(entity, Position)
    with stack.transaction(w, "Replace position"):
        stack.execute(w, RemoveComponent(entity, Position))
        stack.execute(w, AddComponent(entity, Position(15, 15)))
    after = state(w)
    assert len(stack) == 1 and w.nearby((15, 15), 0) == [entity]
    for _ in range(2):
        stack.undo(w)
        assert state(w) == before and w.get(entity, Position) is original
        stack.redo(w)
        assert state(w) == after and w.nearby((15, 15), 0) == [entity]
