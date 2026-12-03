"""Filled rectangle geometry and atomic sparse cell edits."""

import numpy as np
import pytest

from simworld import Position, World
from simworld.editor import Brush, CommandStack, PaintCells, ValidationError
from simworld.editor.painting_tools import rectangle_preview
from tests.editor_helpers import roundtrip, state


@pytest.mark.parametrize("start,end,bounds", [
    ((1.9, .1), (3.1, 2.9), (1, 0, 4, 3)),
    ((3.1, 2.9), (1.9, .1), (1, 0, 4, 3)),
    ((1.1, 1.1), (1.9, 1.9), (1, 1, 2, 2)),
    ((-.1, -.1), (2, 1), (0, 0, 3, 2)),
    ((3, 2), (9, 9), (3, 2, 5, 4)),
    ((-3, -2), (-.1, -.1), None),
    ((5, 0), (8, 2), None),
    ((-1e308, -1e308), (1e308, 1e308), (0, 0, 5, 4)),
])
def test_rectangle_is_inclusive_floored_normalized_clipped_and_pure(start, end, bounds):
    world = World(5, 4, seed=84)
    layer = world.define_layer("heat")
    world.spawn(Position(2, 2))
    before = state(world)
    brush = Brush("circle", 512, "set", 7)
    preview = rectangle_preview(world, "heat", start, end, brush)
    assert preview.bounds == bounds
    assert state(world) == before
    assert "Rectangle" in preview.description and "heat" in preview.description
    expected = () if bounds is None else tuple((x, y) for y in range(bounds[1], bounds[3])
                                              for x in range(bounds[0], bounds[2]))
    assert preview.cells == expected
    stack = CommandStack()
    stack.execute(world, PaintCells("heat", preview.cells, brush, label="Paint rectangle"))
    actual = tuple((int(x), int(y)) for y, x in np.argwhere(layer.data == 7))
    assert actual == preview.cells
    if expected:
        assert len(stack) == 1 and stack.undo_label == "Paint rectangle"
        after = state(world)
        stack.undo(world)
        assert state(world) == before
        stack.redo(world)
        assert state(world) == after
    else:
        assert not stack.can_undo


def test_duplicate_cells_are_sorted_and_add_is_applied_once_with_detached_inputs():
    world = World(4, 3)
    layer = world.define_layer("heat", default=1)
    cells = [[2, 1], [0, 0], [2, 1], [1, 0]]
    brush = Brush(mode="add", value=3)
    command = PaintCells("heat", cells, brush)
    cells[0][0] = 99
    brush.value = 99
    assert command.cells == ((0, 0), (1, 0), (2, 1))
    before = state(world)
    stack = CommandStack()
    stack.execute(world, command)
    assert layer.data[1, 2] == 4 and layer.data[0, 0] == 4
    assert layer.data[2, 2] == 1 and len(stack) == 1
    stack.undo(world)
    assert state(world) == before


@pytest.mark.parametrize("cells", [[[True, 0]], [[0, False]], [[0., 1]], [[1.5, 0]],
                                   [[1]], [[1, 2, 3]], ["12"], [None], None])
def test_invalid_coordinate_shapes_and_types_are_rejected_before_execution(cells):
    with pytest.raises(ValidationError, match="integer coordinate pairs"):
        PaintCells("heat", cells, Brush())


@pytest.mark.parametrize("bad_cell", [(-1, 0), (3, 0), (0, 2), (10**100, 0)])
def test_out_of_bounds_coordinate_rejects_entire_edit_and_history(bad_cell):
    world = World(3, 2)
    world.define_layer("heat")
    before, stack = state(world), CommandStack()
    token = stack.token
    with pytest.raises(ValidationError, match="outside layer"):
        stack.execute(world, PaintCells("heat", [(0, 0), bad_cell], Brush(value=4)))
    assert state(world) == before and stack.token == token and not stack.can_undo


