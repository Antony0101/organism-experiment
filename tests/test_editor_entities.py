"""Exact lifecycle roundtrips for undoable entity edits."""

from copy import deepcopy

import pytest

from simworld import Brain, Position, SimWorldError, World
from simworld.ecs import EntityAllocator
from simworld.editor.commands import CommandStack
from tests.editor_helpers import build_demo, roundtrip, state


@pytest.mark.parametrize("components", [
    (), [Position(1, 2)], {"Position": {"x": 1, "y": 2}},
    {Position: {"x": 1}, Brain: {"params": {"step": 2}}},
])
def test_create_roundtrips_instances_mappings_and_empty_entities(components):
    from simworld.editor.commands import CreateEntity

    roundtrip(build_demo(), CreateEntity(components, name="created"))


@pytest.mark.parametrize("recycle", [False, True])
def test_create_undo_restores_allocator_and_next_spawn_id(recycle):
    from simworld.editor.commands import CreateEntity

    w = World()
    if recycle:
        entities = [w.spawn() for _ in range(3)]
        w.despawn(entities[0])
        w.despawn(entities[2])
    expected = EntityAllocator.from_dict(w._alloc.to_dict()).alloc()
    before, stack, cmd = state(w), CommandStack(), CreateEntity([Position(2, 3)], name="new")
    stack.execute(w, cmd)
    assert cmd.entity == expected and w.entity("new") == expected
    assert w.nearby((2, 3), 0) == [expected]
    after = state(w)
    stack.undo(w)
    assert state(w) == before and not w.nearby((2, 3), 0)
    stack.redo(w)
    assert cmd.entity == expected and state(w) == after
    stack.undo(w)
    assert state(w) == before and w.spawn() == expected


@pytest.mark.parametrize("mapping", [False, True])
def test_create_copies_templates_at_construction_and_each_do(mapping):
    from simworld.editor.commands import CreateEntity

    brain = Brain("random_walk", {"step": 2, "notes": [1]})
    spec = {"Brain": {"params": deepcopy(brain.params)}} if mapping else [brain]
    cmd, w, stack = CreateEntity(spec), World(), CommandStack()
    if mapping:
        spec["Brain"]["params"]["notes"].append(9)
    else:
        brain.params["notes"].append(9)
    stack.execute(w, cmd)
    instance = w.get(cmd.entity, Brain)
    assert instance.params["notes"] == [1] and instance is not brain
    first = state(w)
    instance.params["notes"].append(8)
    stack.undo(w)
    stack.redo(w)
    assert state(w) == first and w.get(cmd.entity, Brain) is not instance


@pytest.mark.parametrize("components,name", [
    ([("Position", {"x": 1})], None), ([Position(), Position()], None),
    ({"Position": {"typo": 1}}, None), ({"MissingEditorComponent": {}}, None),
    ([Position(float("nan"), 0)], None), ([Position(float("inf"), 0)], None),
    ([Position(None, 0)], None), ((), "occupied"), ((), 123),
])
def test_create_failures_leave_full_state_history_and_spatial_index_unchanged(components, name):
    from simworld.editor.commands import CreateEntity

    w, stack = build_demo(), CommandStack()
    w.set_name(w.entities()[0], "occupied")
    before, nearby, token = state(w), w.nearby((5, 5), 20), stack.token
    with pytest.raises((SimWorldError, TypeError, ValueError)):
        stack.execute(w, CreateEntity(components, name=name))
    assert state(w) == before and stack.token == token and len(stack) == 0
    assert w.nearby((5, 5), 20) == nearby


@pytest.mark.parametrize("empty", [False, True])
def test_delete_roundtrips_named_and_empty_entities(empty):
    from simworld.editor.commands import DeleteEntity

    w = build_demo()
    entity = w.spawn(name="") if empty else w.entities()[2]
    roundtrip(w, DeleteEntity(entity))


