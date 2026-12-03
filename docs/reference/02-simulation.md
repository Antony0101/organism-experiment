# Simulation services: grids, behavior and navigation

This chapter explains the simulation interfaces implemented in the current
`simworld` package. It describes executable engine behavior, including its
boundaries, rather than features proposed for the Editor v2 roadmap. The API
appendix supplies the complete signature inventory; this chapter explains how
the major calls work together and what callers must preserve.

## 1. How a simulation decision becomes a change

A useful starting point is an organism standing in a field of food. Its
`Position` component says where it is. A `Brain` component describes a decision
policy. A field layer stores food quantities at grid cells. A policy can inspect
these values and return `Consume("food", 1)`. It has requested a change; it has
not removed food. During the action stage the action processor verifies the
request, removes the amount actually available and emits a `consumed` event.
If the metabolism module is loaded, its event handler converts that amount to
energy. Later in the same step, the resources module can regrow food and the
metabolism system can burn basal energy.

The default stages are `input`, `sense`, `decide`, `act`, `update`, `late`.
Core spatial synchronization runs at `sense/-100`, brain decisions at
`decide/0`, action processing at `act/0`, and a second spatial synchronization
at `late/100`. Systems within a stage use their configured order and stable
registration ordering. Deferred ECS commands apply after each system. Events
dispatch at each stage boundary, followed by another command application.
Consequently a consumed-food event from `act` affects energy before basal burn
in `update`.

During a step, systems and policies see the current tick. `World.step()` adds
the elapsed time and increments the tick only after the scheduled pass
succeeds. A temporary `step(dt=...)` applies for that pass and the prior `dt`
is restored afterward. An exception does not roll back changes already made;
a failed step is not a transaction.

```python
from simworld import Consume, Energy, Metabolism, Position, World

world = World(3, 3, modules=("metabolism",))
food = world.define_field("food", initial=2)
organism = world.spawn(Position(1.5, 1.5), Energy(8, 10),
                       Metabolism(basal=2, diet={"food": 3}))
world.act(organism, Consume("food", 99))
assert food.get(1, 1) == 2  # Submission has not executed the request.
world.step(dt=0.5)
assert food.get(1, 1) == 0
assert world.get_energy(organism) == 9  # Gain 6, cap at 10, then burn 1.
```

## 2. Coordinates and layer storage

World interfaces use `(x, y)`. NumPy arrays use `[y, x]`. A world of width 5
and height 3 has five columns and three rows. Cell `(2, 1)` covers
`[2, 3) × [1, 2)`; its center is `(2.5, 1.5)`. Rendering places the origin at
the top left, so x increases rightward and y downward. Coordinate-based layer
access uses `floor`: `-0.2` belongs to cell -1 and is outside the world.

`World.define_layer(name, dtype=float, default=0, *, shape=(), ...)` creates a
`Layer` using the world's dimensions. It fails with `DuplicateNameError` when
the name already exists unless `replace=True` is supplied. A replacement
installs a new layer; an old variable or array view continues to refer to the
old data. Look up `world.layers[name]` again when following replacements.

| Interface | Meaning |
| --- | --- |
| `layer.data` | Mutable NumPy array; shape `(height, width, *shape)` |
| `dtype` | NumPy storage type, such as float or `int16` |
| `shape=()` | One scalar per cell |
| `shape=(2,)` | Two values per cell, such as a vector |
| `kind="layer"` | General data; automatic resources updates skip it |
| `kind="field"` | A field eligible for resources updates |
| `min`, `max` | Float write/clamp limits, rather than universal validation |
| `props` | Additional metadata used by modules or application code |

`World.define_field()` is the convenient float-field interface. It defaults
to `initial=0.0`, `min=0.0`, no maximum and zero decay, diffusion and regrowth.
A nonzero `regrow` requires `max`. A named `regrow_by` property must already
exist on at least one terrain definition. These prerequisites are checked
again during resources updates because definitions can change later.

```python
from simworld import Position, World

world = World(5, 3)
food = world.define_field("food", initial=2, max=10)
food.set(2.8, 1.2, 20)
assert food.get(Position(2.5, 1.5)) == 10
assert food.data[1, 2] == 10
assert food.add((2, 1), -3) == -3
assert food.take(2, 1, 100) == 7
assert food.get(-0.2, 1, default=0) == 0
```

### Cell access, arithmetic and ownership

