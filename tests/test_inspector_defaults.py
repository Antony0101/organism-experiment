"""Registered default resets remain detached and exactly undoable."""

from copy import deepcopy
import dataclasses as dc

import pytest

from simworld import Appearance, Brain, Position, World, component, prop
from simworld.components import Parent
from simworld.editor import CommandStack, SetField, ValidationError
from simworld.editor.inspector_tools import ResetPlan, reset_command, reset_plan
from simworld.registry import COMPONENTS, FieldInfo
from tests.editor_helpers import roundtrip, state


def test_field_and_component_reset_use_registered_defaults_and_exact_undo():
    world = World(10, 8)
    entity = world.spawn(Appearance((10, 20, 30), 4), Position(3, 4))
    before = state(world)
    plan = reset_plan(world, entity, "Appearance")
    assert isinstance(plan, ResetPlan)
    assert plan.values == {"color": (255, 255, 255), "size": 1} and plan.unavailable == {}
    assert state(world) == before
    roundtrip(world, reset_command(world, entity, "Appearance", "size"))
    roundtrip(world, reset_command(world, entity, Appearance))
    roundtrip(world, reset_command(world, entity, "Position"))


def test_factory_snapshot_is_copied_without_running_factory_or_constructor(clean_components):
    world = World(10, 8, seed=91)
    calls = {"factory": 0, "post": 0}

    def factory():
        calls["factory"] += 1
        return {"values": [int(world.rng.integers(0, 1000))]}

    @component
    class ResetFactoryProbe:
        payload: dict = prop(default_factory=factory)

        def __post_init__(self):
            calls["post"] += 1

    first, second = world.spawn(ResetFactoryProbe()), world.spawn(ResetFactoryProbe())
    world.get(first, "ResetFactoryProbe").payload = {"changed": [1]}
    world.get(second, "ResetFactoryProbe").payload = {"changed": [2]}
    snapshot = deepcopy(COMPONENTS.get("ResetFactoryProbe").fields[0].default)
    baseline, before = dict(calls), state(world)
    plan = reset_plan(world, first, "ResetFactoryProbe")
    plan.values["payload"]["values"].append(99)
    assert state(world) == before and calls == baseline
    assert COMPONENTS.get("ResetFactoryProbe").fields[0].default == snapshot
    stack = CommandStack()
    stack.execute(world, reset_command(world, first, "ResetFactoryProbe"))
    stack.execute(world, reset_command(world, second, "ResetFactoryProbe"))
    a, b = world.get(first, "ResetFactoryProbe").payload, world.get(second, "ResetFactoryProbe").payload
    assert a == b == snapshot and a is not b and a["values"] is not b["values"]
    assert calls == baseline
    after = state(world)
    stack.undo(world)
    stack.undo(world)
    assert state(world) == before
    stack.redo(world)
    stack.redo(world)
    assert state(world) == after and calls == baseline


def test_required_fields_are_explained_but_real_none_defaults_can_reset(clean_components):
    @component
    class RequiredResetProbe:
        required: int
        optional: object = None
        runtime: int = prop(1, serialize=False)
        readonly: int = prop(2, widget="readonly")

    world = World()
    entity = world.spawn(RequiredResetProbe(9, {"changed": 1}, 3, 4))
    before = state(world)
    plan = reset_plan(world, entity, "RequiredResetProbe")
    assert plan.values == {"optional": None}
    assert "no registered default" in plan.unavailable["required"]
    assert "Runtime" in plan.unavailable["runtime"] and "readonly" in plan.unavailable["readonly"]
    for field in ("required", "runtime", "readonly", "missing"):
        with pytest.raises(ValidationError, match="No supported defaults"):
            reset_command(world, entity, "RequiredResetProbe", field)
    assert state(world) == before
    roundtrip(world, reset_command(world, entity, "RequiredResetProbe"))


def test_component_with_no_supported_defaults_rejects_without_mutation(clean_components):
    @component
    class NoResetDefaults:
        required: int

    world = World()
    entity = world.spawn(NoResetDefaults(8))
    before = state(world)
    with pytest.raises(ValidationError, match="required.*no registered default"):
        reset_command(world, entity, "NoResetDefaults")
    assert state(world) == before


def test_defaults_that_violate_constraints_are_reported_without_clamping(clean_components):
    @component
    class InvalidResetDefault:
        amount: int = prop(0, min=1)

    world = World()
    entity = world.spawn(InvalidResetDefault(4))
    before = state(world)
    plan = reset_plan(world, entity, "InvalidResetDefault", "amount")
    assert not plan.values and "at least 1" in plan.unavailable["amount"]
    with pytest.raises(ValidationError):
        reset_command(world, entity, "InvalidResetDefault")
    assert state(world) == before


def test_parent_default_uses_hierarchy_command_and_restores_same_instance_and_store_order():
    world = World()
    parent = world.spawn()
    first = world.spawn(Parent(parent))
    child = world.spawn(Parent(parent))
    last = world.spawn(Parent(parent))
    reference = world.get(child, Parent)
    store = world._stores["Parent"]
    before, stack = state(world), CommandStack()
    stack.execute(world, reset_command(world, child, "Parent", "entity"))
    assert not world.has(child, Parent) and list(store) == [first, last]
    stack.undo(world)
    assert state(world) == before and world.get(child, Parent) is reference
    assert world._stores["Parent"] is store


