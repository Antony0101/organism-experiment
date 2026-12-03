"""Guided creation validates metadata before running constructors or allocating."""

from copy import deepcopy

import pytest

from simworld import Appearance, Position, World, component, prop
from simworld.editor import EditorModeError, EditorSession, ValidationError
from simworld.editor.entity_creation import (CreationSpec, create_from_spec, creation_fields,
                                             creation_spec, creator_components)
from tests.editor_helpers import state


def test_presets_use_registered_components_and_validate_unknown_or_duplicate_choices():
    assert creator_components("marker") == ("Position", "Appearance")
    assert creator_components("ORGANISM") == ("Position", "Appearance", "Brain", "Mover", "Energy")
    assert creator_components("Advanced") == ("Position",)
    for names in (("MissingCreatorType",), ("Position", "Position")):
        with pytest.raises(ValidationError):
            creation_fields(names)
    with pytest.raises(ValidationError):
        creator_components("unknown")


def test_browsing_and_draft_validation_do_not_run_factories_or_post_init(clean_components):
    world = World(8, 6, seed=19)
    calls = {"factory": 0, "post": 0}

    def factory():
        calls["factory"] += 1
        return {"sample": int(world.rng.integers(0, 1000))}

    @component
    class CreatorMetadataProbe:
        payload: dict = prop(default_factory=factory)

        def __post_init__(self):
            calls["post"] += 1

    baseline, before = dict(calls), state(world)
    for _ in range(3):
        fields = creation_fields(("CreatorMetadataProbe",))
        spec = creation_spec(world, ("CreatorMetadataProbe",), position=(2, 3))
        assert spec.components["CreatorMetadataProbe"] == {}
    assert fields[0].factory and not fields[0].required
    fields[0].info.default["sample"] = -99
    assert creation_fields(("CreatorMetadataProbe",))[0].info.default["sample"] != -99
    assert calls == baseline and state(world) == before


def test_required_init_fields_are_visible_and_runtime_or_init_false_fields_omitted(clean_components):
    world = World(8, 6)

    @component
    class CreatorRequiredProbe:
        count: int
        calculated: int = prop(4, init=False)
        runtime: object = prop(None, serialize=False)

    fields = creation_fields(("CreatorRequiredProbe",))
    assert [(field.info.name, field.required, field.factory) for field in fields] == [("count", True, False)]
    with pytest.raises(ValidationError, match="count is required"):
        creation_spec(world, ("CreatorRequiredProbe",))
    for field in ("calculated", "runtime"):
        with pytest.raises(ValidationError, match="not an editable constructor field"):
            creation_spec(world, ("CreatorRequiredProbe",), {"CreatorRequiredProbe": {"count": 3, field: 1}})
    spec = creation_spec(world, ("CreatorRequiredProbe",), {"CreatorRequiredProbe": {"count": 3}})
    session = EditorSession(world)
    entity = create_from_spec(session, spec)
    assert world.get(entity, "CreatorRequiredProbe").count == 3
    assert world.get(entity, "CreatorRequiredProbe").calculated == 4


@pytest.mark.parametrize("values", [
    {"Appearance": {"size": 0}}, {"Appearance": {"size": True}},
    {"Appearance": {"size": float("nan")}}, {"Appearance": {"color": [1, 2]}},
    {"Appearance": {"unknown": 2}}, {"Unselected": {}},
    {"Appearance": [("size", 2), ("size", 3)]},
])
def test_invalid_values_reject_before_any_factory_or_allocator_changes(values, clean_components):
    world = World(8, 6)
    calls = []

    @component
    class CreatorValidationProbe:
        values: list = prop(default_factory=lambda: calls.append("factory") or [])

    baseline, before = list(calls), state(world)
    with pytest.raises(ValidationError):
        creation_spec(world, ("Appearance", "CreatorValidationProbe"), values, position=(2, 3))
    assert calls == baseline and state(world) == before


@pytest.mark.parametrize("name,position", [(123, (1, 1)), ("occupied", (1, 1)),
                                         (None, (-.001, 1)), (None, (8, 1)),
                                         (None, (1, float("inf"))), (None, (True, 1))])
def test_name_and_position_rejections_happen_without_constructors(name, position, clean_components):
    world = World(8, 6)
    world.spawn(name="occupied")
    calls = []

    @component
    class CreatorNoEarlyFactory:
        values: list = prop(default_factory=lambda: calls.append("factory") or [])

    baseline, before = list(calls), state(world)
    with pytest.raises(ValidationError):
        creation_spec(world, ("CreatorNoEarlyFactory",), name=name, position=position)
    assert calls == baseline and state(world) == before