`get(x, y)` also accepts a pair or Position-like object. Outside the grid it
raises `OutOfBoundsError`, unless an explicit `default=` is provided. `set`
accepts `set(x, y, value)` or `set(position_or_pair, value)`. Bounds are checked
before writing. Float values are clipped to configured limits. Integer layers
do not receive that float clamping.

`add` returns the signed amount that actually changed after conversion and
clamping. `take` returns the actual amount removed, respecting `min` or zero
when no minimum exists. A negative take amount raises `SimWorldError`.
Integer removal rounds down so taking 0.8 from an integer cell removes zero,
rather than accidentally removing a whole unit. Both operations require
scalar cells; vector-cell arithmetic raises `SimWorldError`.

`fill(value)` changes the full array in place and calls `clamp()`. `total()`
and `mean()` reduce across all dimensions, including vector dimensions.
`layer[y, x]` and `layer.data[y, x]` deliberately use raw NumPy indexing:
negative indices wrap as NumPy normally does, and writes bypass coordinate
checks and range clamping. Vector `get` results can also be array views. Copy
data when an independent value is required.

### Sampling, neighborhoods and evolution

`sample(x, y)` performs bilinear interpolation from cell centers. It extends
the nearest grid edge even when the coordinate lies outside the world;
sampling an empty layer raises `OutOfBoundsError`. Scalar sampling returns a
float; vector sampling returns an array. `gradient(x, y)` returns x and y
centered differences using samples one world unit to either side.

`window(x, y, radius=1)` returns `(view, x0, y0)`: a clipped square view and
the world-cell coordinates of its top-left corner. The radius is a nonnegative
integer. Mutating the view mutates the layer. `neighbours(x, y, diagonal=True)`
yields in-bounds `(x, y, value)` triples in row order, excluding the center.
With `diagonal=False`, only the four orthogonal neighbors are yielded.

`diffuse(rate, mask=None)` transfers values between adjacent cells in a float
layer. The single-step rate must be in `[0, 0.25]`. Transfers do not cross the
world border; a mask permits exchange only when both cells are true. Its
shape must be `(height, width)`, including for vector layers. This pairwise
operation conserves total mass within floating-point tolerance.
`decay(rate=None, dt=1.0)` multiplies data by `exp(-rate * dt)`, using the
stored decay rate when none is supplied. Rate and dt must be finite and
nonnegative. Decay and diffusion reject non-float layers and do not implicitly
clamp after their calculations.

Fields do not evolve merely because their metadata contains rates. Loading
the `resources` module schedules, in order: decay; regrowth toward the maximum;
diffusion; final clamping. Regrowth uses
`max(maximum - data, 0) * clip(regrow * dt * fertility, 0, 1)`. Fertility is one
without `regrow_by`; otherwise it comes from a terrain property, with zero
for terrain lacking that property. `diffuse_on` restricts exchange to named
terrains. Large diffusion intervals are divided into
`max(1, ceil(diffusion * dt / 0.25))` stable substeps.

## 3. Terrain definitions and terrain cells

A `Terrain` record gives a name and integer id meaning: movement cost,
passability, RGB color and arbitrary properties. The terrain layer stores
those ids, rather than copies of the whole record. `world.terrains` is the
`TerrainRegistry` joining cells to definitions.

`define_terrain(name, id, move_cost=1.0, passable=True, color=..., **props)`
defines metadata without allocating or repainting the grid. Ids must be
non-boolean integers from 0 through 32767; colors must be three integer
channels from 0 through 255. Movement costs must be finite and strictly
positive for passable terrain. Defining the same name and id updates its
record, while a conflicting name/id pairing raises `DuplicateNameError`.
Redefine through the API to rebuild lookup tables; mutating a record's fields
directly does not perform that rebuild.

```python
from simworld import World

world = World(6, 4)
world.define_terrain("grass", 0, color=(50, 110, 45), fertility=1.0)
world.define_terrain("mud", 1, move_cost=2, fertility=0.2)
world.define_terrain("rock", 2, passable=False)
world.fill_terrain("grass")
world.set_terrain(3, 1, "rock")
assert not world.terrains.passable_at(3.5, 1.5)
assert world.terrain_at(0.5, 0.5).name == "grass"
assert world.terrains.prop_grid("fertility")[0, 0] == 1
```

