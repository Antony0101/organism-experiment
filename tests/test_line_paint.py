"""Line geometry agrees with brush dabs and sparse commands preserve exact data."""
from math import ceil, hypot

import numpy as np
import pytest

from simworld import Position, World
from simworld.editor import Brush, CommandStack, PaintCells, ValidationError, brush_cells
from simworld.editor.painting_tools import line_preview
from tests.editor_helpers import state


@pytest.mark.parametrize('shape', ['circle', 'square'])
@pytest.mark.parametrize('radius', [0, .1, .5, 1.25, 4])
def test_line_matches_union_of_established_brush_dabs_in_both_directions(shape, radius):
    world = World(20, 15, seed=7)
    world.define_layer('heat')
    before = state(world)
    rng = np.random.default_rng(61)
    for _ in range(16):
        start, end = rng.uniform([0, 0], [20, 15], (2, 2))
        start, end = sorted((tuple(start), tuple(end)))
        dx, dy = end[0] - start[0], end[1] - start[1]
        count = max(1, ceil(hypot(dx, dy) * 2))
        expected = set()
        for i in range(count + 1):
            expected.update(brush_cells(shape, start[0] + dx * (i / count), start[1] + dy * (i / count), radius, 20, 15))
        brush = Brush(shape, radius, value=9)
        result = line_preview(world, 'heat', start, end, brush)
        assert set(result.cells) == expected
        assert result == line_preview(world, 'heat', end, start, brush)
        assert result.cells == tuple(sorted(expected, key=lambda cell: (cell[1], cell[0])))
    assert before == state(world)


@pytest.mark.parametrize('shape', ['circle', 'square'])
def test_long_fast_line_has_no_fixed_dab_cap_or_missing_endpoint(shape):
    world = World(1600, 4, seed=3)
    layer = world.define_layer('heat', dtype='uint64', default=2**63 + 5)
    world.spawn(Position(5, 3))
    before = state(world)
    brush = Brush(shape, 0, 'add', 7)
    preview = line_preview(world, 'heat', (.5, 1.5), (1599.5, 1.5), brush)
    assert preview.cells == tuple((x, 1) for x in range(1600))
    assert preview.bounds == (0, 1, 1600, 2) and state(world) == before
    stack = CommandStack()
    stack.execute(world, PaintCells('heat', preview.cells, brush, label='Paint line'))
    assert len(stack) == 1 and stack.undo_label == 'Paint line'
    assert np.all(layer.data[1] == 2**63 + 12)
    after = state(world)
    stack.undo(world)
    assert state(world) == before
    stack.redo(world)
    assert state(world) == after


@pytest.mark.parametrize('start,end,expected', [
    ((-1e308, 2.5), (1e308, 2.5), {(x, 2) for x in range(8)}),
    ((2.5, -1e308), (2.5, 1e308), {(2, y) for y in range(6)}),
    ((-1e308, -1e308), (1e308, 1e308), {(i, i) for i in range(6)}),
    ((-100, -100), (-99, -99), set()),
    ((1.2, 2.8), (1.2, 2.8), {(1, 2)}),
    ((0, 0), (1e-300, 0), {(0, 0)}),
])
def test_clipping_extreme_finite_points_and_zero_length(start, end, expected):
    world = World(8, 6)
    world.define_layer('heat')
    before = state(world)
    result = line_preview(world, 'heat', start, end, Brush(radius=0))
    assert set(result.cells) == expected and before == state(world)
    assert result == line_preview(world, 'heat', end, start, Brush(radius=0))


@pytest.mark.parametrize('shape', ['circle', 'square'])
@pytest.mark.parametrize('mode', ['set', 'add', 'erase'])
def test_vector_values_add_once_per_cell_and_roundtrip(shape, mode):
    world = World(9, 7, seed=8)
    layer = world.define_layer('flow', dtype='float32', shape=(2,), default=[1, 2])
    before = state(world)
    brush = Brush(shape, 2, mode, [3, 4])
    preview = line_preview(world, 'flow', (1.5, 2.5), (7.5, 4.5), brush)
    assert before == state(world)
    stack = CommandStack()
    stack.execute(world, PaintCells('flow', preview.cells, brush))
    expected = [3, 4] if mode == 'set' else [4, 6] if mode == 'add' else [1, 2]
    assert all(np.array_equal(layer.data[y, x], expected) for x, y in preview.cells)
    if mode == 'erase':
        assert not stack.can_undo
    else:
        after = state(world)
        stack.undo(world)
        assert before == state(world)
        stack.redo(world)
        assert after == state(world)


@pytest.mark.parametrize('bad', [(float('nan'), 0), (float('inf'), 0), (0,), 'bad'])
def test_invalid_endpoints_are_rejected_without_mutation(bad):
    world = World(3, 3)
    world.define_layer('heat')
    before = state(world)
    with pytest.raises(ValidationError):
        line_preview(world, 'heat', (1, 1), bad, Brush())
    assert state(world) == before


def test_later_cell_overflow_and_invalid_vector_fail_before_any_write():
    world = World(4, 2)
    layer = world.define_layer('heat', dtype='float32')
    layer.data[0, 3] = 3e38
    before = state(world)
    for brush in [Brush(radius=0, mode='add', value=1e38), Brush(value=[1, 2, 3])]:
        with pytest.raises(ValidationError):
            line_preview(world, 'heat', (.5, .5), (3.5, .5), brush)
        assert before == state(world)


def test_terrain_names_and_wide_brush_cover_exact_cells_without_duplicates():
    world = World(8, 6)
    world.define_terrain('land', 0)
    world.define_terrain('wall', 1, passable=False)
    world.fill_terrain('land')
    before = state(world)
    brush = Brush('square', 512, value='wall')
    preview = line_preview(world, 'terrain', (.5, .5), (7.5, 5.5), brush)
    assert len(preview.cells) == 48 and len(set(preview.cells)) == 48
    assert before == state(world)
    stack = CommandStack()
    stack.execute(world, PaintCells('terrain', preview.cells, brush))
    assert np.all(world.layers['terrain'].data == 1)
    stack.undo(world)
    assert before == state(world)
