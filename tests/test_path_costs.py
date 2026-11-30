"""The grid cost model is independent of search and cache behavior."""

from math import inf, sqrt

import numpy as np
import pytest

from simworld import Position, World


def test_no_terrain_grids_are_unit_cost_without_creating_a_layer():
    from simworld.pathfinding import PathStats, cell_of, terrain_grids
    world = World(5, 3)
    passable, cost = terrain_grids(world)
    assert passable.shape == cost.shape == (3, 5)
    np.testing.assert_array_equal(passable, True)
    np.testing.assert_array_equal(cost, 1)
    assert 'terrain' not in world.layers
    assert cell_of(Position(2.9, -0.1)) == (2, -1)
    assert vars(PathStats()) == dict(searches=0, cache_hits=0, nodes_expanded=0, invalidations=0)


def test_terrain_grids_preserve_cheap_costs_and_block_zero_cost_cells():
    from simworld.pathfinding import terrain_grids
    world = World(4, 1)
    world.define_terrain('cheap', 0, move_cost=0.25)
    world.define_terrain('zero', 1, move_cost=0, passable=False)
    world.define_terrain('wall', 2, move_cost=2, passable=False)
    world.define_terrain('negative', 3, move_cost=-2, passable=False)
    world.terrains.ensure_layer().data[:] = [[0, 1, 2, 3]]
    passable, cost = terrain_grids(world)
    np.testing.assert_array_equal(passable, [[True, False, False, False]])
    np.testing.assert_allclose(cost, [[0.25, 0, 2, 0]])


def test_path_cost_averages_endpoints_for_orthogonal_and_diagonal_edges():
    from simworld.pathfinding import path_cost
    passable, cost = np.ones((2, 3), bool), np.ones((2, 3))
    cost[0, 0], cost[1, 1] = 0.5, 2
    assert path_cost(passable, cost, [(0, 0), (1, 1), (2, 1)]) == pytest.approx(1.25 * sqrt(2) + 1.5)
    assert path_cost(passable, cost, [(0, 0)]) == 0
    assert path_cost(passable, cost, None) == inf


def test_path_cost_allows_blocked_start_but_rejects_invalid_steps_and_corners():
    from simworld.pathfinding import path_cost
    passable = np.array([[False, True], [True, True]])
    cost = np.array([[0., 2.], [1., 1.]])
    assert path_cost(passable, cost, [(0, 0), (1, 0)]) == 1
    assert path_cost(passable, cost, [(1, 0), (0, 0)]) == inf
    assert path_cost(passable, cost, [(-1, 0), (1, 0)]) == inf
    passable[0, 1] = False
    assert path_cost(passable, cost, [(0, 0), (1, 1)]) == inf


def test_path_cost_rejects_incompatible_or_negative_grids():
    from simworld.pathfinding import path_cost
    with pytest.raises(ValueError):
        path_cost(np.ones((2, 2), bool), np.ones((2, 3)), [(0, 0)])
    with pytest.raises(ValueError):
        path_cost(np.ones((2, 2), bool), -np.ones((2, 2)), [(0, 0)])
