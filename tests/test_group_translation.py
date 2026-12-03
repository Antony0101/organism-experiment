"""Whole-group translation is pure to preview and atomic to commit."""

from copy import deepcopy

import numpy as np
import pytest

from simworld import Appearance, Position, SimWorldError, World
from simworld.editor import CommandStack, RenameEntity, TranslateEntities, ValidationError, translation_preview
from tests.editor_helpers import state


@pytest.fixture
def scene():
    world = World(10, 8, seed=48, cell_size=1)
    a = world.spawn(Position(2, 2), Appearance(), name="first")
    b = world.spawn(Position(4, 3), Appearance(), name="second")
    untouched = world.spawn(Position(8, 6), Appearance(), name="untouched")
    return world, a, b, untouched


def test_preview_deduplicates_in_input_order_is_pure_and_keeps_shared_offsets(scene):
    world, a, b, _ = scene
    before = state(world)
    spatial = deepcopy((world.spatial._where, world.spatial._cells))
    targets = translation_preview(world, [b, a, b], (1.5, -1))
    assert targets == ((b, 5.5, 2), (a, 3.5, 1))
    assert state(world) == before
    assert (world.spatial._where, world.spatial._cells) == spatial


@pytest.mark.parametrize("delta", [(1000, 1000), (-1000, -1000), (1e308, -1e308)])
def test_shared_boundary_clamp_preserves_offsets_instead_of_clamping_each_entity(scene, delta):
    world, a, b, _ = scene
    targets = translation_preview(world, [a, b], delta)
    (_, ax, ay), (_, bx, by) = targets
    assert bx - ax == pytest.approx(2) and by - ay == pytest.approx(1)
    assert 0 <= ax < world.width and 0 <= bx < world.width
    assert 0 <= ay < world.height and 0 <= by < world.height
    if delta[0] > 0:
        assert bx == pytest.approx(world.width)
    else:
        assert ax == 0


def test_one_command_exact_undo_redo_keeps_components_stores_rng_and_spatial(scene):
    world, a, b, untouched = scene
    stores = {name: store for name, store in world._stores.items()}
    refs = {e: world.get(e, Position) for e in (a, b, untouched)}
    before, stack = state(world), CommandStack()
    command = TranslateEntities([b, a, b], (2, 1))
    stack.execute(world, command)
    assert len(stack) == 1 and stack.undo_label == "Move selected entities"
    assert world.nearby((4, 3), .1) == [a]
    assert world.nearby((6, 4), .1) == [b]
    assert world.get(untouched, Position) == Position(8, 6)
    after = state(world)
    for _ in range(2):
        stack.undo(world)
        assert state(world) == before
        assert type(world.get(a, Position).x) is int
        assert type(world.get(b, Position).y) is int
        assert world.nearby((2, 2), .1) == [a]
        stack.redo(world)
        assert state(world) == after
        assert world.nearby((6, 4), .1) == [b]
        assert all(world._stores[name] is store for name, store in stores.items())
        assert all(world.get(e, Position) is reference for e, reference in refs.items())


def test_gesture_origins_are_detached_and_live_movement_rejects_before_changes(scene):
    world, a, b, _ = scene
    origins = {a: [2, 2], b: [4, 3]}
    command = TranslateEntities([a, b], (1, 1), origins=origins)
    origins[a][0] = 99
    CommandStack().execute(world, command)
    assert world.get(a, Position) == Position(3, 3)
    before = state(world)
    with pytest.raises(ValidationError, match="moved after the gesture"):
        translation_preview(world, [a, b], (1, 1), origins={a: (2, 2), b: (4, 3)})
    with pytest.raises(ValidationError, match="missing"):
        translation_preview(world, [a, b], (1, 1), origins={a: (3, 3)})
    assert state(world) == before


@pytest.mark.parametrize("bad_delta", [(float("nan"), 0), (0, float("inf")), (True, 1), (1,), "1, 2"])
def test_nonfinite_or_invalid_delta_rejects_without_mutation(scene, bad_delta):
    world, a, b, _ = scene
    before = state(world)
    with pytest.raises(ValidationError):
        CommandStack().execute(world, TranslateEntities([a, b], bad_delta))
    assert state(world) == before


@pytest.mark.parametrize("bad_id", [0, True, 1.5, "1", np.bool_(True)])
def test_entity_ids_are_strict_and_rejected_before_edit(scene, bad_id):
    world, a, _, _ = scene
    before = state(world)
    with pytest.raises(ValidationError):
        CommandStack().execute(world, TranslateEntities([a, bad_id], (1, 1)))
    assert state(world) == before