@pytest.mark.parametrize("kind", ["stale", "cycle", "live"])
def test_parent_registered_reference_defaults_validate_liveness_and_cycles(kind, clean_components):
    world = World()
    parent = world.spawn()
    entity = world.spawn(Parent(parent))
    descendant = world.spawn(Parent(entity))
    stale = world.spawn()
    world.despawn(stale)
    default = {"stale": stale, "cycle": descendant, "live": parent}[kind]
    info = COMPONENTS.get("Parent")
    fields = deepcopy(info.fields)
    fields[0].default = default
    COMPONENTS.register("Parent", dc.replace(info, fields=fields), replace=True)
    before = state(world)
    plan = reset_plan(world, entity, "Parent")
    if kind == "live":
        assert plan.values == {"entity": parent}
        CommandStack().execute(world, reset_command(world, entity, "Parent"))
        assert state(world) == before
    else:
        assert not plan.values
        assert "not a live entity" in plan.unavailable["entity"] if kind == "stale" else "cycle" in plan.unavailable["entity"]
        with pytest.raises(ValidationError):
            reset_command(world, entity, "Parent")
        assert state(world) == before


def test_inferred_entity_annotation_default_rejects_stale_id(clean_components):
    world = World()
    stale = world.spawn()
    world.despawn(stale)

    @component
    class ResetInferredReference:
        target: "Entity" = stale

    entity = world.spawn(ResetInferredReference(0))
    plan = reset_plan(world, entity, "ResetInferredReference")
    assert not plan.values and "not a live entity" in plan.unavailable["target"]


def test_custom_setters_are_unavailable_before_they_can_run(clean_components):
    calls = []

    @component
    class ResetSetterProbe:
        value: int = 0

        def __setattr__(self, key, value):
            calls.append((key, value))
            object.__setattr__(self, key, value)

    world = World()
    entity = world.spawn(ResetSetterProbe(9))
    calls.clear()
    before = state(world)
    plan = reset_plan(world, entity, "ResetSetterProbe")
    assert not plan.values and "Custom attribute setters" in plan.unavailable["value"]
    with pytest.raises(ValidationError):
        reset_command(world, entity, "ResetSetterProbe")
    assert state(world) == before and calls == []


def test_brain_reset_changes_real_policy_and_undo_redo_restores_captured_runtime():
    world = World(10, 8, seed=7)
    entity = world.spawn(Position(1, 1), Brain.of("random_walk", step=0))
    brain = world.get(entity, Brain)
    old_policy = brain.get_policy()
    assert old_policy.decide(world, entity).dx == 0
    before = state(world)
    stack = CommandStack()
    stack.execute(world, reset_command(world, entity, "Brain"))
    assert brain.params == {} and brain.policy is None
    changed = brain.get_policy()
    assert changed is not old_policy and changed.step is None
    after = state(world)
    stack.undo(world)
    assert state(world) == before and brain.get_policy().step == 0
    stack.redo(world)
    assert state(world) == after and brain.get_policy().step is None


def test_reset_is_separate_from_previous_field_edit_and_noop_preserves_redo():
    world = World()
    entity = world.spawn(Appearance())
    stack = CommandStack()
    stack.execute(world, SetField(entity, "Appearance", "size", 4))
    stack.execute(world, reset_command(world, entity, "Appearance", "size"))
    assert len(stack) == 2 and world.get(entity, Appearance).size == 1
    stack.undo(world)
    assert world.get(entity, Appearance).size == 4
    stack.undo(world)
    before, token = state(world), stack.token
    stack.execute(world, reset_command(world, entity, "Appearance"))
    assert state(world) == before and stack.token == token and stack.can_redo


def test_extended_parent_reset_composite_preserves_identity_and_undo(clean_components):
    info = COMPONENTS.get("Parent")
    extended = dc.make_dataclass("ParentWithNote", [("entity", int, 0), ("note", int, 4)],
                                 slots=True, namespace={"__component_name__": "Parent"})
    fields = deepcopy(info.fields) + [FieldInfo("note", "int", 4)]
    COMPONENTS.register("Parent", dc.replace(info, cls=extended, fields=fields), replace=True)
    world = World()
    parent = world.spawn()
    entity = world.spawn(extended(parent, 9))
    instance = world.get(entity, "Parent")
    before, stack = state(world), CommandStack()
    command = reset_command(world, entity, "Parent")
    assert command.merge_key is None
    stack.execute(world, command)
    assert not world.has(entity, "Parent") and len(stack) == 1
    stack.undo(world)
    assert state(world) == before and world.get(entity, "Parent") is instance
    stack.redo(world)
    assert not world.has(entity, "Parent")


def test_opaque_default_is_unavailable_without_attempting_custom_deepcopy(clean_components):
    calls = []

    class OpaqueDefault:
        def __deepcopy__(self, memo):
            calls.append("copy")
            raise RuntimeError("Opaque data must not be copied")

    @component
    class OpaqueResetProbe:
        payload: object = OpaqueDefault()

    world = World()
    entity = world.spawn(OpaqueResetProbe())
    plan = reset_plan(world, entity, "OpaqueResetProbe")
    assert not plan.values and "not JSON serializable" in plan.unavailable["payload"]
    assert calls == []
