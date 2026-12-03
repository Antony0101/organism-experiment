"""Generated terrain applies as one exact, layer-scoped edit."""

from copy import deepcopy
import dataclasses as dc

import numpy as np
import pytest

from simworld import Appearance, Position, World
from simworld.editor import ApplyGeneratedTerrain, CommandStack, RenameEntity, ValidationError
from simworld.editor.terrain_tools import terrain_preview
from tests.editor_helpers import state


@pytest.fixture
def scene():
    world = World(12, 8, seed=84, cell_size=1)
    world.define_terrain("base", 0, fertility=1)
    world.define_terrain("feature", 1, passable=False, fertility=0)
    world.fill_terrain("base")
    world.define_layer("heat", dtype="float32", default=3, min=1, max=8, tooltip="untouched", shape=(2,))
    world.spawn(Position(1, 1), Appearance(), name="held")
    world.resources["notes"] = {"keep": [1, 2]}
    return world


def candidate(world):
    return terrain_preview(world, seed=4, base="base", feature="feature", scale=3, octaves=2)


def test_apply_undo_redo_exact_bytes_metadata_order_rng_references_and_queues(scene):
    world = scene
    layer, array, heat = world.layers["terrain"], world.layers["terrain"].data, world.layers["heat"]
    layer.min, layer.max, layer.tooltip, layer.color = 0, 1, "held metadata", (4, 5, 6)
    layer.props["nested"] = {"keep": [8, 9]}
    metadata = deepcopy({key: value for key, value in vars(layer).items() if key != "data"})
    refs = {name: (store, tuple(store.values())) for name, store in world._stores.items()}
    world.events.queue.append(object())
    world.actions.queue.append(object())
    world.commands._ops.append(("sentinel", (), {}))
    queues = tuple(world.events.queue), tuple(world.actions.queue), tuple(world.commands._ops)
    rng, resource = world.rng, world.resources["notes"]
    preview, stack = candidate(world), CommandStack()
    before = state(world)
    stack.execute(world, ApplyGeneratedTerrain(preview))
    assert len(stack) == 1 and stack.undo_label == "Apply generated terrain"
    assert array.tobytes() == preview.data.tobytes()
    after = state(world)
    for _ in range(2):
        stack.undo(world)
        assert state(world) == before
        stack.redo(world)
        assert state(world) == after
        assert world.layers["terrain"] is layer and layer.data is array and world.layers["heat"] is heat
        assert {key: value for key, value in vars(layer).items() if key != "data"} == metadata
        assert all(world._stores[name] is store and tuple(store.values()) == values for name, (store, values) in refs.items())
        assert world.rng is rng and world.resources["notes"] is resource
        assert (tuple(world.events.queue), tuple(world.actions.queue), tuple(world.commands._ops)) == queues


def test_absent_terrain_layer_is_created_normally_removed_on_undo_and_reused_on_redo():
    world = World(12, 8)
    world.define_terrain("base", 0)
    world.define_terrain("feature", 1)
    preview = candidate(world)
    assert "terrain" not in world.layers
    before, stack = state(world), CommandStack()
    stack.execute(world, ApplyGeneratedTerrain(preview))
    layer, array, after = world.layers["terrain"], world.layers["terrain"].data, state(world)
    assert layer.kind == "terrain" and layer.dtype == np.int16 and layer.shape == ()
    stack.undo(world)
    assert state(world) == before and "terrain" not in world.layers
    stack.redo(world)
    assert state(world) == after and world.layers["terrain"] is layer and layer.data is array


