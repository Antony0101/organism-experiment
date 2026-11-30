# Actions, brains and extension modules

This guide supplements the [developer guide](developer-guide.md). Each section records
the behavior available after its numbered step. Later sections extend earlier ones; the
implementation plan remains the source of execution order.

## Current behavior through Step 081

The Phase 3 and 4 gates have passed. A world installs four core systems: spatial_sync in
sense/-100, brain_system in decide/0, action_system in act/0 and spatial_sync_late in
late/100. Brain policies read data and return requests; the act stage validates and
executes them. Stage-boundary events then expose the resulting facts to handlers.
Optional resources updates run in update/-10.

| Policy kind | Configuration | Decision |
| --- | --- | --- |
| random_walk | step=None | One random-direction Move; default distance is speed × dt |
| seek_field | field plus radius/bite/threshold options | Consume locally when hungry, seek a stronger signal, or wander |
| go_to | x/y goal, arrive=0.1, retry=20 | Follow cached routes, report navigation state and wait before retrying a failed route |
| callable | fn function or registered name | Delegate to a Python function |
| rule | rules list/object and optional aliases | Return the first matching rule's actions or delegated decisions |

Policies use world.rng. Eating consumes no random values; seeking consumes a window
noise array and a fallback angle only when needed; random operands draw when evaluated;
action batches with multiple requests use one permutation. Brain.policy caches are per
component and excluded from serialization. Changing kind/params does not invalidate an
existing policy; clear policy or replace Brain when an explicit rebuild is needed.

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
# Consume: 1 -> 0.75; resources regrowth: 0.75 + (3 - 0.75) * 0.25.
assert food.get(1, 1) == 1.3125
```

World.use loads dependencies first and runs setup once per module name. All six
built-in modules are registered on package import; worlds opt in
explicitly. World.modules owns loaded options and enablement. Disabling a module gates
its systems, handlers and actions while retaining data. See [extension
modules](developer-guide.md#extension-modules) for setup ownership, live options,
retries and a complete custom-module example.

Resources applies these operations to each field, in order:

1. `data *= exp(-decay * dt)`.
2. `data += maximum(max - data, 0) * clip(regrow * dt * fertility, 0, 1)`;
   fertility is the named terrain property, or 1 without regrow_by.
3. Diffuse with optional terrain mask in `max(1, ceil(diffusion * dt / 0.25))`
   stable substeps.
4. Clamp to the field's configured bounds.

Metabolism connects consumed and attacked facts to energy changes. Ageing adds
lifespan mortality. Reproduction can automatically create independent offspring
with bounded gene mutation and a population cap. BUILTIN_MODULES lists terrain,
resources, movement, metabolism, reproduction and ageing in canonical order.

```python
from simworld import Consume, Energy, Metabolism, Position, World

world = World(3, 3, modules=("metabolism",))
food = world.define_field("food", initial=2)
entity = world.spawn(Position(), Energy(8, 10),
                     Metabolism(basal=2, diet={"food": 3}))
