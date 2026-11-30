"""Terrain edits keep shared and independently configured path caches current."""

from copy import deepcopy
import gc
import weakref

import numpy as np
import pytest

from simworld import PathFinder, World
from simworld import pathfinding
from simworld.layers import Layer


def terrain_world():
    world = World(3, 1)
    world.define_terrain("ground", 0)
    world.define_terrain("wall", 1, passable=False)
    world.fill_terrain("ground")
    return world


def test_shared_service_is_world_local_lazy_and_weakly_owned():
    from simworld import get_pathfinder

    world = World(3, 1)
    before = deepcopy(world.rng.bit_generator.state)
    finder = get_pathfinder(world)
    assert get_pathfinder(world) is finder
    assert get_pathfinder(World(3, 1)) is not finder
    assert finder._grids is None
    assert "terrain" not in world.layers
    assert finder.find((0, 0), (2, 0)) == [(0, 0), (1, 0), (2, 0)]
    assert "terrain" not in world.layers
    assert world.rng.bit_generator.state == before
    reference = weakref.ref(world)
    del world
    gc.collect()
    assert reference() is None
    with pytest.raises(ReferenceError):
        finder.find((0, 0), (2, 0))


@pytest.mark.parametrize("edit", ["set", "fill", "replace_layer", "redefine", "undefine"])
def test_terrain_apis_immediately_clear_all_cached_data(edit):
    world = terrain_world()
    finder = pathfinding.get_pathfinder(world)
    original = finder.find((0, 0), (2, 0))
    assert finder.find((0, 0), (3, 0)) is None
    assert finder._grids is not None and finder._paths and finder._by_goal and finder._failed
    searches = finder.stats.searches

    if edit == "set":
        world.set_terrain(1, 0, "wall")
    elif edit == "fill":
        world.fill_terrain("wall")
    elif edit == "replace_layer":
        world.define_layer("terrain", dtype=np.int16, default=1, replace=True)
    elif edit == "redefine":
        world.define_terrain("ground", 0, passable=False)
    else:
        world.terrains.undefine("wall")

    assert finder._grids is None
    assert not finder._paths and not finder._by_goal and not finder._failed
    assert finder.stats.invalidations == 1
    assert finder.stats.searches == searches
    route = finder.find((0, 0), (2, 0))
    if edit == "undefine":
        assert route == original
    else:
        assert route is None
    assert original == [(0, 0), (1, 0), (2, 0)]
    assert finder.stats.searches == searches + 1
    assert finder.stats.invalidations == 1  # Rebuilding is not a second invalidation.


def test_redefinition_releases_cached_failures_and_refreshes_costs():
    world = terrain_world()
    world.fill_terrain("wall")
    finder = pathfinding.get_pathfinder(world)
    assert finder.find((0, 0), (2, 0)) is None
    world.define_terrain("wall", 1, passable=True, move_cost=0.25)
    route = finder.find((0, 0), (2, 0))
    assert route == [(0, 0), (1, 0), (2, 0)]
    assert pathfinding.path_cost(*finder._grids, route) == 0.5
    assert finder.stats.searches == 2 and finder.stats.invalidations == 1


def test_raw_writes_are_detected_next_tick_without_repeated_invalidation():
    world = terrain_world()
    finder = pathfinding.get_pathfinder(world)
    original = finder.find((0, 0), (2, 0))
    world.layers["terrain"].data[0, 1] = 1
    assert finder.find((0, 0), (2, 0)) == original
    assert finder.stats.searches == 1 and finder.stats.invalidations == 0
    world.step()
    assert finder.find((0, 0), (2, 0)) is None
    assert finder.stats.searches == 2 and finder.stats.invalidations == 1
    world.step()
    assert finder.find((0, 0), (2, 0)) is None
    assert finder.stats.searches == 2 and finder.stats.invalidations == 1
    world.layers["terrain"].data[0, 1] = 0
    world.step()
    assert finder.find((0, 0), (2, 0)) == original
    assert finder.stats.searches == 3 and finder.stats.invalidations == 2


def test_checksum_is_evaluated_once_per_tick_and_after_explicit_invalidation(monkeypatch):
    world = terrain_world()
    finder = pathfinding.get_pathfinder(world)
    checksum = pathfinding.zlib.adler32
    calls = []

    def count(data):
        calls.append(world.tick)
        return checksum(data)

    monkeypatch.setattr(pathfinding.zlib, "adler32", count)
    for _ in range(3):
        finder.find((0, 0), (2, 0))
    assert calls == [0]
    grids = finder._grids
    world.step()
    finder.find((0, 0), (2, 0))
    finder.find((1, 0), (2, 0))
    assert calls == [0, 1]
    assert finder._grids is grids
    assert finder.stats.searches == 1 and finder.stats.invalidations == 0
    world.layers["terrain"].data[0, 1] = 1
    pathfinding.invalidate_paths(world)
    assert finder.find((0, 0), (2, 0)) is None
    assert calls == [0, 1, 1]
    assert finder.stats.invalidations == 1 and finder.stats.searches == 2