`ensure_layer()` lazily creates an `int16` terrain plane, using the smallest
defined id or zero as its initial value. `layer` reads the current plane or
`None` without creating it. `get(name_or_id)`, `id_of(name)` and `names()`
expose definitions; names are returned in id order. `at(x, y)` resolves a cell
to a defined record. `move_cost_grid()`, `passable_grid(region=None)` and
`prop_grid(name, default=0.0)` return fresh gathered arrays. A region is a
pair of row and column slices. Numeric property tables are cached until
definitions change. `mask(name_or_names)` produces a boolean terrain mask.

`undefine(name)` removes a definition and returns its record, but does not
repaint cells. Reading such a cell with `terrain_at` raises
`UnknownTerrainError`; movement-cost and passability lookup instead fall back
to 1 and true, and property lookup uses its requested default. Prefer explicit
replacement painting when deleting terrain in an application.

## 4. Spatial searches for entities

`SpatialHash(cell_size=8.0)` groups entity ids into uniform spatial buckets.
The bucket size is a finite positive number and is independent of the
one-world-unit terrain cells. Buckets reduce the candidate set for nearby
searches; the final radius test is still exact Euclidean distance. This is an
index of entity positions, not a terrain pathfinder or collision system.

`insert(entity, x, y)` inserts or relocates membership, `remove(entity)`
discards it, and `clear()` empties the index. `sync(positions)` reconciles it
against a complete mapping of entity ids to Position values, removing entities
absent from that mapping. `query(x, y, radius, positions)` returns sorted
`(distance, entity)` pairs within an inclusive radius. Negative or nonfinite
radii raise `ValueError`; ties sort by entity id.

Normally use `World.nearby(pos, radius, *, with_=(), exclude=None,
distances=False)`. Its center can be an entity, pair or Position-like value.
An entity center excludes itself automatically. `with_` requires component
types or registered names. `exclude` removes one additional entity. Results
are ids by default and `(distance, id)` pairs with `distances=True`.

```python
from simworld import Position, World

world = World(20, 10)
first = world.spawn(Position(1, 1))
second = world.spawn(Position(2, 1))
assert world.nearby(first, 1, distances=True) == [(1.0, second)]
world.get(second, Position).x = 12
world.sync_spatial()  # Direct coordinate edits need membership synchronization.
assert world.nearby(first, 1) == []
```

Spawn/despawn and Position addition/replacement/removal update membership.
Direct edits to a Position's x/y do not immediately update its bucket. Core
systems synchronize at the two stage points described earlier, but `nearby`
does not silently synchronize. Call `sync_spatial()` before a search when
coordinates have changed since the last synchronization, especially across
buckets. Rendering reads Position data directly and needs no spatial refresh.

## 5. Actions: requests, validation and costs

Every action inherits `Action` and has a `kind`. The built-in requests are:

| Request | Meaning |
| --- | --- |
| `Move(dx=0, dy=0)` | Request a relative movement vector |
| `MoveTo(x, y)` | Move directly toward a point for this action |
| `GoTo(x, y)` | Take one movement step along a terrain route |
| `Consume(field="", amount=1)` | Remove available resource at the entity's cell |
| `Emit(field="", amount=1)` | Add a resource amount at the entity's cell |
| `Attack(target=0, damage=1, range=1.5, steal=0)` | Emit a validated attack fact |
| `Reproduce()` | Request reproduction supplied by its optional module |
| `Custom(kind, **data)` | Named application action with arbitrary payload fields |

`World.act(entity, action)` delegates to `world.actions.submit()`. Submission
accepts an Action, iterable of actions or `None`; nested iterables are visited
in order. Strings and unsupported values raise `TypeError`. Unknown kinds
raise `UnknownActionError`. A definition without a handler raises `ActionError`
at submission, including reproduction when its module has not been loaded.
Submission is not atomic for a partially invalid iterable: earlier elements
may already have entered the queue.

`ActionSystem.process()` detaches the current batch. Requests submitted while
it processes remain for a later batch. By default a batch of more than one
request is shuffled with one `world.rng.permutation` call. Set
`shuffle_actions=False` when submission order is required. Each request then
checks entity liveness, owning-module enablement and custom validation;
computes cost; checks available energy; runs its handler; and deducts cost
after success. An entity without the configured energy component is not
rejected merely for lacking energy.

Returning `False` or a string from validation rejects the action; `None` or
true accepts. A handler returning exactly `False` rejects, and
`ActionRejected` raised by validation, costing or handling becomes a rejection
reason. Unexpected exceptions propagate. There is no general rollback of a
custom handler's partial writes. Validate before mutating. Rejections do not
deduct the configured cost. `applied[kind]` and `rejected[(kind, reason)]` are
cumulative counters. An `action_rejected` event is queued only if a specific
or wildcard event handler is registered.