world.act(entity, Consume("food", 99))
world.step(dt=0.5)
# Only two units existed: gain 6, cap at 10, then burn 2 * 0.5.
assert food.get(0, 0) == 0
assert world.get_energy(entity) == 9
```

The [pathfinding guide](pathfinding-guide.md) covers A*, shared caches and automatic
terrain invalidation, GoTo execution and stateful navigation policies through Step 078.
World.describe_data/describe expose registrations and ownership from Step 079. The following
sections retain the historical boundary of each numbered step.

## Step 046 — Define action requests and handlers

Action is the request base. Move(dx=0,dy=0), MoveTo(x,y), GoTo(x,y),
Consume(field='',amount=1), Emit(field='',amount=1),
Attack(target=0,damage=1,range=1.5,steal=0), Reproduce() and Custom(kind, **data)
describe intent. Dataclass kinds are ClassVar values, not constructor fields. Custom
exposes payload attributes with helpful missing-field errors.

World.actions owns independent ActionDef copies (name, handler, cost, validate, cls,
module, doc). get uses the exact kind; find ignores case/underscores and also matches
the request class name. register replaces a definition by name, retaining module origin.
set_handler preserves cost/validation unless supplied, including an explicit zero cost.
Reproduce and GoTo remain handlerless until their later modules/pathfinding
integrations. At this step other built-in handlers are also pending Steps 051–053; there
is no submission/execution API yet.

```python
from simworld import World, Move, MoveTo, Custom
world = World()
assert Move().dx == 0
assert world.actions.find('MOVE_TO').cls is MoveTo
assert Custom('heal', amount=3).amount == 3
```

## Step 047 — Validate action submissions

World.act(entity, request) delegates to actions.submit. A single Action, an iterable
(including generators) and None are accepted. Each request is kept by reference in
submission order; submission does not mutate the world or check liveness yet. Unknown
kinds raise UnknownActionError. Handlerless requests raise ActionError immediately, with
reproduction-module guidance for Reproduce. Strings and non-actions raise TypeError.
Iterable submission is sequential: earlier valid requests remain queued when a later
item fails. Processing arrives in Step 048.

## Step 048 — Apply actions with success-only costs

actions.process detaches the submitted queue, checks entity liveness and optional module
enablement, then runs validation, computes cost, checks affordability and calls the
handler. Validation None/True permits execution; False gives 'validation failed' and
strings are rejection reasons. ActionRejected becomes a rejection, a literal False
handler result rejects, and other exceptions propagate. Counters distinguish successes
by action name and rejections by (name, reason). An action_rejected event is queued only
when a matching specific/wildcard listener exists at batch start.

Costs are paid only after successful execution. Exactly the available energy is
sufficient; missing configured energy waives costs. Internal helpers read the configured
energy component's value and optional max; the public World energy helpers remain Step
053. Callbacks may submit requests for the next process call. An unexpected failure does
not roll back earlier changes or replay the remaining detached batch. Processing is
still explicit and ordered at this checkpoint; shuffle/scheduler integration is Step
049.

## Step 049 — Resolve conflicts with the seeded queue shuffle

The core action_system now runs in the act stage at order 0. process makes one
world.rng.permutation(n) call for a multi-action batch when shuffle_actions is true,
then executes immediately and sequentially in that order. Empty and single batches and
shuffle_actions=False consume no randomness. Already-waiting requests precede requests
submitted during processing, which stay for the next batch.

The independently checked seed-3 two-entity test gives the second entity the single
available resource, then rejects the first; the subsequent RNG state matches exactly one
permutation. This is contention ordering, not an entity-id sort. New worlds have two
spatial sync systems and the action system; standalone Scheduler(world) remains empty.

## Step 050 — Plan terrain-aware movement

plan_move(world, entity, dx, dy) returns (nx, ny, actual_distance) or None without
changing Position. It caps displacement by Mover.speed (or settings.default_speed) times
dt divided by the current cell's move_cost, tries the full displacement, then the
dominant axis and the other axis. Candidate destinations are clamped to [0,width-1e-6]
and [0,height-1e-6] and must be passable. Very small/zero steps, missing Position,
outside starts and empty worlds give no plan. A blocked zero-cost starting cell uses
cost one to allow escape rather than dividing by zero. No entity collision or swept-path
check is introduced. Mover itself remains a later module component; the planner reads it
when present.

```python
from simworld import World, Position
from simworld.actions import plan_move
w = World(5, 5, default_speed=2)
e = w.spawn(Position(1, 1))
assert plan_move(w, e, 10, 0) == (3, 1, 2)
assert w.get(e, Position).x == 1
```

## Step 051 — Apply movement and distance costs

Move and MoveTo now have core handlers and distance cost functions. Move is a
displacement request; MoveTo heads toward an absolute target and cannot overshoot it. A
blocked/no-displacement plan rejects as 'blocked'. Cost is Mover.energy_per_unit times
the actual planned distance, or zero without Mover. Insufficient energy prevents any
position mutation; successful moves pay afterward. The existing late sync refreshes
spatial membership. Requests queued after action_system's turn wait for the next batch.

```python
from simworld import World, Position, Move
w = World(5, 5, default_speed=1)
e = w.spawn(Position())
w.act(e, Move(4, 0))
w.step()
assert w.get(e, Position).x == 1
```

## Step 052 — Consume and emit layer resources

Consume calls Layer.take at the entity's floored Position and reports the actual removed
amount in consumed(entity, field, amount). Nonpositive amounts or outside cells reject
as 'nothing to consume'; empty cells reject as 'field empty here'. Emit uses Layer.add
and emits the actual applied delta, including zero when a clamped layer is full; outside
cells reject as 'outside the world'. Missing Position rejects explicitly and missing
layers retain UnknownLayerError. Emit follows Layer.add's signed-amount semantics.

Consumed/emitted events are delivered at the act boundary. No automatic energy gain or
metabolism effect is installed. A seed-3 contention check now uses the real Consume
handler: the second entity takes the sole resource and the other sees it empty.

## Step 053 — Validate attacks and expose configurable energy

Attack first validates a live target, both Positions and inclusive distance <= range.
Its core handler only emits attacked(attacker,target,damage,steal); metabolism will
apply damage later. Rejection reasons distinguish dead targets, missing positions and
range.

World.get_energy reads settings.energy_component and returns None when absent.
add_energy adjusts value and clamps only to an optional max; there is no implicit lower
clamp. The action pipeline now calls these public helpers. kill returns False for
dead/already-dying entities; otherwise it snapshots Position (or None), queues
died(entity,cause,position,**info) and deferred despawn, and returns True. The per-step
_dying guard clears after a successful step; failures retain it and other partial
effects, with no automatic rollback or repeated death event.

## Step 054 — Register user-defined actions

@action(name, cost=0.0, validate=None) preserves a function or Action subclass and
attaches __sim_action__. Functions receive (world, entity, request), commonly a Custom
payload. Action subclasses must define apply(world, entity); instance cost/validate
methods are adapted to the same pipeline. A nonzero/callable decorator cost overrides
the instance cost, and an explicit validator overrides the instance validator. With the
default zero decorator cost, an instance cost method is used.

Inside loading_into, registration happens immediately; otherwise use World.register.
Register also accepts ActionDef directly, and processes system, event and action
metadata on the same object. Definitions remain world-owned copies with current module
origin. User actions receive the same affordability, success-only payment, rejection
counters/events and exception behavior as built-ins.

```python
from simworld import World, Custom, action
w = World()
e = w.spawn()
@action('remember')
def remember(world, entity, request):
    world.resources['message'] = request.message