def test_delete_restores_individual_store_positions_instances_name_and_spatial_queries():
    from simworld.components import Parent
    from simworld.editor.commands import DeleteEntity

    w = build_demo()
    entity = w.entities()[2]
    w.set_name(entity, "middle")
    for name in ("Appearance", "Energy"):
        entries = list(w._stores[name].items())
        entries = list(reversed(entries)) if name == "Appearance" else entries[2:] + entries[:2]
        for e, comp in entries:
            w.remove(e, name)
            w.add(e, comp)
    child = w.spawn(Parent(entity))
    refs = {name: (store, store[entity]) for name, store in w._stores.items() if entity in store}
    before, nearby = state(w), w.nearby((5, 3), 20, distances=True)
    stack, cmd = CommandStack(), DeleteEntity(entity)
    stack.execute(w, cmd)
    after = state(w)
    assert not w.is_alive(entity) and entity not in w.spatial._where
    assert w.get(child, Parent).entity == entity  # bare DeleteEntity leaves children alone
    for _ in range(2):
        stack.undo(w)
        assert state(w) == before and w.entity("middle") == entity
        assert w.nearby((5, 3), 20, distances=True) == nearby
        for name, (store, instance) in refs.items():
            assert w._stores[name] is store and w.get(entity, name) is instance
        stack.redo(w)
        assert state(w) == after
    stack.undo(w)
    assert state(w) == before


def test_create_delete_sequence_roundtrips_free_list_and_allocator():
    from simworld.editor.commands import CreateEntity, DeleteEntity

    w, stack = build_demo(), CommandStack()
    before = state(w)
    creates = [CreateEntity([Position(i, i)], name=f"created-{i}") for i in range(2)]
    for cmd in creates:
        stack.execute(w, cmd)
    for cmd in creates:
        stack.execute(w, DeleteEntity(cmd.entity))
    after = state(w)
    for _ in range(4):
        stack.undo(w)
    assert state(w) == before
    for _ in range(4):
        stack.redo(w)
    assert state(w) == after


@pytest.mark.parametrize("entity", [0, -1, True, 42, 1 << 50])
def test_delete_invalid_ids_do_not_change_state_or_history(entity):
    from simworld import StaleEntityError
    from simworld.editor.commands import DeleteEntity

    w, stack = build_demo(), CommandStack()
    before, token = state(w), stack.token
    with pytest.raises(StaleEntityError):
        stack.execute(w, DeleteEntity(entity))
    assert state(w) == before and stack.token == token


def test_delete_rejects_a_position_that_cannot_be_restored_before_recording_history():
    from simworld.editor.commands import DeleteEntity

    w, stack = build_demo(), CommandStack()
    entity = w.entities()[0]
    w.get(entity, Position).x = float("nan")  # invalid raw edit outside the editor
    before, spatial = state(w), dict(w.spatial._where)
    with pytest.raises(ValueError):
        stack.execute(w, DeleteEntity(entity))
    assert state(w) == before and w.spatial._where == spatial and not stack.can_undo


def test_duplicate_roundtrip_including_allocator_and_source_state():
    from simworld.editor.commands import DuplicateEntity

    w = build_demo()
    w.set_name(w.entities()[0], "critter")
    roundtrip(w, DuplicateEntity(w.entities()[0], offset=(1.5, -2)))


def test_duplicate_offsets_copies_mutable_data_parent_and_uses_unique_names():
    from simworld.components import Parent
    from simworld.editor.commands import DuplicateEntity

    w, stack = build_demo(), CommandStack()
    source = w.entities()[0]
    w.set_name(source, "critter")
    w.spawn(name="critter (2)")
    w.add(source, Parent(w.entity("landmark")))
    w.get(source, Brain).params["notes"] = [1]
    cmd = DuplicateEntity(source, (1.5, -2))
    stack.execute(w, cmd)
    assert w.name_of(cmd.entity) == "critter (3)"
    pos = w.get(cmd.entity, Position)
    assert (pos.x, pos.y) == (3.5, 1)
    assert cmd.entity in w.nearby((3.5, 1), 0)
    for name, original in w.components_of(source).items():
        assert w.get(cmd.entity, name) is not original
    assert w.get(cmd.entity, Parent).entity == w.get(source, Parent).entity
    w.get(cmd.entity, Brain).params["notes"].append(2)
    assert w.get(source, Brain).params["notes"] == [1]


