"""Multi-selection models expose shared, mixed and excluded data honestly."""

from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from simworld import Appearance, Brain, Energy, Mover, Position, World, component, prop
from simworld.editor import EditorSession, ValidationError
from simworld.editor.selection_tools import inspect_selection
from simworld.registry import COMPONENTS
from tests.editor_helpers import state


def test_ordered_unique_targets_and_all_values_never_present_primary_as_common():
    world = World()
    a = world.spawn(Position(1, 2), Appearance((1, 2, 3), 2))
    b = world.spawn(Position(4, 2), Appearance((1, 2, 3), 3))
    before = state(world)
    model = inspect_selection(world, [b, a, b])
    assert model.entities == (b, a)
    fields = {(field.component, field.name): field for field in model.fields}
    assert fields["Position", "x"].values == (4, 1)
    assert fields["Position", "x"].mixed and fields["Position", "x"].value is None
    assert not fields["Position", "y"].mixed and fields["Position", "y"].value == 2
    assert fields["Appearance", "size"].mixed
    assert fields["Appearance", "color"].value == (1, 2, 3)
    assert state(world) == before


def test_common_component_priority_and_excluded_counts_are_explicit():
    world = World()
    a = world.spawn(Mover(), Energy(), Brain(), Appearance(), Position())
    b = world.spawn(Energy(), Position(), Mover(), Brain(), Appearance())
    assert [item.name for item in inspect_selection(world, [a, b]).components] == ["Position", "Appearance", "Brain", "Energy", "Mover"]
    c = world.spawn(Position(), Energy())
    model = inspect_selection(world, [a, b, c])
    assert [item.name for item in model.components] == ["Position", "Energy"]
    assert {item.name: (item.present, item.total) for item in model.excluded} == {
        "Appearance": (2, 3), "Brain": (2, 3), "Mover": (2, 3)}


@pytest.mark.parametrize("first,second,mixed", [
    (None, None, False), (None, 1, True), (True, 1, True), (1, 1., True),
    ([1, 2], [1, 2], False), ([1, 2], (1, 2), True),
    ({"x": [1]}, {"x": [1]}, False), ({"x": 1}, {"x": 1.}, True),
    ({1: "value"}, {True: "value"}, True),
    (np.array([1, 2], dtype="int16"), np.array([1, 2], dtype="int16"), False),
    (np.array([1, 2], dtype="int16"), np.array([1, 2], dtype="int32"), True),
])
def test_mixed_comparison_is_type_aware_and_none_is_not_the_mixed_sentinel(first, second, mixed, clean_components):
    @component
    class SharedValueProbe:
        value: object = None

    world = World()
    a, b = world.spawn(SharedValueProbe(first)), world.spawn(SharedValueProbe(second))
    field = inspect_selection(world, [a, b]).fields[0]
    assert field.mixed is mixed and field.kind == "json"
    if mixed or first is None:
        assert field.value is None
    elif isinstance(first, np.ndarray):
        np.testing.assert_array_equal(field.value, first)
        assert not field.value.flags.writeable
    else:
        assert field.value == first


def test_models_and_metadata_are_detached_and_outer_models_are_readonly(clean_components):
    @component
    class DetachedSelectionProbe:
        data: dict = prop(default_factory=dict, tooltip="Original")

    world = World()
    a = world.spawn(DetachedSelectionProbe({"notes": [1]}))
    b = world.spawn(DetachedSelectionProbe({"notes": [1]}))
    before = state(world)
    model = inspect_selection(world, [a, b])
    field = model.fields[0]
    field.value["notes"].append(9)
    field.values[0]["notes"].append(8)
    field.info.tooltip = "Changed snapshot"
    assert field.values[1] == {"notes": [1]}
    assert state(world) == before
    assert COMPONENTS.get("DetachedSelectionProbe").fields[0].tooltip == "Original"
    with pytest.raises(FrozenInstanceError):
        field.mixed = True


def test_inspection_runs_no_factories_or_policy_creation_and_preserves_rng_history_and_caches(clean_components):
    world = World(seed=95)
    calls = []

    def factory():
        calls.append("factory")
        return [int(world.rng.integers(0, 1000))]

    @component
    class SelectionFactoryProbe:
        values: list = prop(default_factory=factory)

    a, b = world.spawn(SelectionFactoryProbe(), Brain()), world.spawn(SelectionFactoryProbe(), Brain())
    session = EditorSession(world)
    baseline, before, token = list(calls), state(world), session.history.token
    spatial = dict(world.spatial._where)
    for _ in range(3):
        model = inspect_selection(world, [a, b])
        assert "policy" not in [field.name for field in model.fields]
    assert calls == baseline and state(world) == before and session.history.token == token
    assert world.get(a, Brain).policy is None and world.get(b, Brain).policy is None
    assert world.spatial._where == spatial and not session.dirty


@pytest.mark.parametrize("bad", [0, True, 1.5, "1", -1])
def test_invalid_selection_ids_have_readable_errors_and_never_mutate(bad):
    world = World()
    entity = world.spawn(Position())
    before = state(world)
    with pytest.raises(ValidationError, match="Invalid selection id"):
        inspect_selection(world, [entity, bad])
    assert state(world) == before


def test_stale_ids_empty_selection_and_entities_without_shared_components():
    world = World()
    a, b, stale = world.spawn(Position()), world.spawn(Appearance()), world.spawn()
    world.despawn(stale)
    with pytest.raises(ValidationError, match="Cannot inspect selected entity"):
        inspect_selection(world, [a, stale])
    assert inspect_selection(world, []).entities == ()
    assert inspect_selection(world, []).fields == ()
    model = inspect_selection(world, [a, b])
    assert model.components == () and model.fields == ()
    assert [(item.name, item.present, item.total) for item in model.excluded] == [("Position", 1, 2), ("Appearance", 1, 2)]


def test_single_selection_and_set_input_have_consistent_order():
    world = World()
    a, b = world.spawn(Position(1, 2)), world.spawn(Position(3, 4))
    assert inspect_selection(world, a).entities == (a,)
    assert all(not field.mixed for field in inspect_selection(world, a).fields)
    assert inspect_selection(world, {b, a}).entities == (a, b)
