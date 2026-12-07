"""Reference controls retain full ids and never hide stale or invalid values."""

from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from simworld import Position, World, component, prop
from simworld.components import Parent
from simworld.editor.commands import CommandStack
from simworld.editor.errors import ValidationError
from simworld.editor.reference_tools import ReferenceState, describe_reference, reference_candidates, set_reference_command
from tests.editor_helpers import state


def test_descriptions_distinguish_none_live_missing_and_invalid_without_mutation():
    world = World(10, 10, seed=55)
    live = world.spawn(Position(1, 2), name="Alpha")
    empty = world.spawn(name="Empty")
    stale = world.spawn(Position(3, 4))
    world.despawn(stale)
    replacement = world.spawn(Position(5, 6), name="Replacement")
    before = state(world)
    none = describe_reference(world, 0)
    assert none == ReferenceState(0, "none", "(none)", False)
    described = describe_reference(world, live)
    assert described.status == "live" and described.value == live
    assert described.label == f"Alpha [{live}]" and described.can_frame
    assert describe_reference(world, empty).status == "live"
    assert not describe_reference(world, empty).can_frame
    missing = describe_reference(world, stale)
    assert missing.status == "missing" and str(stale) in missing.label and not missing.can_frame
    assert str(replacement) not in missing.label
    assert state(world) == before
    with pytest.raises(FrozenInstanceError):
        described.status = "none"


@pytest.mark.parametrize("value", [None, True, -1, 0.0, "0", [], np.int64(0)])
def test_invalid_reference_values_are_reported_and_never_coerced(value):
    world = World(seed=3)
    before = state(world)
    result = describe_reference(world, value)
    assert result.status == "invalid" and result.value is value and not result.can_frame
    assert "Invalid" in result.label and state(world) == before


def test_opaque_invalid_data_is_not_copied_or_formatted():
    class Opaque:
        def __repr__(self):
            raise AssertionError("repr must not run")

        def __deepcopy__(self, memo):
            raise AssertionError("copy must not run")

    world = World()
    value = Opaque()
    result = describe_reference(world, value)
    assert result.value is value and result.status == "invalid" and "Opaque" in result.label


def test_candidates_search_names_full_ids_and_exclusion_with_generation_precision():
    world = World()
    stale = world.spawn()
    world.despawn(stale)
    world._alloc.generations[0] = (1 << 30) + 1
    high = world.spawn(name="Café Walker")
    lower = world.spawn(name="Alpha")
    unnamed = world.spawn()
    assert high > 2 ** 53
    before = state(world)
    candidates = reference_candidates(world)
    assert [entity for entity, _ in candidates] == sorted((high, lower, unnamed))
    assert all(type(entity) is int for entity, _ in candidates)
    assert (high, f"Café Walker [{high}]") in candidates
    assert reference_candidates(world, " CAFÉ ") == ((high, f"Café Walker [{high}]"),)
    assert reference_candidates(world, str(high)) == ((high, f"Café Walker [{high}]"),)
    assert not reference_candidates(world, str(stale))
    assert high not in [entity for entity, _ in reference_candidates(world, exclude=high)]
    assert state(world) == before
    with pytest.raises(ValidationError):
        reference_candidates(world, 4)
    with pytest.raises(ValidationError):
        reference_candidates(world, exclude=True)


def test_framing_requires_finite_position_and_does_not_create_component_stores():
    world = World()
    empty = world.spawn()
    assert "Position" not in world._stores
    assert not describe_reference(world, empty).can_frame
    assert "Position" not in world._stores
    entity = world.spawn(Position(1, 1))
    position = world.get(entity, Position)
    position.x = float("nan")
    assert not describe_reference(world, entity).can_frame
    position.x = True
    assert not describe_reference(world, entity).can_frame