@pytest.mark.parametrize("failure", ["stale", "missing-position", "nonfinite", "outside", "oversized"])
def test_later_invalid_target_preserves_world_history_redo_and_spatial(scene, failure):
    world, a, b, _ = scene
    if failure == "stale":
        world.despawn(b)
    elif failure == "missing-position":
        world.remove(b, Position)
    elif failure == "nonfinite":
        world.get(b, Position).x = float("nan")
    elif failure == "outside":
        world.get(b, Position).x = -1
    else:
        world.get(b, Position).x = 15
    stack = CommandStack()
    stack.execute(world, RenameEntity(a, "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    spatial = deepcopy((world.spatial._where, world.spatial._cells))
    with pytest.raises((ValidationError, SimWorldError)):
        stack.execute(world, TranslateEntities([a, b], (1, 1)))
    assert state(world) == before and stack.token == token and stack.can_redo
    assert (world.spatial._where, world.spatial._cells) == spatial


def test_later_custom_setter_is_rejected_before_any_earlier_component_is_touched(scene):
    world, a, b, _ = scene
    calls = []

    class CustomPosition(Position):
        def __setattr__(self, name, value):
            calls.append((name, value))
            object.__setattr__(self, name, value)

    world._stores["Position"][b] = CustomPosition(4, 3)
    calls.clear()
    before = state(world)
    with pytest.raises(ValidationError, match="custom setters"):
        CommandStack().execute(world, TranslateEntities([a, b], (1, 1)))
    assert state(world) == before and calls == []
    assert world.get(a, Position) == Position(2, 2)


def test_late_spatial_failure_rolls_back_failing_child_and_previous_targets(scene, monkeypatch):
    world, a, b, _ = scene
    stack = CommandStack()
    stack.execute(world, RenameEntity(a, "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    spatial = deepcopy((world.spatial._where, world.spatial._cells))
    original = world.spatial.insert

    def broken(entity, x, y):
        original(entity, x, y)
        if entity == b:
            raise RuntimeError("late spatial failure")

    monkeypatch.setattr(world.spatial, "insert", broken)
    with pytest.raises(RuntimeError, match="late spatial failure"):
        stack.execute(world, TranslateEntities([a, b], (1, 1)))
    assert state(world) == before and stack.token == token and stack.can_redo
    assert (world.spatial._where, world.spatial._cells) == spatial


def test_late_failure_during_undo_leaves_positions_spatial_and_history_unchanged(scene, monkeypatch):
    world, a, b, _ = scene
    stack = CommandStack()
    stack.execute(world, TranslateEntities([a, b], (1, 1)))
    before, token = state(world), stack.token
    refs = world.get(a, Position), world.get(b, Position)
    spatial = deepcopy((world.spatial._where, world.spatial._cells))
    original = world.spatial.insert

    def broken(entity, x, y):
        original(entity, x, y)
        if entity == b:
            raise RuntimeError("undo spatial failure")

    monkeypatch.setattr(world.spatial, "insert", broken)
    with pytest.raises(RuntimeError, match="undo spatial failure"):
        stack.undo(world)
    assert state(world) == before and stack.token == token and len(stack) == 1
    assert (world.spatial._where, world.spatial._cells) == spatial
    assert world.get(a, Position) is refs[0] and world.get(b, Position) is refs[1]


def test_custom_descriptor_on_later_target_is_rejected_before_assignment(scene):
    world, a, b, _ = scene
    calls = []

    class Descriptor:
        def __get__(self, instance, owner=None):
            return self if instance is None else 4

        def __set__(self, instance, value):
            calls.append(value)

    class DescriptorPosition(Position):
        x = Descriptor()

    position = object.__new__(DescriptorPosition)
    object.__setattr__(position, "y", 3)
    world._stores["Position"][b] = position
    before = state(world)
    with pytest.raises(ValidationError, match="descriptor setter"):
        CommandStack().execute(world, TranslateEntities([a, b], (1, 1)))
    assert state(world) == before and calls == []


def test_empty_and_zero_moves_are_noops_preserving_existing_redo(scene):
    world, a, b, _ = scene
    stack = CommandStack()
    stack.execute(world, RenameEntity(a, "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    stack.execute(world, TranslateEntities([], (1, 1)))
    stack.execute(world, TranslateEntities([a, b], (0, 0)))
    assert state(world) == before and stack.token == token and stack.can_redo


def test_commands_never_merge_and_redo_uses_captured_targets(scene):
    world, a, b, _ = scene
    stack = CommandStack()
    first = TranslateEntities([a, b], (1, 1))
    stack.execute(world, first)
    stack.execute(world, TranslateEntities([a, b], (1, 0)))
    assert len(stack) == 2
    stack.undo(world)
    stack.undo(world)
    first.delta = (999, 999)
    stack.redo(world)
    assert world.get(a, Position) == Position(3, 3)
    assert world.get(b, Position) == Position(5, 4)
