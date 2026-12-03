# Grid pathfinding

This guide records the available pathfinding contracts in implementation order.
Later sections extend earlier ones.

## Current API through Step 081

Use astar for a single grid search and get_pathfinder(world) for repeated requests
through a shared PathFinder. Routes are lists of integer (x,y) cells, including start and goal. Position
objects and coordinate pairs are floored when converted to cells. Arrays remain
indexed [y,x], with shape (height,width).

An orthogonal edge costs the average of its endpoint costs; a diagonal edge
multiplies that average by sqrt(2). Costs below one remain useful cheap terrain.
Both orthogonal neighbors must be open for a diagonal, so a route cannot slip
through a blocked corner. The starting cell may be blocked; the goal must be
passable even for a same-cell request. Absent terrain gives unit costs without
allocating a layer. Nonpositive blocked terrain costs become zero in path grids;
direct cost arrays must be finite and nonnegative.

```python
import numpy as np
from simworld.pathfinding import PathStats, astar, path_cost

passable = np.ones((3, 5), dtype=bool)
cost = np.ones((3, 5))
cost[0] = 0.1
stats = PathStats()
route = astar(passable, cost, (0, 1), (4, 1), diagonal=False, stats=stats)
assert abs(path_cost(passable, cost, route) - 1.5) < 1e-12
assert (2, 0) in route
assert stats.searches == 1
```

The geometric direct route above costs 4. The longer cheap-terrain route costs
1.5. Scaling the heuristic by the cheapest passable cost lets A* find that route
without overestimating the remaining cost. A fixed neighbor order and monotonic
heap tie counter make route choices repeatable; no world randomness is consumed.

max_nodes limits a search independently of earlier calls. The blueprint's guard
runs after closing a node, so a budget-N failure can count N+1 expansions. A
same-cell result needs no expansions. PathStats accumulates searches,
cache_hits, nodes_expanded and invalidations; cache hits do not add searches or
expansions. A missing/unreachable route returns None; path_cost reports infinity
for missing or invalid routes.

## Cache ownership and terrain changes

PathFinder(world, max_cached=256, diagonal=True, max_nodes=None) holds a weak
reference to its world and caches grids at first use. get_pathfinder(world)
returns the same default finder on repeated calls for that world. The service
uses a WeakKeyDictionary, so it does not keep worlds alive. Construct PathFinder
directly when you need an independent cache with different capacity, diagonal
defaults or a search budget. These custom instances also receive terrain change
notifications and are tracked weakly so they can be collected independently.
Creating a finder does not allocate terrain or build path grids. Calling a
finder after its world has been collected raises ReferenceError. World.find_path
uses that world's shared finder. The public find_path helper also accepts
diagonal and max_nodes options. A non-None node budget performs an independent
search, so a budget failure cannot poison the shared cache.

Successful routes are indexed by goal and diagonal mode. A request starting on
one of those routes can use its suffix without a search. Hits refresh LRU order;
eviction also removes its per-goal index. Failed start/goal/mode queries are
cached, including failures under the finder's configured search budget. Failure
storage clears when its size exceeds four times route capacity. Zero capacity
disables both caches.

Treat every returned route as read-only. A newly searched list is shared with
the cache; suffix hits return slices. Finding a suffix leaves the original route
intact. To modify a route for application use, copy it first.

Terrain API changes now invalidate automatically. set_terrain, fill_terrain,
terrain definition/redefinition/removal and define_layer("terrain") call the
world's change hook after a successful mutation. The hook clears grids, routes,
per-goal indexes and failed pairs for every existing finder in that world. No
service is created by the hook if paths have never been requested. Repainting
an unchanged cell still sends a notification. Invalidation increments that
finder's invalidations counter; searches, cache hits and expansions remain
cumulative. Rebuilding grids afterward does not count a second invalidation.