w.register(remember)
w.act(e, Custom('remember', message='hello'))
w.step()
assert w.resources['message'] == 'hello'
```

## Step 055 — Register and cache brain policies

A Policy decides what an entity should request. Its decide(world, entity) method returns
one Action, an iterable of actions or None. Policies should read the world and return
requests; action handlers perform changes. Scheduling these decisions starts at Step
056.

BRAINS maps names to Policy classes. @brain(name) registers a class and replaces a
previous registration with that name. make_policy(kind, **params) constructs the named
class; unknown kinds raise UnknownBrainError, and constructor TypeError becomes
ConfigError with the original cause. BRAIN_FUNCTIONS and @brain_function(name) give
decision functions stable names for serialization. These registries belong to the
process and are shared across worlds.

Brain stores kind, an independent params dictionary, and a runtime policy field.
get_policy builds on first use and returns that same cached object thereafter. Editing
kind or params does not invalidate an existing cache; set policy to None or replace the
Brain when rebuilding is required. The policy field is excluded from the constructor and
component serialization.

Brain.of accepts a name, Policy instance or function. Named configurations copy their
parameter data. Passing a Policy instance copies both its configuration and runtime
state so entities do not share its mutable state; its constructor should retain
configuration in params, and its class must be registered if saved configuration needs
to reconstruct it. A function registered with @brain_function is stored by name. An
unregistered callable can be retained in memory, but _check_serializable and
component_to_dict reject it with SerializationError. General JSON validation of
arbitrary parameter values remains later persistence work.

```python
from simworld import Brain, Move, Policy, brain
from simworld.registry import component_to_dict

@brain('example_walk')
class Walk(Policy):
    def __init__(self, step=1):
        super().__init__(step=step)
        self.step = step

    def decide(self, world, entity):
        return Move(self.step, 0)