def test_parent_reference_rejects_stale_ids_and_accepts_live_or_none():
    world = World(8, 6)
    parent = world.spawn()
    stale = world.spawn()
    world.despawn(stale)
    before = state(world)
    with pytest.raises(ValidationError, match="not alive"):
        creation_spec(world, ("Parent",), {"Parent": {"entity": stale}})
    assert creation_spec(world, ("Parent",), {"Parent": {"entity": parent}}).components["Parent"]["entity"] == parent
    assert creation_spec(world, ("Parent",), {"Parent": {"entity": 0}}).components["Parent"]["entity"] == 0
    assert state(world) == before


def test_position_override_detachment_and_default_values_stay_omitted():
    world = World(8, 6)
    values = {"Position": {"x": 1, "y": 2}, "Appearance": {"color": [20, 30, 40]}}
    spec = creation_spec(world, creator_components("marker"), values, name="marker", position=(4.25, 3.75))
    values["Appearance"]["color"][0] = 99
    assert spec.components["Position"] == {"x": 4.25, "y": 3.75}
    assert spec.components["Appearance"] == {"color": (20, 30, 40)}
    assert "size" not in spec.components["Appearance"]
    assert creation_spec(world, ("Position",), {"Position": {"x": 2}}).position == (2, 0)
    assert creation_spec(world, ()).position == (4, 3)


@pytest.mark.parametrize("preset", ["marker", "organism", "advanced"])
def test_created_preset_is_one_exact_undo_redo_with_allocator_order_rng_and_spatial(preset):
    world = World(8, 6, seed=39)
    old = world.spawn(Position(1, 1), name="old")
    freed = world.spawn()
    world.despawn(freed)
    session = EditorSession(world)
    before = state(world)
    spec = creation_spec(world, creator_components(preset), name="created", position=(3.25, 4.75))
    entity = create_from_spec(session, spec)
    assert world.name_of(entity) == "created" and session.primary == entity
    assert world.get(entity, Position) == Position(3.25, 4.75)
    assert world.nearby((3.25, 4.75), 0) == [entity]
    assert world.name_of(old) == "old" and len(session.history) == 1
    after = state(world)
    session.undo()
    assert state(world) == before
    session.redo()
    assert state(world) == after


def test_successful_random_factory_runs_once_and_is_rng_neutral_on_create_undo_redo(clean_components):
    world = World(8, 6, seed=43)
    calls = []

    def factory():
        calls.append("factory")
        return {"draw": int(world.rng.integers(0, 1000))}

    @component
    class CreatorRandomProbe:
        payload: dict = prop(default_factory=factory)

    session = EditorSession(world)
    baseline, before = len(calls), state(world)
    rng = world.rng
    rng_state = deepcopy(world.rng.bit_generator.state)
    entity = create_from_spec(session, creation_spec(world, ("CreatorRandomProbe",), position=(2, 2)))
    assert len(calls) == baseline + 1 and world.rng is rng
    assert world.rng.bit_generator.state == rng_state
    value = deepcopy(world.get(entity, "CreatorRandomProbe").payload)
    after = state(world)
    session.undo()
    assert state(world) == before and world.rng is rng
    session.redo()
    assert state(world) == after and world.get(entity, "CreatorRandomProbe").payload == value
    assert len(calls) == baseline + 1


def test_failing_factory_rewinds_rng_and_preserves_allocator_history_and_existing_redo(clean_components):
    world = World(8, 6, seed=46)
    broken = False

    def factory():
        world.rng.random()
        if broken:
            raise RuntimeError("factory rejected")
        return []

    @component
    class CreatorFailureProbe:
        payload: list = prop(default_factory=factory)

    session = EditorSession(world)
    session.create_entity(name="temporary")
    session.undo()
    before, token = state(world), session.history.token
    spec = creation_spec(world, ("CreatorFailureProbe",), position=(2, 2))
    broken = True
    with pytest.raises(RuntimeError, match="factory rejected"):
        create_from_spec(session, spec)
    assert state(world) == before and session.history.token == token and session.history.can_redo


def test_mutated_or_outdated_spec_revalidates_before_factory_runs(clean_components):
    world = World(8, 6)
    calls = []

    @component
    class CreatorRevalidateProbe:
        payload: list = prop(default_factory=lambda: calls.append(1) or [])

    session = EditorSession(world)
    spec = creation_spec(world, ("CreatorRevalidateProbe", "Appearance"), name="later", position=(2, 2))
    world.spawn(name="later")
    baseline, before = len(calls), state(world)
    with pytest.raises(ValidationError, match="already exists"):
        create_from_spec(session, spec)
    assert len(calls) == baseline and state(world) == before
    bad = CreationSpec({"Appearance": {"size": 0}}, None, (2, 2))
    with pytest.raises(ValidationError):
        create_from_spec(session, bad)
    assert state(world) == before
    session.mode = "paused"
    with pytest.raises(EditorModeError):
        create_from_spec(session, spec)