def test_candidate_bytes_and_parameters_are_copied_on_construction_and_redo_never_runs_recipe(scene, monkeypatch):
    world = scene
    preview = candidate(world)
    mutable = preview.data.copy()
    params = dict(preview.parameters)
    command = ApplyGeneratedTerrain(dc.replace(preview, data=mutable, parameters=params))
    expected = mutable.tobytes()
    mutable[:] = 99
    params["base"] = "changed"
    from simworld.editor import terrain_tools
    monkeypatch.setattr(terrain_tools.worldgen, "terrain_from_noise", lambda *args, **kwargs: pytest.fail("Apply must not regenerate"))
    stack = CommandStack()
    stack.execute(world, command)
    assert world.layers["terrain"].data.tobytes() == expected
    stack.undo(world)
    stack.redo(world)
    assert world.layers["terrain"].data.tobytes() == expected and command.parameters["base"] == "base"


@pytest.mark.parametrize("change", ["signature", "world-dimensions", "unknown-id", "read-only", "wrong-dtype", "vector", "wrong-kind", "wrong-name"])
def test_invalid_apply_preserves_world_existing_redo_and_history(scene, change):
    world = scene
    preview = candidate(world)
    if change == "signature":
        world.define_terrain("extra", 2)
    elif change == "world-dimensions":
        world.settings.width += 1
    elif change == "unknown-id":
        data = preview.data.copy()
        data[0, 0] = 42
        preview = dc.replace(preview, data=data)
    elif change == "read-only":
        world.layers["terrain"].data.setflags(write=False)
    elif change == "wrong-dtype":
        world.layers["terrain"].dtype = np.dtype("float32")
        world.layers["terrain"].data = world.layers["terrain"].data.astype("float32")
    elif change == "vector":
        world.layers["terrain"].shape = (2,)
    elif change == "wrong-kind":
        world.layers["terrain"].kind = "field"
    elif change == "wrong-name":
        world.layers["terrain"].name = "other"
    stack = CommandStack()
    entity = world.entity("held")
    stack.execute(world, RenameEntity(entity, "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    with pytest.raises(ValidationError):
        stack.execute(world, ApplyGeneratedTerrain(preview))
    assert state(world) == before and stack.token == token and stack.can_redo


@pytest.mark.parametrize("malformed", ["type", "float-width", "bool-height", "shape", "dtype", "signature"])
def test_malformed_candidate_rejects_before_world_mutation(scene, malformed):
    preview = candidate(scene)
    if malformed == "type":
        preview = None
    elif malformed == "float-width":
        preview = dc.replace(preview, width=12.)
    elif malformed == "bool-height":
        preview = dc.replace(preview, height=True)
    elif malformed == "shape":
        preview = dc.replace(preview, data=np.zeros((8, 12, 1), dtype=np.int16))
    elif malformed == "dtype":
        preview = dc.replace(preview, data=preview.data.astype(np.int32))
    else:
        preview = dc.replace(preview, terrain_signature="invalid")
    before = state(scene)
    with pytest.raises(ValidationError):
        ApplyGeneratedTerrain(preview)
    assert state(scene) == before


@pytest.mark.parametrize("limits", [(0, 0), (1, 1), (2, 1)])
def test_ids_outside_layer_limits_reject_without_clamping_or_partial_mutation(scene, limits):
    world = scene
    layer = world.layers["terrain"]
    layer.min, layer.max = limits
    before, stack = state(world), CommandStack()
    with pytest.raises(ValidationError, match="limits"):
        stack.execute(world, ApplyGeneratedTerrain(candidate(world)))
    assert state(world) == before and not stack.can_undo


def test_property_path_and_nearby_results_are_valid_on_apply_and_undo(scene):
    world = scene
    route = world.find_path((0, 4), (11, 4))
    assert route
    world.terrains.prop_grid("fertility")
    old_cache = world.terrains._prop_cache[("fertility", 0.0)]
    preview = candidate(world)
    wall = np.zeros((8, 12), dtype=np.int16)
    wall[:, 6] = 1
    stack = CommandStack()
    stack.execute(world, ApplyGeneratedTerrain(dc.replace(preview, data=wall)))
    assert world.terrains._prop_cache == {}
    assert world.find_path((0, 4), (11, 4)) is None
    assert np.all(world.terrains.prop_grid("fertility")[:, 6] == 0)
    assert world.nearby((1, 1), 0) == [world.entity("held")]
    stack.undo(world)
    assert world.terrains._prop_cache == {}
    assert world.find_path((0, 4), (11, 4)) == route
    assert world.terrains.prop_grid("fertility")[4, 6] == 1
    assert world.terrains._prop_cache[("fertility", 0.0)] is not old_cache


@pytest.mark.parametrize("external", ["bytes", "layer", "array", "metadata", "definitions"])
def test_external_changes_before_undo_reject_without_overwriting_them(scene, external):
    world = scene
    stack = CommandStack()
    stack.execute(world, ApplyGeneratedTerrain(candidate(world)))
    layer = world.layers["terrain"]
    if external == "bytes":
        layer.data[0, 0] = 1 - layer.data[0, 0]
    elif external == "layer":
        from simworld.layers import Layer
        world.layers["terrain"] = Layer("terrain", 12, 8, dtype=np.int16, kind="terrain")
    elif external == "array":
        layer.data = layer.data.copy()
    elif external == "metadata":
        layer.tooltip = "external edit"
    else:
        world.terrains.by_name["base"].props["external"] = 1
    before, token = state(world), stack.token
    with pytest.raises(ValidationError):
        stack.undo(world)
    assert state(world) == before and stack.token == token and len(stack) == 1


def test_external_redo_base_changes_and_absent_layer_insertion_are_rejected(scene):
    world = scene
    stack = CommandStack()
    stack.execute(world, ApplyGeneratedTerrain(candidate(world)))
    stack.undo(world)
    world.layers["terrain"].data[0, 0] = 1
    before, token = state(world), stack.token
    with pytest.raises(ValidationError, match="data changed"):
        stack.redo(world)
    assert state(world) == before and stack.token == token and stack.can_redo

    absent = World(12, 8)
    absent.define_terrain("base", 0)
    absent.define_terrain("feature", 1)
    history = CommandStack()
    history.execute(absent, ApplyGeneratedTerrain(candidate(absent)))
    history.undo(absent)
    absent.fill_terrain("base")
    before, token = state(absent), history.token
    with pytest.raises(ValidationError, match="added outside"):
        history.redo(absent)
    assert state(absent) == before and history.token == token and history.can_redo


@pytest.mark.parametrize("absent", [False, True])
def test_late_cache_invalidation_failure_restores_data_layer_order_and_history(scene, absent, monkeypatch):
    world = scene
    preview = candidate(world)
    if absent:
        world.layers.pop("terrain")
    else:
        world.terrains.prop_grid("fertility")
    layers = tuple(world.layers.items())
    cached = dict(world.terrains._prop_cache)
    before, stack = state(world), CommandStack()

    def broken():
        raise RuntimeError("cache callback rejected")

    monkeypatch.setattr(world, "_paths_changed", broken)
    with pytest.raises(RuntimeError, match="cache callback rejected"):
        stack.execute(world, ApplyGeneratedTerrain(preview))
    assert state(world) == before and tuple(world.layers.items()) == layers
    assert not stack.can_undo
    assert world.terrains._prop_cache.keys() == cached.keys()
    assert all(world.terrains._prop_cache[key] is value for key, value in cached.items())


def test_identical_candidate_is_noop_preserving_existing_redo_and_caches(scene):
    world = scene
    preview = candidate(world)
    preview = dc.replace(preview, data=world.layers["terrain"].data.copy())
    world.terrains.prop_grid("fertility")
    cache = world.terrains._prop_cache[("fertility", 0.0)]
    stack = CommandStack()
    stack.execute(world, RenameEntity(world.entity("held"), "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    stack.execute(world, ApplyGeneratedTerrain(preview))
    assert state(world) == before and stack.token == token and stack.can_redo
    assert world.terrains._prop_cache[("fertility", 0.0)] is cache