### Movement and resource behavior

Movement uses `Mover.speed` when present, otherwise
`WorldSettings.default_speed`. Maximum distance is speed × dt divided by
the current cell's positive terrain cost. The requested vector can shorten
the step. Coordinates are clamped just inside the world's upper boundaries.
If the intended endpoint is impassable, the planner tries axis-aligned slides,
testing the larger movement axis first. No Position, an invalid starting
position, zero movement or blocked alternatives produces rejection `blocked`.
Movement cost is `Mover.energy_per_unit` times the actual planned distance.
`plan_move(world, entity, dx, dy)` exposes the nonmutating planner, returning
`(x, y, distance)` or `None`.

Movement tests destination passability, rather than sweeping a body through
every intermediate cell. It does not prevent organism overlap, implement
entity-size collisions or reserve space. `MoveTo` does not discover a detour
around obstacles; use `GoTo` for that purpose.

Consume uses `Layer.take` and emits the actual amount as `consumed`. Empty
cells, nonpositive requested amounts and out-of-world positions reject.
Emit uses `Layer.add` and emits the actual signed change as `emitted`.
Both require a Position and a scalar layer, and a missing field raises the
layer lookup error. Attack verifies a live target, both Positions and an
inclusive Euclidean range, then emits `attacked`. Damage and stealing occur
in the metabolism event handler, not in the core Attack handler.

### Custom handlers

`@action(name, cost=0.0, validate=None)` decorates a `(world, entity, action)`
function or an Action subclass defining `apply(world, entity)`. Decorated
classes may also implement instance `cost` and `validate` methods. The
decorator attaches an `ActionDef`; registration is automatic only inside a
world-loading context. Outside one, use `world.register(decorated_object)`.
`ActionSystem.register` stores a world-owned shallow definition copy and
replaces an existing definition with the same name. `get(kind)` is exact;
`find(name)` additionally matches class names without underscores or case
distinctions. `set_handler` replaces the handler and optionally its cost and
validator.

```python
from simworld import Custom, World, action

@action("remember")
def remember(world, entity, request):
    world.resources["remembered"] = request.value

world = World()
world.register(remember)
entity = world.spawn()
world.act(entity, Custom("remember", value=42))
world.step()
assert world.resources["remembered"] == 42
```

## 6. Brains and policy ownership

A policy implements `decide(world, entity)` and returns an Action, iterable
of actions or `None`. Decisions should inspect state and return requests;
direct mutation inside custom policies defeats that separation even though
Python does not forbid it. Core `brain_system` snapshots Brain membership,
visits live entities in store insertion order and submits each decision.

`Brain(kind="random_walk", params={...})` contains serializable configuration
and a nonserialized `policy` runtime cache. Each default params dictionary is
independent. `get_policy()` compares the current configuration with a detached
copy of the configuration used by the cached policy. Changed kind or params,
including nested parameter edits, invalidate the cache; it then lazily calls
`make_policy(kind, **params)`. Equal configuration and unrelated field edits
preserve valid runtime state. Construction and invalidation do not consume the
world's random generator; decisions can consume it.

A configuration change starts a fresh policy, discarding navigation retry timers
and delegated policy memory from the previous configuration. Editor undo restores
the previous configuration and its captured policy state; redo restores the
edited configuration and state captured at Undo. Play/Stop deep-copies supported
policies, including custom private state, and rejects uncopyable policies before
Preview starts. Saving and reloading preserves configuration, not cached policy
state. See the [policy cache contract](../../plans/editor-v2/policy-cache-contract.md)
for concrete stateful-policy examples and restoration limits.

`Brain.of("kind", **params)` deep-copies configuration.
`Brain.of(policy_instance)` deep-copies both its recorded parameters and the
configured instance; passing additional parameters with an instance raises
`ConfigError`. `Brain.of(function)` adapts a decision function. Direct
functions work in memory, but serialization requires a registered name from
`@brain_function(name)`. Use `Brain.of("callable", fn="registered_name")` for
an explicit saved configuration. The function must be available when loaded.

`@brain(name)` registers a `Policy` subclass, replacing the existing global
definition of that name. `make_policy(kind, **params)` constructs it; unknown
names raise `UnknownBrainError`, and incompatible constructor arguments become
`ConfigError`. Custom constructors should record reconstruction parameters
with `super().__init__(...)`. Registration changes do not rewrite already
cached instances.