def test_entity_reference_command_validates_metadata_and_exact_undo_redo(clean_components):
    @component
    class RepairableReferences:
        inferred: "Entity" = 0
        explicit: int = prop(0, widget="entity")
        ordinary: int = 0
        runtime: "Entity" = prop(0, serialize=False)

    world = World(seed=9)
    target = world.spawn(RepairableReferences())
    live = world.spawn(Position(4, 5))
    reference, before = world.get(target, "RepairableReferences"), state(world)
    stack = CommandStack()
    command = set_reference_command(world, target, "RepairableReferences", "inferred", live)
    assert state(world) == before  # Preparing the edit does not frame or mutate.
    stack.execute(world, command)
    after = state(world)
    assert reference.inferred == live and len(stack) == 1
    stack.undo(world)
    assert state(world) == before and world.get(target, "RepairableReferences") is reference
    stack.redo(world)
    assert state(world) == after
    stack.execute(world, set_reference_command(world, target, "RepairableReferences", "inferred", 0))
    assert reference.inferred == 0
    for field in ("ordinary", "missing", "runtime"):
        with pytest.raises(ValidationError):
            set_reference_command(world, target, "RepairableReferences", field, live)


@pytest.mark.parametrize("value", [True, -1, 0.0, "0", np.int64(0)])
def test_reference_setter_requires_nonnegative_python_int(value):
    world = World()
    parent, child = world.spawn(), world.spawn(Parent())
    before = state(world)
    with pytest.raises(ValidationError, match="Python integer"):
        set_reference_command(world, child, Parent, "entity", value)
    assert state(world) == before


def test_missing_reference_can_clear_or_repair_but_cannot_resolve_a_reused_slot(clean_components):
    @component
    class StaleRepair:
        target: "Entity" = 0

    world = World()
    stale = world.spawn()
    entity = world.spawn(StaleRepair(stale))
    world.despawn(stale)
    replacement = world.spawn()
    before, stack = state(world), CommandStack()
    assert describe_reference(world, world.get(entity, "StaleRepair").target).status == "missing"
    with pytest.raises(ValidationError, match="not alive"):
        set_reference_command(world, entity, "StaleRepair", "target", stale)
    stack.execute(world, set_reference_command(world, entity, "StaleRepair", "target", replacement))
    assert world.get(entity, "StaleRepair").target == replacement
    stack.undo(world)
    assert state(world) == before
    stack.execute(world, set_reference_command(world, entity, "StaleRepair", "target", 0))
    assert world.get(entity, "StaleRepair").target == 0
    stack.undo(world)
    assert state(world) == before


@pytest.mark.parametrize("invalid", [False, 0.0])
def test_invalid_zero_like_reference_is_repaired_to_an_integer_with_exact_undo(invalid, clean_components):
    @component
    class ZeroLikeRepair:
        target: "Entity" = 0

    world = World()
    entity = world.spawn(ZeroLikeRepair(invalid))
    instance = world.get(entity, "ZeroLikeRepair")
    before, stack = state(world), CommandStack()
    command = set_reference_command(world, entity, "ZeroLikeRepair", "target", 0)
    stack.execute(world, command)
    assert not command.noop and len(stack) == 1
    assert type(instance.target) is int and instance.target == 0
    stack.undo(world)
    assert state(world) == before and type(instance.target) is type(invalid)
    stack.redo(world)
    assert type(instance.target) is int and instance.target == 0


def test_parent_cycles_and_late_stale_targets_preserve_history_and_repair_order():
    world = World(seed=12)
    parent = world.spawn()
    child = world.spawn(Parent(parent))
    descendant = world.spawn(Parent(child))
    reference, store = world.get(child, Parent), world._stores["Parent"]
    before, stack = state(world), CommandStack()
    with pytest.raises(ValidationError, match="cycle"):
        set_reference_command(world, child, Parent, "entity", descendant)
    stack.execute(world, set_reference_command(world, child, Parent, "entity", 0))
    assert not world.has(child, Parent)
    stack.undo(world)
    assert state(world) == before and world.get(child, Parent) is reference and world._stores["Parent"] is store
    new_parent = world.spawn()
    command = set_reference_command(world, child, Parent, "entity", new_parent)
    world.despawn(new_parent)
    before, token = state(world), stack.token
    with pytest.raises(ValidationError, match="not alive"):
        stack.execute(world, command)
    assert state(world) == before and stack.token == token and stack.can_redo
