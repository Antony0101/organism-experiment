# Actions and brain foundations

This guide supplements the [developer guide](developer-guide.md). Each section
records the behavior available after its numbered step. Later sections extend
earlier ones; the implementation plan remains the source of execution order.

## Step 046 — Define action requests and handlers

Action is the request base. Move(dx=0,dy=0), MoveTo(x,y), GoTo(x,y), Consume(field='',amount=1), Emit(field='',amount=1), Attack(target=0,damage=1,range=1.5,steal=0), Reproduce() and Custom(kind, **data) describe intent. Dataclass kinds are ClassVar values, not constructor fields. Custom exposes payload attributes with helpful missing-field errors.

World.actions owns independent ActionDef copies (name, handler, cost, validate, cls, module, doc). get uses the exact kind; find ignores case/underscores and also matches the request class name. register replaces a definition by name, retaining module origin. set_handler preserves cost/validation unless supplied, including an explicit zero cost. Reproduce and GoTo remain handlerless until their later modules/pathfinding integrations. At this step other built-in handlers are also pending Steps 051–053; there is no submission/execution API yet.

```python
from simworld import World, Move, MoveTo, Custom
world = World()
assert Move().dx == 0
assert world.actions.find('MOVE_TO').cls is MoveTo
assert Custom('heal', amount=3).amount == 3
```

## Step 047 — Validate action submissions

World.act(entity, request) delegates to actions.submit. A single Action, an iterable (including generators) and None are accepted. Each request is kept by reference in submission order; submission does not mutate the world or check liveness yet. Unknown kinds raise UnknownActionError. Handlerless requests raise ActionError immediately, with reproduction-module guidance for Reproduce. Strings and non-actions raise TypeError. Iterable submission is sequential: earlier valid requests remain queued when a later item fails. Processing arrives in Step 048.

## Step 048 — Apply actions with success-only costs

actions.process detaches the submitted queue, checks entity liveness and optional module enablement, then runs validation, computes cost, checks affordability and calls the handler. Validation None/True permits execution; False gives 'validation failed' and strings are rejection reasons. ActionRejected becomes a rejection, a literal False handler result rejects, and other exceptions propagate. Counters distinguish successes by action name and rejections by (name, reason). An action_rejected event is queued only when a matching specific/wildcard listener exists at batch start.

Costs are paid only after successful execution. Exactly the available energy is sufficient; missing configured energy waives costs. Internal helpers read the configured energy component's value and optional max; the public World energy helpers remain Step 053. Callbacks may submit requests for the next process call. An unexpected failure does not roll back earlier changes or replay the remaining detached batch. Processing is still explicit and ordered at this checkpoint; shuffle/scheduler integration is Step 049.

## Step 049 — Resolve conflicts with the seeded queue shuffle

The core action_system now runs in the act stage at order 0. process makes one world.rng.permutation(n) call for a multi-action batch when shuffle_actions is true, then executes immediately and sequentially in that order. Empty and single batches and shuffle_actions=False consume no randomness. Already-waiting requests precede requests submitted during processing, which stay for the next batch.

The independently checked seed-3 two-entity test gives the second entity the single available resource, then rejects the first; the subsequent RNG state matches exactly one permutation. This is contention ordering, not an entity-id sort. New worlds have two spatial sync systems and the action system; standalone Scheduler(world) remains empty.

## Step 050 — Plan terrain-aware movement

plan_move(world, entity, dx, dy) returns (nx, ny, actual_distance) or None without changing Position. It caps displacement by Mover.speed (or settings.default_speed) times dt divided by the current cell's move_cost, tries the full displacement, then the dominant axis and the other axis. Candidate destinations are clamped to [0,width-1e-6] and [0,height-1e-6] and must be passable. Very small/zero steps, missing Position, outside starts and empty worlds give no plan. A blocked zero-cost starting cell uses cost one to allow escape rather than dividing by zero. No entity collision or swept-path check is introduced. Mover itself remains a later module component; the planner reads it when present.

```python
from simworld import World, Position
from simworld.actions import plan_move
w = World(5, 5, default_speed=2)
e = w.spawn(Position(1, 1))
assert plan_move(w, e, 10, 0) == (3, 1, 2)
assert w.get(e, Position).x == 1
```

## Step 051 — Apply movement and distance costs