```python
from simworld import World, get_pathfinder

world = World(3, 1)
world.define_terrain("ground", 0)
world.define_terrain("wall", 1, passable=False)
finder = get_pathfinder(world)
original = finder.find((0, 0), (2, 0))
assert finder.find((1, 0), (2, 0)) == original[1:]
assert finder.stats.searches == 1
world.set_terrain(1, 0, "wall")
assert finder.find((0, 0), (2, 0)) is None
assert finder.stats.searches == 2 and finder.stats.invalidations == 1
assert original == [(0, 0), (1, 0), (2, 0)]
```

## Direct array edits and tick synchronization

Writing layer.data bypasses World mutation APIs. To detect those edits, a finder
remembers a fingerprint containing the terrain array's shape and Adler-32
checksum, the movement-cost and passability tables, and world width/height.
Without a terrain layer it fingerprints the absent plane and uses unit grids.

Before a query uses its cache, the finder compares (world.tick, id(terrain layer))
with its last checked marker. When the marker changes it recomputes the
fingerprint. A changed fingerprint drops every cached result, including failures;
an unchanged fingerprint preserves the grids and paths. Each finder therefore
scans the array at most once per tick during ordinary queries. A different layer
object forces a check even within that tick, so replacing, adding or removing
the terrain layer directly is noticed on the next query.

Raw writes to the same layer within a tick remain invisible until the first
query in the next tick. Use finder.invalidate() to refresh one finder immediately,
or import invalidate_paths(world) from simworld.pathfinding to clear every
existing finder. Both reset the tick marker so the next query reads fresh data,
even if the tick has not advanced. The checksum accepts noncontiguous arrays.

```python
from simworld import World, get_pathfinder
from simworld.pathfinding import invalidate_paths

world = World(3, 1)
world.define_terrain("ground", 0)
world.define_terrain("wall", 1, passable=False)
world.fill_terrain("ground")
finder = get_pathfinder(world)
original = finder.find((0, 0), (2, 0))

world.layers["terrain"].data[0, 1] = 1
assert finder.find((0, 0), (2, 0)) == original  # Same tick: cached terrain.
world.step()
assert finder.find((0, 0), (2, 0)) is None  # First query checks the changed array.

world.layers["terrain"].data[0, 1] = 0
invalidate_paths(world)  # Force an immediate refresh after this raw edit.
assert finder.find((0, 0), (2, 0)) == original
assert finder.stats.invalidations == 2
```

## Navigation actions and brains

GoTo(x, y) requests one movement step along a cached route. Intermediate targets
are the next cell's center. Once the entity is inside the goal cell, it heads
toward the exact requested coordinates. It uses the existing terrain speed,
sliding, bounds and distance-energy rules. An unreachable goal rejects with
"no path"; an entity already within 1e-9 rejects with "arrived". Rejected actions
pay no energy.

GoToBrain(x, y, arrive=0.1, retry=20), also registered as "go_to", submits these
actions automatically. Its state starts as idle, becomes moving while a route
exists, arrived within the configured distance, or no_path after a failed search.
A failure suppresses further requests until tick + retry, even if terrain opens
sooner. Arrival is checked before that wait; a missing Position returns None.
Decisions leave Position unchanged; movement happens in the act stage.

```python
from simworld import Brain, GoToBrain, Position, World

world = World(6, 3)
entity = world.spawn(Position(0.5, 1.5), Brain.of(GoToBrain(4.5, 1.5)))
world.run(8)
assert world.get(entity, Position) == Position(4.5, 1.5)
assert world.get(entity, Brain).get_policy().state == "arrived"
```

The policy cache is runtime state. Changing `Brain.kind` or `Brain.params`
invalidates it, and the next decision constructs a policy for the new
configuration. Direct and nested parameter edits are checked by `get_policy()`;
editor field commands invalidate immediately. Equal configuration and unrelated
field edits preserve a valid cache, including navigation retry state. Undo/redo
restore captured configuration and policy state. Disk saves preserve only the
configuration; reopening starts a fresh navigation policy.

