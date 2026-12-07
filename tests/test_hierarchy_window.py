"""Row windows preserve complete hierarchy ordering and full-ID bindings."""

from dataclasses import FrozenInstanceError

import pytest

from simworld import Appearance, Position, World
from simworld.components import Parent
from simworld.ecs import EntityAllocator
from simworld.editor.hierarchy_model import build_hierarchy_model
from simworld.editor.hierarchy_window import HIERARCHY_WINDOW_LIMIT, hierarchy_window


def test_empty_window_is_immutable_and_has_no_phantom_last_row():
    model = build_hierarchy_model(World())
    window = hierarchy_window(model, start=999)
    assert HIERARCHY_WINDOW_LIMIT == 400
    assert (window.rows, window.start, window.stop, window.total, window.limit, window.max_start) == (
        (), 0, 0, 0, 400, 0)
    with pytest.raises(FrozenInstanceError):
        window.start = 1
    assert model.rows == ()


def test_nonzero_window_reaches_beyond_old_cap_and_keeps_source_row_objects():
    world = World()
    entities = [world.spawn(name=f"Entity {index}") for index in range(1003)]
    model = build_hierarchy_model(world)
    source_rows = model.rows
    first, second = hierarchy_window(model), hierarchy_window(model, start=400)
    assert [row.entity for row in first.rows] == entities[:400]
    assert [row.entity for row in second.rows] == entities[400:800]
    assert (second.start, second.stop, second.total, second.limit, second.max_start) == (400, 800, 1003, 400, 1002)
    assert all(row is model.rows[index + 400] for index, row in enumerate(second.rows))
    assert isinstance(second.rows, tuple) and model.rows is source_rows
    assert len(model.rows) == 1003


@pytest.mark.parametrize("start,limit,expected_start,expected_stop", [
    (-100, 3, 0, 3), (0, 1, 0, 1), (3, 3, 3, 6),
    (6, 400, 6, 7), (7, 2, 6, 7), (10**100, 2, 6, 7),
    (1, 10**100, 1, 7),
])
def test_start_clamps_to_final_row_and_limits_allow_short_tail(start, limit, expected_start, expected_stop):
    world = World()
    for _ in range(7):
        world.spawn()
    model = build_hierarchy_model(world)
    window = hierarchy_window(model, start=start, limit=limit)
    assert (window.start, window.stop, window.max_start) == (expected_start, expected_stop, 6)
    assert window.rows == model.rows[expected_start:expected_stop]
    assert window.limit == limit and window.total == 7


def test_filter_context_and_collapse_projection_define_window_total():
    world = World()
    root = world.spawn(name="Root")
    branch = world.spawn(Parent(root), Position(), name="Branch")
    leaf = world.spawn(Parent(branch), Position(), Appearance(), name="Needle")
    other = world.spawn(Position(), Appearance(), name="Other")
    collapsed = {root, branch}
    plain = build_hierarchy_model(world, collapsed=collapsed)
    assert [row.entity for row in plain.rows] == [root, other]
    window = hierarchy_window(plain, start=1, limit=1)
    assert window.rows == (plain.rows[1],) and window.total == 2
    filtered = build_hierarchy_model(world, text_filter="Needle", components=("Position", "Appearance"),
                                     collapsed=collapsed)
    assert [row.entity for row in filtered.rows] == [root, branch, leaf]
    visible = hierarchy_window(filtered, start=1, limit=2)
    assert visible.rows == filtered.rows[1:] and visible.total == 3
    assert visible.rows[0].context_only and visible.rows[0].parent == root
    assert visible.rows[1].matched and visible.rows[1].parent == branch
    assert collapsed == {root, branch}
    assert [row.entity for row in hierarchy_window(plain).rows] == [root, other]


def test_deep_window_keeps_original_depth_and_parent_outside_the_window():
    world = World()
    entities = [world.spawn()]
    for _ in range(1500):
        entities.append(world.spawn(Parent(entities[-1])))
    model = build_hierarchy_model(world)
    window = hierarchy_window(model, start=1000, limit=400)
    assert [row.entity for row in window.rows] == entities[1000:1400]
    assert window.rows[0].depth == 1000 and window.rows[0].parent == entities[999]
    assert window.rows[-1].depth == 1399 and window.total == 1501
    assert model.rows[0].depth == 0 and len(model.rows) == 1501


def test_window_does_not_retarget_full_generations_or_stale_rows_after_slot_reuse():
    world = World()
    world._alloc = EntityAllocator.from_dict({"generations": [2**25 + 90], "alive": [False], "free": [0]})
    old = world.spawn(name="Old")
    later = world.spawn(name="Later")
    source = build_hierarchy_model(world)
    stale_window = hierarchy_window(source, limit=1)
    world.despawn(old)
    replacement = world.spawn(name="Replacement")
    assert old > 2**53 and replacement != old
    fresh = hierarchy_window(build_hierarchy_model(world), limit=1)
    assert stale_window.rows[0].entity == old
    assert fresh.rows[0].entity == replacement and fresh.rows[0] is not stale_window.rows[0]
    assert source.rows[1].entity == later and stale_window.rows[0] is source.rows[0]


@pytest.mark.parametrize("controls,error", [
    ({"start": True}, TypeError), ({"start": False}, TypeError),
    ({"start": 1.0}, TypeError), ({"start": "1"}, TypeError), ({"start": None}, TypeError),
    ({"limit": True}, TypeError), ({"limit": False}, TypeError),
    ({"limit": 1.0}, TypeError), ({"limit": "1"}, TypeError), ({"limit": None}, TypeError),
    ({"limit": 0}, ValueError), ({"limit": -1}, ValueError),
])
def test_invalid_controls_reject_without_mutating_source(controls, error):
    world = World()
    world.spawn(name="Retained")
    model = build_hierarchy_model(world)
    original = model.rows
    with pytest.raises(error):
        hierarchy_window(model, **controls)
    assert model.rows is original and model.rows[0].label == "Retained"
