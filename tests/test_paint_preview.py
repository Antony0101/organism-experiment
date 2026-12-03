"""Brush previews agree with command geometry and remain read-only."""

from dataclasses import FrozenInstanceError

import numpy as np
import pytest

from simworld import Position, World
from simworld.editor import Brush, EditorSession, PaintLayer, ValidationError
from simworld.editor.painting_tools import PaintPreview, brush_preview
from tests.editor_helpers import state


@pytest.mark.parametrize("shape", ["circle", "square"])
@pytest.mark.parametrize("point,radius", [
    ((0.0, 0.0), 0), ((1.1, 2.1), 0), ((6.999, 3.999), 0),
    ((0.1, 0.1), 1.5), ((6.9, 3.9), 2), ((-0.2, 1.1), 1),
    ((-2, -2), 0), ((20, 20), 1),
])
def test_preview_cells_match_actual_changed_cells_at_edges(shape, point, radius):
    world = World(7, 4, seed=4)
    layer = world.define_layer("heat", dtype="float32", default=0)
    session = EditorSession(world)
    brush = Brush(shape, radius, "set", 3)
    before = state(world)
    token = session.history.token
    preview = brush_preview(world, "heat", point, brush)
    assert state(world) == before and session.history.token == token
    assert not session.history.can_undo
    session.execute(PaintLayer("heat", *point, brush))
    changed = tuple((int(x), int(y)) for y, x in np.argwhere(layer.data != 0))
    assert preview.cells == changed
    if changed:
        assert preview.bounds == (min(x for x, y in changed), min(y for x, y in changed),
                                  max(x for x, y in changed) + 1, max(y for x, y in changed) + 1)
        session.undo()
        assert state(world) == before
    else:
        assert preview.bounds is None


@pytest.mark.parametrize("zoom", [.05, .5, 8, 73, 400])
def test_hover_through_camera_is_neutral_and_zoom_independent(zoom):
    world = World(7, 4, seed=53)
    world.define_layer("flow", shape=(2,), dtype="float32")
    session = EditorSession(world)
    session.brush = Brush("circle", .8, "set", [2, 3])
    camera = session.viewport.camera
    camera.set_zoom(zoom)
    point = (.125, 3.875)
    screen = camera.world_to_screen(*point)
    before, token = state(world), session.history.token
    preview = brush_preview(world, "flow", camera.screen_to_world(*screen), session.brush)
    assert preview == brush_preview(world, "flow", point, session.brush)
    assert state(world) == before and session.history.token == token
    assert session.brush.value == [2, 3]
    assert session.selection == [] and session.tool == "select"


@pytest.mark.parametrize("mode,value,initial", [
    ("set", [4, 6], 1), ("add", [4, 6], 1), ("erase", "unused", 3),
])
def test_vector_preview_uses_command_broadcast_and_erase_rules(mode, value, initial):
    world = World(3, 2)
    layer = world.define_layer("flow", shape=(2,), dtype="float32", default=0)
    layer.data.fill(initial)
    brush = Brush("square", 1, mode, value)
    before = state(world)
    preview = brush_preview(world, "flow", (.5, .5), brush)
    assert state(world) == before
    PaintLayer("flow", .5, .5, brush).do(world)
    mask = np.any(layer.data != initial, axis=-1)
    assert preview.cells == tuple((int(x), int(y)) for y, x in np.argwhere(mask))


def test_terrain_names_and_python_position_follow_command_rules_without_invalidating_cache():
    world = World(3, 2)
    world.define_terrain("land", 0, fertility=1)
    world.define_terrain("water", 1, fertility=0)
    world.fill_terrain("land")
    world.terrains.prop_grid("fertility")
    cached = world.terrains._prop_cache[("fertility", 0.0)]
    before = state(world)
    preview = brush_preview(world, "terrain", Position(1.1, .1), Brush(radius=0, value="water"))
    assert preview.cells == ((1, 0),)
    assert "terrain" in preview.description and "water" in preview.description
    assert state(world) == before
    assert world.terrains._prop_cache[("fertility", 0.0)] is cached
    with pytest.raises(ValidationError):
        brush_preview(world, "terrain", (1, 1), Brush(value="missing"))
    assert state(world) == before


def test_preview_is_frozen_and_contains_only_detached_immutable_geometry():
    world = World(2, 2)
    world.define_layer("heat")
    preview = brush_preview(world, "heat", (.1, .1), Brush(radius=0, value=3))
    assert isinstance(preview, PaintPreview)
    assert preview.cells == ((0, 0),) and preview.bounds == (0, 0, 1, 1)
    assert all(word in preview.description for word in ("heat", "set", "3", "1 cells", "bounds"))
    with pytest.raises(FrozenInstanceError):
        preview.description = "modified"


@pytest.mark.parametrize("point", [(float("nan"), 1), (1, float("inf")), (True, 1), (1,), "1, 2"])
def test_invalid_positions_are_validation_errors_without_mutation(point):
    world = World(2, 2)
    world.define_layer("heat")
    before = state(world)
    with pytest.raises(ValidationError):
        brush_preview(world, "heat", point, Brush())
    assert state(world) == before


@pytest.mark.parametrize("value", [[1, 2, 3], float("nan"), {"bad": 1}, "text"])
def test_invalid_values_fail_even_for_off_grid_empty_footprint(value):
    world = World(2, 2)
    world.define_layer("flow", shape=(2,))
    before = state(world)
    with pytest.raises(ValidationError):
        brush_preview(world, "flow", (-100, -100), Brush(radius=0, value=value))
    assert state(world) == before


@pytest.mark.parametrize("dtype", ["complex64", "U4", object])
def test_unsupported_layer_dtype_rejected_without_layer_change(dtype):
    world = World(2, 2)
    layer = world.define_layer("unsupported", dtype=dtype)
    before = layer.data.copy()
    with pytest.raises(ValidationError, match="real numeric"):
        brush_preview(world, "unsupported", (1, 1), Brush())
    np.testing.assert_array_equal(layer.data, before)


def test_unknown_layer_invalid_brush_and_invalidated_brush_rejected():
    world = World(2, 2)
    world.define_layer("heat")
    with pytest.raises(ValidationError, match="Unknown paint layer"):
        brush_preview(world, "missing", (1, 1), Brush())
    with pytest.raises(ValidationError, match="requires a Brush"):
        brush_preview(world, "heat", (1, 1), {})
    brush = Brush()
    brush.radius = -1
    with pytest.raises(ValidationError):
        brush_preview(world, "heat", (1, 1), brush)