| Registered policy | Main behavior |
| --- | --- |
| `random_walk` | One random-angle Move; optional `step`, otherwise speed × dt |
| `seek_field` | Consume locally, seek a stronger window signal, or wander |
| `go_to` | Route toward a point; expose navigation state and retry failures |
| `callable` | Delegate to a direct or named Python decision function |
| `rule` | Execute the first matching declarative rule |

RandomWalk consumes one angle from `world.rng`; without Position it consumes
none. SeekField defaults to radius 3, bite 1, eat threshold 0.05, minimum
signal improvement 0.001, impassable avoidance and eating enabled. It eats
locally when food meets its threshold and energy is below its maximum; absence
of energy or a maximum also counts as hungry. Otherwise it scores a clipped
square window, masks impassable cells if requested and adds tiny seeded noise
for tie-breaking. A sufficiently stronger cell produces `MoveTo` toward its
center. Otherwise RandomWalk supplies a fallback. Eating consumes no random
values; searching draws one noise array and fallback wandering draws an angle.
SeekField is local steering, not obstacle-aware route planning.

### Declarative rule grammar

`RuleBrain(rules, aliases=None)` accepts a rules list or an object containing
`rules` and optional `aliases`. Each rule needs `do`. Omitted or `None` `when`
is unconditional. Rules run in order; only the first match contributes actions.

Conditions can be comparison strings, dictionaries with exactly `lhs`, `op`
and `rhs`, or lists of those clauses. Lists and the whitespace-delimited
`and` keyword are conjunctions and short-circuit. Supported comparisons are
`<`, `<=`, `>`, `>=`, `==`, `!=`.

| Operand | Example |
| --- | --- |
| Numeric constant | `0.5`, `-2`, `1e3` |
| Quoted string | `'grass'` |
| Component field | `Energy.value`, `Position.x` |
| Local field value | `field:food` |
| Local terrain name | `terrain` |
| Random draw at evaluation | `random` |
| Alias | `energy`, `energy_max`, `age`, `x`, `y`, or a custom alias |

Aliases resolve up to five nested expansions; cycles or excessive depth raise
`ConfigError`. Missing components/attributes or missing Position produce
nonmatching conditions when the operand returns `None`. Type-incompatible
comparisons also return false. Missing field names still raise lookup errors.
This is a deliberately restricted grammar: it does not support `or`, `not`,
arithmetic expressions, arbitrary function calls or general Python execution.
Action parameter values are literal specification data, not expressions.

`do` is one specification or a list. Each specification needs exactly one
`action` or `brain` key; other keys are constructor/payload arguments. Action
names accept case/underscore variants through action lookup. Delegated brains
are constructed lazily and retained per specification, preserving their state.
A rule can therefore return several requests, but default action shuffling
means their later execution order is not guaranteed. Unknown actions, invalid
arguments or invalid delegated results raise configuration errors. Rule
conditions are compiled when constructed; action/delegate errors may only
surface when their matching rule executes. `RuleBrain.from_json(path)` reads
the same object or list format; malformed JSON becomes `ConfigError`.

```python
from simworld import Brain, Position, World

world = World(4, 4, modules=("resources",))
food = world.define_field("food", initial=1, max=3, regrow=0.25)
rules = [
    {"when": "field:food > 0.1",
     "do": {"action": "consume", "field": "food", "amount": 0.25}},
    {"do": {"brain": "random_walk"}},
]
entity = world.spawn(Position(1.5, 1.5), Brain.of("rule", rules=rules))
world.step()
assert world.get(entity, Position) == Position(1.5, 1.5)
assert food.get(1, 1) == 1.3125
```

## 7. Pathfinding: routes before movement

Pathfinding answers which terrain cells to visit. It does not itself move an
entity. `astar` searches arbitrary passability/cost arrays; `PathFinder`
adds world-aware caching; `GoTo` turns a route into one movement request;
`GoToBrain` repeats navigation over successive ticks.

### Cost model and A-star

`cell_of(position)` floors a pair or Position-like object into `(x, y)`.
`terrain_grids(world)` produces fresh `(passable, cost)` arrays in `[y, x]`
order. If terrain is absent it returns unit planes without allocating a
terrain layer. Terrain's nonpositive blocked costs normalize to zero.