Move and MoveTo now have core handlers and distance cost functions. Move is a displacement request; MoveTo heads toward an absolute target and cannot overshoot it. A blocked/no-displacement plan rejects as 'blocked'. Cost is Mover.energy_per_unit times the actual planned distance, or zero without Mover. Insufficient energy prevents any position mutation; successful moves pay afterward. The existing late sync refreshes spatial membership. Requests queued after action_system's turn wait for the next batch.

```python
from simworld import World, Position, Move
w = World(5, 5, default_speed=1)
e = w.spawn(Position())
w.act(e, Move(4, 0))
w.step()
assert w.get(e, Position).x == 1
```

## Step 052 — Consume and emit layer resources

Consume calls Layer.take at the entity's floored Position and reports the actual removed amount in consumed(entity, field, amount). Nonpositive amounts or outside cells reject as 'nothing to consume'; empty cells reject as 'field empty here'. Emit uses Layer.add and emits the actual applied delta, including zero when a clamped layer is full; outside cells reject as 'outside the world'. Missing Position rejects explicitly and missing layers retain UnknownLayerError. Emit follows Layer.add's signed-amount semantics.

Consumed/emitted events are delivered at the act boundary. No automatic energy gain or metabolism effect is installed. A seed-3 contention check now uses the real Consume handler: the second entity takes the sole resource and the other sees it empty.

## Step 053 — Validate attacks and expose configurable energy

Attack first validates a live target, both Positions and inclusive distance <= range. Its core handler only emits attacked(attacker,target,damage,steal); metabolism will apply damage later. Rejection reasons distinguish dead targets, missing positions and range.

World.get_energy reads settings.energy_component and returns None when absent. add_energy adjusts value and clamps only to an optional max; there is no implicit lower clamp. The action pipeline now calls these public helpers. kill returns False for dead/already-dying entities; otherwise it snapshots Position (or None), queues died(entity,cause,position,**info) and deferred despawn, and returns True. The per-step _dying guard clears after a successful step; failures retain it and other partial effects, with no automatic rollback or repeated death event.

## Step 054 — Register user-defined actions

@action(name, cost=0.0, validate=None) preserves a function or Action subclass and attaches __sim_action__. Functions receive (world, entity, request), commonly a Custom payload. Action subclasses must define apply(world, entity); instance cost/validate methods are adapted to the same pipeline. A nonzero/callable decorator cost overrides the instance cost, and an explicit validator overrides the instance validator. With the default zero decorator cost, an instance cost method is used.

Inside loading_into, registration happens immediately; otherwise use World.register. Register also accepts ActionDef directly, and processes system, event and action metadata on the same object. Definitions remain world-owned copies with current module origin. User actions receive the same affordability, success-only payment, rejection counters/events and exception behavior as built-ins.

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

A Policy decides what an entity should request. Its decide(world, entity) method returns one Action, an iterable of actions or None. Policies should read the world and return requests; action handlers perform changes. Scheduling these decisions starts at Step 056.

BRAINS maps names to Policy classes. @brain(name) registers a class and replaces a previous registration with that name. make_policy(kind, **params) constructs the named class; unknown kinds raise UnknownBrainError, and constructor TypeError becomes ConfigError with the original cause. BRAIN_FUNCTIONS and @brain_function(name) give decision functions stable names for serialization. These registries belong to the process and are shared across worlds.

Brain stores kind, an independent params dictionary, and a runtime policy field. get_policy builds on first use and returns that same cached object thereafter. Editing kind or params does not invalidate an existing cache; set policy to None or replace the Brain when rebuilding is required. The policy field is excluded from the constructor and component serialization.

Brain.of accepts a name, Policy instance or function. Named configurations copy their parameter data. Passing a Policy instance copies both its configuration and runtime state so entities do not share its mutable state; its constructor should retain configuration in params, and its class must be registered if saved configuration needs to reconstruct it. A function registered with @brain_function is stored by name. An unregistered callable can be retained in memory, but _check_serializable and component_to_dict reject it with SerializationError. General JSON validation of arbitrary parameter values remains later persistence work.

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

At Step 055, attaching Brain does not execute it automatically. Brain() defaults to the future random_walk kind, which is not registered until Step 056; get_policy on that default currently raises UnknownBrainError. Built-in policies, brain_system scheduling and the callable runtime adapter remain Steps 056–060. GoTo pathfinding and reproduction execution remain Phase 4 work.

