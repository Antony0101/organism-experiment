"""Path reuse, bounded storage, manual invalidation and weak world ownership."""

from copy import deepcopy
import gc
from math import sqrt
import weakref

import pytest

from simworld import Position, World


def test_repeated_and_suffix_requests_reuse_one_search_without_consuming_original_path():
    from simworld import PathFinder
    world = World(6, 1)
    before = deepcopy(world.rng.bit_generator.state)
    finder = PathFinder(world)
    path = finder.find((0, 0), (5, 0))
    original = list(path)
    assert finder.find(Position(0.1, 0.1), (5.8, 0.8)) == original
    assert finder.find((2.9, 0.1), (5.1, 0.9)) == original[2:]
    assert path == original
    assert (finder.stats.searches, finder.stats.cache_hits) == (1, 2)
    assert world.rng.bit_generator.state == before


def test_unreachable_pairs_are_cached_without_more_search_or_expansion():
    from simworld import PathFinder
    world = World(3, 1)
    world.define_terrain('land', 0)
    world.define_terrain('wall', 1, passable=False)
    world.set_terrain(1, 0, 'wall')
    finder = PathFinder(world)
    assert finder.find((0, 0), (2, 0)) is None
    expanded = finder.stats.nodes_expanded
    assert finder.find((0, 0), (2, 0)) is None
    assert finder.stats.searches == 1 and finder.stats.cache_hits == 1
    assert finder.stats.nodes_expanded == expanded


def test_lru_eviction_removes_per_goal_lookup_entries():
    from simworld import PathFinder
    world = World(5, 2)
    finder = PathFinder(world, max_cached=2)
    finder.find((0, 0), (1, 0))
    finder.find((0, 0), (2, 0))
    finder.find((0, 0), (1, 0))  # Refresh the oldest route.
    finder.find((0, 0), (3, 0))
    assert finder.stats.searches == 3
    finder.find((0, 0), (2, 0))  # This route was evicted.
    assert finder.stats.searches == 4
    assert len(finder._paths) == 2
    assert sum(len(group) for group in finder._by_goal.values()) == 2


def test_failure_storage_is_bounded_and_zero_capacity_disables_caching():
    from simworld import PathFinder
    world = World(6, 1)
    world.define_terrain('wall', 0, passable=False)
    world.fill_terrain('wall')
    finder = PathFinder(world, max_cached=1)
    for x in range(1, 6):
        assert finder.find((0, 0), (x, 0)) is None
        assert len(finder._failed) <= 4
    world = World(2, 1)
    finder = PathFinder(world, max_cached=0)
    finder.find((0, 0), (1, 0))
    finder.find((0, 0), (1, 0))
    assert finder.stats.searches == 2 and finder.stats.cache_hits == 0


def test_diagonal_modes_have_separate_routes():
    from simworld import PathFinder
    from simworld.pathfinding import path_cost, terrain_grids
    world = World(3, 3)
    finder = PathFinder(world)
    diagonal = finder.find((0, 0), (2, 2))
    orthogonal = finder.find((0, 0), (2, 2), diagonal=False)
    grids = terrain_grids(world)
    assert path_cost(*grids, diagonal) == pytest.approx(2 * sqrt(2))
    assert path_cost(*grids, orthogonal) == 4
    assert finder.stats.searches == 2


def test_explicit_invalidation_discards_paths_failures_and_cached_grids():
    from simworld import PathFinder
    world = World(3, 1)
    world.define_terrain('ground', 0)
    world.define_terrain('wall', 1, passable=False)
    world.terrains.ensure_layer()
    finder = PathFinder(world)
    original = finder.find((0, 0), (2, 0))
    world.layers['terrain'].data[0, 1] = 1
    finder.invalidate()
    assert finder.find((0, 0), (2, 0)) is None
    assert original == [(0, 0), (1, 0), (2, 0)]
    assert finder.stats.searches == 2 and finder.stats.invalidations == 1


def test_finder_does_not_keep_its_world_alive():
    from simworld import PathFinder
    world = World()
    reference = weakref.ref(world)
    finder = PathFinder(world)
    del world
    gc.collect()
    assert reference() is None
    with pytest.raises(ReferenceError):
        finder.find((0, 0), (1, 1))


def test_multiple_routes_to_one_goal_survive_partial_lru_eviction():
    from simworld import PathFinder
    world = World(5, 3)
    finder = PathFinder(world, max_cached=2)
    goal = (4, 1)
    finder.find((0, 0), goal)
    second = finder.find((0, 2), goal)
    assert finder.find((0, 2), goal) == second
    finder.find((4, 2), (0, 1))  # Evict the first route while retaining the second.
    searches = finder.stats.searches
    assert finder.find((0, 2), goal) == second
    assert finder.stats.searches == searches
    assert len(finder._by_goal[(goal, True)]) == 1
