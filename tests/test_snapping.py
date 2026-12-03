"""Explicit cell-center snapping preserves group geometry and editor state."""

from math import floor

import pytest

from simworld import Position, World
from simworld.editor import EditorSession, TranslateEntities, ValidationError, translation_preview
from simworld.editor.placement_tools import placement_point, snapped_translation_delta
from tests.editor_helpers import state


@pytest.mark.parametrize("point,expected", [
    ((0, 0), (.5, .5)), ((1.999, 2.1), (1.5, 2.5)),
    ((3.9999, 2.9999), (3.5, 2.5)), (Position(1.1, .1), (1.5, .5)),
])
def test_placement_uses_containing_cell_center_without_world_or_rng_changes(point, expected):
    world = World(4, 3, seed=68)
    before = state(world)
    assert placement_point(world, point, snap=True) == expected
    if hasattr(point, "x"):
        point = point.x, point.y
    assert placement_point(world, point) == point
    assert state(world) == before


@pytest.mark.parametrize("snap", [False, True])
@pytest.mark.parametrize("point", [(-.0001, 0), (0, -.0001), (4, 1), (1, 3), (20, 20),
                                   (float("nan"), 1), (1, float("inf")), (True, 1), (1,)])
def test_negative_outside_and_nonfinite_placement_reject_even_with_snapping(snap, point):
    world = World(4, 3)
    before = state(world)
    with pytest.raises(ValidationError):
        placement_point(world, point, snap=snap)
    assert state(world) == before


@pytest.fixture
def group():
    world = World(10, 8, seed=82, cell_size=1)
    a = world.spawn(Position(2.2, 1.1))
    b = world.spawn(Position(4.9, 3.4))
    session = EditorSession(world)
    return session, a, b


@pytest.mark.parametrize("requested", [(1.1, .3), (-100, -100), (100, 100), (-100, 100), (1e308, -1e308)])
def test_primary_center_stays_feasible_and_fractional_group_offsets_are_preserved(group, requested):
    session, a, b = group
    world = session.world
    before, token = state(world), session.history.token
    delta = snapped_translation_delta(world, [a, b, a], requested)
    targets = translation_preview(world, [a, b], delta)
    (_, ax, ay), (_, bx, by) = targets
    assert bx == floor(bx) + .5 and by == floor(by) + .5
    assert bx - ax == pytest.approx(2.7) and by - ay == pytest.approx(2.3)
    assert 0 <= ax < world.width and 0 <= bx < world.width
    assert 0 <= ay < world.height and 0 <= by < world.height
    assert state(world) == before and session.history.token == token
    assert not session.dirty and not session.history.can_undo


def test_explicit_primary_and_requested_cell_center_control_the_shared_delta(group):
    session, a, b = group
    world = session.world
    delta = snapped_translation_delta(world, [a, b], (1.1, .3), primary=a)
    targets = translation_preview(world, [a, b], delta)
    assert targets[0] == (a, 3.5, 1.5)
    assert targets[1][1:] == pytest.approx((6.2, 3.8))
    last_anchor_delta = snapped_translation_delta(world, [a, b], (1.1, .3))
    assert last_anchor_delta != delta


def test_preview_and_committed_coordinates_agree_and_one_undo_is_exact(group):
    session, a, b = group
    world = session.world
    origins = {a: (2.2, 1.1), b: (4.9, 3.4)}
    before = state(world)
    delta = snapped_translation_delta(world, [a, b], (-100, 100), origins=origins)
    preview = translation_preview(world, [a, b], delta, origins=origins)
    session.execute(TranslateEntities([a, b], delta, origins=origins))
    assert tuple((e, world.get(e, Position).x, world.get(e, Position).y) for e in (a, b)) == preview
    assert len(session.history) == 1
    session.undo()
    assert state(world) == before
    session.redo()
    assert tuple((e, world.get(e, Position).x, world.get(e, Position).y) for e in (a, b)) == preview


@pytest.mark.parametrize("axis", ["x", "y"])
def test_no_grid_center_fits_a_nearly_world_sized_group_and_never_mutates(axis):
    world = World(10, 10)
    a = world.spawn(Position(.1, .1))
    b = world.spawn(Position(9.9 if axis == "x" else .2, 9.9 if axis == "y" else .2))
    before = state(world)
    with pytest.raises(ValidationError, match="No cell center.*turn snapping off"):
        snapped_translation_delta(world, [a, b], (0, 0))
    assert state(world) == before


def test_feasible_centers_use_strict_upper_edge_instead_of_snapping_then_continuous_clamping():
    world = World(5, 4)
    a = world.spawn(Position(1, 1))
    b = world.spawn(Position(4.5, 2))
    delta = snapped_translation_delta(world, [a, b], (100, 0), primary=a)
    preview = translation_preview(world, [a, b], delta)
    assert preview[0][1] == .5
    assert preview[1][1] == 4


def test_stale_origins_invalid_primary_empty_group_and_nonfinite_delta_reject(group):
    session, a, b = group
    world = session.world
    before = state(world)
    calls = [
        lambda: snapped_translation_delta(world, [a, b], (0, 0), origins={a: (0, 0), b: (4.9, 3.4)}),
        lambda: snapped_translation_delta(world, [a, b], (0, 0), primary=999),
        lambda: snapped_translation_delta(world, [], (0, 0)),
        lambda: snapped_translation_delta(world, [a, b], (float("nan"), 0)),
    ]
    for call in calls:
        with pytest.raises(ValidationError):
            call()
    assert state(world) == before