`astar(passable, cost, start, goal, *, diagonal=True, max_nodes=None,
stats=None)` returns a list containing both start and goal, or `None` when
unreachable, outside bounds or over budget. The arrays must be matching
two-dimensional grids. Costs must be finite and nonnegative; zero-cost cells
are treated as impassable even if the boolean grid says true. A blocked
starting cell may be exited; the goal must be passable, including a same-cell
request.

An orthogonal edge costs the average of its two endpoint costs. A diagonal
costs that average multiplied by square root of two. Both adjacent orthogonal
cells must be passable for a diagonal; routes cannot cut blocked corners.
Costs below one remain valid cheap terrain. The heuristic is scaled by the
minimum passable cost, rather than assuming unit costs. Fixed neighbor order
and a monotonic heap tie counter make equal-cost choices repeatable. Search
does not mutate grids or consume world randomness.

```python
import numpy as np
from simworld.pathfinding import PathStats, astar, path_cost

passable = np.ones((3, 5), dtype=bool)
cost = np.ones((3, 5))
cost[0] = 0.1
stats = PathStats()
route = astar(passable, cost, (0, 1), (4, 1),
              diagonal=False, stats=stats)
assert route is not None and (2, 0) in route
assert abs(path_cost(passable, cost, route) - 1.5) < 1e-12
assert stats.searches == 1
```

The direct route in that example costs 4, while the longer cheap-row detour
costs 1.5. `path_cost` independently measures a legal route using the same
edge model, returning infinity for absent, empty, out-of-bounds, blocked,
nonadjacent or corner-cutting routes. It measures supplied diagonal steps
regardless of the mode used by a caller's search.

`max_nodes` must be a nonnegative integer or `None`. The budget guard runs
after closing a node, so a failed budget of N may record N+1 expanded nodes.
A valid same-cell route expands none. `PathStats` accumulates `searches`,
`cache_hits`, `nodes_expanded` and `invalidations`. Cache hits do not count as
searches. Independent Dijkstra-oracle tests exercise the current algorithm's
small-grid optimality; these tests do not establish performance for arbitrary
large worlds.

### World services, route ownership and invalidation

`get_pathfinder(world)` returns a lazily created shared finder. The finder
weakly references its world, and shared-service tracking does not keep worlds
alive. `PathFinder(world, *, max_cached=256, diagonal=True, max_nodes=None)`
creates an independent configurable finder. Creation does not build grids or
allocate terrain. Using a finder after its world has been collected raises
`ReferenceError`.

`finder.find(start, goal, *, diagonal=None)` uses the configured default when
diagonal is omitted. Successful routes are indexed by goal and mode: a start
already on a cached route can reuse its suffix. Hits refresh least-recently-
used order. Failed start/goal/mode pairs are cached too, including failures
from the finder's configured node budget; failure storage clears when it
exceeds four times route capacity. Capacity zero disables retained results.
Treat returned paths as read-only. A newly searched list is also held by the
cache; suffix hits return slices. Copy a route before modifying it.

`World.find_path(start, goal)` uses the shared default finder. The module-level
`find_path(world, start, goal, *, diagonal=True, max_nodes=None)` adds options;
a non-None node budget performs a separate search, preventing its failure from
polluting the shared cache.

| Change | Cached-path effect |
| --- | --- |
| `set_terrain`, `fill_terrain` | Immediate invalidation |
| Define/redefine/undefine terrain | Immediate invalidation and lookup rebuild |
| Define/replace named terrain layer | Immediate invalidation |
| World-generation terrain painting | Immediate invalidation |
| Raw same-array terrain writes | Detected on first query in the next tick |
| Replace/add/remove terrain array owner layer | Detected on next query through layer identity |

Automatic invalidation reaches custom as well as shared finders and does not
create a service if none exists. Raw-write detection compares a marker of tick
and layer identity, then a fingerprint containing shape, Adler-32 checksum,
terrain movement/passability tables and world dimensions. An unchanged
fingerprint preserves routes. A changed one clears grids, routes and failures.
The same layer is ordinarily scanned at most once per finder per tick.

After a same-tick raw array edit, call `finder.invalidate()` for one finder
or `invalidate_paths(world)` for all existing finders to guarantee an
immediate refresh. These calls retain cumulative search statistics and
increment invalidations. Prefer terrain APIs for routine edits.

### GoTo and GoToBrain

`GoTo(x, y)` requests one terrain-aware movement step. `next_target(path,
goal_xy)` chooses the next cell's center, or the exact goal coordinate when
already in its cell. Empty paths produce no target. GoTo uses the ordinary
speed, terrain, bounds, sliding and energy rules. No route rejects with
`no path`; being within `1e-9` of the exact goal rejects with `arrived`.

