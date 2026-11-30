"""Deterministic grid search with bounded expansion and cheap-terrain heuristics."""

from copy import deepcopy
from math import sqrt

import numpy as np
import pytest


@pytest.mark.parametrize('diagonal,expected', [(False, 6), (True, 3 * sqrt(2))])
def test_open_grid_search_and_inputs_remain_unchanged(diagonal, expected):
    from simworld.pathfinding import PathStats, astar, path_cost
    passable, cost = np.ones((4, 4), bool), np.ones((4, 4))
    before = deepcopy((passable, cost))
    stats = PathStats()
    path = astar(passable, cost, (0, 0), (3, 3), diagonal=diagonal, stats=stats)
    assert path[0] == (0, 0) and path[-1] == (3, 3)
    assert path_cost(passable, cost, path) == pytest.approx(expected)
    assert stats.searches == 1 and stats.nodes_expanded > 0
    np.testing.assert_array_equal(passable, before[0])
    np.testing.assert_array_equal(cost, before[1])


def test_blocked_start_escapes_but_goals_and_corners_are_respected():
    from simworld.pathfinding import astar
    passable, cost = np.ones((2, 2), bool), np.ones((2, 2))
    passable[0, 0], cost[0, 0] = False, 0
    assert astar(passable, cost, (0, 0), (1, 0)) == [(0, 0), (1, 0)]
    assert astar(passable, cost, (1, 0), (0, 0)) is None
    passable[0, 1] = passable[1, 0] = False
    assert astar(passable, cost, (0, 0), (1, 1)) is None


def test_outside_unreachable_empty_and_same_cell_cases():
    from simworld.pathfinding import astar
    passable, cost = np.ones((3, 4), bool), np.ones((3, 4))
    assert astar(passable, cost, (1, 1), (1, 1)) == [(1, 1)]
    assert astar(passable, cost, (-1, 0), (1, 1)) is None
    assert astar(passable, cost, (0, 0), (4, 0)) is None
    passable[:, 2] = False
    assert astar(passable, cost, (0, 0), (3, 0)) is None
    assert astar(np.ones((0, 0), bool), np.ones((0, 0)), (0, 0), (0, 0)) is None


def test_cheap_detour_beats_shorter_geometric_route():
    from simworld.pathfinding import astar, path_cost
    passable, cost = np.ones((3, 5), bool), np.ones((3, 5))
    cost[0] = 0.1
    path = astar(passable, cost, (0, 1), (4, 1), diagonal=False)
    assert path_cost(passable, cost, path) == pytest.approx(1.5)
    assert (2, 0) in path


def test_ties_are_repeatable_and_node_budget_is_per_search():
    from simworld.pathfinding import PathStats, astar
    passable, cost = np.ones((3, 3), bool), np.ones((3, 3))
    expected = [(0, 0), (1, 0), (2, 0), (2, 1)]
    assert all(astar(passable, cost, (0, 0), (2, 1), diagonal=False) == expected for _ in range(4))
    stats = PathStats()
    assert astar(np.ones((1, 10), bool), np.ones((1, 10)), (0, 0), (9, 0), max_nodes=2, stats=stats) is None
    assert stats.searches == 1 and stats.nodes_expanded == 3
    assert astar(passable, cost, (1, 1), (1, 1), max_nodes=0, stats=stats) == [(1, 1)]
