"""Prefab ghosts describe data without constructing an instance."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
import dataclasses as dc

import pytest

from simworld import World, component, prop
from simworld.editor import EditorSession, ValidationError
from simworld.editor.placement_tools import PrefabPreview, prefab_preview
from simworld.registry import COMPONENTS
from tests.editor_helpers import state


def test_explicit_appearance_and_position_are_detached_and_preview_is_immutable():
    world = World(8, 6)
    world.define_prefab("marker", {"Appearance": {"color": [20, 30, 40], "size": 3}})
    before = state(world)
    preview = prefab_preview(world, "marker", (2.25, 3.75))
    assert isinstance(preview, PrefabPreview)
    assert preview.position == (2.25, 3.75) and preview.color == (20, 30, 40) and preview.size == 3
    assert preview.components == ("Appearance", "Position")
    assert "marker" in preview.description and "Appearance" in preview.description
    assert state(world) == before
    world._prefabs["marker"]["Appearance"]["color"][0] = 99
    assert preview.color == (20, 30, 40)
    with pytest.raises(FrozenInstanceError):
        preview.size = 99


@pytest.mark.parametrize("template", [{}, {"Position": {}}, {"Position": {}, "Appearance": {}}])
def test_missing_appearance_and_static_defaults_match_viewport_white_size_one(template):
    world = World(8, 6)
    world.define_prefab("plain", template)
    preview = prefab_preview(world, "plain", (.1, .1), snap=True)
    assert preview.position == (.5, .5)
    assert preview.color == (255, 255, 255) and preview.size == 1
    assert "Position" in preview.components


def test_repeated_hover_runs_no_factory_constructor_rng_allocation_or_history(clean_components):
    world = World(8, 6, seed=51)
    calls = {"factory": 0, "post": 0}

    def factory():
        calls["factory"] += 1
        return {"draw": int(world.rng.integers(0, 1000))}

    @component
    class GhostFactoryProbe:
        payload: dict = prop(default_factory=factory)

        def __post_init__(self):
            calls["post"] += 1

    world.define_prefab("probe", {"Position": {}, "GhostFactoryProbe": {}})
    session = EditorSession(world)
    baseline, before, token = dict(calls), state(world), session.history.token
    for point in ((0, 0), (2.25, 3.75), (7.999, 5.999)):
        for snap in (False, True):
            preview = prefab_preview(world, "probe", point, snap=snap)
            assert preview.components == ("Position", "GhostFactoryProbe")
    assert calls == baseline and state(world) == before
    assert session.history.token == token and not session.dirty


@pytest.mark.parametrize("point", [(-.0001, 0), (0, -.0001), (8, 1), (1, 6),
                                   (float("nan"), 1), (1, float("inf")), (True, 1)])
@pytest.mark.parametrize("snap", [False, True])
def test_invalid_placement_never_becomes_valid_through_snap(point, snap):
    world = World(8, 6)
    world.define_prefab("marker", {"Appearance": {}})
    before = state(world)
    with pytest.raises(ValidationError):
        prefab_preview(world, "marker", point, snap=snap)
    assert state(world) == before


@pytest.mark.parametrize("appearance", [
    {"color": [256, 0, 0]}, {"color": [1, 2]}, {"color": [float("nan"), 1, 2]},
    {"size": 0}, {"size": True}, {"size": 1.5}, {"unknown": 1},
])
def test_malformed_appearance_has_readable_errors_without_mutation(appearance):
    world = World(8, 6)
    world._prefabs["bad"] = {"Appearance": appearance}
    before = state(world)
    with pytest.raises(ValidationError):
        prefab_preview(world, "bad", (1, 1))
    assert state(world) == before


def test_unknown_prefab_removed_component_unknown_field_and_required_fields_reject(clean_components):
    world = World(8, 6)
    with pytest.raises(ValidationError, match="Unknown prefab"):
        prefab_preview(world, "missing", (1, 1))
    world._prefabs["stale"] = {"RemovedGhostComponent": {}}
    with pytest.raises(ValidationError, match="unknown component"):
        prefab_preview(world, "stale", (1, 1))

    @component
    class RequiredGhostProbe:
        amount: int

    world._prefabs["required"] = {"RequiredGhostProbe": {}}
    with pytest.raises(ValidationError, match="requires field RequiredGhostProbe.amount"):
        prefab_preview(world, "required", (1, 1))
    world._prefabs["unknown"] = {"RequiredGhostProbe": {"amount": 2, "removed": 3}}
    with pytest.raises(ValidationError, match="unknown fields"):
        prefab_preview(world, "unknown", (1, 1))


def test_generated_appearance_requires_explicit_value_without_invoking_factory(clean_components):
    world = World(8, 6)
    calls = []

    @dc.dataclass
    class GeneratedAppearance:
        color: tuple = dc.field(default_factory=lambda: calls.append("factory") or (1, 2, 3))
        size: int = 1

    previous = COMPONENTS.get("Appearance")
    COMPONENTS.register("Appearance", dc.replace(previous, cls=GeneratedAppearance), replace=True)
    world._prefabs["generated"] = {"Appearance": {}}
    before = state(world)
    with pytest.raises(ValidationError, match="explicit Appearance.color"):
        prefab_preview(world, "generated", (1, 1))
    assert calls == [] and state(world) == before
    world._prefabs["generated"]["Appearance"]["color"] = [5, 6, 7]
    assert prefab_preview(world, "generated", (1, 1)).color == (5, 6, 7)
    assert calls == []


def test_placement_overrides_stored_position_without_constructing_or_mutating_template():
    world = World(8, 6)
    world.define_prefab("offset", {"Position": {"x": 1e30, "y": -20}, "Appearance": {}})
    before = deepcopy(world._prefabs)
    preview = prefab_preview(world, "offset", (3.1, 4.9), snap=True)
    assert preview.position == (3.5, 4.5)
    assert world._prefabs == before