`GoToBrain(x, y, arrive=0.1, retry=20)`, registered as `go_to`, repeats those
requests. `state` starts as `idle`, becomes `moving` while a route exists,
`arrived` within the configured distance, or `no_path` after failure. A failed
search suppresses further attempts until the current tick plus retry, even
if terrain opens sooner. Arrival is checked before the retry wait. Without
Position it returns no action. A decision can search and update policy state
but leaves Position unchanged until the act stage.

```python
from simworld import Brain, GoToBrain, Position, World

world = World(6, 3)
entity = world.spawn(Position(0.5, 1.5),
                     Brain.of(GoToBrain(4.5, 1.5)))
world.run(8)
assert world.get(entity, Position) == Position(4.5, 1.5)
assert world.get(entity, Brain).get_policy().state == "arrived"
```

The route model is terrain-only. Other entities do not block route cells,
and a route does not model variable body radius or future moving obstacles.

## 8. Optional ecosystem modules

Built-in module definitions are registered on package import, but a world
loads them explicitly through `modules=(...)` or `world.use(name, **options)`.
Dependencies load first and setup runs once per module name. Repeating use
preserves the already loaded options. Each world owns its `ModuleState` and
live options dictionary. Disablement gates owned systems, event handlers and
actions while preserving their data. It does not undo previous changes or
necessarily disable definitions owned by another module.

| Module | Main interface and behavior |
| --- | --- |
| `terrain` | Optionally define terrain records; ensure its plane exists |
| `movement` | Expose `Mover(speed=1, energy_per_unit=0)`; core movement reads it |
| `resources` | Require terrain; evolve field layers at `update/-10` |
| `metabolism` | `Energy(value=50, max=100)`, `Metabolism(basal=0.1, diet={})`; energy events and basal burn |
| `reproduction` | `Reproduction`, `Genome`; timers, eligibility, offspring and action handler |
| `ageing` | `Age(value=0, lifespan=0)`; increment age and kill at positive lifespan |

Metabolism's `consumed` handler multiplies the actual resource amount by the
diet's conversion factor. Basal burn subtracts basal × dt at `update/0`,
queuing starvation when energy reaches zero. Attack damage removes energy;
stealing gains a fraction of what was available to take. The upper energy
maximum is respected, but `add_energy` does not impose a general zero floor.
`kill` queues death and deferred despawn once, avoiding duplicate death facts
for the same entity in that step. Ageing runs at `update/10`; lifespan zero
means no age-based mortality.

Reproduction defaults include threshold 80, cost 10, offspring energy 30,
cooldown 10, mutation rate 0.05, spawn radius 1, automatic reproduction true
and timer zero. The parent must meet threshold, cooldown, population cap
and the action processor's funds check for cost plus offspring energy.
`max_population` counts entities with Reproduction plus pending offspring,
not every entity in the world. Timers advance in `sense/0`; automatic requests
are submitted at `decide/50`.

Offspring deep-copy the parent's components, including independent cached
policy state when copyable. Energy starts at the configured investment; its
inherited maximum is increased if needed. Age and reproduction timer reset.
`Genome.genes` maps `"Component.field"` to numeric gene values. Targets are
validated before mutation randomness; mutation multiplies each gene value by
`1 + normal(0, mutation_rate)` and clamps it to reflected min/max hints.
The child receives one random position-jitter pair, clamped inside the world;
an impassable candidate leaves its inherited position in place. The child is
spawned through deferred commands and a `born` event reports parent and child.
The core does not promise that arbitrary custom component payloads can be
deep-copied.

For extension modules, subclass `Module` or use
`@module(name, requires=(), description="")` on a setup function. Setup
registers world-owned systems, handlers and actions inside a loading context.
Use the same APIs as the built-ins; module ownership lets enablement and
inspection remain coherent.

## 9. Procedural generation and headless output

The `simworld.worldgen` helpers use an explicit generator or `world.rng`.
`value_noise(rng, height, width, scale=32.0, octaves=4,
persistence=0.5)` blends bilinear random lattices and normalizes output to
`[0, 1]`. Scale is initial lattice spacing in cells, with a minimum effective
spacing of one; each octave halves it. Constant output normalizes to zero,
and empty output consumes no randomness. Invalid dimensions, octave count,
scale or persistence raise `ValueError`.

