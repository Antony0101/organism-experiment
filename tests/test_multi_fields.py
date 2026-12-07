"""Shared inspector edits bind every target and roll back as one sparse edit."""

from copy import deepcopy
import dataclasses as dc

import pytest

from simworld import Appearance, Brain, Position, World, component, prop
from simworld.components import Parent
from simworld.editor.commands import CommandStack, SetFields
from simworld.editor.commands_inspector import MultiSetFields
from simworld.editor.errors import ValidationError
from simworld.registry import COMPONENTS, FieldInfo
from tests.editor_helpers import state


def test_ordered_unique_targets_roundtrip_exact_types_identity_order_and_spatial():
    world = World(20, 20, seed=45)
    first = world.spawn(Position(1, 2), Appearance())
    second = world.spawn(Position(3, 4), Appearance())
    instances = [world.get(entity, Position) for entity in (first, second)]
    store = world._stores["Position"]
    before, stack = state(world), CommandStack()
    command = MultiSetFields(world, [second, first, second], Position, {"x": 7.5, "y": 8})
    assert command.entities == (second, first) and state(world) == before
    stack.execute(world, command)
    after = state(world)
    assert len(stack) == 1 and world.nearby((7.5, 8), .1) == sorted((first, second))
    for _ in range(2):
        stack.undo(world)
        assert state(world) == before and world._stores["Position"] is store
        assert [world.get(entity, Position) for entity in (first, second)] == instances
        assert all(type(instance.x) is int and type(instance.y) is int for instance in instances)
        assert world.nearby((1, 2), .1) == [first] and world.nearby((3, 4), .1) == [second]
        stack.redo(world)
        assert state(world) == after


def test_independent_json_containers_and_no_command_merging(clean_components):
    @component
    class SharedPayload:
        payload: dict = prop(default_factory=dict)

    world = World()
    first, second = world.spawn(SharedPayload()), world.spawn(SharedPayload())
    before, stack = state(world), CommandStack()
    values = {"payload": {"items": [1]}}
    command = MultiSetFields(world, [first, second], "SharedPayload", values)
    values["payload"]["items"].append(99)
    exposed = command.values
    exposed["payload"]["items"].append(100)
    stack.execute(world, command)
    a, b = world.get(first, "SharedPayload"), world.get(second, "SharedPayload")
    assert a.payload == b.payload == {"items": [1]}
    assert a.payload is not b.payload and a.payload["items"] is not b.payload["items"]
    after = state(world)
    stack.execute(world, MultiSetFields(world, [first, second], "SharedPayload", {"payload": {"items": [2]}}))
    assert len(stack) == 2
    stack.undo(world)
    assert state(world) == after
    stack.undo(world)
    assert state(world) == before


@pytest.mark.parametrize("kind", ["changed", "replaced", "missing", "dead", "class", "world"])
def test_stale_secondary_binding_rejects_every_target_without_losing_redo(kind, clean_components):
    world = World()
    first, second = world.spawn(Appearance()), world.spawn(Appearance())
    stack = CommandStack()
    stack.execute(world, SetFields(first, "Appearance", {"size": 4}))
    stack.undo(world)
    command = MultiSetFields(world, [first, second], "Appearance", {"size": 7})
    target_world = world
    if kind == "changed":
        world.get(second, Appearance).size = 3
    elif kind == "replaced":
        world._stores["Appearance"][second] = Appearance()
    elif kind == "missing":
        world.remove(second, Appearance)
    elif kind == "dead":
        world.despawn(second)
    elif kind == "class":
        info = COMPONENTS.get("Appearance")
        COMPONENTS.register("Appearance", dc.replace(info, cls=dc.make_dataclass("Replacement", [("size", int)])), replace=True)
    else:
        target_world = World()
    before, token = state(world), stack.token
    with pytest.raises(Exception):
        stack.execute(target_world, command)
    assert state(world) == before and stack.token == token and stack.can_redo
    assert world.get(first, "Appearance").size == 1


def test_invalid_readonly_runtime_and_inferred_refs_validate_before_any_write(clean_components):
    @component
    class SharedReference:
        target: "Entity" = 0
        runtime: int = prop(1, serialize=False)
        locked: int = prop(1, widget="readonly")

    world = World()
    first, second = world.spawn(SharedReference()), world.spawn(SharedReference())
    stale = world.spawn()
    world.despawn(stale)
    before = state(world)
    for values in ({"target": stale}, {"runtime": 3}, {"locked": 2}, {"missing": 1}, {"target": True}):
        with pytest.raises(ValidationError):
            MultiSetFields(world, [first, second], "SharedReference", values)
        assert state(world) == before
    live = world.spawn()
    stack = CommandStack()
    stack.execute(world, MultiSetFields(world, [first, second], "SharedReference", {"target": live}))
    assert world.get(first, "SharedReference").target == live
    stack.undo(world)
    assert world.get(first, "SharedReference").target == 0