@pytest.mark.parametrize("mode,value", [("set", [2, 3]), ("add", [2, 3]), ("erase", "ignored")])
def test_vector_rectangle_roundtrips_exact_bytes_and_order(mode, value):
    world = World(4, 3, seed=18)
    layer = world.define_layer("flow", dtype="float32", shape=(2,), default=1)
    layer.data[1, 1] = [8.125, 4.25]
    world.spawn(Position(3, 2))
    world.spawn(Position(1, 1))
    brush = Brush(mode=mode, value=value)
    before = state(world)
    preview = rectangle_preview(world, "flow", (0, 0), (2.9, 1.9), brush)
    assert state(world) == before
    roundtrip(world, PaintCells("flow", preview.cells, brush))


def test_terrain_rectangle_uses_names_and_invalidates_navigation_on_commit_only():
    world = World(4, 3)
    world.define_terrain("land", 0, fertility=1)
    world.define_terrain("wall", 1, passable=False, fertility=0)
    world.fill_terrain("land")
    world.terrains.prop_grid("fertility")
    cached = world.terrains._prop_cache[("fertility", 0.0)]
    before = state(world)
    brush = Brush(value="wall")
    preview = rectangle_preview(world, "terrain", (1.1, .1), (1.9, 1.9), brush)
    assert world.terrains._prop_cache[("fertility", 0.0)] is cached
    assert state(world) == before
    stack = CommandStack()
    stack.execute(world, PaintCells("terrain", preview.cells, brush))
    assert not world.terrains.passable_grid()[:2, 1].any()
    assert world.terrains._prop_cache == {}
    stack.undo(world)
    assert state(world) == before


@pytest.mark.parametrize("dtype,value", [("uint64", 2**63 + 321), ("int64", -(2**63) + 321)])
def test_large_integer_vector_values_keep_every_bit(dtype, value):
    world = World(3, 2)
    layer = world.define_layer("wide", dtype=dtype, shape=(2,), default=0)
    brush = Brush(value=[value, value + 1])
    preview = rectangle_preview(world, "wide", (0, 0), (1, 1), brush)
    roundtrip(world, PaintCells("wide", preview.cells, brush))
    PaintCells("wide", preview.cells, brush).do(world)
    assert layer.data[0, 0].tolist() == [value, value + 1]


def test_overflow_at_later_cell_and_invalid_broadcast_validate_before_mutation():
    world = World(3, 2)
    layer = world.define_layer("flow", dtype="float32", shape=(2,), default=0)
    layer.data[0, 1] = [3e38, 3e38]
    before, stack = state(world), CommandStack()
    brush = Brush(mode="add", value=[1e38, 1e38])
    with pytest.raises(ValidationError):
        rectangle_preview(world, "flow", (0, 0), (2, 1), brush)
    with pytest.raises(ValidationError):
        stack.execute(world, PaintCells("flow", [(0, 0), (1, 0)], brush))
    with pytest.raises(ValidationError):
        stack.execute(world, PaintCells("flow", [(0, 0)], Brush(value=[1, 2, 3])))
    assert state(world) == before and not stack.can_undo


def test_rectangle_ignores_brush_radius_and_unaffected_cell_overflow():
    world = World(4, 3)
    layer = world.define_layer("heat", dtype="float32")
    layer.data[0, 0] = 3e38
    before = state(world)
    brush = Brush(radius=512, mode="add", value=1e38)
    preview = rectangle_preview(world, "heat", (2, 2), (2.9, 2.9), brush)
    assert preview.cells == ((2, 2),) and state(world) == before
    PaintCells("heat", preview.cells, brush).do(world)
    assert layer.data[0, 0] == np.float32(3e38)
    assert layer.data[2, 2] == np.float32(1e38)


def test_noop_does_not_allocate_history_and_invalid_preview_endpoints_reject():
    world = World(3, 2)
    world.define_layer("heat", default=2)
    before, stack = state(world), CommandStack()
    token = stack.token
    stack.execute(world, PaintCells("heat", [], Brush(value=3)))
    stack.execute(world, PaintCells("heat", [(0, 0)], Brush(value=2)))
    assert stack.token == token and state(world) == before
    for end in ((float("nan"), 1), (1, float("inf")), (True, 1)):
        with pytest.raises(ValidationError):
            rectangle_preview(world, "heat", (0, 0), end, Brush())
    assert state(world) == before
