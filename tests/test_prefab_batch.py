"""Bounded prefab placement batches validate fully and undo exactly."""

from copy import deepcopy

import pytest

from simworld import Appearance, Position, World, component, prop
from simworld.editor import CommandStack, RenameEntity, SpawnPrefabBatch, ValidationError
from simworld.editor.placement_tools import prefab_batch_positions
from tests.editor_helpers import state


@pytest.fixture
def scene():
    world = World(10, 8, seed=63, cell_size=1)
    old = world.spawn(Position(1, 1), Appearance(), name="existing")
    hole = world.spawn()
    world.despawn(hole)
    world.define_prefab("marker", {"Position": {}, "Appearance": {"color": [20, 30, 40]}})
    return world, old


def test_batch_geometry_snaps_only_anchor_and_preserves_signed_fractional_spacing(scene):
    world, _ = scene
    before = state(world)
    assert prefab_batch_positions(world, (4.1, 3.9), 3, (-1.25, .125), snap=True) == (
        (4.5, 3.5), (3.25, 3.625), (2, 3.75))
    assert prefab_batch_positions(world, (4.1, 3.9), 3, (0, 0)) == ((4.1, 3.9),) * 3
    assert state(world) == before


@pytest.mark.parametrize("count", [0, 101, -1, True, 1., 2.5])
def test_batch_count_is_strict_and_bounded(scene, count):
    world, _ = scene
    with pytest.raises(ValidationError, match="integer from 1 to 100"):
        prefab_batch_positions(world, (1, 1), count)


@pytest.mark.parametrize("spacing", [(float("nan"), 0), (0, float("inf")), (True, 0), (1,), (1e308, 0)])
def test_invalid_spacing_or_overflow_rejects_entire_geometry(scene, spacing):
    world, _ = scene
    before = state(world)
    with pytest.raises(ValidationError):
        prefab_batch_positions(world, (1, 1), 3, spacing)
    assert state(world) == before


def test_snap_does_not_rescue_an_outside_anchor_or_last_position(scene):
    world, _ = scene
    before = state(world)
    for anchor, spacing in (((-.1, 1), (1, 0)), ((8.1, 1), (1, 0))):
        with pytest.raises(ValidationError):
            prefab_batch_positions(world, anchor, 3, spacing, snap=True)
    assert state(world) == before


def test_one_batch_exact_undo_redo_restores_free_list_order_names_rng_spatial_and_existing_refs(scene):
    world, old = scene
    refs = {name: (store, store[old]) for name, store in world._stores.items() if old in store}
    positions = prefab_batch_positions(world, (2.25, 3.75), 3, (1.25, .25))
    command = SpawnPrefabBatch("marker", positions, names=("a", "b", "c"))
    before, stack, rng = state(world), CommandStack(), world.rng
    stack.execute(world, command)
    assert len(stack) == 1 and stack.undo_label == "Place prefab batch"
    assert len(command.entities) == 3 and len(set(command.entities)) == 3
    assert tuple(world.name_of(e) for e in command.entities) == ("a", "b", "c")
    assert tuple((world.get(e, Position).x, world.get(e, Position).y) for e in command.entities) == positions
    for entity, point in zip(command.entities, positions):
        assert world.nearby(point, 0) == [entity]
    after, ids = state(world), command.entities
    for _ in range(2):
        stack.undo(world)
        assert state(world) == before and world.rng is rng
        stack.redo(world)
        assert state(world) == after and command.entities == ids and world.rng is rng
        assert all(world._stores[name] is store and store[old] is instance for name, (store, instance) in refs.items())


def test_overlapping_instances_and_input_copies_are_independent(scene):
    world, _ = scene
    positions = [[2, 2], [2, 2]]
    names = ["one", "two"]
    command = SpawnPrefabBatch("marker", positions, names=names)
    positions[0][0] = 99
    names[0] = "changed"
    CommandStack().execute(world, command)
    a, b = command.entities
    assert world.get(a, Position) is not world.get(b, Position)
    assert world.get(a, Appearance) is not world.get(b, Appearance)
    assert world.nearby((2, 2), 0) == sorted(command.entities)
    assert world.name_of(a) == "one"


@pytest.mark.parametrize("names", [("same", "same"), ("only",), ("one", 4), "name"])
def test_bad_names_reject_before_any_allocation(scene, names):
    world, _ = scene
    before = state(world)
    with pytest.raises(ValidationError):
        CommandStack().execute(world, SpawnPrefabBatch("marker", [(2, 2), (3, 3)], names=names))
    assert state(world) == before


def test_late_bounds_or_name_collision_runs_no_factory(scene, clean_components):
    world, _ = scene
    calls = []

    @component
    class BatchEarlyValidationProbe:
        payload: list = prop(default_factory=lambda: calls.append("factory") or [])

    world.define_prefab("probe", {"BatchEarlyValidationProbe": {}})
    baseline, before = len(calls), state(world)
    for positions, names in (([(2, 2), (10, 3)], None),
                             ([(2, 2), (3, 3)], ("new", "existing"))):
        with pytest.raises(ValidationError):
            CommandStack().execute(world, SpawnPrefabBatch("probe", positions, names=names))
    assert len(calls) == baseline and state(world) == before