def test_all_custom_setters_preflight_before_any_write(clean_components):
    @component
    class SetterBatch:
        value: int = 1

    world = World()
    first, second = world.spawn(SetterBatch()), world.spawn(SetterBatch())
    command = MultiSetFields(world, [first, second], "SetterBatch", {"value": 9})
    calls = []
    original = SetterBatch.__setattr__

    def custom(self, key, value):
        calls.append((key, value))
        object.__setattr__(self, key, value)

    SetterBatch.__setattr__ = custom
    before = state(world)
    try:
        with pytest.raises(ValidationError, match="custom setters"):
            command.do(world)
    finally:
        SetterBatch.__setattr__ = original
    assert state(world) == before and calls == []


def test_parent_batch_removal_preserves_instance_and_store_ordinals_on_undo():
    world = World()
    parent = world.spawn()
    ids = [world.spawn(Parent(parent)) for _ in range(4)]
    references = [world.get(entity, Parent) for entity in ids]
    store, before, stack = world._stores["Parent"], state(world), CommandStack()
    stack.execute(world, MultiSetFields(world, [ids[2], ids[0]], "Parent", {"entity": 0}))
    assert list(store) == [ids[1], ids[3]]
    after = state(world)
    stack.undo(world)
    assert state(world) == before and world._stores["Parent"] is store
    assert all(world.get(entity, Parent) is instance for entity, instance in zip(ids, references))
    stack.redo(world)
    assert state(world) == after
    stack.undo(world)
    with pytest.raises(ValidationError, match="cycle"):
        MultiSetFields(world, [ids[0], ids[1]], "Parent", {"entity": ids[0]})


def test_late_position_callback_failure_restores_failing_child_and_existing_redo(monkeypatch):
    world = World(20, 20, seed=1)
    first, second = world.spawn(Position(1, 2)), world.spawn(Position(3, 4))
    stack = CommandStack()
    stack.execute(world, SetFields(first, Position, {"x": 5}))
    stack.undo(world)
    before, token = state(world), stack.token
    references = tuple(world.get(entity, Position) for entity in (first, second))
    original = world.spatial.insert

    def failing(entity, x, y):
        original(entity, x, y)
        if entity == second:
            world.rng.random()
            raise RuntimeError("late index failure")

    monkeypatch.setattr(world.spatial, "insert", failing)
    with pytest.raises(RuntimeError, match="late index failure"):
        stack.execute(world, MultiSetFields(world, [first, second], "Position", {"x": 9, "y": 9}))
    assert state(world) == before and stack.token == token and stack.can_redo
    assert all(world.get(entity, Position) is instance for entity, instance in zip((first, second), references))
    assert world.nearby((1, 2), .1) == [first] and world.nearby((3, 4), .1) == [second]


def test_brain_real_cache_roundtrip_and_later_uncopyable_policy_preflight():
    world = World(10, 10, seed=11)
    ids = [world.spawn(Position(1, 1), Brain.of("random_walk", step=0)) for _ in range(2)]
    brains = [world.get(entity, Brain) for entity in ids]
    for brain in brains:
        brain.get_policy()
    before, stack = state(world), CommandStack()
    stack.execute(world, MultiSetFields(world, ids, "Brain", {"params": {"step": .5}}))
    assert all(brain.policy is None for brain in brains)
    for brain in brains:
        assert brain.get_policy().step == .5
    after = state(world)
    stack.undo(world)
    assert state(world) == before and all(brain.get_policy().step == 0 for brain in brains)
    stack.redo(world)
    assert state(world) == after and all(brain.get_policy().step == .5 for brain in brains)

    class Uncopyable:
        def __deepcopy__(self, memo):
            raise RuntimeError("cannot capture policy")

    command = MultiSetFields(world, ids, "Brain", {"params": {"step": .75}})
    first_policy = brains[0].policy
    brains[1].policy = Uncopyable()
    before, token = state(world), stack.token
    with pytest.raises(RuntimeError, match="cannot capture policy"):
        stack.execute(world, command)
    assert state(world) == before and stack.token == token and brains[0].policy is first_policy


def test_noop_preserves_redo_and_ignores_uncopyable_unchanged_brain_cache():
    world = World()
    ids = [world.spawn(Brain.of("random_walk", step=0)) for _ in range(2)]
    stack = CommandStack()
    stack.execute(world, SetFields(ids[0], "Brain", {"params": {"step": 1}}))
    stack.undo(world)

    class Uncopyable:
        def __deepcopy__(self, memo):
            raise RuntimeError("unused cache")

    world.get(ids[1], Brain).policy = Uncopyable()
    before, token = state(world), stack.token
    command = MultiSetFields(world, ids, "Brain", {"params": {"step": 0}})
    stack.execute(world, command)
    assert command.noop and state(world) == before and stack.token == token and stack.can_redo
