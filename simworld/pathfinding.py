"""Deterministic grid paths, independently verified costs and bounded caching."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from heapq import heappop, heappush
from math import floor, inf, sqrt
from operator import index
import weakref
import zlib

import numpy as np

from .terrain import TERRAIN_LAYER


Cell = tuple[int, int]
SQRT2 = sqrt(2)
ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))
DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))


@dataclass
class PathStats:
    searches: int = 0
    cache_hits: int = 0
    nodes_expanded: int = 0
    invalidations: int = 0


def cell_of(position) -> Cell:
    if hasattr(position, "x") and hasattr(position, "y"):
        return floor(position.x), floor(position.y)
    x, y = position
    return floor(x), floor(y)


def _normalize_grids(passable, cost):
    passable, cost = np.asarray(passable, dtype=bool), np.asarray(cost, dtype=float)
    if passable.ndim != 2 or cost.shape != passable.shape:
        raise ValueError("Passability and costs must be matching two-dimensional grids.")
    if np.any(~np.isfinite(cost)) or np.any(cost < 0):
        raise ValueError("Path costs must be finite and non-negative.")
    return passable & (cost > 0), cost


def terrain_grids(world):
    """Return fresh passability/cost planes without allocating absent terrain."""
    if TERRAIN_LAYER not in world.layers:
        shape = (world.height, world.width)
        return np.ones(shape, dtype=bool), np.ones(shape, dtype=float)
    cost = world.terrains.move_cost_grid()
    # Terrain permits nonpositive costs for blocked cells; paths use zero there.
    return _normalize_grids(world.terrains.passable_grid(), np.maximum(cost, 0))


def _inside(cell, width, height):
    return 0 <= cell[0] < width and 0 <= cell[1] < height


def path_cost(passable, cost, path):
    """Measure a legal path; absent, blocked or nonadjacent routes cost infinity."""
    passable, cost = _normalize_grids(passable, cost)
    if path is None:
        return inf
    cells = [cell_of(cell) for cell in path]
    height, width = passable.shape
    if not cells or any(not _inside(cell, width, height) for cell in cells):
        return inf
    if not passable[cells[-1][1], cells[-1][0]]:
        return inf
    total = 0.0
    for (x, y), (nx, ny) in zip(cells, cells[1:]):
        dx, dy = abs(nx - x), abs(ny - y)
        if max(dx, dy) != 1 or not passable[ny, nx]:
            return inf
        if dx and dy and not (passable[y, nx] and passable[ny, x]):
            return inf
        total += (SQRT2 if dx and dy else 1.0) * (cost[y, x] + cost[ny, nx]) * 0.5
    return float(total)


def astar(passable, cost, start, goal, *, diagonal=True, max_nodes=None, stats=None):
    """Find an optimal route with deterministic heap ties and no corner cutting."""
    passable, cost = _normalize_grids(passable, cost)
    if max_nodes is not None:
        max_nodes = index(max_nodes)
        if max_nodes < 0:
            raise ValueError("max_nodes must be non-negative or None.")
    stats = PathStats() if stats is None else stats
    stats.searches += 1
    start, goal = cell_of(start), cell_of(goal)
    height, width = passable.shape
    if not _inside(start, width, height) or not _inside(goal, width, height):
        return None
    if not passable[goal[1], goal[0]]:
        return None
    if start == goal:
        return [start]
    minimum = float(cost[passable].min())

    def heuristic(cell):
        dx, dy = abs(cell[0] - goal[0]), abs(cell[1] - goal[1])
        return minimum * (dx + dy + (SQRT2 - 2) * min(dx, dy))

    pas, cst = passable.tolist(), cost.tolist()
    heap = [(heuristic(start), 0.0, 0, start)]
    best, parent, closed = {start: 0.0}, {}, set()
    tie = 0
    neighbours = ORTHO + DIAG if diagonal else ORTHO
    while heap:
        _, distance, _, current = heappop(heap)
        if current in closed:
            continue
        if current == goal:
            path = [current]
            while current != start:
                current = parent[current]
                path.append(current)
            path.reverse()
            return path
        closed.add(current)
        stats.nodes_expanded += 1
        if max_nodes is not None and len(closed) > max_nodes:
            return None
        x, y = current
        for dx, dy in neighbours:
            next_cell = nx, ny = x + dx, y + dy
            if not _inside(next_cell, width, height) or not pas[ny][nx] or next_cell in closed:
                continue
            if dx and dy and not (pas[y][nx] and pas[ny][x]):
                continue
            step = SQRT2 if dx and dy else 1.0
            candidate = distance + step * (cst[y][x] + cst[ny][nx]) * 0.5
            if candidate < best.get(next_cell, inf):
                best[next_cell], parent[next_cell] = candidate, current
                tie += 1
                heappush(heap, (candidate + heuristic(next_cell), candidate, tie, next_cell))
    return None


@dataclass
class _PathEntry:
    path: list[Cell]
    indices: dict[Cell, int]


class PathFinder:
    """Cache routes and failures without keeping the owning world alive.

    Treat returned routes as read-only. Terrain APIs invalidate immediately;
    direct array edits are detected on the first request in the next tick.
    """

    def __init__(self, world, *, max_cached=256, diagonal=True, max_nodes=None):
        self._world = weakref.ref(world)
        self.max_cached = index(max_cached)
        if self.max_cached < 0:
            raise ValueError("max_cached must be non-negative.")
        self.diagonal, self.max_nodes = bool(diagonal), max_nodes
        self.stats = PathStats()
        self._grids = None
        self._paths = OrderedDict()
        self._by_goal = {}
        self._failed = set()
        self._marker = None
        self._fingerprint = None
        # Custom finders receive terrain notifications too, without being retained.
        _FINDERS.setdefault(world, weakref.WeakSet()).add(self)

    def _sync(self):
        world = self._world()
        if world is None:
            raise ReferenceError("The PathFinder's world no longer exists.")
        layer = world.layers.get(TERRAIN_LAYER)
        marker = (world.tick, id(layer))
        if marker == self._marker:
            return
        fingerprint = (
            None if layer is None else layer.data.shape,
            None if layer is None else zlib.adler32(np.ascontiguousarray(layer.data)),
            tuple(world.terrains._mc), tuple(world.terrains._pass),
            world.width, world.height,
        )
        if self._fingerprint is not None and fingerprint != self._fingerprint:
            self.invalidate()
        if self._grids is None:
            self._grids = terrain_grids(world)
        self._fingerprint, self._marker = fingerprint, marker

    def invalidate(self):
        """Discard grids, routes and failed pairs; retain cumulative statistics."""
        self._grids = None
        self._paths.clear()
        self._by_goal.clear()
        self._failed.clear()
        self._marker = None
        self._fingerprint = None
        self.stats.invalidations += 1

    def _remember(self, path, goal, diagonal):
        if self.max_cached == 0:
            return
        key = (path[0], goal, diagonal)
        self._paths[key] = _PathEntry(path, {cell: i for i, cell in enumerate(path)})
        self._by_goal.setdefault((goal, diagonal), []).append(key)
        if len(self._paths) > self.max_cached:
            evicted, _ = self._paths.popitem(last=False)
            group = (evicted[1], evicted[2])
            self._by_goal[group].remove(evicted)
            if not self._by_goal[group]:
                del self._by_goal[group]

    def find(self, start, goal, *, diagonal=None):
        self._sync()
        start, goal = cell_of(start), cell_of(goal)
        diagonal = self.diagonal if diagonal is None else bool(diagonal)
        for key in self._by_goal.get((goal, diagonal), ()):
            entry = self._paths[key]
            if start in entry.indices:
                self._paths.move_to_end(key)
                self.stats.cache_hits += 1
                return entry.path[entry.indices[start]:]
        pair = (start, goal, diagonal)
        if pair in self._failed:
            self.stats.cache_hits += 1
            return None
        path = astar(*self._grids, start, goal, diagonal=diagonal,
                     max_nodes=self.max_nodes, stats=self.stats)
        if path is None:
            self._failed.add(pair)
            if len(self._failed) > self.max_cached * 4:
                self._failed.clear()
        else:
            self._remember(path, goal, diagonal)
        return path


# Values never own their world. Weak sets also let custom finders be collected.
_SERVICES = weakref.WeakKeyDictionary()
_FINDERS = weakref.WeakKeyDictionary()


def get_pathfinder(world) -> PathFinder:
    """Return a world's shared finder, creating it lazily with default options."""
    finder = _SERVICES.get(world)
    if finder is None:
        finder = PathFinder(world)
        _SERVICES[world] = finder
    return finder


def invalidate_paths(world) -> None:
    """Invalidate existing finders without allocating a service or terrain grid."""
    for finder in _FINDERS.get(world, ()):
        finder.invalidate()


def find_path(world, start, goal, *, diagonal=True, max_nodes=None):
    """Use the shared cache, or perform an independent budget-limited search."""
    if max_nodes is not None:
        return astar(*terrain_grids(world), start, goal,
                     diagonal=diagonal, max_nodes=max_nodes)
    return get_pathfinder(world).find(start, goal, diagonal=diagonal)


def next_target(path, goal_xy):
    """Head for the next cell center, then the exact goal within its cell."""
    if not path:
        return None
    if len(path) == 1:
        return tuple(goal_xy)
    x, y = path[1]
    return x + 0.5, y + 0.5


__all__ = [
    "Cell", "PathStats", "cell_of", "terrain_grids", "path_cost", "astar",
    "PathFinder", "get_pathfinder", "invalidate_paths", "find_path", "next_target",
]