def test_random_factories_run_once_per_instance_before_allocation_and_never_on_redo(scene, clean_components):
    world, _ = scene
    calls, allocator_states = [], []

    def factory():
        calls.append("factory")
        allocator_states.append(deepcopy(world._alloc.to_dict()))
        return {"draw": int(world.rng.integers(0, 100000))}

    @component
    class BatchRandomProbe:
        payload: dict = prop(default_factory=factory)

    world.define_prefab("random", {"BatchRandomProbe": {}})
    baseline, before = len(calls), state(world)
    allocation = deepcopy(world._alloc.to_dict())
    rng = world.rng
    stack, command = CommandStack(), SpawnPrefabBatch("random", [(2, 2), (3, 2), (4, 2)])
    stack.execute(world, command)
    assert len(calls) == baseline + 3
    assert allocator_states[-3:] == [allocation] * 3
    assert world.rng is rng and world.rng.bit_generator.state == before[0]["rng"]
    payloads = [world.get(e, "BatchRandomProbe").payload for e in command.entities]
    assert len({payload["draw"] for payload in payloads}) > 1
    assert len({id(payload) for payload in payloads}) == 3
    after = state(world)
    stack.undo(world)
    assert state(world) == before
    stack.redo(world)
    assert state(world) == after and len(calls) == baseline + 3


def test_second_factory_failure_restores_state_allocator_rng_and_existing_redo(scene, clean_components):
    world, old = scene
    count, broken = 0, False

    def factory():
        nonlocal count
        count += 1
        world.rng.random()
        if broken and count == 2:
            raise RuntimeError("second factory rejected")
        return []

    @component
    class BatchFailureProbe:
        payload: list = prop(default_factory=factory)

    world.define_prefab("broken", {"BatchFailureProbe": {}})
    count, broken = 0, True
    stack = CommandStack()
    stack.execute(world, RenameEntity(old, "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    with pytest.raises(RuntimeError, match="second factory"):
        stack.execute(world, SpawnPrefabBatch("broken", [(2, 2), (3, 3)]))
    assert state(world) == before and stack.token == token and stack.can_redo


def test_failure_after_later_spawn_allocation_rolls_back_failing_child_too(scene, monkeypatch):
    world, old = scene
    stack = CommandStack()
    stack.execute(world, RenameEntity(old, "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    refs = {name: store for name, store in world._stores.items()}
    rng, original, calls = world.rng, world.spawn, 0

    def broken(*components, **kwargs):
        nonlocal calls
        calls += 1
        entity = original(*components, **kwargs)
        world.rng.random()
        if calls == 2:
            raise RuntimeError("late spawn callback")
        return entity

    monkeypatch.setattr(world, "spawn", broken)
    with pytest.raises(RuntimeError, match="late spawn callback"):
        stack.execute(world, SpawnPrefabBatch("marker", [(2, 2), (3, 3)]))
    assert state(world) == before and stack.token == token and stack.can_redo and world.rng is rng
    assert all(world._stores[name] is store for name, store in refs.items())


def test_post_allocation_callback_failure_with_fresh_slots_keeps_original_error_and_exact_state(monkeypatch):
    world = World(10, 8, seed=64, cell_size=1)
    world.define_prefab("marker", {"Position": {}, "Appearance": {}})
    before, stack = state(world), CommandStack()
    allocator, original, calls = world._alloc, world.spawn, 0

    def broken(*components, **kwargs):
        nonlocal calls
        calls += 1
        entity = original(*components, **kwargs)
        if calls == 2:
            raise RuntimeError("fresh-slot spawn callback")
        return entity

    monkeypatch.setattr(world, "spawn", broken)
    command = SpawnPrefabBatch("marker", [(2, 2), (3, 3), (4, 4)])
    with pytest.raises(RuntimeError, match="fresh-slot spawn callback"):
        stack.execute(world, command)
    assert state(world) == before and world._alloc is allocator
    assert command.entities == () and not stack.can_undo
    assert world._stores == {} and world.spatial._where == {}


def test_late_undo_failure_restores_whole_batch_and_retains_history(scene, monkeypatch):
    world, _ = scene
    stack, command = CommandStack(), SpawnPrefabBatch("marker", [(2, 2), (3, 3)])
    stack.execute(world, command)
    before, token = state(world), stack.token
    original = world.despawn

    def broken(entity):
        original(entity)
        if entity == command.entities[0]:
            raise RuntimeError("late undo callback")

    monkeypatch.setattr(world, "despawn", broken)
    with pytest.raises(RuntimeError, match="late undo callback"):
        stack.undo(world)
    assert state(world) == before and stack.token == token and len(stack) == 1


@pytest.mark.parametrize("reference_kind", ["stale", "live", "none"])
def test_inferred_entity_annotation_validates_references_before_allocation_and_preserves_rng(scene, clean_components,
                                                                                           monkeypatch, reference_kind):
    world, old = scene
    stale = world.spawn()
    world.despawn(stale)

    @component
    class BatchInferredEntityReference:
        target: "Entity" = 0
        payload: list = prop(default_factory=lambda: [float(world.rng.random())])

    reference = {"stale": stale, "live": old, "none": 0}[reference_kind]
    world.define_prefab("inferred-reference", {"BatchInferredEntityReference": {"target": reference}})
    stack = CommandStack()
    stack.execute(world, RenameEntity(old, "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    command = SpawnPrefabBatch("inferred-reference", [(2, 2), (3, 3)])
    if reference_kind == "stale":
        monkeypatch.setattr(world._alloc, "alloc", lambda: pytest.fail("Invalid references must fail before allocation"))
        with pytest.raises(ValidationError, match="referenced entity.*not alive"):
            stack.execute(world, command)
        assert state(world) == before and stack.token == token and stack.can_redo
        assert command.entities == ()
    else:
        stack.execute(world, command)
        assert tuple(world.get(entity, "BatchInferredEntityReference").target for entity in command.entities) == (reference,) * 2
        after = state(world)
        assert after[0]["rng"] == before[0]["rng"]
        stack.undo(world)
        assert state(world) == before
        stack.redo(world)
        assert state(world) == after