configuration = Brain.of('example_walk', step=2)
assert configuration.policy is None
policy = configuration.get_policy()
assert policy.decide(None, 0) == Move(2, 0)
assert configuration.get_policy() is policy
assert component_to_dict(configuration) == {
    'kind': 'example_walk', 'params': {'step': 2}
}
```

At Step 055, attaching Brain does not execute it automatically. Brain() defaults to the
future random_walk kind, which is not registered until Step 056; get_policy on that
default currently raises UnknownBrainError. Built-in policies, brain_system scheduling
and the callable runtime adapter remain Steps 056–060. GoTo pathfinding and reproduction
execution remain Phase 4 work.

## Step 056 — Connect the brain stage and random walks

RandomWalk(step=None) draws one angle from world.rng and returns Move. Its default
distance is Mover.speed (or settings.default_speed) times dt; an explicit step sets the
requested distance. Missing Position returns None without an RNG draw. The core
brain_system snapshots Brain membership in decide/order 0, builds cached policies and
submits decisions. The act-stage action system then applies movement and costs. Empty
worlds consume no brain randomness. Same-seed bounded walkers and decision/action
separation are verified.

## Step 057 — Implement local field seeking

SeekField(field, radius=3, bite=1.0, eat_threshold=0.05, min_signal=1e-3,
avoid_impassable=True, eat=True) returns Consume when local food is sufficient and
configured energy is below its optional maximum, or absent. Otherwise it copies a
clipped window, masks blocked cells to -1, adds one world.rng.random(window.shape) noise
array times 1e-6 and targets the best cell center if its score exceeds
max(here,0)+min_signal. Without improvement it draws a random-walk angle. Eating and
missing Position consume no randomness; missing layers raise UnknownLayerError. Actual
resource removal happens in act.

## Step 058 — Support callable brain adapters

CallableBrain(fn) accepts a function or a BRAIN_FUNCTIONS name and delegates
decide(world, entity). Unknown names and non-callables raise ConfigError during policy
construction. Brain.of(registered_function) persists its name and excludes the runtime
cache; direct functions execute in memory but cannot be saved unless registered.
Function return values flow unchanged through action submission, including iterables and
None.

## Step 059 — Compile declarative rule conditions

Rule conditions compile at construction. Operators are < <= > >= == !=. Operands include
numeric or quoted-string literals, Component.field, field:name, terrain, random and
aliases (at most five nested expansions). Default aliases are energy, energy_max, age, x
and y. Missing component/attribute values make a clause false, including !=;
incompatible comparison types also give false. Conjunctions split only outside quoted
strings and evaluate left-to-right with short-circuiting. Numeric parsing and
quoted-string literal decoding never execute expressions. Rule/do shape errors fail
early with ConfigError. Step 059 compiles conditions; Step 060 supplies decision
execution.

## Step 060 — Execute rule actions and delegation

RuleBrain(rules, aliases=None) evaluates rules in order and returns requests from the
first matching rule, or None. A do specification contains action or brain; lists combine
their decisions. Actions resolve through world.actions.find, remaining keys are
constructor arguments, and unknown names/bad arguments raise ConfigError. Custom
function handlers receive Custom payloads. Delegated policies are constructed once per
specification and retain state across decisions; separate RuleBrain instances own
independent caches. RuleBrain.from_json(path) accepts a rules list or the rules/aliases
object schema. Configuration stores plain rule data and runtime caches are excluded with
Brain.policy. GoTo requests can be constructed, but their handler and policy remain
Steps 077–078.

## Step 061 — Verify the behavior milestone

The Phase 3 gate passed. The [recorded milestone](artifacts/phase-3-behavior.json) pins
a manually checked two-entity resource conflict: with seed 3, the second queued entity
takes the sole resource and the first rejects after observing the empty cell. Rule
decisions make no random draws and the action queue uses exactly one permutation. The
artifact records the actual Python/NumPy/pytest environment; reproducibility claims
apply to matching versions. GoTo execution and its stateful policy remain Steps 077–078;
the complete blueprint brain surface is not yet implemented.

## Step 062 — Define extension modules

Module describes a named extension with requires, description and setup(world,
**options). FunctionModule adapts setup functions; @module(name, requires=(),
description=...) registers one and preserves the original function. MODULES is
process-global; resolve_module accepts a name, Module instance or no-argument Module
subclass. ModuleState holds per-world options, enablement, description and builtin
metadata. World loading is connected in Step 063; only definitions are available at this
checkpoint.

## Step 063 — Load modules into individual worlds

World.use(spec, **options) resolves dependencies before setup, then records ModuleState
and runs setup inside loading_into with module ownership. Repeated use preserves the
first options and enablement. Constructor entries may be names/classes/instances or
(spec, options_dict). module_options returns the loaded live mapping;
enable_module/disable_module gate owned systems, handlers and actions without removing
data. Disabling dependencies does not recursively disable dependent modules. Untagged or
unknown-owner registrations remain enabled; asking for options or toggling an unloaded
name raises UnknownModuleError. Cycles fail clearly. Failure removes the failed
ModuleState and restores contexts, while already-loaded dependencies and other setup
side effects remain; setup is not a general transaction.

## Step 064 — Provide terrain and movement modules

The terrain module accepts terrains=() dictionaries and allocates the int16 terrain
plane without repainting existing data. The movement module requires terrain and
provides Mover(speed=1.0, energy_per_unit=0.0), with speed metadata [0,20] and
nonnegative energy-cost metadata. Both are registered when simworld imports, but worlds
install them only through use or constructor modules. Importing a component makes its
type available globally; loading a module records per-world services/options. Movement
handlers remain core and use settings.default_speed when Mover is absent.

## Step 065 — Update fields with the resources module

The resources module requires terrain and registers update_fields in update/order -10.
Only kind=field layers evolve: exponential decay; regrowth toward max with rate
clip(regrow*dt*terrain.prop_grid(regrow_by),0,1), or clip(regrow*dt,0,1) without a
property; diffusion split into ceil(diffusion*dt/0.25) stable substeps with an optional
diffuse_on terrain mask; then float bounds clamp. Runtime metadata edits that remove
required max/terrain properties raise ConfigError. Regrowth property grids broadcast
across trailing cell dimensions. Ordinary layers are untouched. The module consumes no
randomness and can be disabled without deleting field data. Metabolism/food-to-energy
conversion starts at Step 066; pathfinding and the remaining built-ins are still later
work.


## Step 066 — Add metabolic energy and food conversion

Energy defaults to value=50 and max=100. Metabolism defaults to basal=0.1 and an
independent diet dictionary. Loading metabolism registers basal_burn at update/0 and
eat_consumed on consumed. Actual consumed amount times diet[field] is added through the
configured energy helper and capped at max; missing diet entries give zero. Basal use is
basal*dt and energy<=0 queues starvation death/despawn. Missing energy is skipped.
Worlds without the module retain core-only action effects. Attack effects are Step 067.

## Step 067 — Apply attack effects through metabolism

Loading metabolism registers apply_attack on attacked. Live targets with configured
energy lose nonnegative damage; the attacker gains actual removed energy times positive
steal through add_energy, respecting its maximum. Overkill theft uses the remaining
available energy, not requested excess damage. Energy<=0 queues killed death with killer
metadata. Already-dying targets are ignored by later attack events. Core attacks still
only emit facts in module-free worlds, and range failure produces no metabolic effect.

## Step 068 — Add age-based mortality

Age(value=0, lifespan=0) accumulates world.dt in ageing at update/10. A positive
lifespan reached or exceeded queues old_age death through World.kill; zero lifespan
remains immortal. Disabling ageing freezes age without deleting the component.
Metabolism runs first at update/0 and its queued despawns are applied before ageing, so
one entity does not die twice.

## Step 069 — Define reproductive state and eligibility

Reproduction defaults are threshold=80, cost=10, offspring_energy=30, cooldown=10,
mutation_rate=0.05, spawn_radius=1, auto=True and timer=0. Genome owns an independent
genes dictionary. Eligibility requires configured energy meeting threshold, cooldown and
len(Reproduction store)+reproduction_pending below optional max_population;
affordability separately checks cost+offspring_energy. No energy means ineligible. A cap
of None is unlimited; zero forbids births. reproduction_timers at sense/0 clears pending
reservations and increments timers by dt. This step installs validation/cost metadata;
actual offspring creation is Step 070, followed by automatic submission in Step 071.

## Step 070 — Create and mutate offspring

Successful reproduction deep-copies every parent component, including runtime Brain
policy state. It sets child energy to offspring_energy (raising an inherited maximum if
needed), resets Age.value and reproduction timer, mutates Genome values with one normal
draw per gene in insertion order, clamps to reflected field limits and writes both genes
and fields. Targets are validated before draws. Position uses one two-value uniform
jitter draw, bounded by the world; blocked proposals retain the copied position. The
handler reserves commands.spawn, increments reproduction_pending, resets the parent
timer and emits born(parent, child). The action pipeline then charges
cost+offspring_energy. No automatic submission occurs until Step 071.

## Step 071 — Connect automatic reproduction and built-in exports

auto_reproduce runs at decide/50 after core brain decisions. It submits Reproduce for
automatic entities meeting cooldown and eligibility; the act-stage validator rechecks
live state and pending population. All six built-ins are exported in canonical order:
terrain, resources, movement, metabolism, reproduction, ageing. Importing registers
components/definitions; World still defaults to modules=(). The shared world fixture is
20x20, seed 1, with all built-ins and blueprint land/mud/water/rock metadata. The first
reproduction timer increment occurs in the first sense stage. Phase 4 remains open until
its pathfinding/demo gate.