@pytest.mark.parametrize("name,expected", [(None, "Entity #0"), ("", " (2)")])
def test_duplicate_unnamed_and_empty_named_entities(name, expected):
    from simworld.editor.commands import DuplicateEntity

    w = World()
    source = w.spawn(name=name)
    cmd = DuplicateEntity(source)
    CommandStack().execute(w, cmd)
    assert w.name_of(cmd.entity) == expected and w.components_of(cmd.entity) == {}


@pytest.mark.parametrize("offset", [(1,), (1, 2, 3), (True, 0), (float("nan"), 0), "1,2"])
def test_duplicate_bad_offsets_reject_before_mutation(offset):
    from simworld.editor.commands import DuplicateEntity
    from simworld.editor.errors import ValidationError

    w = build_demo()
    before = state(w)
    with pytest.raises(ValidationError):
        CommandStack().execute(w, DuplicateEntity(w.entities()[0], offset))
    assert state(w) == before


def test_duplicate_invalid_source_or_uncopyable_data_is_atomic():
    from simworld import StaleEntityError
    from simworld.editor.commands import DuplicateEntity

    class NoCopy:
        def __deepcopy__(self, memo):
            raise RuntimeError("cannot copy policy")
    w, stack = build_demo(), CommandStack()
    before = state(w)
    with pytest.raises(StaleEntityError):
        stack.execute(w, DuplicateEntity(0))
    assert state(w) == before and len(stack) == 0
    source = w.entities()[0]
    w.get(source, Brain).policy = NoCopy()
    with pytest.raises(RuntimeError, match="cannot copy"):
        stack.execute(w, DuplicateEntity(source))
    assert state(w) == before and len(stack) == 0
    w.get(source, Brain).policy = None
    w.get(source, Position).x = float("nan")
    invalid = state(w)
    with pytest.raises(ValueError):
        stack.execute(w, DuplicateEntity(source))
    assert state(w) == invalid and len(stack) == 0


@pytest.mark.parametrize("old,new", [(None, "new"), ("old", None), ("", "new"), ("old", "")])
def test_rename_roundtrip_for_names_and_removal(old, new):
    from simworld.editor.commands import RenameEntity

    w = World()
    entity = w.spawn(name=old)
    roundtrip(w, RenameEntity(entity, new))


def test_rename_merge_keeps_original_old_and_latest_new():
    from simworld.editor.commands import RenameEntity

    w, stack = build_demo(), CommandStack()
    entity = w.entity("landmark")
    before = state(w)
    stack.execute(w, RenameEntity(entity, "one"))
    first_token = stack.token
    stack.execute(w, RenameEntity(entity, "two"))
    assert len(stack) == 1 and stack.token != first_token
    after = state(w)
    stack.undo(w)
    assert state(w) == before
    stack.redo(w)
    assert state(w) == after and w.name_of(entity) == "two"
    stack.undo(w)
    assert state(w) == before


def test_rename_noops_duplicate_names_invalid_names_and_stale_ids_are_atomic():
    from simworld.editor.commands import RenameEntity

    w, stack = build_demo(), CommandStack()
    entity = w.entities()[0]
    before, token = state(w), stack.token
    stack.execute(w, RenameEntity(entity, None))
    assert state(w) == before and stack.token == token
    for target, name in [(entity, "landmark"), (entity, 123), (0, "new")]:
        with pytest.raises((SimWorldError, TypeError)):
            stack.execute(w, RenameEntity(target, name))
        assert state(w) == before and stack.token == token
