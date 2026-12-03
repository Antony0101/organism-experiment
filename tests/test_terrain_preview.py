"""Procedural candidates are deterministic, immutable and detached from play."""

from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from simworld import Position, World, component, prop
from simworld.editor import EditorSession, ValidationError
from simworld.editor.terrain_tools import TerrainPreview, terrain_preview, terrain_signature
from tests.editor_helpers import state


@pytest.fixture
def scene():
    world = World(23, 17, seed=76)
    world.define_terrain("base", 3, color=(30, 80, 40), fertility=1, nested={"values": [1, 2]})
    world.define_terrain("feature", 7, move_cost=2, passable=False, color=(40, 60, 100), fertility=0)
    world.define_terrain("unused", 9)
    world.fill_terrain("unused")
    world.define_layer("heat", default=2)
    world.spawn(Position(2, 3), name="held")
    return world


@pytest.mark.parametrize("recipe", ["noise", "blobs"])
def test_identical_controls_reproduce_bytes_while_seed_changes_candidate(scene, recipe):
    before = state(scene)
    first = terrain_preview(scene, recipe=recipe, seed=71, base="base", feature="feature", scale=5,
                            octaves=3, count=8, radius=(1, 4))
    same = terrain_preview(scene, recipe=recipe, seed=71, base="base", feature="feature", scale=5,
                           octaves=3, count=8, radius=(1, 4))
    other = terrain_preview(scene, recipe=recipe, seed=72, base="base", feature="feature", scale=5,
                            octaves=3, count=8, radius=(1, 4))
    assert first.data.tobytes() == same.data.tobytes()
    assert first.data.tobytes() != other.data.tobytes()
    assert set(np.unique(first.data)) <= {3, 7}
    assert state(scene) == before


def test_preview_has_owned_immutable_bytes_controls_and_no_live_layer_alias(scene):
    radius = [1, 4]
    candidate = terrain_preview(scene, base="base", feature="feature", radius=radius)
    assert isinstance(candidate, TerrainPreview)
    assert (candidate.width, candidate.height, candidate.seed, candidate.recipe) == (23, 17, 0, "noise")
    assert candidate.data.shape == (17, 23) and candidate.data.dtype == np.int16
    assert not candidate.data.flags.writeable
    assert not np.shares_memory(candidate.data, scene.layers["terrain"].data)
    with pytest.raises(ValueError):
        candidate.data[0, 0] = 99
    with pytest.raises(ValueError):
        candidate.data.setflags(write=True)
    with pytest.raises(TypeError):
        candidate.parameters["base"] = "changed"
    with pytest.raises(FrozenInstanceError):
        candidate.seed = 99
    radius[0] = 99
    assert candidate.parameters["radius"] == (1, 4)
    scene.layers["terrain"].data[:] = 9
    assert 9 not in candidate.data


def test_preview_leaves_live_rng_layers_allocator_history_caches_and_references_unchanged(scene):
    session = EditorSession(scene)
    scene.terrains.prop_grid("fertility")
    cached = scene.terrains._prop_cache[("fertility", 0.0)]
    layer, array, rng = scene.layers["terrain"], scene.layers["terrain"].data, scene.rng
    before, token = state(scene), session.history.token
    for recipe in ("noise", "blobs"):
        terrain_preview(scene, recipe=recipe, seed=17, base=3, feature=7)
    assert state(scene) == before and session.history.token == token and not session.dirty
    assert scene.layers["terrain"] is layer and layer.data is array and scene.rng is rng
    assert scene.terrains._prop_cache[("fertility", 0.0)] is cached


def test_live_world_without_terrain_layer_keeps_it_absent():
    world = World(12, 8)
    world.define_terrain("base", 0)
    world.define_terrain("feature", 1)
    assert "terrain" not in world.layers
    before = state(world)
    signature = terrain_signature(world)
    candidate = terrain_preview(world, recipe="blobs", seed=2, base="base", feature="feature", count=0)
    assert np.all(candidate.data == 0)
    assert candidate.terrain_signature == signature
    assert state(world) == before and "terrain" not in world.layers


def test_signature_covers_every_definition_and_deep_property_value_independent_of_grid(scene):
    baseline = terrain_signature(scene)
    scene.layers["terrain"].data[:] = 3
    assert terrain_signature(scene) == baseline
    scene.terrains.by_name["base"].props["nested"]["values"].append(3)
    assert terrain_signature(scene) != baseline
    nested = terrain_signature(scene)
    scene.terrains.by_name["unused"].color = (1, 2, 3)
    assert terrain_signature(scene) != nested


def test_signatures_are_value_based_and_dictionary_insertion_order_independent():
    first, second = World(3, 2), World(3, 2)
    first.define_terrain("base", 0, nested={"a": 1, "b": [2, 3]})
    second.define_terrain("base", 0, nested={"b": [2, 3], "a": 1})
    assert terrain_signature(first) == terrain_signature(second)


def test_generation_copies_terrain_properties_and_never_instantiates_registered_components(scene, clean_components, monkeypatch):
    calls = []

    @component
    class TerrainFactoryProbe:
        payload: list = prop(default_factory=lambda: calls.append("factory") or [])

    baseline, before = list(calls), state(scene)
    from simworld.editor import terrain_tools
    original = terrain_tools.worldgen.terrain_from_noise

    def inspect_candidate(candidate, *args, **kwargs):
        candidate.terrains.by_name["base"].props["nested"]["values"].append(99)
        assert candidate is not scene and candidate.rng is not scene.rng
        return original(candidate, *args, **kwargs)

    monkeypatch.setattr(terrain_tools.worldgen, "terrain_from_noise", inspect_candidate)
    terrain_preview(scene, base="base", feature="feature")
    assert calls == baseline and state(scene) == before


@pytest.mark.parametrize("options", [
    {"seed": -1}, {"seed": True}, {"seed": 1.5},
    {"recipe": "missing"}, {"scale": 0}, {"scale": -1}, {"scale": 4097},
    {"scale": float("nan")}, {"scale": float("inf")}, {"scale": True},
    {"octaves": 0}, {"octaves": 9}, {"octaves": True}, {"octaves": 2.5},
    {"count": -1}, {"count": 1001}, {"count": True}, {"count": 1.5},
    {"radius": (0, 1)}, {"radius": (2, 1)}, {"radius": (1, float("inf"))},
    {"radius": (True, 2)}, {"base": "missing"}, {"feature": 999}, {"base": True},
])
def test_invalid_controls_fail_without_live_changes(scene, options):
    before = state(scene)
    with pytest.raises(ValidationError):
        terrain_preview(scene, **{"base": "base", "feature": "feature", **options})
    assert state(scene) == before


def test_signature_rejects_opaque_or_cyclic_metadata_without_creating_layer():
    world = World(3, 2)
    world.define_terrain("base", 0, unsupported=object())
    with pytest.raises(ValidationError, match="cannot be compared safely"):
        terrain_signature(world)
    world.terrains.by_name["base"].props.clear()
    cycle = []
    cycle.append(cycle)
    world.terrains.by_name["base"].props["cycle"] = cycle
    with pytest.raises(ValidationError, match="cycles"):
        terrain_signature(world)
    assert "terrain" not in world.layers