`terrain_from_noise(world, bands, scale=40.0, octaves=4)` paints the first
matching `(terrain_name, upper_threshold)` band, using `noise <= threshold`.
The last terrain is also the fallback. Band order is meaningful; it is not
sorted automatically. The helper returns the noise array. `paint_blobs(world,
terrain, count, radius=(5, 15))` overlays random ellipses using cell-center
tests. Radius bounds must satisfy `0 < low <= high`; negative count fails.
Both painting helpers notify path caches.

`random_positions(world, n, *, passable_only=True, area=None)` returns
floating pairs in a half-open `(xmin, ymin, xmax, ymax)` rectangle. The area
must be finite, nonempty and inside the world. Rejection sampling shares a
budget of `1000 * max(n, 1)` attempts across the whole request; exhausted
sampling raises `RuntimeError` rather than returning a short list. Zero
positions returns immediately. No spacing or uniqueness between samples is
promised.

```python
from simworld import World, worldgen

world = World(12, 8, seed=7)
world.define_terrain("grass", 0)
world.define_terrain("water", 1, passable=False)
noise = worldgen.terrain_from_noise(world,
    [("water", 0.2), ("grass", 1.0)], scale=4, octaves=2)
positions = worldgen.random_positions(world, 3)
assert noise.shape == (8, 12) and len(positions) == 3
assert all(world.terrains.passable_at(x, y) for x, y in positions)
```

`render_rgb(world, *, fields=None, scale=1, entities=True,
entity_color=None, field_alpha=0.6)` produces a fresh `uint8` RGB array.
Terrain forms the base; selected scalar colored fields overlay it in order;
entity markers draw last in Position-store insertion order. Later entities
win if several share a cell. With no override, Appearance supplies color and
otherwise markers are white. Current headless markers occupy one cell;
Appearance size does not enlarge them. An `entity_color(world, entity)`
callback can override colors.

Field intensity divides by configured maximum or the current data maximum,
then clips into `[0, 1]`. Vector fields selected for rendering raise
`ValueError`. Positive integer scale enlarges pixels by nearest-neighbor
repetition. `field_alpha` must be finite and in `[0, 1]`.
`render_ascii(world, max_width=100, entities=True)` uses a terrain `char`
property or its name's first character, marks entities `o`, and downsamples
square cells to fit the width. Unknown terrain ids appear `?`.

`encode_png(rgb)` returns PNG bytes for a nonempty `uint8` array with shape
`(height, width, 3)`. Wrong shape/dimensions raise `ValueError`; wrong dtype
raises `TypeError`. `save_png(path, rgb)` encodes before writing and returns
the destination Path. `save_frame(world, path, **render_options)` combines
rendering and saving. Parent directories must already exist. These interfaces
use NumPy and the standard library; they do not need a GUI, Pillow or pygame.

```python
from simworld import Appearance, Position, World, encode_png, render_rgb

world = World(3, 2)
world.spawn(Position(1.5, 0.5), Appearance(color=(255, 0, 0)))
rgb = render_rgb(world, scale=2)
assert rgb.shape == (4, 6, 3)
assert tuple(rgb[0, 2]) == (255, 0, 0)
assert encode_png(rgb).startswith(b"\x89PNG\r\n\x1a\n")
```

## 10. Reproducibility and extension checklist

Use `world.rng` for custom stochastic behavior, record seed and code versions,
and preserve iteration order when a process depends on it. Determinism depends
on the same operations consuming random values in the same sequence: policy
decisions, SeekField tie-breaking, action shuffling, generation and offspring
mutation all share the world's generator. Pathfinding and built-in rendering
consume no randomness. A user-provided callback can still consume it.

When extending these services, check the boundary that matters to the change:

- Read-only decisions return requests; handlers validate before mutation.
- Use the actual `take`/`add` return value for resource accounting.
- Synchronize direct Position edits before indexed spatial queries.
- Use terrain APIs or explicit path invalidation after raw terrain edits.
- Change Brain configuration through editor commands when its runtime state must
  be recoverable through undo/redo.
- Load the modules that supply desired dynamics; metadata alone is inert.
- Keep runtime policy state and persistent configuration distinct.
- Test both rejection and success, plus state/RNG ordering when stochastic.

These are current engine contracts. Independent desktop editor windows,
structured behavior-authoring improvements and expanded diagnostics belong to
the proposed follow-up roadmap and are not implemented by these interfaces.