## Independent correctness evidence

The tests compare A* with an exhaustive O(V²) Dijkstra oracle. The oracle scans
unsettled vertices and possible edges directly, computes its own costs with
hypot, and does not call production search, heuristic, neighbor or cost helpers.
Returned paths are also checked independently for adjacency, passability,
corners and total cost.

There are 384 seeded queries across 24 grids and two diagonal modes, plus two
hand-built blocked-start/cheap-detour cases. Both unreachable and reachable
results agree, within 1e-12 tolerance for route costs. These are small-grid
correctness checks; large-scale pathfinding performance remains unmeasured.

The following sections record each step's historical boundary.


## Step 072 — Implement the grid path cost model

Cells are integer (x,y), obtained by flooring coordinate pairs or Position-like objects.
terrain_grids returns fresh (passable,cost) arrays indexed [y,x], with unit fallback and
no new terrain layer when absent. Costs below one remain unchanged; nonpositive blocked
terrain costs normalize to zero. Direct grids must match in two dimensions and contain
finite nonnegative costs; zero-cost cells cannot be entered. path_cost sums
distance*(endpoint costs)/2, permits a blocked start, forbids blocked destinations and
corner cutting, and returns infinity for missing/invalid routes. PathStats records
searches, cache_hits, nodes_expanded and invalidations. Search is Step 073.

## Step 073 — Implement deterministic A-star

astar(passable,cost,start,goal,diagonal=True,max_nodes=None,stats=None) returns a cell
list or None. Goals must be inside and passable, including same-cell requests; blocked
starts may escape. Orthogonal neighbors precede diagonals in a fixed order, and a
monotonic heap tie counter makes equal-cost choices repeatable. Diagonals require both
adjacent orthogonal cells passable. The octile heuristic is scaled by the cheapest
passable cost so sub-unit costs remain admissible. Supplied stats accumulate searches
and expanded nodes; node budgets apply separately to each call. A* does not mutate grids
or consume RNG. Independent optimality proof follows in Step 074.

## Step 074 — Prove path optimality independently

A* optimality agrees with an independent exhaustive Dijkstra implementation on 384
seeded requests across 48 grid/mode combinations, plus blocked-start and cheap-detour
cases in both modes. The oracle does not call production search/cost/neighbor/heuristic
helpers; returned routes are independently checked for adjacency, passability, corner
constraints and total cost. Tests cover both reachable and unreachable queries and
sub-unit costs. This verifies small-grid correctness, not a large-scale performance
claim.

## Step 075 — Cache successful and failed paths

PathFinder(world,max_cached=256,diagonal=True,max_nodes=None) holds a weak reference and
caches grids, routes and failed (start,goal,diagonal) pairs. find floors coordinates,
looks up cached routes by goal/mode and returns a suffix when its start lies on a route.
Hits refresh LRU order and increment cache_hits without searching. Failed storage clears
when it exceeds four times route capacity; zero capacity disables caching. invalidate
clears all cached data and increments invalidations. Treat returned routes as read-only:
newly searched lists are shared with the cache and suffix results are slices. At Step
075 terrain changes require explicit invalidate; the weak per-world service and
automatic hooks/checksums are Step 076, and World.find_path/GoTo execution remain Step
077.

## Step 076 — Invalidate paths after terrain changes

get_pathfinder(world) supplies a lazy, weakly owned shared finder. Terrain API
notifications invalidate shared and custom finders immediately, including grids,
successful routes, goal indexes and failed pairs. Raw terrain writes are detected
by a shape/checksum/table/dimension fingerprint on the first query next tick.
Layer identity changes trigger a check within the same tick. Unchanged
fingerprints preserve cached data; explicit invalidate() or invalidate_paths(world)
forces a refresh without resetting cumulative statistics. Automatic hooks do not
allocate a service for worlds without finders. World.find_path and GoTo execution
remain Step 077.
