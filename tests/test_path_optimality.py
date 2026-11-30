"""Independent exhaustive Dijkstra oracle; no production search/cost helpers."""

from math import hypot, inf, isinf

import numpy as np
import pytest


def oracle_cost(passable, cost, start, goal, diagonal):
    """O(V²) Dijkstra by scanning every unsettled cell and every possible edge."""
    rows, columns = passable.shape
    if not passable[goal[1], goal[0]] or cost[goal[1], goal[0]] <= 0:
        return inf
    vertices = {(x, y) for y in range(rows) for x in range(columns)
                if passable[y, x] and cost[y, x] > 0}
    vertices.add(start)
    distance = {vertex: inf for vertex in vertices}
    distance[start] = 0.0
    while vertices:
        current = min(vertices, key=lambda vertex: (distance[vertex], vertex))
        vertices.remove(current)
        if isinf(distance[current]) or current == goal:
            return distance[current] if current == goal else inf
        x, y = current
        for nx, ny in vertices:
            dx, dy = abs(nx - x), abs(ny - y)
            if max(dx, dy) != 1 or (not diagonal and dx + dy != 1):
                continue
            if dx and dy and not (passable[y, nx] and cost[y, nx] > 0
                                  and passable[ny, x] and cost[ny, x] > 0):
                continue
            candidate = distance[current] + hypot(dx, dy) * (float(cost[y, x]) + float(cost[ny, nx])) / 2
            distance[(nx, ny)] = min(distance[(nx, ny)], candidate)
    return inf


def measured_cost(passable, cost, path, diagonal):
    total = 0.0
    assert len(set(path)) == len(path)
    for (x, y), (nx, ny) in zip(path, path[1:]):
        dx, dy = abs(nx - x), abs(ny - y)
        assert max(dx, dy) == 1 and (diagonal or dx + dy == 1)
        assert passable[ny, nx] and cost[ny, nx] > 0
        if dx and dy:
            assert passable[y, nx] and cost[y, nx] > 0
            assert passable[ny, x] and cost[ny, x] > 0
        total += hypot(dx, dy) * (float(cost[y, x]) + float(cost[ny, nx])) / 2
    return total


@pytest.mark.parametrize('diagonal', [False, True])
@pytest.mark.parametrize('seed', range(24))
def test_astar_matches_independent_oracle_on_seeded_small_grids(seed, diagonal):
    from simworld.pathfinding import astar
    rng = np.random.default_rng(seed)
    passable = rng.random((4, 5)) > 0.25
    cost = rng.choice([0.025, 0.1, 0.4, 1., 2., 5.], (4, 5))
    for _ in range(8):
        coordinates = rng.integers((0, 0), (5, 4), size=(2, 2))
        start, goal = tuple(map(int, coordinates[0])), tuple(map(int, coordinates[1]))
        expected = oracle_cost(passable, cost, start, goal, diagonal)
        path = astar(passable, cost, start, goal, diagonal=diagonal)
        if isinf(expected):
            assert path is None
        else:
            assert path is not None and path[0] == start and path[-1] == goal
            assert measured_cost(passable, cost, path, diagonal) == pytest.approx(expected, rel=1e-12, abs=1e-12)


@pytest.mark.parametrize('diagonal', [False, True])
def test_zero_cost_blocked_start_and_cheap_detour_match_oracle(diagonal):
    from simworld.pathfinding import astar
    passable, cost = np.ones((3, 5), bool), np.ones((3, 5))
    cost[0] = 0.05
    passable[1, 0], cost[1, 0] = False, 0
    start, goal = (0, 1), (4, 1)
    path = astar(passable, cost, start, goal, diagonal=diagonal)
    assert measured_cost(passable, cost, path, diagonal) == pytest.approx(oracle_cost(passable, cost, start, goal, diagonal))
