"""Cell sampling is precise, detached and observational."""

from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from simworld import Position, World
from simworld.editor import EditorSession, ValidationError
from simworld.editor.painting_tools import SampledCell, sample_cell
from tests.editor_helpers import state


@pytest.mark.parametrize("point,cell", [
    ((0, 0), (0, 0)), ((.999, .999), (0, 0)), ((1.0, 1.0), (1, 1)),
    ((3.9999, 2.9999), (3, 2)), (Position(2.1, .1), (2, 0)),
])
def test_sample_floors_world_coordinates_and_preserves_history_world_rng(point, cell):
    world = World(4, 3, seed=28)
    layer = world.define_layer("heat", dtype="float32")
    layer.data[:] = np.arange(12).reshape(3, 4)
    session = EditorSession(world)
    before, token = state(world), session.history.token
    sample = sample_cell(world, "heat", point)
    assert isinstance(sample, SampledCell)
    assert sample.layer == "heat" and sample.cell == cell
    assert type(sample.value) is float and sample.value == layer.data[cell[1], cell[0]]
    assert "float32" in sample.description and "heat" in sample.description
    assert state(world) == before and session.history.token == token
    assert not session.history.can_undo and not session.dirty


@pytest.mark.parametrize("dtype,value,python_type", [
    ("uint64", 2**63 + 123, int), ("int64", -(2**63) + 123, int),
    ("int16", -17, int), ("bool", True, bool), ("float32", 1.25, float),
])
def test_sample_scalars_use_native_python_types_without_integer_precision_loss(dtype, value, python_type):
    world = World(2, 2)
    layer = world.define_layer("value", dtype=dtype, default=value)
    before = state(world)
    sample = sample_cell(world, "value", (.5, .5))
    assert type(sample.value) is python_type
    assert sample.value == value
    assert state(world) == before and layer.data[0, 0] == value


@pytest.mark.parametrize("shape,value,dtype", [
    ((2,), [1.25, 2.5], "float32"),
    ((2, 2), [[2**63 + 1, 2**63 + 2], [2**63 + 3, 2**63 + 4]], "uint64"),
])
def test_vector_samples_are_detached_nested_python_lists(shape, value, dtype):
    world = World(2, 2)
    layer = world.define_layer("flow", dtype=dtype, shape=shape)
    layer.data[1, 0] = value
    before = state(world)
    sample = sample_cell(world, "flow", (.1, 1.1))
    assert sample.value == value and type(sample.value) is list
    assert str(shape) in sample.description and dtype in sample.description
    if len(shape) == 1:
        sample.value[0] = -99
    else:
        sample.value[0][0] = -99
    assert state(world) == before
    assert sample_cell(world, "flow", (.1, 1.1)).value == value
    layer.data[1, 0] = 3
    assert sample.value != layer.data[1, 0].tolist()


def test_known_and_unknown_terrain_ids_are_readable_without_refreshing_property_caches():
    world = World(2, 2)
    world.define_terrain("land", 0, fertility=1)
    world.define_terrain("water", 1, fertility=0)
    world.fill_terrain("land")
    world.layers["terrain"].data[0, 1] = 1
    world.layers["terrain"].data[1, 1] = 42
    world.terrains.prop_grid("fertility")
    cached = world.terrains._prop_cache[("fertility", 0.0)]
    before = state(world)
    known = sample_cell(world, "terrain", (1.1, .1))
    unknown = sample_cell(world, "terrain", (1.1, 1.1))
    assert known.value == 1 and "'water' (id 1)" in known.description
    assert unknown.value == 42 and "unknown terrain id 42" in unknown.description
    assert world.terrains._prop_cache[("fertility", 0.0)] is cached
    assert state(world) == before


@pytest.mark.parametrize("point", [(-.001, 0), (0, -.001), (4, 1), (1, 3),
                                        (1e300, 1), (float("nan"), 1), (1, float("inf")),
                                        (True, 1), (1,), "1, 2"])
def test_outside_or_invalid_coordinates_fail_without_changes(point):
    world = World(4, 3)
    world.define_layer("heat")
    before = state(world)
    with pytest.raises(ValidationError):
        sample_cell(world, "heat", point)
    assert state(world) == before


@pytest.mark.parametrize("dtype", ["complex64", "U4", object])
def test_unsupported_dtype_rejected_without_read_side_effects(dtype):
    world = World(2, 2)
    layer = world.define_layer("unsupported", dtype=dtype)
    before = layer.data.copy()
    with pytest.raises(ValidationError, match="real numeric"):
        sample_cell(world, "unsupported", (0, 0))
    np.testing.assert_array_equal(layer.data, before)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_nonfinite_values_cannot_become_active_paint_values(value):
    world = World(2, 2)
    layer = world.define_layer("heat", default=value)
    before = layer.data.tobytes()
    with pytest.raises(ValidationError, match="finite Python numbers"):
        sample_cell(world, "heat", (0, 0))
    assert layer.data.tobytes() == before


def test_missing_layer_and_frozen_result_metadata():
    world = World(2, 2)
    world.define_layer("heat")
    with pytest.raises(ValidationError, match="Unknown sample layer"):
        sample_cell(world, "missing", (0, 0))
    with pytest.raises(ValidationError):
        sample_cell(world, [], (0, 0))
    sample = sample_cell(world, "heat", (0, 0))
    with pytest.raises(FrozenInstanceError):
        sample.cell = (1, 1)