def test_replacing_layer_directly_is_detected_within_the_same_tick():
    world = terrain_world()
    finder = pathfinding.get_pathfinder(world)
    finder.find((0, 0), (2, 0))
    world.layers["terrain"] = Layer("terrain", 3, 1, dtype=np.int16, default=1)
    assert finder.find((0, 0), (2, 0)) is None
    assert world.tick == 0 and finder.stats.invalidations == 1


def test_raw_layer_creation_and_removal_are_detected_within_the_same_tick():
    world = World(3, 1)
    world.define_terrain("wall", 1, passable=False)
    finder = pathfinding.get_pathfinder(world)
    original = finder.find((0, 0), (2, 0))
    world.layers["terrain"] = Layer("terrain", 3, 1, dtype=np.int16, default=1)
    assert finder.find((0, 0), (2, 0)) is None
    del world.layers["terrain"]
    assert finder.find((0, 0), (2, 0)) == original
    assert "terrain" not in world.layers
    assert world.tick == 0 and finder.stats.invalidations == 2


def test_shape_change_is_detected_even_when_checksum_bytes_are_unchanged():
    world = World(6, 1)
    world.define_layer("terrain", dtype=np.int16)
    finder = pathfinding.get_pathfinder(world)
    assert finder.find((0, 0), (5, 0)) is not None
    world.layers["terrain"].data = world.layers["terrain"].data.reshape(2, 3)
    world.step()
    assert finder.find((0, 0), (5, 0)) is None
    assert finder._grids[0].shape == (2, 3)
    assert finder.stats.invalidations == 1


def test_checksum_accepts_noncontiguous_terrain_data():
    world = terrain_world()
    world.layers["terrain"].data = np.zeros((1, 6), dtype=np.int16)[:, ::2]
    finder = pathfinding.get_pathfinder(world)
    assert finder.find((0, 0), (2, 0)) is not None
    world.layers["terrain"].data[0, 1] = 1
    world.step()
    assert finder.find((0, 0), (2, 0)) is None
    assert finder.stats.invalidations == 1


def test_unit_grid_dimensions_are_refreshed_on_the_next_tick():
    world = World(3, 1)
    finder = pathfinding.get_pathfinder(world)
    assert finder.find((0, 0), (3, 0)) is None
    world.settings.width = 4
    world.step()
    assert finder.find((0, 0), (3, 0)) is not None
    assert finder._grids[0].shape == (1, 4)
    assert "terrain" not in world.layers
    assert finder.stats.invalidations == 1


@pytest.mark.parametrize("definition", [{"move_cost": 0.25}, {"passable": False}])
def test_fingerprint_includes_terrain_tables_when_notification_is_bypassed(monkeypatch, definition):
    world = terrain_world()
    finder = pathfinding.get_pathfinder(world)
    finder.find((0, 0), (2, 0))
    monkeypatch.setattr(world, "_paths_changed", lambda: None)
    world.define_terrain("ground", 0, **definition)
    world.step()
    route = finder.find((0, 0), (2, 0))
    if definition.get("passable") is False:
        assert route is None
    else:
        assert pathfinding.path_cost(*finder._grids, route) == 0.5
    assert finder.stats.invalidations == 1


def test_api_edits_and_manual_hook_refresh_independently_configured_finders():
    world = terrain_world()
    shared = pathfinding.get_pathfinder(world)
    custom = PathFinder(world, diagonal=False, max_cached=1)
    assert pathfinding.get_pathfinder(world) is shared
    for finder in (shared, custom):
        finder.find((0, 0), (2, 0))
    world.set_terrain(1, 0, "wall")
    for finder in (shared, custom):
        assert finder._grids is None
        assert finder.find((0, 0), (2, 0)) is None
        assert finder.stats.invalidations == 1
    world.layers["terrain"].data[0, 1] = 0
    pathfinding.invalidate_paths(world)
    for finder in (shared, custom):
        assert finder.find((0, 0), (2, 0)) is not None
        assert finder.stats.invalidations == 2


def test_tracking_custom_finders_does_not_extend_their_lifetime():
    world = terrain_world()
    finder = PathFinder(world)
    reference = weakref.ref(finder)
    del finder
    gc.collect()
    assert reference() is None
    pathfinding.invalidate_paths(world)


def test_invalidating_an_unused_world_does_not_construct_a_service(monkeypatch):
    world = World(3, 1)

    def unexpected(*args, **kwargs):
        pytest.fail("Terrain edits must not allocate an unused PathFinder.")

    monkeypatch.setattr(pathfinding, "PathFinder", unexpected)
    pathfinding.invalidate_paths(world)
    world.define_terrain("ground", 0)
    world.fill_terrain("ground")
    world.define_layer("terrain", dtype=np.int16, replace=True)
