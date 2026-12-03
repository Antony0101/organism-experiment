# Public API reference

This catalog is generated from this checkout. It includes every non-underscore top-level function/class defined in the scanned modules, their declared public methods/properties, explicit container protocols, dataclass fields, public instance attribute names and public constants. Package re-exports are mapped to their owners. Inherited methods are documented at the base class; generated dataclass equality/repr methods and private helpers are not repeated.

The original generated catalog predates Editor v2; relevant core contracts below
are updated as they change. New Qt/workspace interfaces and recovery ownership
are described in the [desktop developer guide](../developer-guide.md#optional-native-desktop-application).
Printed source line numbers retain their original snapshot locations; use the
named module and method in the current source when lines have moved.

A public-looking name is a discoverable interface, not an additional compatibility guarantee. The root package and editor __all__ lists define their advertised import surfaces. Signatures come from runtime inspection where possible and source AST for optional GUI modules. A missing annotation does not imply that every input type is valid. See the narrative chapters and source validation for behavior. `<sentinel>` marks an internal omitted-value marker; `<factory>` marks a dataclass default factory. Do not pass those printed markers as strings.

## simworld

Source: `simworld/__init__.py`.

A general-purpose 2D simulation engine, built incrementally.

Public re-exports:

| Import name | Defined by / value |
| --- | --- |
| `SimWorldError` | `simworld.errors.SimWorldError` |
| `UnknownNameError` | `simworld.errors.UnknownNameError` |
| `UnknownComponentError` | `simworld.errors.UnknownComponentError` |
| `UnknownLayerError` | `simworld.errors.UnknownLayerError` |
| `UnknownTerrainError` | `simworld.errors.UnknownTerrainError` |
| `UnknownActionError` | `simworld.errors.UnknownActionError` |
| `UnknownModuleError` | `simworld.errors.UnknownModuleError` |
| `UnknownBrainError` | `simworld.errors.UnknownBrainError` |
| `UnknownPrefabError` | `simworld.errors.UnknownPrefabError` |
| `UnknownSystemError` | `simworld.errors.UnknownSystemError` |
| `StaleEntityError` | `simworld.errors.StaleEntityError` |
| `MissingComponentError` | `simworld.errors.MissingComponentError` |
| `DuplicateNameError` | `simworld.errors.DuplicateNameError` |
| `NotAComponentError` | `simworld.errors.NotAComponentError` |
| `OutOfBoundsError` | `simworld.errors.OutOfBoundsError` |
| `ActionError` | `simworld.errors.ActionError` |
| `ActionRejected` | `simworld.errors.ActionRejected` |
| `ConfigError` | `simworld.errors.ConfigError` |
| `PluginError` | `simworld.errors.PluginError` |
| `SerializationError` | `simworld.errors.SerializationError` |
| `COMPONENTS` | `simworld.registry.COMPONENTS` |
| `component` | `simworld.registry.component` |
| `prop` | `simworld.registry.prop` |
| `Position` | `simworld.components.Position` |
| `Appearance` | `simworld.components.Appearance` |
| `entity_index` | `simworld.ecs.entity_index` |
| `entity_generation` | `simworld.ecs.entity_generation` |
| `World` | `simworld.world.World` |
| `WorldSettings` | `simworld.world.WorldSettings` |
| `world_from_config` | `simworld.config.world_from_config` |
| `system` | `simworld.systems.system` |
| `Event` | `simworld.events.Event` |
| `on` | `simworld.events.on` |
| `DEFAULT_STAGES` | `('input', 'sense', 'decide', 'act', 'update', 'late')` |
| `Action` | `simworld.actions.Action` |
| `Move` | `simworld.actions.Move` |
| `MoveTo` | `simworld.actions.MoveTo` |
| `GoTo` | `simworld.actions.GoTo` |
| `Consume` | `simworld.actions.Consume` |
| `Emit` | `simworld.actions.Emit` |
| `Attack` | `simworld.actions.Attack` |
| `Reproduce` | `simworld.actions.Reproduce` |
| `Custom` | `simworld.actions.Custom` |
| `action` | `simworld.actions.action` |
| `Brain` | `simworld.brains.Brain` |
| `Policy` | `simworld.brains.Policy` |
| `RandomWalk` | `simworld.brains.RandomWalk` |
| `SeekField` | `simworld.brains.SeekField` |
| `CallableBrain` | `simworld.brains.CallableBrain` |
| `RuleBrain` | `simworld.brains.RuleBrain` |
| `BRAINS` | `simworld.registry.BRAINS` |
| `BRAIN_FUNCTIONS` | `simworld.registry.BRAIN_FUNCTIONS` |
| `brain` | `simworld.brains.brain` |
| `brain_function` | `simworld.brains.brain_function` |
| `make_policy` | `simworld.brains.make_policy` |
| `Module` | `simworld.modules.base.Module` |
| `Mover` | `simworld.modules.movement.Mover` |
| `Energy` | `simworld.modules.metabolism.Energy` |
| `Metabolism` | `simworld.modules.metabolism.Metabolism` |
| `Age` | `simworld.modules.ageing.Age` |
| `Genome` | `simworld.modules.reproduction.Genome` |
| `Reproduction` | `simworld.modules.reproduction.Reproduction` |
| `BUILTIN_MODULES` | `('terrain', 'resources', 'movement', 'metabolism', 'reproduction', 'ageing')` |
| `module` | `simworld.modules.base.module` |
| `PathFinder` | `simworld.pathfinding.PathFinder` |
| `find_path` | `simworld.pathfinding.find_path` |
| `get_pathfinder` | `simworld.pathfinding.get_pathfinder` |
| `GoToBrain` | `simworld.brains.GoToBrain` |
| `define_terrain` | `simworld.plugin.define_terrain` |
| `define_layer` | `simworld.plugin.define_layer` |
| `define_field` | `simworld.plugin.define_field` |
| `define_prefab` | `simworld.plugin.define_prefab` |
| `Layer` | `simworld.layers.Layer` |
| `Terrain` | `simworld.terrain.Terrain` |
| `SpatialHash` | `simworld.spatial.SpatialHash` |
| `worldgen` | `module simworld.worldgen` |
| `render_rgb` | `simworld.render.render_rgb` |
| `render_ascii` | `simworld.render.render_ascii` |
| `save_png` | `simworld.render.save_png` |
| `save_frame` | `simworld.render.save_frame` |
| `encode_png` | `simworld.render.encode_png` |
| `__version__` | `'0.1.0'` |

## simworld.actions

Source: `simworld/actions.py`.

Action requests and world-owned handler definitions.

Public constants and aliases:

- `Handler = typing.Callable[[ForwardRef('World'), int, simworld.actions.Action], bool | None]`
- `CostFn = typing.Callable[[ForwardRef('World'), int, simworld.actions.Action], float]`
- `ValidateFn = typing.Callable[[ForwardRef('World'), int, simworld.actions.Action], None | bool | str]`

### Action

```python-signature
Action()
```

A request to change the simulation through an action handler.

Source location: `simworld/actions.py:17`.

### Move

```python-signature
Move(dx: 'float' = 0.0, dy: 'float' = 0.0) -> None
```

Bases: `Action`. Inherited interfaces are documented with their defining base.

Source location: `simworld/actions.py:24`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `dx` | `float` | `0.0` |
| `dy` | `float` | `0.0` |

### MoveTo

```python-signature
MoveTo(x: 'float', y: 'float') -> None
```

Bases: `Action`. Inherited interfaces are documented with their defining base.

Source location: `simworld/actions.py:31`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `x` | `float` | `required` |
| `y` | `float` | `required` |

### GoTo

```python-signature
GoTo(x: 'float', y: 'float') -> None
```

Bases: `Action`. Inherited interfaces are documented with their defining base.

Source location: `simworld/actions.py:38`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `x` | `float` | `required` |
| `y` | `float` | `required` |

### Consume

```python-signature
Consume(field: 'str' = '', amount: 'float' = 1.0) -> None
```

Bases: `Action`. Inherited interfaces are documented with their defining base.

Source location: `simworld/actions.py:45`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `field` | `str` | `''` |
| `amount` | `float` | `1.0` |

### Emit

```python-signature
Emit(field: 'str' = '', amount: 'float' = 1.0) -> None
```

Bases: `Action`. Inherited interfaces are documented with their defining base.

Source location: `simworld/actions.py:52`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `field` | `str` | `''` |
| `amount` | `float` | `1.0` |

### Attack

```python-signature
Attack(target: 'int' = 0, damage: 'float' = 1.0, range: 'float' = 1.5, steal: 'float' = 0.0) -> None
```

Bases: `Action`. Inherited interfaces are documented with their defining base.

Source location: `simworld/actions.py:59`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `target` | `int` | `0` |
| `damage` | `float` | `1.0` |
| `range` | `float` | `1.5` |
| `steal` | `float` | `0.0` |

### Reproduce

```python-signature
Reproduce() -> None
```

Bases: `Action`. Inherited interfaces are documented with their defining base.

Source location: `simworld/actions.py:68`.

### Custom

```python-signature
Custom(kind, **data)
```

A named user action with arbitrary payload fields.

Bases: `Action`. Inherited interfaces are documented with their defining base.

Source location: `simworld/actions.py:72`.

Public instance attributes discovered in source assignments: `kind`, `data`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

### ActionDef

```python-signature
ActionDef(name: 'str', handler: 'Handler | None' = None, cost: 'float | CostFn' = 0.0, validate: 'ValidateFn | None' = None, cls: 'type | None' = None, module: 'str | None' = None, doc: 'str' = '') -> None
```

Source location: `simworld/actions.py:97`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `handler` | `Handler \| None` | `None` |
| `cost` | `float \| CostFn` | `0.0` |
| `validate` | `ValidateFn \| None` | `None` |
| `cls` | `type \| None` | `None` |
| `module` | `str \| None` | `None` |
| `doc` | `str` | `''` |

### ActionSystem

```python-signature
ActionSystem(world: 'World')
```

World-local action definitions and lookup by kind or request class name.

Source location: `simworld/actions.py:107`.

Public instance attributes discovered in source assignments: `defs`, `queue`, `applied`, `rejected`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### ActionSystem.register

```python-signature
ActionSystem.register(self, ad: 'ActionDef') -> 'None'
```

Store a dataclass copy of ActionDef under its name, replacing any prior definition of that name. An active module owner overrides its module field. Returns None; handler code is not executed or validated by registration.

Source: `simworld/actions.py:124`.

#### ActionSystem.get

```python-signature
ActionSystem.get(self, kind) -> 'ActionDef'
```

Return the live ActionDef for an exact action kind, or raise UnknownActionError listing known kinds. Lookup does not require the definition to have a handler; submission checks handler availability separately.

Source: `simworld/actions.py:130`.

#### ActionSystem.find

```python-signature
ActionSystem.find(self, name) -> 'ActionDef'
```

Return the first registered ActionDef whose kind or associated request-class name matches after removing underscores and case-folding. Unknown names raise UnknownActionError. This lookup does not execute the action.

Source: `simworld/actions.py:136`.

#### ActionSystem.set_handler

```python-signature
ActionSystem.set_handler(self, kind, handler, *, cost=None, validate=None) -> 'None'
```

Update a registered definition's handler and optionally cost/validator in place, attributing it to the active module when present. Returns None; an unknown kind raises UnknownActionError. cost=None and validate=None preserve their prior values, so None does not clear an existing validator.

Source: `simworld/actions.py:146`.

#### ActionSystem.submit

```python-signature
ActionSystem.submit(self, entity, act) -> 'None'
```

Validate availability now; retain requests in submission order.

Source: `simworld/actions.py:156`.

#### ActionSystem.process

```python-signature
ActionSystem.process(self) -> 'None'
```

Detach and process the current queue once, optionally shuffling it with world.rng. Returns None. Validation/module/liveness/energy rejection records counters, and subscribed rejection events are queued; cost is charged only after handler success. ActionRejected becomes a rejection reason; other exceptions propagate without rolling back earlier effects. Requests submitted during processing remain for a later batch; this method does not itself apply deferred commands.

Source: `simworld/actions.py:201`.

### action

```python-signature
action(name, *, cost=0.0, validate=None)
```

Describe a function handler or an Action subclass with instance methods.

Source location: `simworld/actions.py:220`.

### action_system

```python-signature
action_system(world)
```

Execute the queued batch in the act stage.

Source location: `simworld/actions.py:258`.

### plan_move

```python-signature
plan_move(world, entity, dx, dy)
```

Return a bounded terrain-aware (x, y, distance) plan without mutating Position.

Source location: `simworld/actions.py:263`.

## simworld.brains

Source: `simworld/brains.py`.

Policy registration, lazy Brain caches and scheduled declarative decisions.

Public constants and aliases:

- `Decision = typing.Union[simworld.actions.Action, typing.Iterable[simworld.actions.Action], NoneType]`
- `BRAINS = Registry: ['random_walk', 'seek_field', 'go_to', 'callable', 'rule']`
- `BRAIN_FUNCTIONS = Registry: []`
- `DEFAULT_ALIASES = {'energy': 'Energy.value', 'energy_max': 'Energy.max', 'age': 'Age.value', 'x': 'Position.x', 'y': 'Position.y'}`

### Policy

```python-signature
Policy(**params)
```

A decision maker; decide returns requests without mutating the world.

Source location: `simworld/brains.py:23`.

Public instance attributes discovered in source assignments: `params`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### Policy.decide

```python-signature
Policy.decide(self, world, entity) -> 'Decision'
```

Override this method in a policy subclass. Its contract is to return one Action, an iterable of actions or None for the given world/entity, with actions requesting later behavior. The base method raises NotImplementedError. Avoid direct world mutation by policy convention; the base class does not enforce read-only access.

Source: `simworld/brains.py:31`.

### brain

```python-signature
brain(name)
```

Register a policy class, replacing a previous definition of that name.

Source location: `simworld/brains.py:39`.

### brain_function

```python-signature
brain_function(name)
```

Give a decision function a name usable in serialized Brain configuration.

Source location: `simworld/brains.py:50`.

### make_policy

```python-signature
make_policy(kind, **params) -> 'Policy'
```

Source location: `simworld/brains.py:60`.

### Brain

```python-signature
Brain(kind: 'str' = 'random_walk', params: 'dict' = <factory>) -> None
```

Serializable policy configuration plus a nonserialized runtime cache.

Source location: `simworld/brains.py:69`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `kind` | `str` | `'random_walk'` |
| `params` | `dict` | `factory=dict` |
| `policy` | `t.Any` | `None`; excluded from constructor |
| `_policy_configuration` | `t.Any` | `None`; private cache stamp, excluded from constructor |

Field metadata (hints are not automatic runtime validation):

- `params`: min=None, max=None, tooltip='', serialize=True
- `policy`: min=None, max=None, tooltip='', serialize=False
- `_policy_configuration`: min=None, max=None, tooltip='', serialize=False

#### Brain.get_policy

```python-signature
Brain.get_policy(self) -> 'Policy'
```

Return the policy for the current configuration, constructing it lazily with
`make_policy(kind, **params)`. Changed kind/params, including nested parameter
edits, invalidate the previous cache; equal configuration preserves its runtime
state. An explicitly installed policy is accepted for the current configuration
on first use or after explicit replacement. Unknown kinds raise
`UnknownBrainError`; incompatible constructor arguments are wrapped in
`ConfigError`. Construction and invalidation do not draw
from the world's RNG.

Source: `simworld/brains.py:77`.

#### Brain.of

```python-signature
Brain.of(kind, **params)
```

Return a Brain from a kind string plus copied params, a deep-copied configured Policy instance, or a callable adapted through the callable brain. Extra params with a Policy instance or unsupported inputs raise ConfigError. Named functions remain serializable; an unregistered callable can run but fails the callable serialization check. String-kind lookup is deferred until policy construction.

Source: `simworld/brains.py:99`.

### RandomWalk

```python-signature
RandomWalk(step=None)
```

Request one random-direction move using the world's generator.

Bases: `Policy`. Inherited interfaces are documented with their defining base.

Source location: `simworld/brains.py:107`.

Public instance attributes discovered in source assignments: `step`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### RandomWalk.decide

```python-signature
RandomWalk.decide(self, world, entity) -> 'Decision'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/brains.py:114`.

### SeekField

```python-signature
SeekField(field, radius=3, bite=1.0, eat_threshold=0.05, min_signal=0.001, avoid_impassable=True, eat=True)
```

Eat locally when hungry, otherwise seek a stronger nearby signal.

Bases: `Policy`. Inherited interfaces are documented with their defining base.

Source location: `simworld/brains.py:126`.

Public instance attributes discovered in source assignments: `field`, `radius`, `bite`, `eat_threshold`, `min_signal`, `avoid_impassable`, `eat`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SeekField.decide

```python-signature
SeekField.decide(self, world, entity) -> 'Decision'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/brains.py:138`.

### GoToBrain

```python-signature
GoToBrain(x, y, arrive=0.1, retry=20)
```

Request navigation, pausing failed searches until a retry tick.

Bases: `Policy`. Inherited interfaces are documented with their defining base.

Source location: `simworld/brains.py:164`.

Public instance attributes discovered in source assignments: `x`, `y`, `arrive`, `retry`, `state`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### GoToBrain.decide

```python-signature
GoToBrain.decide(self, world, entity) -> 'Decision'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/brains.py:172`.

### CallableBrain

```python-signature
CallableBrain(fn)
```

Adapt a named or direct decision function without changing its result.

Bases: `Policy`. Inherited interfaces are documented with their defining base.

Source location: `simworld/brains.py:190`.

Public instance attributes discovered in source assignments: `fn`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### CallableBrain.decide

```python-signature
CallableBrain.decide(self, world, entity) -> 'Decision'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/brains.py:204`.

### RuleBrain

```python-signature
RuleBrain(rules, aliases=None)
```

Return actions from the first matching rule, retaining delegated policies.

Bases: `Policy`. Inherited interfaces are documented with their defining base.

Source location: `simworld/brains.py:303`.

#### RuleBrain.from_json

```python-signature
RuleBrain.from_json(path)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/brains.py:326`.

#### RuleBrain.decide

```python-signature
RuleBrain.decide(self, world, entity) -> 'Decision'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/brains.py:353`.

### brain_system

```python-signature
brain_system(world)
```

Snapshot Brain membership and queue decisions for the act stage.

Source location: `simworld/brains.py:375`.

## simworld.components

Source: `simworld/components.py`.

Core data components shared by the simulation engine and editor.

### Position

```python-signature
Position(x: float = 0.0, y: float = 0.0) -> None
```

An entity's location in the flat 2D world.

Source location: `simworld/components.py:7`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `x` | `<class 'float'>` | `0.0` |
| `y` | `<class 'float'>` | `0.0` |

### Appearance

```python-signature
Appearance(color: tuple = (255, 255, 255), size: int = 1) -> None
```

An entity's display color and marker size.

Source location: `simworld/components.py:15`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `color` | `<class 'tuple'>` | `(255, 255, 255)` |
| `size` | `<class 'int'>` | `1` |

Field metadata (hints are not automatic runtime validation):

- `color`: min=None, max=None, tooltip='Display color.', serialize=True, widget='color'
- `size`: min=1, max=None, tooltip='Display size.', serialize=True

### Parent

```python-signature
Parent(entity: int = 0) -> None
```

Optional parent entity id; zero means that there is no parent.

Source location: `simworld/components.py:23`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `entity` | `<class 'int'>` | `0` |

Field metadata (hints are not automatic runtime validation):

- `entity`: min=None, max=None, tooltip='Parent entity; zero means none.', serialize=True, widget='entity'

## simworld.config

Source: `simworld/config.py`.

Load and validate hand-written world recipes.

### world_from_config

```python-signature
world_from_config(config: 'dict | str | Path') -> 'World'
```

Build a new world from a detached recipe in fixed dependency order.

Source location: `simworld/config.py:245`.

## simworld.ecs

Source: `simworld/ecs.py`.

Entity ids, generation-aware allocation and deferred structural commands.

Public constants and aliases:

- `Entity = builtins.int`
- `INDEX_BITS = 32`
- `INDEX_MASK = 4294967295`

### entity_index

```python-signature
entity_index(e: 'Entity') -> 'int'
```

Extract the slot index from an entity id.

Source location: `simworld/ecs.py:23`.

### entity_generation

```python-signature
entity_generation(e: 'Entity') -> 'int'
```

Extract the generation from an entity id.

Source location: `simworld/ecs.py:28`.

### EntityAllocator

```python-signature
EntityAllocator()
```

Reuse released slots while keeping earlier ids stale.

Source location: `simworld/ecs.py:33`.

Public instance attributes discovered in source assignments: `generations`, `alive`, `free`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### EntityAllocator.alloc

```python-signature
EntityAllocator.alloc(self) -> 'Entity'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/ecs.py:41`.

#### EntityAllocator.release

```python-signature
EntityAllocator.release(self, e: 'Entity') -> 'None'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/ecs.py:51`.

#### EntityAllocator.revive

```python-signature
EntityAllocator.revive(self, e: 'Entity') -> 'None'
```

Undo the most recent release, restoring the original generation.

Source: `simworld/ecs.py:58`.

#### EntityAllocator.rollback_alloc

```python-signature
EntityAllocator.rollback_alloc(self, e: 'Entity') -> 'None'
```

Undo allocation without incrementing its generation; callers must undo in LIFO order.

Source: `simworld/ecs.py:76`.

#### EntityAllocator.is_alive

```python-signature
EntityAllocator.is_alive(self, e) -> 'bool'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/ecs.py:89`.

#### EntityAllocator.check

```python-signature
EntityAllocator.check(self, e) -> 'None'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/ecs.py:99`.

#### EntityAllocator.count_alive

```python-signature
EntityAllocator.count_alive(self) -> 'int'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/ecs.py:117`.

#### EntityAllocator.to_dict

```python-signature
EntityAllocator.to_dict(self) -> 'dict'
```

Copy allocator state, retaining the order of slots available for reuse.

Source: `simworld/ecs.py:120`.

#### EntityAllocator.from_dict

```python-signature
EntityAllocator.from_dict(data)
```

Restore allocator state from its serialized lists without sharing them.

Source: `simworld/ecs.py:129`.

### CommandBuffer

```python-signature
CommandBuffer(world: 'World')
```

Queue world mutations, reserving spawned ids before attaching their data.

Source location: `simworld/ecs.py:138`.

Public instance attributes discovered in source assignments: `skipped`, `strict`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### CommandBuffer.spawn

```python-signature
CommandBuffer.spawn(self, *components, name=None) -> 'Entity'
```

Reserve a live id now; validate and attach components at apply time.

Source: `simworld/ecs.py:147`.

#### CommandBuffer.spawn_prefab

```python-signature
CommandBuffer.spawn_prefab(self, prefab, *, entity_name=None, **overrides) -> 'Entity'
```

Build independent prefab components now, then queue their attachment.

Source: `simworld/ecs.py:153`.

#### CommandBuffer.despawn

```python-signature
CommandBuffer.despawn(self, e: 'Entity') -> 'None'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/ecs.py:158`.

#### CommandBuffer.add

```python-signature
CommandBuffer.add(self, e: 'Entity', *components) -> 'None'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/ecs.py:161`.

#### CommandBuffer.remove

```python-signature
CommandBuffer.remove(self, e: 'Entity', *components) -> 'None'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/ecs.py:164`.

#### CommandBuffer.defer

```python-signature
CommandBuffer.defer(self, fn: 't.Callable[[World], None]') -> 'None'
```

Queue a callback that receives the world when applied.

Source: `simworld/ecs.py:167`.

#### CommandBuffer.apply

```python-signature
CommandBuffer.apply(self, world=None, max_rounds=100) -> 'int'
```

Return successful op count; accumulate stale skips unless strict is enabled.

Source: `simworld/ecs.py:171`.

## simworld.editor

Source: `simworld/editor/__init__.py`.

Headless editing API; importing this package needs no graphics libraries.

Public re-exports:

| Import name | Defined by / value |
| --- | --- |
| `EditorError` | `simworld.editor.errors.EditorError` |
| `ValidationError` | `simworld.editor.errors.ValidationError` |
| `EditorModeError` | `simworld.editor.errors.EditorModeError` |
| `SceneError` | `simworld.editor.errors.SceneError` |
| `ProjectError` | `simworld.editor.errors.ProjectError` |
| `SchemaError` | `simworld.editor.errors.SchemaError` |
| `WIDGET_KINDS` | `('float', 'int', 'bool', 'text', 'color', 'vec2', 'tuple', 'entity', 'choice', 'list', 'json', 'readonly')` |
| `normalize_type` | `simworld.editor.fields.normalize_type` |
| `register_field_widget` | `simworld.editor.fields.register_field_widget` |
| `widget_kind` | `simworld.editor.fields.widget_kind` |
| `field_choices` | `simworld.editor.fields.field_choices` |
| `coerce_value` | `simworld.editor.fields.coerce_value` |
| `world_fingerprint` | `simworld.editor.state.world_fingerprint` |
| `store_order` | `simworld.editor.state.store_order` |
| `WorldSnapshot` | `simworld.editor.state.WorldSnapshot` |
| `TreeNode` | `simworld.editor.hierarchy.TreeNode` |
| `display_name` | `simworld.editor.hierarchy.display_name` |
| `parent_of` | `simworld.editor.hierarchy.parent_of` |
| `parent_map` | `simworld.editor.hierarchy.parent_map` |
| `children_map` | `simworld.editor.hierarchy.children_map` |
| `children_of` | `simworld.editor.hierarchy.children_of` |
| `ancestors` | `simworld.editor.hierarchy.ancestors` |
| `descendants` | `simworld.editor.hierarchy.descendants` |
| `would_cycle` | `simworld.editor.hierarchy.would_cycle` |
| `roots` | `simworld.editor.hierarchy.roots` |
| `build_tree` | `simworld.editor.hierarchy.build_tree` |
| `flatten_tree` | `simworld.editor.hierarchy.flatten_tree` |
| `unique_name` | `simworld.editor.hierarchy.unique_name` |
| `Command` | `simworld.editor.commands.Command` |
| `Composite` | `simworld.editor.commands.Composite` |
| `CommandStack` | `simworld.editor.commands.CommandStack` |
| `CreateEntity` | `simworld.editor.commands.CreateEntity` |
| `DeleteEntity` | `simworld.editor.commands.DeleteEntity` |
| `DuplicateEntity` | `simworld.editor.commands.DuplicateEntity` |
| `RenameEntity` | `simworld.editor.commands.RenameEntity` |
| `ReparentEntity` | `simworld.editor.commands.ReparentEntity` |
| `delete_entity_command` | `simworld.editor.commands.delete_entity_command` |
| `AddComponent` | `simworld.editor.commands.AddComponent` |
| `RemoveComponent` | `simworld.editor.commands.RemoveComponent` |
| `SetFields` | `simworld.editor.commands.SetFields` |
| `SetField` | `simworld.editor.commands.SetField` |
| `Brush` | `simworld.editor.commands_world.Brush` |
| `brush_cells` | `simworld.editor.commands_world.brush_cells` |
| `PaintLayer` | `simworld.editor.commands_world.PaintLayer` |
| `PaintCells` | `simworld.editor.commands_world.PaintCells` |
| `translation_preview` | `simworld.editor.commands_authoring.translation_preview` |
| `TranslateEntities` | `simworld.editor.commands_authoring.TranslateEntities` |
| `SpawnPrefabBatch` | `simworld.editor.commands_authoring.SpawnPrefabBatch` |
| `ApplyGeneratedTerrain` | `simworld.editor.commands_authoring.ApplyGeneratedTerrain` |
| `FillLayerRegion` | `simworld.editor.commands_world.FillLayerRegion` |
| `DefineLayer` | `simworld.editor.commands_world.DefineLayer` |
| `SetLayerProperty` | `simworld.editor.commands_world.SetLayerProperty` |
| `DefineTerrain` | `simworld.editor.commands_world.DefineTerrain` |
| `EditTerrain` | `simworld.editor.commands_world.EditTerrain` |
| `SetWorldSetting` | `simworld.editor.commands_world.SetWorldSetting` |
| `SetResourceValue` | `simworld.editor.commands_world.SetResourceValue` |
| `SetModuleEnabled` | `simworld.editor.commands_world.SetModuleEnabled` |
| `SetSystemEnabled` | `simworld.editor.commands_world.SetSystemEnabled` |
| `SetSystemOrder` | `simworld.editor.commands_world.SetSystemOrder` |
| `DefinePrefab` | `simworld.editor.commands_world.DefinePrefab` |
| `DefinePrefabFromEntity` | `simworld.editor.commands_world.DefinePrefabFromEntity` |
| `DeletePrefab` | `simworld.editor.commands_world.DeletePrefab` |
| `SpawnPrefab` | `simworld.editor.commands_world.SpawnPrefab` |
| `SCHEMA_FORMAT` | `'simworld-component'` |
| `SCHEMA_FORMAT_VERSION` | `1` |
| `SCHEMA_MODULE` | `'simworld_user_components'` |
| `FIELD_TYPES` | `('float', 'int', 'bool', 'str', 'vec2', 'color', 'entity', 'choice')` |
| `FieldSchema` | `simworld.editor.schema.FieldSchema` |
| `ComponentSchema` | `simworld.editor.schema.ComponentSchema` |
| `SchemaStore` | `simworld.editor.schema.SchemaStore` |
| `DefineComponentSchema` | `simworld.editor.schema.DefineComponentSchema` |
| `RemoveComponentSchema` | `simworld.editor.schema.RemoveComponentSchema` |
| `LEVELS` | `('debug', 'info', 'warning', 'error')` |
| `LogEntry` | `simworld.editor.log.LogEntry` |
| `LogModel` | `simworld.editor.log.LogModel` |
| `MIN_ZOOM` | `0.05` |
| `MAX_ZOOM` | `400.0` |
| `Camera` | `simworld.editor.viewport.Camera` |
| `ViewportSettings` | `simworld.editor.viewport.ViewportSettings` |
| `Overlay` | `simworld.editor.viewport.Overlay` |
| `ramp_lut` | `simworld.editor.viewport.ramp_lut` |
| `Viewport` | `simworld.editor.viewport.Viewport` |
| `FieldWidget` | `simworld.editor.inspector.FieldWidget` |
| `ComponentPanel` | `simworld.editor.inspector.ComponentPanel` |
| `EntityInspector` | `simworld.editor.inspector.EntityInspector` |
| `inspect_entity` | `simworld.editor.inspector.inspect_entity` |
| `entity_choices` | `simworld.editor.inspector.entity_choices` |
| `LayerRow` | `simworld.editor.inspector.LayerRow` |
| `TerrainRow` | `simworld.editor.inspector.TerrainRow` |
| `WorldSettingRow` | `simworld.editor.inspector.WorldSettingRow` |
| `ResourceRow` | `simworld.editor.inspector.ResourceRow` |
| `ModuleRow` | `simworld.editor.inspector.ModuleRow` |
| `SystemRow` | `simworld.editor.inspector.SystemRow` |
| `WorldPanel` | `simworld.editor.inspector.WorldPanel` |
| `PrefabRow` | `simworld.editor.inspector.PrefabRow` |
| `world_panel` | `simworld.editor.inspector.world_panel` |
| `prefab_panel` | `simworld.editor.inspector.prefab_panel` |
| `EDIT` | `'edit'` |
| `PLAY` | `'play'` |
| `PAUSED` | `'paused'` |
| `SPEEDS` | `(0.25, 0.5, 1, 2, 4, 8)` |
| `STEPS_PER_SECOND` | `30.0` |
| `MAX_STEPS_PER_ADVANCE` | `20` |
| `TOOLS` | `('select', 'paint', 'spawn')` |
| `EditorSession` | `simworld.editor.session.EditorSession` |

## simworld.editor.commands

Source: `simworld/editor/commands.py`.

Headless edit commands and bounded, LIFO undo history.

Individual commands must validate before mutation and make do() atomic. History
changes only after a successful operation; the stack cannot repair arbitrary
partial mutations inside a failing command.

### Command

```python-signature
Command()
```

An edit whose do can repeat after exact, strictly LIFO undo.

Source location: `simworld/editor/commands.py:29`.

#### Command.do

```python-signature
Command.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:36`.

#### Command.undo

```python-signature
Command.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:39`.

#### Command.merge

```python-signature
Command.merge(self, newer) -> 'bool'
```

Absorb an applied edit; deterministic, mutating only this receiver.

Keep the original undo state. Returning False must leave it unchanged.

Source: `simworld/editor/commands.py:42`.

### Composite

```python-signature
Composite(commands, label='Group')
```

Run children in order, reversing completed edits if a child fails.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:50`.

Public instance attributes discovered in source assignments: `commands`, `label`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### Composite.merge_key

Property (read access).

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/commands.py:60`.

#### Composite.do

```python-signature
Composite.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:64`.

#### Composite.undo

```python-signature
Composite.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:80`.

#### Composite.merge

```python-signature
Composite.merge(self, newer)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/commands.py:84`.

### CommandStack

```python-signature
CommandStack(limit=200)
```

Keep the newest limit edits; successful new edits discard redo history.

Source location: `simworld/editor/commands.py:105`.

Public instance attributes discovered in source assignments: `limit`, `revision`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### CommandStack.__len__

```python-signature
CommandStack.__len__(self)
```

Return the number of retained undo entries. Redo entries and commands in an active transaction are not counted.

Source: `simworld/editor/commands.py:122`.

#### CommandStack.can_undo

Property (read access).

Read-only property: True when a retained undo entry exists. Undo is still prohibited during a transaction.

Source: `simworld/editor/commands.py:126`.

#### CommandStack.can_redo

Property (read access).

Read-only property: True when a redo entry exists. A successful new non-noop edit discards redo history.

Source: `simworld/editor/commands.py:130`.

#### CommandStack.undo_label

Property (read access).

Read-only property: label of the newest undo command, or an empty string when no undo entry exists.

Source: `simworld/editor/commands.py:134`.

#### CommandStack.redo_label

Property (read access).

Read-only property: label of the next redo command, or an empty string when no redo entry exists.

Source: `simworld/editor/commands.py:138`.

#### CommandStack.labels

```python-signature
CommandStack.labels(self)
```

Return undo-command labels from oldest to newest as a new list. Does not mutate the world or history.

Source: `simworld/editor/commands.py:141`.

#### CommandStack.token

Property (read access).

Identify the current saved-history point, including merged revisions.

Empty history uses a base version: after truncation its world is no
longer the original empty-history world. Versions are monotonic so
recycled Python object ids cannot resurrect a discarded saved token.

Source: `simworld/editor/commands.py:145`.

#### CommandStack.seal

```python-signature
CommandStack.seal(self)
```

Prevent the next edit from merging into the preceding history entry. Returns None; use at gesture, save or other user-action boundaries.

Source: `simworld/editor/commands.py:156`.

#### CommandStack.clear

```python-signature
CommandStack.clear(self)
```

Discard undo/redo entries, update the history version and revision, and seal merging. Does not undo world edits. Raises EditorError inside a transaction.

Source: `simworld/editor/commands.py:159`.

#### CommandStack.execute

```python-signature
CommandStack.execute(self, world, cmd)
```

Call cmd.do(world), then record a successful non-noop command or append it to the active transaction; return cmd. An active transaction must use the same world. Failures propagate without recording the command, so custom do() methods must provide their own atomic mutation behavior.

Source: `simworld/editor/commands.py:168`.

#### CommandStack.transaction

```python-signature
CommandStack.transaction(self, world, label)
```

Group nested edits; a caught inner failure rolls back only its scope.

Source: `simworld/editor/commands.py:186`.

#### CommandStack.undo

```python-signature
CommandStack.undo(self, world)
```

Undo the newest retained command, move it to redo history, update revision and return that command; return None if history is empty. Raises EditorError during a transaction; command failures propagate before entries move.

Source: `simworld/editor/commands.py:231`.

#### CommandStack.redo

```python-signature
CommandStack.redo(self, world)
```

Reapply the next redo command, move it to undo history, update revision and return that command; return None if redo is empty. Raises EditorError during a transaction; command failures propagate before entries move.

Source: `simworld/editor/commands.py:243`.

### CreateEntity

```python-signature
CreateEntity(components=(), name=None, label='Create entity')
```

Spawn detached templates; undo returns the exact allocator state.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:353`.

Public instance attributes discovered in source assignments: `components`, `name`, `label`, `entity`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### CreateEntity.do

```python-signature
CreateEntity.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:361`.

#### CreateEntity.undo

```python-signature
CreateEntity.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:370`.

### DeleteEntity

```python-signature
DeleteEntity(entity)
```

Delete only this entity; retain original instances and each store ordinal.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:376`.

Public instance attributes discovered in source assignments: `entity`, `name`, `components`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### DeleteEntity.do

```python-signature
DeleteEntity.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:384`.

#### DeleteEntity.undo

```python-signature
DeleteEntity.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:394`.

### AddComponent

```python-signature
AddComponent(entity, comp, values=None)
```

Attach a detached template, rejecting replacement of an existing component.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:401`.

Public instance attributes discovered in source assignments: `entity`, `component`, `name`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### AddComponent.do

```python-signature
AddComponent.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:411`.

#### AddComponent.undo

```python-signature
AddComponent.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:417`.

### RemoveComponent

```python-signature
RemoveComponent(entity, comp)
```

Remove one component; undo restores its original instance and store ordinal.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:421`.

Public instance attributes discovered in source assignments: `entity`, `name`, `component`, `index`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### RemoveComponent.do

```python-signature
RemoveComponent.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:429`.

#### RemoveComponent.undo

```python-signature
RemoveComponent.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:435`.

### SetFields

```python-signature
SetFields(entity, comp, values, *, clamp=False)
```

Validate edits at construction; retain the oldest values across merges.

Changed Brain.kind/params invalidate the cached policy without running it.
Undo/redo restore detached configuration and captured policy state. Merged edits
retain the oldest before-state and latest after-state; equal configuration and
unrelated edits preserve valid caches.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:439`.

Public instance attributes discovered in source assignments: `entity`, `name`, `new`, `merge_key`, `noop`, `old`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SetFields.do

```python-signature
SetFields.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:486`.

#### SetFields.undo

```python-signature
SetFields.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:496`.

#### SetFields.merge

```python-signature
SetFields.merge(self, newer)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/commands.py:499`.

### SetField

```python-signature
SetField(entity, comp, field, value, *, clamp=False)
```

Bases: `SetFields`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:506`.

### DuplicateEntity

```python-signature
DuplicateEntity(entity, offset=(0, 0))
```

Copy one entity, offset its Position and choose a deterministic name.

Bases: `CreateEntity`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:511`.

Public instance attributes discovered in source assignments: `source`, `offset`, `components`, `name`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### DuplicateEntity.do

```python-signature
DuplicateEntity.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:520`.

### RenameEntity

```python-signature
RenameEntity(entity, name)
```

Rename/remove a name, merging repeated edits of the same entity.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:533`.

Public instance attributes discovered in source assignments: `entity`, `name`, `merge_key`, `noop`, `old`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### RenameEntity.do

```python-signature
RenameEntity.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:543`.

#### RenameEntity.undo

```python-signature
RenameEntity.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:554`.

#### RenameEntity.merge

```python-signature
RenameEntity.merge(self, newer)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/commands.py:557`.

### ReparentEntity

```python-signature
ReparentEntity(entity, parent)
```

Add/update/remove Parent while retaining its exact prior object and slot.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands.py:564`.

Public instance attributes discovered in source assignments: `entity`, `parent`, `old`, `old_value`, `old_index`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### ReparentEntity.do

```python-signature
ReparentEntity.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands.py:572`.

#### ReparentEntity.undo

```python-signature
ReparentEntity.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands.py:598`.

### delete_entity_command

```python-signature
delete_entity_command(world, entity, *, recursive=False)
```

Group branch deletion or direct-child reparenting into one undo entry.

Source location: `simworld/editor/commands.py:607`.

## simworld.editor.commands_world

Source: `simworld/editor/commands_world.py`.

Undoable world edits; no front-end imports or simulation execution.

### Brush

```python-signature
Brush(shape: 'str' = 'circle', radius: 'float' = 1.5, mode: 'str' = 'set', value: 'object' = 1.0) -> None
```

Source location: `simworld/editor/commands_world.py:29`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `shape` | `str` | `'circle'` |
| `radius` | `float` | `1.5` |
| `mode` | `str` | `'set'` |
| `value` | `object` | `1.0` |

### brush_cells

```python-signature
brush_cells(shape, cx, cy, radius, width, height)
```

Return clipped (x, y) cells in row order, using cell-centre distances.

Source location: `simworld/editor/commands_world.py:44`.

### PaintLayer

```python-signature
PaintLayer(layer, x, y, brush, *, stroke=None)
```

Bases: `_LayerEdit`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:135`.

Public instance attributes discovered in source assignments: `layer`, `x`, `y`, `brush`, `merge_key`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### PaintLayer.do

```python-signature
PaintLayer.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:144`.

### PaintCells

```python-signature
PaintCells(layer, cells, brush, *, label="Paint cells")
```

One atomic sparse edit over detached, row-sorted, unique `(x, y)` cells. Each
coordinate is an integer (booleans/fractions are rejected) and must be in bounds.
Duplicate input cells apply Add once. Numeric/vector/terrain/erase validation
finishes before any write; no-op results add no history entry. Execute through
`EditorSession.execute` or `CommandStack.execute`. `do(world)` retains prepared
old/new elements for exact `undo(world)` and redo. Exports from `simworld.editor`.

Source: [commands_world.py](../../simworld/editor/commands_world.py).

### FillLayerRegion

```python-signature
FillLayerRegion(layer, x0, y0, x1, y1, value=1.0, mode='set')
```

Bases: `_LayerEdit`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:155`.

Public instance attributes discovered in source assignments: `layer`, `rect`, `value`, `mode`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### FillLayerRegion.do

```python-signature
FillLayerRegion.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:164`.

### DefineLayer

```python-signature
DefineLayer(name, dtype=<class 'float'>, default=0, *, kind='layer', **kw)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:177`.

Public instance attributes discovered in source assignments: `name`, `dtype`, `default`, `kind`, `kw`, `old`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### DefineLayer.do

```python-signature
DefineLayer.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:184`.

#### DefineLayer.undo

```python-signature
DefineLayer.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:193`.

### SetLayerProperty

```python-signature
SetLayerProperty(layer, attr, value)
```

Change metadata only; changing min/max does not rewrite existing cells.

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:200`.

Public instance attributes discovered in source assignments: `layer`, `attr`, `value`, `merge_key`, `noop`, `existed`, `old`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SetLayerProperty.do

```python-signature
SetLayerProperty.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:229`.

#### SetLayerProperty.undo

```python-signature
SetLayerProperty.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:245`.

#### SetLayerProperty.merge

```python-signature
SetLayerProperty.merge(self, newer)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/commands_world.py:253`.

### DefineTerrain

```python-signature
DefineTerrain(name, id, move_cost=1.0, passable=True, color=(128, 128, 128), **props)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:270`.

Public instance attributes discovered in source assignments: `name`, `id`, `kw`, `old`, `created_layer`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### DefineTerrain.do

```python-signature
DefineTerrain.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:277`.

#### DefineTerrain.undo

```python-signature
DefineTerrain.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:284`.

### EditTerrain

```python-signature
EditTerrain(name, **changes)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:291`.

Public instance attributes discovered in source assignments: `name`, `changes`, `merge_key`, `old`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### EditTerrain.do

```python-signature
EditTerrain.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:308`.

#### EditTerrain.undo

```python-signature
EditTerrain.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:320`.

#### EditTerrain.merge

```python-signature
EditTerrain.merge(self, newer)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/commands_world.py:323`.

### SetWorldSetting

```python-signature
SetWorldSetting(name, value)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:340`.

Public instance attributes discovered in source assignments: `name`, `value`, `old`, `existed`, `noop`, `old_rng`, `rng_state`, `old_dt`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SetWorldSetting.do

```python-signature
SetWorldSetting.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:361`.

#### SetWorldSetting.undo

```python-signature
SetWorldSetting.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:399`.

### SetResourceValue

```python-signature
SetResourceValue(key, value)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:415`.

Public instance attributes discovered in source assignments: `key`, `value`, `existed`, `old`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SetResourceValue.do

```python-signature
SetResourceValue.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:424`.

#### SetResourceValue.undo

```python-signature
SetResourceValue.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:430`.

### SetModuleEnabled

```python-signature
SetModuleEnabled(module, enabled)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:437`.

Public instance attributes discovered in source assignments: `name`, `enabled`, `old`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SetModuleEnabled.do

```python-signature
SetModuleEnabled.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:444`.

#### SetModuleEnabled.undo

```python-signature
SetModuleEnabled.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:453`.

### SetSystemEnabled

```python-signature
SetSystemEnabled(system, enabled)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:457`.

Public instance attributes discovered in source assignments: `name`, `enabled`, `old`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SetSystemEnabled.do

```python-signature
SetSystemEnabled.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:464`.

#### SetSystemEnabled.undo

```python-signature
SetSystemEnabled.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:473`.

### SetSystemOrder

```python-signature
SetSystemOrder(system, order)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:477`.

Public instance attributes discovered in source assignments: `name`, `order`, `merge_key`, `old`, `noop`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SetSystemOrder.do

```python-signature
SetSystemOrder.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:484`.

#### SetSystemOrder.undo

```python-signature
SetSystemOrder.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:494`.

#### SetSystemOrder.merge

```python-signature
SetSystemOrder.merge(self, newer)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/commands_world.py:498`.

### DefinePrefab

```python-signature
DefinePrefab(name, spec)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:505`.

Public instance attributes discovered in source assignments: `name`, `spec`, `existed`, `old`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### DefinePrefab.do

```python-signature
DefinePrefab.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:511`.

#### DefinePrefab.undo

```python-signature
DefinePrefab.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:516`.

### DefinePrefabFromEntity

```python-signature
DefinePrefabFromEntity(world, entity, name)
```

Bases: `DefinePrefab`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:523`.

### DeletePrefab

```python-signature
DeletePrefab(name)
```

Bases: `Command`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:530`.

Public instance attributes discovered in source assignments: `name`, `old`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### DeletePrefab.do

```python-signature
DeletePrefab.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:536`.

#### DeletePrefab.undo

```python-signature
DeletePrefab.undo(self, world)
```

Reverse this command through history; direct calls bypass history coordination.

Source: `simworld/editor/commands_world.py:542`.

### SpawnPrefab

```python-signature
SpawnPrefab(prefab, position=None, overrides=None, name=None)
```

Bases: `CreateEntity`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/commands_world.py:546`.

Public instance attributes discovered in source assignments: `prefab`, `overrides`, `position`, `components`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SpawnPrefab.do

```python-signature
SpawnPrefab.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/commands_world.py:554`.

## simworld.editor.painting_tools

These helpers read world metadata/arrays without GUI imports, edits, entity
allocation, clock advancement or RNG draws. Geometry uses `(x, y)` world
coordinates and clips to the active grid. Values follow layer command rules.

| Public interface | Result and contract |
| --- | --- |
| `PaintPreview(cells, bounds, description)` | Frozen data; unique row-ordered cell tuple, half-open bounds or None, readable explanation |
| `brush_preview(world, layer_name, point, brush)` | Exact circle/square `brush_cells` footprint, including the containing-cell rule |
| `rectangle_preview(world, layer_name, start, end, brush)` | Filled normalized rectangle containing both floored endpoints; brush radius/shape do not expand it |
| `line_preview(world, layer_name, start, end, brush)` | Direction-independent union of clipped brush dabs; endpoint inclusion, at most half-cell spacing and no fixed dab cap; Add once per unique cell when committed |
| `SampledCell(layer, cell, value, description)` | Frozen container; value is a detached Python scalar/list without array aliases |
| `sample_cell(world, layer_name, point)` | Supported real numeric cell; finite scalar/vector values, exact integer precision and readable known/unknown terrain feedback |

Malformed coordinates, missing layers, unsupported dtypes, invalid broadcast
values and nonfinite/overflowing results raise `ValidationError`. Sampling an
out-of-grid point also fails. Shape previews validate every affected value
without writing; pass their cells to `PaintCells` to commit separately.

Source: [painting_tools.py](../../simworld/editor/painting_tools.py).

## simworld.editor.commands_authoring

These later Editor v2 additions are maintained alongside the older generated
catalog. Execute commands through `EditorSession.execute` or `CommandStack`.

| Public interface | Result and contract |
| --- | --- |
| `translation_preview(world, entities, delta, *, origins=None)` | Detached `(entity, x, y)` targets in first-occurrence ID order; validates live ordinary mutable Positions and optional captured origins; applies one shared bounded delta |
| `TranslateEntities(entities, delta, *, origins=None)` | Atomic group move; exact numeric values/types, instances, store order and spatial membership survive Undo; redo uses prepared coordinates; no merging |
| `SpawnPrefabBatch(prefab, positions, *, names=None)` | Preflight 1–100 inside-world positions and optional unique names, prepare distinct components before allocation, preserve RNG, one exact Undo/Redo; `entities` contains allocated full IDs |
| `ApplyGeneratedTerrain(preview)` | Copy candidate bytes, validate dimensions/definitions/IDs and target scalar int16 terrain layer/limits; replace in place or reversibly create missing terrain; preserve entities/unrelated data and invalidate property/path caches; exact captured-byte Undo/Redo |

Source: [commands_authoring.py](../../simworld/editor/commands_authoring.py).

## simworld.editor.placement_tools

| Public interface | Result and contract |
| --- | --- |
| `placement_point(world, point, *, snap=False)` | Validated finite world pair; optionally its containing cell center; outside points reject before snapping |
| `snapped_translation_delta(world, entities, delta, *, origins=None, primary=None)` | Shared delta landing the primary on a feasible cell center while preserving group offsets; last distinct ID is the default primary |
| `PrefabPreview(prefab, position, color, size, components, description)` | Frozen placement metadata; no live component references |
| `prefab_preview(world, prefab, point, *, snap=False)` | Metadata-only ghost, with stored/static appearance defaults; generated appearance defaults require explicit values; executes no constructors/factories/RNG draws |
| `prefab_batch_positions(world, point, count=1, spacing=(1., 0.), *, snap=False)` | Validate all 1–100 positions without allocation; snap anchor once, preserve signed/fractional/zero spacing and reject any outside member |

Source: [placement_tools.py](../../simworld/editor/placement_tools.py).

## simworld.editor.entity_creation

| Public interface | Result and contract |
| --- | --- |
| `CreationField(component, info, required, factory)` | Detached field description for the guided creator |
| `CreationSpec(components, name, position)` | Detached validated input; defaults omitted until explicit creation |
| `creation_fields(component_names)` | Describe registered init/serialized editable fields without constructors/factories |
| `creator_components(preset)` | Component names for Marker, Organism or Advanced presets |
| `creation_spec(world, component_names, values=None, *, name=None, position=None)` | Validate explicit overrides, required fields, unique optional name and inside-world position before allocating |
| `create_from_spec(session, spec)` | Edit-only one-command creation; prepare constructors once, validate generated fields, preserve simulation RNG; Undo/Redo reuse captured templates |

Source: [entity_creation.py](../../simworld/editor/entity_creation.py).
The optional native [EntityCreatorDialog](../../simworld/editor/gui_entity_creator.py)
uses these helpers. Cancel and form browsing allocate nothing.

## simworld.editor.terrain_tools

| Public interface | Result and contract |
| --- | --- |
| `TerrainPreview(width, height, seed, recipe, parameters, data, terrain_signature)` | Frozen candidate container; `terrain_preview` supplies an immutable parameter mapping and detached, irreversibly read-only int16 `(height, width)` array |
| `terrain_signature(world)` | Hash all supported terrain definition metadata by value without creating or reading a grid |
| `terrain_preview(world, *, recipe="noise", seed=0, base, feature, scale=40., octaves=4, count=8, radius=(2., 5.))` | Run existing worldgen in a separate seeded world; copy definitions, never entities/plugins/live RNG; return a deterministic candidate without an edit |

Noise assigns base through normalized noise 0.55 and feature above it. Blobs fill
base then overlay feature ellipses. Both require registered terrain choices.
Seed is a nonnegative integer; scale is `(0, 4096]`, octaves 1–8, count 0–1000,
and radii must be finite, positive and ordered. Invalid input raises
`ValidationError` without modifying the live world. Parameters include controls
for both recipes; changing an unused control does not change that recipe's data.
`ApplyGeneratedTerrain` copies and validates candidate data even when the caller
constructs the container with a mutable external array or parameter mapping.

Source: [terrain_tools.py](../../simworld/editor/terrain_tools.py).

## simworld.editor.editor_actions

`ActionSpec(id, label, shortcut='', help='')` and
`ActionState(enabled, reason='')` are frozen metadata. `ACTION_CATALOG` is the
shared tuple used by native menus, tool selection and action search.
`action_state(spec, session, *, busy=False)` returns current availability and a
readable blocking reason; it does not invoke the command.
`search_actions(query, catalog=ACTION_CATALOG)` returns specs matching every
case-insensitive query token in id/label/shortcut/help. Importing these definitions
does not load Qt. Native `DesktopApp.invoke_action(id)` rechecks the state before
execution; shortcut metadata alone installs no global text-field shortcuts.

Source: [editor_actions.py](../../simworld/editor/editor_actions.py).

## simworld.editor.errors

Source: `simworld/editor/errors.py`.

Errors shared by editor models, commands and future front ends.

### EditorError

```python-signature
EditorError(*args, **kwargs)
```

Base exception for editor operations.

Bases: `SimWorldError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/errors.py:9`.

### ValidationError

```python-signature
ValidationError(*args, **kwargs)
```

An edit contains an invalid value.

Bases: `EditorError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/errors.py:13`.

### EditorModeError

```python-signature
EditorModeError(*args, **kwargs)
```

An operation is unavailable in the current editor mode.

Bases: `EditorError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/errors.py:17`.

### SceneError

```python-signature
SceneError(*args, **kwargs)
```

A scene cannot be read or written.

Bases: `EditorError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/errors.py:21`.

### ProjectError

```python-signature
ProjectError(*args, **kwargs)
```

A project cannot be read or written.

Bases: `EditorError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/errors.py:25`.

### SchemaError

```python-signature
SchemaError(*args, **kwargs)
```

A user component schema is invalid.

Bases: `EditorError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/errors.py:29`.

## simworld.editor.fields

Source: `simworld/editor/fields.py`.

Describe editable values without importing a GUI toolkit.

Public constants and aliases:

- `WIDGET_KINDS = ('float', 'int', 'bool', 'text', 'color', 'vec2', 'tuple', 'entity', 'choice', 'list', 'json', 'readonly')`

### normalize_type

```python-signature
normalize_type(tp) -> 'str'
```

Reduce reflected/forward type names to their editable base type.

Optional/union annotations use their first non-None member. Unknown custom
names retain their case so applications can register a matching widget kind.

Source location: `simworld/editor/fields.py:25`.

### register_field_widget

```python-signature
register_field_widget(type_name, kind) -> 'None'
```

Map a type name to a supported description; no widgets are constructed.

Source location: `simworld/editor/fields.py:52`.

### field_choices

```python-signature
field_choices(fi: 'FieldInfo') -> 'tuple'
```

Return immutable choice descriptions, or an empty tuple.

Source location: `simworld/editor/fields.py:59`.

### widget_kind

```python-signature
widget_kind(fi: 'FieldInfo') -> 'str'
```

Apply explicit widget metadata, choices, then the normalized type map.

Source location: `simworld/editor/fields.py:65`.

### coerce_value

```python-signature
coerce_value(fi: 'FieldInfo', value, *, clamp=False, label=None)
```

Validate an edit and return detached data before a command mutates state.

Input is already parsed Python data; numeric strings and JSON text are not
parsed here. Colors use Python's round() for channels. Integer tuple defaults
require whole items. Integer bounds round inward, retaining integer results.

Source location: `simworld/editor/fields.py:77`.

## simworld.editor.gui_dpg

Source: `simworld/editor/gui_dpg.py`.

Optional Dear PyGui application; all simulation/editing logic lives in session.

Public constants and aliases:

- `FONT_CANDIDATES = ('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf', '/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf', '/usr/share/fonts/TTF/DejaVuSans.ttf', 'C:/Windows/Fonts/segoeui.ttf', '/Library/Fonts/Arial.ttf')`
- `ENTITY_PAYLOAD = 'simworld_entity'`
- `CONSOLE_LINES = 400`
- `LOG_COLORS = {'debug': (150, 155, 165), 'info': (215, 220, 230), 'warning': (255, 205, 90), 'error': (255, 115, 115)}`

### EditorApp

```python-signature
EditorApp(session=None, *, width=1600, height=900, font_size=15, title='simworld editor')
```

Own one DPG context in one process, and forward callbacks to a session.

Source location: `simworld/editor/gui_dpg.py:36`.

Public instance attributes discovered in source assignments: `session`, `width`, `height`, `font_size`, `base_title`, `flags`, `gate`, `inspector`, `world_view`, `prefab_view`, `schema_dialog`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### EditorApp.setup

```python-signature
EditorApp.setup(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:68`.

#### EditorApp.cmd_new_plugin

```python-signature
EditorApp.cmd_new_plugin(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:172`.

#### EditorApp.cmd_shortcuts

```python-signature
EditorApp.cmd_shortcuts(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:203`.

#### EditorApp.cmd_about

```python-signature
EditorApp.cmd_about(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:211`.

#### EditorApp.prompt

```python-signature
EditorApp.prompt(self, title, label, default, callback)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:231`.

#### EditorApp.confirm

```python-signature
EditorApp.confirm(self, message, callback)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:242`.

#### EditorApp.cmd_new_scene

```python-signature
EditorApp.cmd_new_scene(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:264`.

#### EditorApp.cmd_open_scene

```python-signature
EditorApp.cmd_open_scene(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:277`.

#### EditorApp.cmd_new_project

```python-signature
EditorApp.cmd_new_project(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:281`.

#### EditorApp.cmd_open_project

```python-signature
EditorApp.cmd_open_project(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:285`.

#### EditorApp.cmd_save

```python-signature
EditorApp.cmd_save(self, *, after=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:295`.

#### EditorApp.cmd_save_as

```python-signature
EditorApp.cmd_save_as(self, *, after=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:302`.

#### EditorApp.cmd_quit

```python-signature
EditorApp.cmd_quit(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:311`.

#### EditorApp.cmd_play_pause

```python-signature
EditorApp.cmd_play_pause(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:349`.

#### EditorApp.cmd_unparent

```python-signature
EditorApp.cmd_unparent(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:460`.

#### EditorApp.cmd_rename

```python-signature
EditorApp.cmd_rename(self, entity=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:465`.

#### EditorApp.cmd_fill

```python-signature
EditorApp.cmd_fill(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:610`.

#### EditorApp.act

```python-signature
EditorApp.act(self, fn)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:722`.

#### EditorApp.cbv

```python-signature
EditorApp.cbv(self, fn)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:727`.

#### EditorApp.cmd_fit

```python-signature
EditorApp.cmd_fit(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:732`.

#### EditorApp.frame

```python-signature
EditorApp.frame(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:895`.

#### EditorApp.run

```python-signature
EditorApp.run(self, max_frames=None, on_frame=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:931`.

#### EditorApp.shutdown

```python-signature
EditorApp.shutdown(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_dpg.py:944`.

### open_target

```python-signature
open_target(session, target)
```

Open a project directory or scene/world file in an existing session.

Source location: `simworld/editor/gui_dpg.py:957`.

### main

```python-signature
main(argv=None)
```

Launch the editor, optionally opening a project or scene first.

Source location: `simworld/editor/gui_dpg.py:972`.

## simworld.editor.gui_model

Source: `simworld/editor/gui_model.py`.

Pure field/texture adapters shared by GUI callbacks; no graphics imports.

Public constants and aliases:

- `PANELS = ('hierarchy', 'inspector', 'world', 'prefabs', 'palette', 'toolbar', 'viewport', 'console', 'title')`
- `HIERARCHY_LIMIT = 400`
- `SHORTCUTS = (('Ctrl+N', 'New scene'), ('Ctrl+O', 'Open scene'), ('Ctrl+S', 'Save'), ('Ctrl+Shift+S', 'Save as'), ('Ctrl+Z', 'Undo'), ('Ctrl+Y / Ctrl+Shift+Z', 'Redo'), ('Ctrl+D', 'Duplicate'), ('Delete', 'Delete selected'), ('F2', 'Rename selected'), ('F5', 'Play or pause'), ('Shift+F5', 'Stop and restore'), ('F10', 'Step once'), ('F', 'Frame world'), ('Q / B / P', 'Select, paint or spawn tool over viewport'), ('Mouse wheel', 'Zoom at cursor'), ('Middle drag / Space+drag', 'Pan view'), ('Left click/drag', 'Use the selected tool'), ('Shift+click', 'Toggle entity selection'))`

### DirtyFlags

```python-signature
DirtyFlags()
```

Remember pending panel refreshes until each consumer takes its flag.

Source location: `simworld/editor/gui_model.py:38`.

#### DirtyFlags.mark

```python-signature
DirtyFlags.mark(self, *panels)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_model.py:44`.

#### DirtyFlags.on_topic

```python-signature
DirtyFlags.on_topic(self, topic)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_model.py:50`.

#### DirtyFlags.take

```python-signature
DirtyFlags.take(self, panel)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_model.py:53`.

### compute_layout

```python-signature
compute_layout(width, height, *, menu_h=22, toolbar_h=36, status_h=24, left_w=270, right_w=340, console_h=190)
```

Source location: `simworld/editor/gui_model.py:61`.

### HierarchyRow

```python-signature
HierarchyRow(entity: int, label: str, depth: int) -> None
```

Source location: `simworld/editor/gui_model.py:86`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `entity` | `<class 'int'>` | `required` |
| `label` | `<class 'str'>` | `required` |
| `depth` | `<class 'int'>` | `required` |

### hierarchy_rows

```python-signature
hierarchy_rows(world, text_filter='', limit=400)
```

Source location: `simworld/editor/gui_model.py:92`.

### clamp_int

```python-signature
clamp_int(value, lo, hi, default)
```

Source location: `simworld/editor/gui_model.py:105`.

### FrameGate

```python-signature
FrameGate(play_fps: float = 30, settle: float = 0.15) -> None
```

Render on demand, cap play frames and wait for a stable texture size.

Source location: `simworld/editor/gui_model.py:114`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `play_fps` | `<class 'float'>` | `30` |
| `settle` | `<class 'float'>` | `0.15` |
| `_dirty` | `<class 'bool'>` | `True`; excluded from constructor |
| `_last_render` | `<class 'float'>` | `-inf`; excluded from constructor |
| `_wanted` | `tuple \| None` | `None`; excluded from constructor |
| `_wanted_since` | `<class 'float'>` | `0.0`; excluded from constructor |

#### FrameGate.request

```python-signature
FrameGate.request(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_model.py:128`.

#### FrameGate.should_render

```python-signature
FrameGate.should_render(self, now, playing)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_model.py:131`.

#### FrameGate.rendered

```python-signature
FrameGate.rendered(self, now)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_model.py:136`.

#### FrameGate.size_change

```python-signature
FrameGate.size_change(self, current, wanted, now)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_model.py:139`.

### format_value

```python-signature
format_value(kind, value)
```

Display sequences as comma-separated numbers, structured data as JSON.

Source location: `simworld/editor/gui_model.py:152`.

### parse_text_value

```python-signature
parse_text_value(kind, text)
```

Parse text as data; field commands enforce component-specific bounds.

Source location: `simworld/editor/gui_model.py:164`.

### dpg_color_to_rgb

```python-signature
dpg_color_to_rgb(values)
```

DPG colors use 0–255 floats; ignore alpha and clamp/round RGB channels.

Source location: `simworld/editor/gui_model.py:199`.

### rgba_to_texture

```python-signature
rgba_to_texture(rgba)
```

Return independent flat C-contiguous float32 channels in [0, 1].

Source location: `simworld/editor/gui_model.py:207`.

## simworld.editor.gui_panels

Source: `simworld/editor/gui_panels.py`.

Dear PyGui views of the detached editor models; model commands own edits.

### InspectorView

```python-signature
InspectorView(app, parent='insp_body')
```

Keep field item identities stable while synchronizing detached values.

Source location: `simworld/editor/gui_panels.py:21`.

Public instance attributes discovered in source assignments: `app`, `parent`, `widgets`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### InspectorView.refresh

```python-signature
InspectorView.refresh(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:81`.

#### InspectorView.set_enabled

```python-signature
InspectorView.set_enabled(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:164`.

### WorldView

```python-signature
WorldView(app, parent='world_body')
```

Render world rows and commit their model-produced commands.

Source location: `simworld/editor/gui_panels.py:170`.

Public instance attributes discovered in source assignments: `app`, `parent`, `widgets`, `system_order`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### WorldView.refresh

```python-signature
WorldView.refresh(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:193`.

#### WorldView.set_enabled

```python-signature
WorldView.set_enabled(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:288`.

### PrefabView

```python-signature
PrefabView(app, parent='prefab_body')
```

Source location: `simworld/editor/gui_panels.py:318`.

Public instance attributes discovered in source assignments: `app`, `parent`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### PrefabView.refresh

```python-signature
PrefabView.refresh(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:327`.

#### PrefabView.set_enabled

```python-signature
PrefabView.set_enabled(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:354`.

### SchemaDialog

```python-signature
SchemaDialog(app)
```

Edit data-only schema rows; registration and migration stay in session.

Source location: `simworld/editor/gui_panels.py:365`.

Public instance attributes discovered in source assignments: `app`, `rows`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SchemaDialog.show

```python-signature
SchemaDialog.show(self, name=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:380`.

#### SchemaDialog.add_row

```python-signature
SchemaDialog.add_row(self, field=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:407`.

#### SchemaDialog.remove_row

```python-signature
SchemaDialog.remove_row(self, row)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:430`.

#### SchemaDialog.apply

```python-signature
SchemaDialog.apply(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:460`.

#### SchemaDialog.delete

```python-signature
SchemaDialog.delete(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:468`.

#### SchemaDialog.set_enabled

```python-signature
SchemaDialog.set_enabled(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/gui_panels.py:476`.

## simworld.editor.hierarchy

Source: `simworld/editor/hierarchy.py`.

Read-only Parent relationships and cycle-safe tree descriptions.

### TreeNode

```python-signature
TreeNode(entity: 'int', label: 'str', children: 'list[TreeNode]' = <factory>, depth: 'int' = 0) -> None
```

One displayed entity; children have independent lists.

Source location: `simworld/editor/hierarchy.py:15`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `entity` | `int` | `required` |
| `label` | `str` | `required` |
| `children` | `list[TreeNode]` | `factory=list` |
| `depth` | `int` | `0` |

### display_name

```python-signature
display_name(world, entity)
```

Use an explicit name (even empty), otherwise Entity #<slot>.

Source location: `simworld/editor/hierarchy.py:24`.

### parent_of

```python-signature
parent_of(world, entity)
```

Return a live, nonself parent or None; dead entities are also roots.

Source location: `simworld/editor/hierarchy.py:30`.

### parent_map

```python-signature
parent_map(world)
```

Source location: `simworld/editor/hierarchy.py:39`.

### children_map

```python-signature
children_map(world)
```

Include each live entity and None (natural roots); children use slot order.

Source location: `simworld/editor/hierarchy.py:43`.

### children_of

```python-signature
children_of(world, entity)
```

Source location: `simworld/editor/hierarchy.py:52`.

### roots

```python-signature
roots(world)
```

Return natural roots; closed cycles have no natural root.

Source location: `simworld/editor/hierarchy.py:56`.

### ancestors

```python-signature
ancestors(world, entity)
```

Nearest parent first, stopping before a repeated entity.

Source location: `simworld/editor/hierarchy.py:61`.

### descendants

```python-signature
descendants(world, entity)
```

Pre-order descendants, excluding self and visiting cycle members once.

Source location: `simworld/editor/hierarchy.py:74`.

### would_cycle

```python-signature
would_cycle(world, entity, parent)
```

Whether the proposed chain reaches self or an existing malformed cycle.

Source location: `simworld/editor/hierarchy.py:90`.

### build_tree

```python-signature
build_tree(world, *, filter=None)
```

Build a forest; promote unvisited cycle members in slot order.

Text filtering matches case-insensitive labels or exact entity ids, retaining
matches and their ancestor context while pruning other branches. Matching a
parent does not automatically match all of its descendants.

Source location: `simworld/editor/hierarchy.py:101`.

### flatten_tree

```python-signature
flatten_tree(tree)
```

Flatten pre-order iteratively, also tolerating malformed view-model cycles.

Source location: `simworld/editor/hierarchy.py:147`.

### unique_name

```python-signature
unique_name(world, base)
```

Choose the first free suffix without reserving or assigning a name.

Source location: `simworld/editor/hierarchy.py:160`.

## simworld.editor.inspector

Source: `simworld/editor/inspector.py`.

Detached panel descriptions and command factories for any editor front end.

### FieldWidget

```python-signature
FieldWidget(component: 'str', name: 'str', type: 'str', kind: 'str', value: 'object', default: 'object', min: 'float | None', max: 'float | None', tooltip: 'str', choices: 'list', entity: 'int', readonly: 'bool' = False) -> None
```

Source location: `simworld/editor/inspector.py:31`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `component` | `str` | `required` |
| `name` | `str` | `required` |
| `type` | `str` | `required` |
| `kind` | `str` | `required` |
| `value` | `object` | `required` |
| `default` | `object` | `required` |
| `min` | `float \| None` | `required` |
| `max` | `float \| None` | `required` |
| `tooltip` | `str` | `required` |
| `choices` | `list` | `required` |
| `entity` | `int` | `required` |
| `readonly` | `bool` | `False` |

#### FieldWidget.label

Property (read access).

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:46`.

#### FieldWidget.make_command

```python-signature
FieldWidget.make_command(self, value, *, clamp=False)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:49`.

### ComponentPanel

```python-signature
ComponentPanel(name: 'str', category: 'str', doc: 'str', fields: 'list[FieldWidget]', removable: 'bool' = True) -> None
```

Source location: `simworld/editor/inspector.py:56`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `category` | `str` | `required` |
| `doc` | `str` | `required` |
| `fields` | `list[FieldWidget]` | `required` |
| `removable` | `bool` | `True` |

### EntityInspector

```python-signature
EntityInspector(entity: 'int', label: 'str', name: 'str | None', parent: 'int', components: 'list[ComponentPanel]', addable: 'list[str]') -> None
```

Source location: `simworld/editor/inspector.py:65`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `entity` | `int` | `required` |
| `label` | `str` | `required` |
| `name` | `str \| None` | `required` |
| `parent` | `int` | `required` |
| `components` | `list[ComponentPanel]` | `required` |
| `addable` | `list[str]` | `required` |

### entity_choices

```python-signature
entity_choices(world, exclude=None)
```

Source location: `simworld/editor/inspector.py:74`.

### inspect_entity

```python-signature
inspect_entity(world, entity)
```

Source location: `simworld/editor/inspector.py:83`.

### LayerRow

```python-signature
LayerRow(name: 'str', kind: 'str', dtype: 'str', shape: 'tuple', min: 'float | None', max: 'float | None', decay: 'float', diffusion: 'float', color: 'object', tooltip: 'str', props: 'dict', visible: 'bool') -> None
```

Source location: `simworld/editor/inspector.py:105`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `kind` | `str` | `required` |
| `dtype` | `str` | `required` |
| `shape` | `tuple` | `required` |
| `min` | `float \| None` | `required` |
| `max` | `float \| None` | `required` |
| `decay` | `float` | `required` |
| `diffusion` | `float` | `required` |
| `color` | `object` | `required` |
| `tooltip` | `str` | `required` |
| `props` | `dict` | `required` |
| `visible` | `bool` | `required` |

#### LayerRow.property_command

```python-signature
LayerRow.property_command(self, attr, value)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:119`.

### TerrainRow

```python-signature
TerrainRow(name: 'str', id: 'int', move_cost: 'float', passable: 'bool', color: 'object', props: 'dict') -> None
```

Source location: `simworld/editor/inspector.py:124`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `id` | `int` | `required` |
| `move_cost` | `float` | `required` |
| `passable` | `bool` | `required` |
| `color` | `object` | `required` |
| `props` | `dict` | `required` |

#### TerrainRow.edit_command

```python-signature
TerrainRow.edit_command(self, **changes)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:132`.

### WorldSettingRow

```python-signature
WorldSettingRow(name: 'str', value: 'object', type: 'str', readonly: 'bool' = False) -> None
```

Source location: `simworld/editor/inspector.py:137`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `value` | `object` | `required` |
| `type` | `str` | `required` |
| `readonly` | `bool` | `False` |

#### WorldSettingRow.make_command

```python-signature
WorldSettingRow.make_command(self, value)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:143`.

### ResourceRow

```python-signature
ResourceRow(key: 'str', value: 'object', readonly: 'bool' = False) -> None
```

Source location: `simworld/editor/inspector.py:150`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `key` | `str` | `required` |
| `value` | `object` | `required` |
| `readonly` | `bool` | `False` |

#### ResourceRow.make_command

```python-signature
ResourceRow.make_command(self, value)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:155`.

### ModuleRow

```python-signature
ModuleRow(name: 'str', enabled: 'bool', builtin: 'bool', description: 'str', options: 'dict') -> None
```

Source location: `simworld/editor/inspector.py:162`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `enabled` | `bool` | `required` |
| `builtin` | `bool` | `required` |
| `description` | `str` | `required` |
| `options` | `dict` | `required` |

#### ModuleRow.toggle_command

```python-signature
ModuleRow.toggle_command(self, enabled=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:169`.

### SystemRow

```python-signature
SystemRow(name: 'str', stage: 'str', order: 'float', module: 'str | None', enabled: 'bool', every: 'int', reads: 'tuple', writes: 'tuple', doc: 'str', position: 'int') -> None
```

Source location: `simworld/editor/inspector.py:174`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `stage` | `str` | `required` |
| `order` | `float` | `required` |
| `module` | `str \| None` | `required` |
| `enabled` | `bool` | `required` |
| `every` | `int` | `required` |
| `reads` | `tuple` | `required` |
| `writes` | `tuple` | `required` |
| `doc` | `str` | `required` |
| `position` | `int` | `required` |

#### SystemRow.toggle_command

```python-signature
SystemRow.toggle_command(self, enabled=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:186`.

#### SystemRow.order_command

```python-signature
SystemRow.order_command(self, order)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:189`.

### WorldPanel

```python-signature
WorldPanel(width: 'int', height: 'int', tick: 'int', layers: 'list[LayerRow]', terrains: 'list[TerrainRow]', settings: 'list[WorldSettingRow]', resources: 'list[ResourceRow]', modules: 'list[ModuleRow]', systems: 'list[SystemRow]') -> None
```

Source location: `simworld/editor/inspector.py:194`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `width` | `int` | `required` |
| `height` | `int` | `required` |
| `tick` | `int` | `required` |
| `layers` | `list[LayerRow]` | `required` |
| `terrains` | `list[TerrainRow]` | `required` |
| `settings` | `list[WorldSettingRow]` | `required` |
| `resources` | `list[ResourceRow]` | `required` |
| `modules` | `list[ModuleRow]` | `required` |
| `systems` | `list[SystemRow]` | `required` |

### PrefabRow

```python-signature
PrefabRow(name: 'str', components: 'list[str]', in_project: 'bool') -> None
```

Source location: `simworld/editor/inspector.py:207`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `components` | `list[str]` | `required` |
| `in_project` | `bool` | `required` |

#### PrefabRow.spawn_command

```python-signature
PrefabRow.spawn_command(self, position=None, overrides=None, name=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/inspector.py:212`.

### world_panel

```python-signature
world_panel(world, view_settings)
```

Report all systems in stage/order/registration order, including disabled ones.

Reads and writes describe intent; they do not imply automatic dependencies.
Reserved and non-JSON resources are displayed but cannot be edited here.

Source location: `simworld/editor/inspector.py:216`.

### prefab_panel

```python-signature
prefab_panel(world, project_prefabs=())
```

Source location: `simworld/editor/inspector.py:255`.

## simworld.editor.log

Source: `simworld/editor/log.py`.

Bounded human-readable diagnostics, separate from deterministic world state.

Public constants and aliases:

- `LEVELS = ('debug', 'info', 'warning', 'error')`

### LogEntry

```python-signature
LogEntry(level: str, message: str, source: str = 'editor', stamp: datetime.datetime = <factory>, seq: int = 0) -> None
```

Source location: `simworld/editor/log.py:18`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `level` | `<class 'str'>` | `required` |
| `message` | `<class 'str'>` | `required` |
| `source` | `<class 'str'>` | `'editor'` |
| `stamp` | `<class 'datetime.datetime'>` | `factory=LogEntry.<lambda>` |
| `seq` | `<class 'int'>` | `0` |

#### LogEntry.format

```python-signature
LogEntry.format(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:28`.

### LogModel

```python-signature
LogModel(limit=1000)
```

Source location: `simworld/editor/log.py:32`.

Public instance attributes discovered in source assignments: `limit`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### LogModel.__len__

```python-signature
LogModel.__len__(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:41`.

#### LogModel.subscribe

```python-signature
LogModel.subscribe(self, fn)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:44`.

#### LogModel.log

```python-signature
LogModel.log(self, level, message, source='editor')
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:53`.

#### LogModel.debug

```python-signature
LogModel.debug(self, message, source='editor')
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:62`.

#### LogModel.info

```python-signature
LogModel.info(self, message, source='editor')
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:65`.

#### LogModel.warning

```python-signature
LogModel.warning(self, message, source='editor')
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:68`.

#### LogModel.error

```python-signature
LogModel.error(self, message, source='editor')
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:71`.

#### LogModel.plugin_error

```python-signature
LogModel.plugin_error(self, plugin, exc)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:74`.

#### LogModel.entries

```python-signature
LogModel.entries(self, min_level='debug', source=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:77`.

#### LogModel.error_count

Property (read access).

Number of errors still retained in the bounded log.

Source: `simworld/editor/log.py:82`.

#### LogModel.clear

```python-signature
LogModel.clear(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/log.py:86`.

## simworld.editor.project

Source: `simworld/editor/project.py`.

Project folder metadata, safe file names and validated prefab files.

Public constants and aliases:

- `PROJECT_FORMAT = 'simworld-project'`
- `PROJECT_VERSION = 1`
- `PROJECT_FILE = 'project.json'`
- `PREFAB_FORMAT = 'simworld-prefab'`
- `PLUGIN_TEMPLATE = '"""Project simulation system."""\nfrom simworld import system\n\n@system(stage="update", order=50)\ndef {name}_update(world):\n    """Update project behaviour once per tick."""\n    pass\n'`

### is_project

```python-signature
is_project(folder)
```

Source location: `simworld/editor/project.py:33`.

### ProjectManager

```python-signature
ProjectManager(root, meta)
```

Source location: `simworld/editor/project.py:74`.

Public instance attributes discovered in source assignments: `root`, `meta`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### ProjectManager.create

```python-signature
ProjectManager.create(root, name=None)
```

Create project.json and scenes/, prefabs/, plugins/ and schemas/ under root, and return a ProjectManager with a resolved root. Default name is the folder name. Refuses an existing project.json; invalid metadata and filesystem/encoding failures raise ProjectError. Creation is not an all-directory rollback transaction.

Source: `simworld/editor/project.py:96`.

#### ProjectManager.open

```python-signature
ProjectManager.open(root)
```

Read root/project.json, validate project format/version, name and main-scene metadata, and return a ProjectManager. Does not load a scene or execute plugins. File, JSON, encoding or metadata failures raise ProjectError.

Source: `simworld/editor/project.py:115`.

#### ProjectManager.name

Property (read access).

Read-only property: return the validated project name from metadata.

Source: `simworld/editor/project.py:124`.

#### ProjectManager.scenes_dir

Property (read access).

Read-only property: return root/scenes as a Path. Access does not create the folder.

Source: `simworld/editor/project.py:128`.

#### ProjectManager.prefabs_dir

Property (read access).

Read-only property: return root/prefabs as a Path. Access does not create the folder.

Source: `simworld/editor/project.py:132`.

#### ProjectManager.plugins_dir

Property (read access).

Read-only property: return root/plugins as a Path. Access does not create the folder.

Source: `simworld/editor/project.py:136`.

#### ProjectManager.schemas_dir

Property (read access).

Read-only property: return root/schemas as a Path. Access does not create the folder.

Source: `simworld/editor/project.py:140`.

#### ProjectManager.scene_path

```python-signature
ProjectManager.scene_path(self, name)
```

Validate a scene filename and return its Path under scenes/. Append .scene.json unless the name already ends in .scene.json or .scene.json.gz. Reject empty/hidden names and path-separator, colon or NUL characters with ProjectError; no file is written.

Source: `simworld/editor/project.py:143`.

#### ProjectManager.scenes

```python-signature
ProjectManager.scenes(self)
```

Return sorted scene Paths matching *.scene.json or *.scene.json.gz directly inside scenes/. Does not load or validate their contents.

Source: `simworld/editor/project.py:157`.

#### ProjectManager.main_scene_path

```python-signature
ProjectManager.main_scene_path(self)
```

Return the configured main-scene Path, or the first listed scene when unset, or None when none exist. A configured path must stay inside scenes/; its existence is checked when it is loaded.

Source: `simworld/editor/project.py:160`.

#### ProjectManager.save_meta

```python-signature
ProjectManager.save_meta(self)
```

Revalidate metadata and write project.json through a temporary file followed by os.replace. Return None. Validation or write/encoding failures raise ProjectError.

Source: `simworld/editor/project.py:164`.

#### ProjectManager.prefab_names

```python-signature
ProjectManager.prefab_names(self)
```

Return sorted stems of direct *.json files in prefabs/. Content validation occurs when each prefab is read.

Source: `simworld/editor/project.py:171`.

#### ProjectManager.read_prefab

```python-signature
ProjectManager.read_prefab(self, name)
```

Read and validate a named simworld-prefab file, including its matching name and component specification, and return a detached prepared component mapping. Registered component definitions must be available. Invalid names, contents and I/O failures raise ProjectError.

Source: `simworld/editor/project.py:174`.

#### ProjectManager.save_prefab

```python-signature
ProjectManager.save_prefab(self, name, spec)
```

Validate a named component mapping in a scratch world, then atomically replace its UTF-8 JSON prefab file and return the Path. Registered component definitions must be available. Raises ProjectError on invalid data or write failure; does not add a template to a live world or its undo history.

Source: `simworld/editor/project.py:185`.

#### ProjectManager.delete_prefab_file

```python-signature
ProjectManager.delete_prefab_file(self, name)
```

Delete the named prefab JSON file if it exists; return None. Missing files are accepted, while invalid names or filesystem failures raise ProjectError. Does not remove a live world's prefab or create an undo entry.

Source: `simworld/editor/project.py:191`.

#### ProjectManager.load_prefabs

```python-signature
ProjectManager.load_prefabs(self, world)
```

Read and validate every project prefab before publishing any additions to world. Add only names absent from world._prefabs, preserving scene-owned templates on conflicts; return the added names. Validation failures raise before any project template is published.

Source: `simworld/editor/project.py:197`.

#### ProjectManager.load_schemas

```python-signature
ProjectManager.load_schemas(self, store)
```

Load schema JSON files from schemas/ into the supplied SchemaStore and return that store. This publishes generated classes in the global component registry; SchemaError reports read or validation failures.

Source: `simworld/editor/project.py:204`.

#### ProjectManager.save_schemas

```python-signature
ProjectManager.save_schemas(self, store)
```

Write the supplied SchemaStore to schemas/ and remove obsolete files recognized as owned component-schema files. Return None. This delegates to SchemaStore.save_dir and is separate from scene-file commit and Undo.

Source: `simworld/editor/project.py:207`.

#### ProjectManager.plugin_files

```python-signature
ProjectManager.plugin_files(self)
```

Return sorted direct non-private Python source Paths under plugins/. Does not import or execute them.

Source: `simworld/editor/project.py:210`.

#### ProjectManager.plugin_dirs

```python-signature
ProjectManager.plugin_dirs(self)
```

Return a one-element list containing the project's plugins Path, suitable for explicit plugin-loading arguments.

Source: `simworld/editor/project.py:214`.

#### ProjectManager.load_plugins

```python-signature
ProjectManager.load_plugins(self, world)
```

Execute world.load_plugins(plugins_dir), remember loaded plugin source mtimes for that world, and return loaded plugin names. PluginError propagates; execution is trusted Python rather than a sandbox.

Source: `simworld/editor/project.py:217`.

#### ProjectManager.note_plugins_loaded

```python-signature
ProjectManager.note_plugins_loaded(self, world)
```

Record current source-file mtimes for all plugins loaded into world, including externally loaded plugins. Return None. Missing/unreadable files are recorded with a None timestamp; bookkeeping is per world.

Source: `simworld/editor/project.py:229`.

#### ProjectManager.changed_plugins

```python-signature
ProjectManager.changed_plugins(self, world)
```

Return loaded plugin names whose source mtime differs from the remembered value or has never been recorded for this world. Missing files can count as changed. Does not execute or reload source, and is not a content-hash watcher.

Source: `simworld/editor/project.py:235`.

#### ProjectManager.reload_plugin

```python-signature
ProjectManager.reload_plugin(self, world, name)
```

Delegate to world.reload_plugin(name), then update that world's remembered source mtime and return the plugin's system names. Accept a short name or plugin: prefix. Reload failures propagate and leave the recorded mtime unchanged; runtime reload does not undo source-file edits.

Source: `simworld/editor/project.py:240`.

#### ProjectManager.new_plugin_file

```python-signature
ProjectManager.new_plugin_file(self, name, template=None)
```

Create a new non-private identifier-named .py file exclusively and return its Path. Use the default system template unless template text is supplied. Existing files, invalid names and write/encoding errors raise ProjectError. The new file is not loaded automatically.

Source: `simworld/editor/project.py:246`.

#### ProjectManager.new_scene_world

```python-signature
ProjectManager.new_scene_world(self, store, w, h, seed=1)
```

Load project schemas, construct a built-in-module land world with dimensions w/h and seed, then load project plugins and prefabs; return the new World. This executes plugin Python and publishes global schema registrations. Later failures do not form a project-wide rollback transaction.

Source: `simworld/editor/project.py:262`.

#### ProjectManager.load_scene

```python-signature
ProjectManager.load_scene(self, name_or_path, store)
```

Load project schemas, resolve a scene name or path, restore the scene with project plugin directories, load nonconflicting project prefabs and remember plugin mtimes. Return (world, editor_metadata). SceneError, SchemaError, ProjectError or plugin failures can propagate; plugin code may execute.

Source: `simworld/editor/project.py:270`.

#### ProjectManager.save_scene

```python-signature
ProjectManager.save_scene(self, world, name, store, *, layers='embedded', editor=None)
```

Commit the scene, embedded/NPZ layers, owned schema updates and first main_scene metadata through the root-locked recovery journal; return the scene Path. Loading recovers any interrupted transaction before exposing the files. Failures propagate; only a completed commit publishes the new in-memory project metadata. This manager does not own an EditorSession's clean-history token. See the [save protocol](../../plans/editor-v2/save-protocol.md).

Source: `simworld/editor/project.py:282`.

## simworld.editor.scenes

Source: `simworld/editor/scenes.py`.

Versioned scene envelopes around engine saves and editor-only metadata.

Public constants and aliases:

- `SCENE_FORMAT = 'simworld-scene'`
- `SCENE_VERSION = 1`
- `SCENE_SUFFIX = '.scene.json'`
- `MIGRATIONS = {}`

### new_world

```python-signature
new_world(width=64, height=64, *, seed=0, builtin=True, terrain=True)
```

Source location: `simworld/editor/scenes.py:36`.

### scene_to_dict

```python-signature
scene_to_dict(world, schemas=None, *, name='', editor=None)
```

Source location: `simworld/editor/scenes.py:44`.

### migrate_scene

```python-signature
migrate_scene(data)
```

Source location: `simworld/editor/scenes.py:61`.

### scene_from_dict

```python-signature
scene_from_dict(data, schemas=None, *, plugins=(), base=None)
```

Load schema/plugin definitions before world data; base is a scene folder.

Source location: `simworld/editor/scenes.py:96`.

### load_scene

```python-signature
load_scene(path, schemas=None, *, plugins=())
```

Source location: `simworld/editor/scenes.py:135`.

### save_scene

```python-signature
save_scene(world, path, schemas=None, *, name=None, editor=None, layers='embedded', project=None)
```

Source location: `simworld/editor/scenes.py:186`.

### RecentFiles

```python-signature
RecentFiles(path=None, limit=10)
```

Best-effort user configuration, independent of scene/world operations.

Source location: `simworld/editor/scenes.py:253`.

Public instance attributes discovered in source assignments: `path`, `limit`, `paths`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### RecentFiles.default_path

```python-signature
RecentFiles.default_path()
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/scenes.py:264`.

#### RecentFiles.load

```python-signature
RecentFiles.load(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/scenes.py:272`.

#### RecentFiles.add

```python-signature
RecentFiles.add(self, path)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/scenes.py:299`.

#### RecentFiles.remove

```python-signature
RecentFiles.remove(self, path)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/scenes.py:305`.

#### RecentFiles.existing

```python-signature
RecentFiles.existing(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/scenes.py:310`.

## simworld.editor.schema

Source: `simworld/editor/schema.py`.

Validated data-only descriptions of user components; no code is evaluated.

Public constants and aliases:

- `SCHEMA_FORMAT = 'simworld-component'`
- `SCHEMA_FORMAT_VERSION = 1`
- `SCHEMA_MODULE = 'simworld_user_components'`
- `FIELD_TYPES = ('float', 'int', 'bool', 'str', 'vec2', 'color', 'entity', 'choice')`

### FieldSchema

```python-signature
FieldSchema(name: 'str', type: 'str' = 'float', default: 'object' = None, min: 'float | None' = None, max: 'float | None' = None, tooltip: 'str' = '', choices: 'list' = <factory>) -> None
```

Source location: `simworld/editor/schema.py:35`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `type` | `str` | `'float'` |
| `default` | `object` | `None` |
| `min` | `float \| None` | `None` |
| `max` | `float \| None` | `None` |
| `tooltip` | `str` | `''` |
| `choices` | `list` | `factory=list` |

#### FieldSchema.info

```python-signature
FieldSchema.info(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:77`.

#### FieldSchema.to_dict

```python-signature
FieldSchema.to_dict(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:84`.

#### FieldSchema.from_dict

```python-signature
FieldSchema.from_dict(data)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:88`.

### ComponentSchema

```python-signature
ComponentSchema(name: 'str', fields: 'list[FieldSchema]' = <factory>, category: 'str' = 'user', doc: 'str' = '', version: 'int' = 1) -> None
```

Source location: `simworld/editor/schema.py:98`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `fields` | `list[FieldSchema]` | `factory=list` |
| `category` | `str` | `'user'` |
| `doc` | `str` | `''` |
| `version` | `int` | `1` |

#### ComponentSchema.field

```python-signature
ComponentSchema.field(self, name)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:118`.

#### ComponentSchema.to_dict

```python-signature
ComponentSchema.to_dict(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:124`.

#### ComponentSchema.from_dict

```python-signature
ComponentSchema.from_dict(data)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:130`.

#### ComponentSchema.to_json

```python-signature
ComponentSchema.to_json(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:141`.

#### ComponentSchema.from_json

```python-signature
ComponentSchema.from_json(text)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:145`.

#### ComponentSchema.same_definition

```python-signature
ComponentSchema.same_definition(self, other)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/schema.py:151`.

#### ComponentSchema.build_class

```python-signature
ComponentSchema.build_class(self)
```

Build a real slotted dataclass without publishing it in the registry.

Source: `simworld/editor/schema.py:159`.

### SchemaStore

```python-signature
SchemaStore()
```

Own schema descriptions; generated classes remain process-global.

Source location: `simworld/editor/schema.py:172`.

Public instance attributes discovered in source assignments: `schemas`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SchemaStore.check_name_free

```python-signature
SchemaStore.check_name_free(self, name)
```

Allow absent names and names owned by generated user schemas; raise SchemaError if a registered component with that name belongs to Python code. Return None. This is an ownership check rather than identifier validation.

Source: `simworld/editor/schema.py:178`.

#### SchemaStore.register

```python-signature
SchemaStore.register(self, schema)
```

Validate and copy a ComponentSchema or schema dictionary, build a slotted dataclass, publish its ComponentInfo globally and store the description; return the stored schema. Preserve its supplied schema version. Does not migrate existing world instances; use the session schema command for live editing.

Source: `simworld/editor/schema.py:193`.

#### SchemaStore.define

```python-signature
SchemaStore.define(self, schema)
```

Validate and publish a schema like register(), but retain the old version for an identical definition or increment it for a changed existing definition. Return the stored copied schema. Does not migrate existing instances; use DefineComponentSchema or EditorSession.define_schema for that.

Source: `simworld/editor/schema.py:199`.

#### SchemaStore.remove

```python-signature
SchemaStore.remove(self, name)
```

Remove a known user schema and its global component registration, returning the removed schema. Raise SchemaError for unknown or Python-owned names. Does not itself remove component instances from worlds; the undoable RemoveComponentSchema command coordinates that operation.

Source: `simworld/editor/schema.py:205`.

#### SchemaStore.to_list

```python-signature
SchemaStore.to_list(self)
```

Return JSON-compatible schema dictionaries sorted by component name. Each dictionary includes format/version metadata and detached field descriptions.

Source: `simworld/editor/schema.py:213`.

#### SchemaStore.load_list

```python-signature
SchemaStore.load_list(self, items)
```

Validate and prepare an entire list before publishing its schemas and generated component classes; return self. Reject nonlists, duplicate names, invalid schemas and Python-owned name conflicts with SchemaError. Existing unrelated schemas remain; this is not a replacement of the whole store.

Source: `simworld/editor/schema.py:216`.

#### SchemaStore.load_dir

```python-signature
SchemaStore.load_dir(self, folder)
```

Read sorted direct *.json files from folder and delegate the batch to load_list(); return self. JSON/read failures are wrapped in SchemaError. An absent folder yields an empty load through globbing; no source code is evaluated.

Source: `simworld/editor/schema.py:228`.

#### SchemaStore.save_dir

```python-signature
SchemaStore.save_dir(self, folder)
```

Create folder, write each current schema as UTF-8 JSON, then remove obsolete JSON files only when their schema-format and name identify them as owned schema files. Return None. Unrelated or malformed JSON files are retained. Filesystem failures propagate; the directory update is not a staged atomic batch.

Source: `simworld/editor/schema.py:235`.

### DefineComponentSchema

```python-signature
DefineComponentSchema(store, schema)
```

Bases: `_SchemaCommand`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/schema.py:282`.

Public instance attributes discovered in source assignments: `store`, `schema`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### DefineComponentSchema.do

```python-signature
DefineComponentSchema.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/schema.py:289`.

### RemoveComponentSchema

```python-signature
RemoveComponentSchema(store, name)
```

Bases: `_SchemaCommand`. Inherited interfaces are documented with their defining base.

Source location: `simworld/editor/schema.py:301`.

Public instance attributes discovered in source assignments: `store`, `name`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### RemoveComponentSchema.do

```python-signature
RemoveComponentSchema.do(self, world)
```

Apply this command through the command stack so history and validation are coordinated.

Source: `simworld/editor/schema.py:307`.

## simworld.editor.session

Source: `simworld/editor/session.py`.

Headless editor ownership, command history and change notifications.

Public constants and aliases:

- `EDIT = 'edit'`
- `PLAY = 'play'`
- `PAUSED = 'paused'`
- `SPEEDS = (0.25, 0.5, 1, 2, 4, 8)`
- `STEPS_PER_SECOND = 30.0`
- `MAX_STEPS_PER_ADVANCE = 20`
- `TOOLS = ('select', 'paint', 'spawn')`

### EditorSession

```python-signature
EditorSession(world=None, *, schemas=None, history_limit=200, recent=None, project=None, viewport_size=(640, 480))
```

Own an editable world; all mutations go through validated commands.

Editing, scene/project I/O and reversible play share one session lifecycle.
Subscribe to topic strings to refresh a view after a command or restoration.

Source location: `simworld/editor/session.py:36`.

Public instance attributes include `schemas`, `world`, `history`, `log`, `viewport`, `recent`, `project`, `scene_path`, `scene_name`, `document_id`, `recovery_origin`, `mode`, `speed`, `selection`, `active_layer`, `brush`, `tool`, `active_prefab`, `layers_mode`, `save_outcome` and `last_successful_save`. The last successful save is `None` or a receipt containing a Path under `path` and aware UTC datetime under `saved_at`. Only a successful manual save changes it; adoption resets it. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### EditorSession.subscribe

```python-signature
EditorSession.subscribe(self, fn)
```

Register a callable receiving session topic strings such as world, selection, scene, save or mode, and return a callable that unsubscribes it. Noncallables raise TypeError; notifications are synchronous. Subscriber exceptions are logged and isolated after committed model operations so a view failure cannot misreport a successful adoption as failed.

Source: `simworld/editor/session.py:74`.

#### EditorSession.dirty

Property (read access).

Return whether the command-history token differs from the saved clean point or a nonhistory change has set the miscellaneous dirty flag. This property is not a general detector for arbitrary direct mutations of world objects.

Source: `simworld/editor/session.py:88`.

#### EditorSession.title

Property (read access).

Return the scene name, followed by an asterisk when dirty and the project name when a project is open. Reading the property does not change session state.

Source: `simworld/editor/session.py:92`.

#### EditorSession.restore_recovery

```python-signature
EditorSession.restore_recovery(self, store, document_id, *, allow_plugins=False)
```

Validate the store's current capture and prepare an isolated candidate before
adoption. Success replaces the document, clears history and marks recovered data
dirty; manual files are not overwritten. Missing/corrupt data or rejected code
prerequisites preserve the live world, mode, history and registrations. Trusted
Python prerequisites require `allow_plugins=True` and exact captured file hashes
and directory contents. This headless method does not prompt; the GUI supplies
explicit consent and unsaved/draft decisions. External Python effects cannot be
rolled back. See the [recovery contract](../../plans/editor-v2/recovery-format.md).

#### EditorSession.save_feedback

Property (read access). Describe the latest save attempt together with clean or
dirty state. The independent `last_successful_save` receipt remains available
after canceled/failed attempts and is not updated by recovery captures.

#### EditorSession.report_save

```python-signature
EditorSession.report_save(self, state, message, path=None)
```

Publish transient save-attempt feedback and a `save` topic. This does not commit
files, alter source identity, update the successful-save receipt or mark the
document clean. Application code normally calls `save_scene` for actual saving.

#### EditorSession.select

```python-signature
EditorSession.select(self, entities, additive=False)
```

Preserve ordered input, sort sets, ignore dead ids, and select once.

An explicitly reselected entity becomes primary during additive selection.
Repeated ids in one request retain their first occurrence.

Source: `simworld/editor/session.py:110`.

#### EditorSession.toggle_select

```python-signature
EditorSession.toggle_select(self, entity)
```

Remove an already selected entity, or add a live unselected entity as the primary selection, then return a fresh selection list. Dead entities are ignored by the underlying selection operation; this does not require Edit mode.

Source: `simworld/editor/session.py:131`.

#### EditorSession.clear_selection

```python-signature
EditorSession.clear_selection(self)
```

Clear the ordered selection and return an empty list, emitting selection only when the selection actually changes. This does not edit simulation data or require Edit mode.

Source: `simworld/editor/session.py:136`.

#### EditorSession.primary

Property (read access).

Return the last entity in the ordered selection, or None for an empty selection. The value is an entity id rather than a component or hierarchy node.

Source: `simworld/editor/session.py:140`.

#### EditorSession.execute

```python-signature
EditorSession.execute(self, cmd)
```

Execute an editor command through the history stack in Edit mode and return the command object. Successful execution invalidates existing path caches, prunes dead selected ids and emits world; mode, command or subscriber failures propagate.

Source: `simworld/editor/session.py:143`.

#### EditorSession.run

```python-signature
EditorSession.run(self, cmd)
```

Execute an editor command and return its command object, but catch SimWorldError failures, append an error to the session log and return None. Other exception types propagate; this wrapper does not provide a general rollback beyond the command itself.

Source: `simworld/editor/session.py:149`.

#### EditorSession.transaction

```python-signature
EditorSession.transaction(self, label)
```

Return a context manager yielding the session and grouping its commands into one undo entry in Edit mode. On an exception the history stack undoes commands in that transaction scope, and world-change refresh runs after either commit or rollback.

Source: `simworld/editor/session.py:157`.

#### EditorSession.undo

```python-signature
EditorSession.undo(self)
```

Undo the newest history entry in Edit mode and return its label, or None when there is no entry to undo. A successful undo refreshes world and selection state and records an informational log message; history failures propagate.

Source: `simworld/editor/session.py:166`.

#### EditorSession.redo

```python-signature
EditorSession.redo(self)
```

Redo the newest undone entry in Edit mode and return its label, or None when there is no entry to redo. A successful redo refreshes world and selection state and logs the label; history failures propagate.

Source: `simworld/editor/session.py:175`.

#### EditorSession.create_entity

```python-signature
EditorSession.create_entity(self, components=(), name=None, position=None, *, select=True)
```

Create one undoable entity in Edit mode and return its id, optionally making it the selection. A missing Position is added at the current clamped viewport center or the supplied position; a supplied position also overrides an existing Position, while other component templates are copied by the command.

Source: `simworld/editor/session.py:195`.

#### EditorSession.delete_entities

```python-signature
EditorSession.delete_entities(self, entities=None, *, recursive=True)
```

Delete the supplied live ids, or the current selection, as one Edit-mode transaction and return every id removed from the world. Recursive deletion includes descendants by default; with recursive=False, direct children are reparented to the deleted entity's parent, and invalid ids or command failures abort the transaction.

Source: `simworld/editor/session.py:223`.

#### EditorSession.duplicate_entities

```python-signature
EditorSession.duplicate_entities(self, entities=None, offset=(1, 1))
```

Duplicate the supplied live ids, or the selection, in one Edit-mode transaction, apply the offset to copied Positions and return the new ids. Copies receive independent component data and deterministic unique names, become the selection, and do not recursively duplicate an entire descendant branch.

Source: `simworld/editor/session.py:234`.

#### EditorSession.rename_entity

```python-signature
EditorSession.rename_entity(self, entity, name)
```

Execute an undoable RenameEntity command in Edit mode and return that command. Names must remain world-unique strings, while None removes a name; repeated compatible rename edits may merge into one undo entry.

Source: `simworld/editor/session.py:245`.

#### EditorSession.reparent_entity

```python-signature
EditorSession.reparent_entity(self, entity, parent=None)
```

Execute an undoable Parent-component edit in Edit mode and return the command. A live parent id assigns a parent, None or zero removes the relationship, and stale references or a hierarchy cycle are rejected.

Source: `simworld/editor/session.py:249`.

#### EditorSession.set_field

```python-signature
EditorSession.set_field(self, entity, component, field, value, *, clamp=False)
```

Validate and execute an undoable edit of one reflected component field in Edit
mode, returning the `SetField` command. Values are already parsed Python data;
`clamp=True` permits bound clamping. Changed `Brain.kind` or `Brain.params`
invalidate its policy cache; history preserves detached policy state for
undo/redo. Unrelated edits and equal configuration preserve valid caches.

Source: `simworld/editor/session.py:263`.

#### EditorSession.add_component

```python-signature
EditorSession.add_component(self, entity, component, values=None)
```

Attach an independently copied component template through an undoable Edit-mode command and return it. Registered names or classes accept an optional values mapping, while instances must be passed without values; an already present component is rejected rather than replaced.

Source: `simworld/editor/session.py:257`.

#### EditorSession.remove_component

```python-signature
EditorSession.remove_component(self, entity, component)
```

Remove one existing registered component through an undoable Edit-mode command and return it. A missing component or stale entity raises; undo restores the original component object and its store position.

Source: `simworld/editor/session.py:261`.

#### EditorSession.define_prefab_from_selection

```python-signature
EditorSession.define_prefab_from_selection(self, name)
```

Capture the primary selected entity as an undoable named prefab definition in Edit mode and return the command. It serializes component fields while omitting Parent; no selection or unsupported serialized values raise, and an existing prefab name is replaced with undo support.

Source: `simworld/editor/session.py:265`.

#### EditorSession.spawn_prefab

```python-signature
EditorSession.spawn_prefab(self, prefab, position=None, overrides=None, name=None, *, select=True)
```

Instantiate an undoable prefab in Edit mode and return its entity id, optionally selecting it. Position defaults to the viewport center or the supplied coordinate, component overrides are applied before creation, and an unknown prefab or invalid override raises.

Source: `simworld/editor/session.py:271`.

#### EditorSession.delete_prefab

```python-signature
EditorSession.delete_prefab(self, name)
```

Delete an existing world-owned prefab through an undoable Edit-mode command and return it. An unknown name raises; already spawned entities are not changed.

Source: `simworld/editor/session.py:279`.

#### EditorSession.set_setting

```python-signature
EditorSession.set_setting(self, name, value)
```

Execute an undoable supported world-setting edit in Edit mode and return the command. Dimensions are fixed; supported seed, dt and cell_size changes also synchronize RNG or spatial services, and unsupported names or invalid values raise ValidationError.

Source: `simworld/editor/session.py:283`.

#### EditorSession.set_module_enabled

```python-signature
EditorSession.set_module_enabled(self, name, enabled)
```

Execute an undoable enablement change for a loaded module in Edit mode and return the command. The name must already exist in world.modules; data and registrations remain while owned execution is gated.

Source: `simworld/editor/session.py:287`.

#### EditorSession.set_system_enabled

```python-signature
EditorSession.set_system_enabled(self, name, enabled)
```

Execute an undoable system enablement change in Edit mode and return the command. Unknown system names or invalid boolean values raise rather than creating a registration.

Source: `simworld/editor/session.py:291`.

#### EditorSession.set_system_order

```python-signature
EditorSession.set_system_order(self, name, order)
```

Execute an undoable finite numeric order change for an existing system in Edit mode and return the command. It invalidates scheduler ordering so the next ordered pass uses the new priority; repeated compatible edits can merge.

Source: `simworld/editor/session.py:295`.

#### EditorSession.define_terrain

```python-signature
EditorSession.define_terrain(self, name, id, move_cost=1.0, passable=True, color=(128, 128, 128), **props)
```

Define or redefine terrain metadata through an undoable Edit-mode command and return it, ensuring that a terrain layer exists. Registry name/id, color, cost and passability rules still apply; undo also removes a plane created solely by this definition.

Source: `simworld/editor/session.py:299`.

#### EditorSession.edit_terrain

```python-signature
EditorSession.edit_terrain(self, name, **changes)
```

Edit an existing terrain's move_cost, passable, color or props through an undoable Edit-mode command and return it. Properties merge with existing props, while unsupported keys, unknown names or invalid values raise; changing name or id is not supported here.

Source: `simworld/editor/session.py:303`.

#### EditorSession.set_tool

```python-signature
EditorSession.set_tool(self, tool)
```

Choose select, paint or spawn, finish any pending stroke/drag, seal history merging and emit tool; return None. Unknown tool names raise ValidationError; selecting a tool is allowed during playback, although mutating tool gestures remain Edit-only.

Source: `simworld/editor/session.py:307`.

#### EditorSession.set_active_prefab

```python-signature
EditorSession.set_active_prefab(self, name)
```

Validate an existing registered prefab, finish a pointer gesture, select that
template and switch to the existing spawn tool. This changes tool preferences;
it allocates no entity and adds no history entry. Unknown names fail before
changing the current template. Source: [session.py](../../simworld/editor/session.py).

#### EditorSession.set_active_layer

```python-signature
EditorSession.set_active_layer(self, layer, value=None)
```

Select an existing layer for painting, optionally update the brush value and switch to the paint tool, returning None. It finishes any previous stroke and rejects unknown layers; this changes tool state rather than layer data.

Source: `simworld/editor/session.py:317`.

#### EditorSession.set_active_terrain

```python-signature
EditorSession.set_active_terrain(self, name)
```

Select a defined terrain id as the brush value, set brush mode to set and choose the terrain paint layer, returning None. A missing definition or absent terrain plane raises; this does not allocate or paint a plane.

Source: `simworld/editor/session.py:326`.

#### EditorSession.begin_stroke

```python-signature
EditorSession.begin_stroke(self)
```

Start a new Edit-mode brush stroke after ending the prior stroke and sealing history, returning None. The active layer must exist; subsequent PaintLayer commands share the stroke identity for undo merging.

Source: `simworld/editor/session.py:333`.

#### EditorSession.paint_at

```python-signature
EditorSession.paint_at(self, wx, wy)
```

Apply the current brush at world coordinates in Edit mode, beginning a stroke automatically if needed, and return None. The session interpolates bounded intermediate samples from the previous point to reduce gaps, then executes undoable layer edits whose validation errors propagate.

Source: `simworld/editor/session.py:343`.

#### EditorSession.end_stroke

```python-signature
EditorSession.end_stroke(self)
```

End the current brush stroke, clear its last point and seal history merging, returning None. It does not undo painted cells, require Edit mode or publish a world mutation by itself.

Source: `simworld/editor/session.py:357`.

#### EditorSession.fill_region

```python-signature
EditorSession.fill_region(self, x0, y0, x1, y1, value=None, mode=None)
```

Fill a clipped half-open integer cell rectangle on the active layer through one undoable Edit-mode command and return it. Omitted value and mode use the current brush; an absent active layer, noninteger coordinates or invalid paint data raises, while an empty clipped rectangle is a no-op.

Source: `simworld/editor/session.py:362`.

#### EditorSession.pointer_down

```python-signature
EditorSession.pointer_down(self, sx, sy, *, shift=False)
```

Handle viewport-local screen coordinates: pick/select and optionally begin a primary-entity drag, start a brush stroke, or spawn the active prefab. Return the picked or spawned id when applicable and otherwise None; selection works outside Edit mode, but paint/spawn require Edit, and missing spawn choice logs a warning.

Source: `simworld/editor/session.py:371`.

#### EditorSession.pointer_move

```python-signature
EditorSession.pointer_move(self, sx, sy)
```

Update an active pointer gesture in Edit mode, returning a drag command when executed or None for paint/no work. With no active gesture it returns immediately; paint converts screen to world coordinates and drag uses the viewport's validated command path.

Source: `simworld/editor/session.py:401`.

#### EditorSession.pointer_up

```python-signature
EditorSession.pointer_up(self)
```

End pointer activity, the current stroke and viewport drag, and seal history merging, returning None. It is safe to call without a gesture and does not require Edit mode.

Source: `simworld/editor/session.py:410`.

#### EditorSession.play

```python-signature
EditorSession.play(self)
```

Enter Play mode, capturing a WorldSnapshot and ending gestures when starting from Edit, or resuming the existing run from Paused; return None. Snapshot creation or an open history transaction can raise, and play itself does not execute a simulation step.

Source: `simworld/editor/session.py:424`.

#### EditorSession.pause

```python-signature
EditorSession.pause(self)
```

Change Play to Paused and emit mode, returning None. Calls in Edit or already Paused modes do nothing; the pre-play snapshot remains available for Stop.

Source: `simworld/editor/session.py:430`.

#### EditorSession.stop

```python-signature
EditorSession.stop(self)
```

Restore the captured pre-play world through WorldSnapshot, clear the playback accumulator and snapshot, return to Edit and refresh views, returning None. With no snapshot it does nothing; restoration follows snapshot coverage rather than promising to rewind unsupported shared resources.

Source: `simworld/editor/session.py:435`.

#### EditorSession.step_once

```python-signature
EditorSession.step_once(self)
```

Capture the pre-play snapshot when necessary, enter Paused and attempt one simulation step, returning the number completed, normally one or zero on error. Simulation exceptions are logged with a traceback and leave the session Paused; Stop remains the route back to the captured Edit world.

Source: `simworld/editor/session.py:447`.

#### EditorSession.set_speed

```python-signature
EditorSession.set_speed(self, speed)
```

Set the validated wall-clock playback multiplier to one of 0.25, 0.5, 1, 2, 4 or 8, emit mode and return None. Unsupported or nonfinite values raise ValidationError; this changes scheduling cadence rather than world.dt.

Source: `simworld/editor/session.py:454`.

#### EditorSession.advance

```python-signature
EditorSession.advance(self, seconds)
```

Validate a finite nonnegative elapsed-seconds value and, in Play mode, run accumulated steps at 30 times the speed multiplier per second, returning completed steps. Each call runs at most 20 steps and discards excess whole-step backlog while retaining the fractional remainder; non-Play calls return zero and simulation failures pause and log.

Source: `simworld/editor/session.py:478`.

#### EditorSession.editor_meta

```python-signature
EditorSession.editor_meta(self)
```

Return a dictionary describing camera position/zoom, viewport settings and overlays, brush/tool choices, active layer/prefab and layer storage mode. This is serializable editor presentation metadata, not a simulation snapshot, selection record or undo history.

Source: `simworld/editor/session.py:491`.

#### EditorSession.new_scene

```python-signature
EditorSession.new_scene(self, width=64, height=64, *, seed=0)
```

Stop playback, create a new scene world with the requested dimensions/seed and any current project definitions, adopt it and return that world. This resets selection, history, schemas and dirty state without prompting about unsaved changes; it cannot run inside a history transaction.

Source: `simworld/editor/session.py:576`.

#### EditorSession.open_scene

```python-signature
EditorSession.open_scene(self, path)
```

Prepare and validate a detached scene before adopting it, reset editor/history state on success, update recent files and return the loaded world. Invalid input preserves the current world, Preview/Paused mode, Stop snapshot, history and all four registration maps. Project-local scenes use that project's loading path; outside scenes detach it. Supported file/metadata failures are logged and raised as SceneError; callers provide unsaved-change confirmation. Trusted plugin code may execute during preparation; external effects are outside rollback.

Source: `simworld/editor/session.py:592`.

#### EditorSession.save_scene

```python-signature
EditorSession.save_scene(self, path=None, *, layers=None)
```

Save in Edit mode to the supplied resolved path or existing scene_path and return the saved Path, using embedded or sidecar layers. A first save needs a path and saving is forbidden inside a history transaction. Only a completed durable save updates identity/storage mode, recent files, the clean history token and last_successful_save. Successful Save As outside the project detaches project association; failures preserve it and are logged and raised as SceneError. Recovery cleanup failures do not turn a completed save into a failed save.

Source: `simworld/editor/session.py:613`.

#### EditorSession.new_project

```python-signature
EditorSession.new_project(self, folder, name=None)
```

Stop playback, create a project folder structure, create its initial untitled 64 by 64 world, adopt it and return the ProjectManager. This clears current scene/history state without an unsaved-change prompt, is forbidden inside a history transaction and may raise project or filesystem errors.

Source: `simworld/editor/session.py:649`.

#### EditorSession.open_project

```python-signature
EditorSession.open_project(self, folder)
```

Prepare a detached project and its configured main scene or a new default world, adopt only after complete validation, and return its ProjectManager. It clears scene/history state on success. Supported failures preserve the current world, mode, Stop snapshot, history and all four registry maps and are logged. The caller supplies unsaved-change confirmation and the trusted-project decision; external Python effects are outside rollback.

Source: `simworld/editor/session.py:659`.

#### EditorSession.save_prefab_to_project

```python-signature
EditorSession.save_prefab_to_project(self, name)
```

Persist an existing world prefab through the current project in Edit mode and return its file Path, logging success and emitting world. Missing project or prefab raises; this writes a reusable prefab file rather than saving or marking the current scene clean.

Source: `simworld/editor/session.py:682`.

#### EditorSession.define_schema

```python-signature
EditorSession.define_schema(self, schema)
```

Execute an undoable data-component schema definition or migration in Edit mode and return the command. Migration retains shared field values that satisfy the new schema and uses defaults for invalid or added fields; schema/name/field validation failures raise before publishing the migration.

Source: `simworld/editor/session.py:695`.

#### EditorSession.remove_schema

```python-signature
EditorSession.remove_schema(self, name)
```

Unregister an existing data-component schema and remove its component instances from the current world through an undoable Edit-mode command, returning that command. Undo restores the prior schema, metadata and instances; unknown schemas or conflicts with Python-owned definitions raise.

Source: `simworld/editor/session.py:699`.

#### EditorSession.reload_plugin

```python-signature
EditorSession.reload_plugin(self, name)
```

Reload a named plugin in Edit mode and return the engine's successful reload result, or log any reload exception and return None. It finishes gestures, forbids history transactions and clears incompatible undo history when component classes change; success marks the scene dirty and refreshes world state.

Source: `simworld/editor/session.py:703`.

#### EditorSession.reload_changed_plugins

```python-signature
EditorSession.reload_changed_plugins(self)
```

Detect and reload changed plugins in the open project during Edit mode, returning only names whose reload succeeded. Without a project it returns an empty list, individual reload failures are logged by reload_plugin, and an open history transaction is rejected.

Source: `simworld/editor/session.py:722`.

## simworld.editor.state

Source: `simworld/editor/state.py`.

Detached state descriptions for exact editor undo and play verification.

### store_order

```python-signature
store_order(world) -> 'dict[str, list[int]]'
```

Copy entity iteration order for every populated component store.

Empty stores are omitted: queries create them, removal retains them and play
restoration clears extra stores. Their presence has no execution order.

Source location: `simworld/editor/state.py:17`.

### world_fingerprint

```python-signature
world_fingerprint(world) -> 'dict'
```

Describe world data independently of dictionary/store iteration order.

Store order is compared separately. Derived spatial/path caches, queues,
profiling counters and executable definitions are outside this description.
Brain.policy is excluded through its dataclass serialize=False metadata.

Source location: `simworld/editor/state.py:70`.

### WorldSnapshot

```python-signature
WorldSnapshot(stores: 'dict', alloc: 'dict', names: 'dict', entity_names: 'dict', prefabs: 'dict', layers: 'dict', terrains: 'dict', settings: 'dict', resources: 'dict', shared_resources: 'set', rng: 'object', rng_state: 'dict', module_enabled: 'dict', system_enabled: 'dict', applied: 'object', rejected: 'object', runtime_resources: 'dict') -> None
```

Detached play state, retaining code and uncopyable resources by reference.

shared_resources names the resource values which could not be copied. Their
internal mutations cannot be rewound. Cached Brain.policy is deeply copied with
its configuration stamp and private runtime state. An uncopyable policy rejects
snapshot capture before Preview begins; a custom `__deepcopy__` must detach
mutable state.
The original RNG is retained so live code keeps its references; rng_state
is the detached state restored into that generator on every rewind.

Source location: `simworld/editor/state.py:118`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `stores` | `dict` | `required` |
| `alloc` | `dict` | `required` |
| `names` | `dict` | `required` |
| `entity_names` | `dict` | `required` |
| `prefabs` | `dict` | `required` |
| `layers` | `dict` | `required` |
| `terrains` | `dict` | `required` |
| `settings` | `dict` | `required` |
| `resources` | `dict` | `required` |
| `shared_resources` | `set` | `required` |
| `rng` | `object` | `required` |
| `rng_state` | `dict` | `required` |
| `module_enabled` | `dict` | `required` |
| `system_enabled` | `dict` | `required` |
| `applied` | `object` | `required` |
| `rejected` | `object` | `required` |
| `runtime_resources` | `dict` | `required` |

#### WorldSnapshot.capture

```python-signature
WorldSnapshot.capture(world)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/state.py:146`.

#### WorldSnapshot.restore

```python-signature
WorldSnapshot.restore(self, world)
```

Rewind data in the existing world; code/profiling remain live.

Captured layer objects are restored even if play replaced their names.
Compatible current arrays stay in place. Restore is repeatable.

Source: `simworld/editor/state.py:172`.

## simworld.editor.viewport

Source: `simworld/editor/viewport.py`.

Camera math and headless viewport tools; screen and world axes point down.

Public constants and aliases:

- `MIN_ZOOM = 0.05`
- `MAX_ZOOM = 400.0`

### ramp_lut

```python-signature
ramp_lut(name, n=256)
```

Return an independent RGB lookup table interpolated through ramp anchors.

Source location: `simworld/editor/viewport.py:29`.

### Camera

```python-signature
Camera(cx: 'float', cy: 'float', zoom: 'float' = 8.0, width: 'int' = 640, height: 'int' = 480) -> None
```

View centre in world units, zoom in pixels per unit, size in pixels.

Source location: `simworld/editor/viewport.py:46`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `cx` | `float` | `required` |
| `cy` | `float` | `required` |
| `zoom` | `float` | `8.0` |
| `width` | `int` | `640` |
| `height` | `int` | `480` |

#### Camera.world_to_screen

```python-signature
Camera.world_to_screen(self, x, y)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/viewport.py:61`.

#### Camera.screen_to_world

```python-signature
Camera.screen_to_world(self, sx, sy)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/viewport.py:64`.

#### Camera.set_zoom

```python-signature
Camera.set_zoom(self, zoom)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/viewport.py:67`.

#### Camera.resize

```python-signature
Camera.resize(self, width, height)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/viewport.py:70`.

#### Camera.pan

```python-signature
Camera.pan(self, dx_px, dy_px)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/viewport.py:75`.

#### Camera.zoom_at

```python-signature
Camera.zoom_at(self, sx, sy, factor)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/viewport.py:79`.

#### Camera.fit

```python-signature
Camera.fit(self, width, height, margin=0.95)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/viewport.py:86`.

#### Camera.visible_rect

```python-signature
Camera.visible_rect(self)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/editor/viewport.py:93`.

### Overlay

```python-signature
Overlay(layer: 'str', ramp: 'str' = 'viridis', opacity: 'float' = 0.65, vmin: 'float | None' = None, vmax: 'float | None' = None, visible: 'bool' = True) -> None
```

Source location: `simworld/editor/viewport.py:98`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `layer` | `str` | `required` |
| `ramp` | `str` | `'viridis'` |
| `opacity` | `float` | `0.65` |
| `vmin` | `float \| None` | `None` |
| `vmax` | `float \| None` | `None` |
| `visible` | `bool` | `True` |

### ViewportSettings

```python-signature
ViewportSettings(show_terrain: 'bool' = True, show_entities: 'bool' = True, show_grid: 'bool' = True, grid_min_px: 'float' = 12.0, overlays: 'dict[str, Overlay]' = <factory>, entity_min_px: 'int' = 2, entity_max_px: 'int' = 12, background: 'tuple' = (24, 24, 28), selection_color: 'tuple' = (255, 220, 0)) -> None
```

Source location: `simworld/editor/viewport.py:116`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `show_terrain` | `bool` | `True` |
| `show_entities` | `bool` | `True` |
| `show_grid` | `bool` | `True` |
| `grid_min_px` | `float` | `12.0` |
| `overlays` | `dict[str, Overlay]` | `factory=dict` |
| `entity_min_px` | `int` | `2` |
| `entity_max_px` | `int` | `12` |
| `background` | `tuple` | `(24, 24, 28)` |
| `selection_color` | `tuple` | `(255, 220, 0)` |

### Viewport

```python-signature
Viewport(width=640, height=480)
```

Convert input into picks and commands; callers own command history.

Source location: `simworld/editor/viewport.py:135`.

Public instance attributes discovered in source assignments: `camera`, `settings`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### Viewport.resize

```python-signature
Viewport.resize(self, width, height)
```

Set camera pixel dimensions; return None. Dimensions must be nonnegative integers, including zero for a temporarily empty viewport; invalid dimensions raise ValueError.

Source: `simworld/editor/viewport.py:143`.

#### Viewport.cell_at

```python-signature
Viewport.cell_at(self, world, sx, sy)
```

Convert a viewport-local screen point to a floored (x, y) cell tuple. Return None when the point lies outside either the viewport pixel bounds or the world's bounds. Does not mutate simulation data.

Source: `simworld/editor/viewport.py:146`.

#### Viewport.entity_radius_px

```python-signature
Viewport.entity_radius_px(self, world, entity)
```

Calculate an entity marker radius from Appearance.size and camera zoom, clamped to configured minimum/maximum pixel radii. Use size 1 when Appearance is absent; return the pixel radius without changing the entity.

Source: `simworld/editor/viewport.py:152`.

#### Viewport.pick

```python-signature
Viewport.pick(self, world, sx, sy, tolerance_px=4.0)
```

Synchronize the world's spatial index and return the closest Position entity whose drawn radius plus tolerance covers the screen point; equal distances favor the lower entity handle. Return None when entities are hidden, the point is outside the viewport or there are no hits. Active picking requires a finite nonnegative tolerance, otherwise ValueError.

Source: `simworld/editor/viewport.py:157`.

#### Viewport.pick_rect

```python-signature
Viewport.pick_rect(self, world, sx0, sy0, sx1, sy1)
```

Normalize and clip a screen rectangle to the viewport, then return sorted entity handles whose Position centers lie inside its inclusive edges. Return [] when entities are hidden or the rectangle misses the viewport. Marker-edge overlap alone does not select an entity; no world edit is performed.

Source: `simworld/editor/viewport.py:170`.

#### Viewport.begin_drag

```python-signature
Viewport.begin_drag(self, world, entity, sx, sy)
```

Clear any previous drag and remember the picked entity's world-space cursor offset; return True. Return False for a dead entity or an entity without Position. Does not move the entity or create history.

Source: `simworld/editor/viewport.py:183`.

#### Viewport.drag_command

```python-signature
Viewport.drag_command(self, world, sx, sy)
```

Return a SetFields command for the active drag's new Position, preserving the cursor offset and clamping inside world bounds. Return None with no drag, or clear/return None when the entity is dead or loses Position. The caller must execute the command through editor history; this method alone does not mutate Position.

Source: `simworld/editor/viewport.py:194`.

#### Viewport.end_drag

```python-signature
Viewport.end_drag(self)
```

Forget the active drag and return None. This does not undo moves already executed or seal command history; EditorSession.pointer_up coordinates those gesture boundaries.

Source: `simworld/editor/viewport.py:205`.

#### Viewport.render

```python-signature
Viewport.render(self, world, selection=())
```

Compose world cells once, gather to pixels, then stamp marker disks.

Source: `simworld/editor/viewport.py:257`.

## simworld.errors

Source: `simworld/errors.py`.

Engine exceptions with actionable lookup diagnostics.

### SimWorldError

```python-signature
SimWorldError(*args, **kwargs)
```

Base exception for simulation errors.

Bases: `Exception`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:33`.

### UnknownNameError

```python-signature
UnknownNameError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

A name lookup failed; list available names and likely matches.

Bases: `SimWorldError`, `LookupError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:37`.

### UnknownComponentError

```python-signature
UnknownComponentError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

Bases: `UnknownNameError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:62`.

### UnknownLayerError

```python-signature
UnknownLayerError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

Bases: `UnknownNameError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:66`.

### UnknownTerrainError

```python-signature
UnknownTerrainError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

Bases: `UnknownNameError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:70`.

### UnknownActionError

```python-signature
UnknownActionError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

Bases: `UnknownNameError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:74`.

### UnknownModuleError

```python-signature
UnknownModuleError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

Bases: `UnknownNameError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:78`.

### UnknownBrainError

```python-signature
UnknownBrainError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

Bases: `UnknownNameError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:82`.

### UnknownPrefabError

```python-signature
UnknownPrefabError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

Bases: `UnknownNameError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:86`.

### UnknownSystemError

```python-signature
UnknownSystemError(name: 'object', known: 't.Iterable[object]', kind: 'str | None' = None, hint: 'str | None' = None)
```

Bases: `UnknownNameError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:90`.

### StaleEntityError

```python-signature
StaleEntityError(*args, **kwargs)
```

An entity id is dead, stale or was never allocated.

Bases: `SimWorldError`, `LookupError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:94`.

### MissingComponentError

```python-signature
MissingComponentError(*args, **kwargs)
```

A live entity lacks the requested component.

Bases: `SimWorldError`, `LookupError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:98`.

### DuplicateNameError

```python-signature
DuplicateNameError(*args, **kwargs)
```

A name or identity is already in use.

Bases: `SimWorldError`, `ValueError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:102`.

### NotAComponentError

```python-signature
NotAComponentError(*args, **kwargs)
```

A value is not a registered component.

Bases: `SimWorldError`, `TypeError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:106`.

### OutOfBoundsError

```python-signature
OutOfBoundsError(*args, **kwargs)
```

A layer coordinate is outside the world.

Bases: `SimWorldError`, `IndexError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:110`.

### ActionError

```python-signature
ActionError(*args, **kwargs)
```

An action cannot be submitted.

Bases: `SimWorldError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:114`.

### ActionRejected

```python-signature
ActionRejected(*args, **kwargs)
```

A handler rejected an action without charging its cost.

Bases: `SimWorldError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:118`.

### ConfigError

```python-signature
ConfigError(*args, **kwargs)
```

Configuration data is invalid.

Bases: `SimWorldError`, `ValueError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:122`.

### PluginError

```python-signature
PluginError(*args, **kwargs)
```

A plugin could not be loaded or executed.

Bases: `SimWorldError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:126`.

### SerializationError

```python-signature
SerializationError(*args, **kwargs)
```

State could not be encoded or restored.

Bases: `SimWorldError`. Inherited interfaces are documented with their defining base.

Source location: `simworld/errors.py:130`.

## simworld.events

Source: `simworld/events.py`.

Event payloads, handler registration and bounded FIFO dispatch.

### Event

```python-signature
Event(name: 'str', data: 'dict[str, t.Any]')
```

A named event whose payload fields can be read as attributes.

Source location: `simworld/events.py:19`.

Public instance attributes discovered in source assignments: `name`, `data`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

### HandlerDef

```python-signature
HandlerDef(event: 'str', fn: 't.Callable[[World, Event], None]', name: 'str' = '', order: 'float' = 0, module: 'str | None' = None, seq: 'int' = 0) -> None
```

An event handler and its ordering and module metadata.

Source location: `simworld/events.py:40`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `event` | `str` | `required` |
| `fn` | `t.Callable[[World, Event], None]` | `required` |
| `name` | `str` | `''` |
| `order` | `float` | `0` |
| `module` | `str \| None` | `None` |
| `seq` | `int` | `0` |

### on

```python-signature
on(event, *, order=0, name=None)
```

Attach handler metadata and register inside an active loading context.

Source location: `simworld/events.py:51`.

### EventBus

```python-signature
EventBus(world: 'World')
```

Own a world's queued events and ordered handler registrations.

Source location: `simworld/events.py:66`.

Public instance attributes discovered in source assignments: `queue`, `handlers`, `dispatched`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### EventBus.add_handler

```python-signature
EventBus.add_handler(self, hd: 'HandlerDef') -> 'None'
```

Store a world-owned copy, ordered by priority and registration sequence.

Source: `simworld/events.py:76`.

#### EventBus.has_handlers

```python-signature
EventBus.has_handlers(self, name: 'str') -> 'bool'
```

Report whether a specific or wildcard registration matches the name.

Source: `simworld/events.py:87`.

#### EventBus.emit

```python-signature
EventBus.emit(self, name: 'str', **data) -> 'None'
```

Queue an event without invoking handlers, even if no handler matches.

Source: `simworld/events.py:91`.

#### EventBus.dispatch

```python-signature
EventBus.dispatch(self, max_events=100000) -> 'int'
```

Drain queued events, including handler emissions, within an event budget.

Source: `simworld/events.py:95`.

## simworld.layers

Source: `simworld/layers.py`.

Typed grid storage and metadata for world layers and fields.

### Layer

```python-signature
Layer(name, width, height, dtype=<class 'float'>, default=0, *, shape=(), min=None, max=None, decay=0.0, diffusion=0.0, color=None, tooltip='', kind='layer', props=None)
```

Allocate a grid indexed by row, column and optional cell dimensions.

Source location: `simworld/layers.py:18`.

Public instance attributes discovered in source assignments: `name`, `width`, `height`, `dtype`, `default`, `shape`, `min`, `max`, `decay_rate`, `diffusion_rate`, `color`, `tooltip`, `kind`, `props`, `data`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### Layer.is_float

Property (read access).

Whether this layer stores real floating-point values.

Source: `simworld/layers.py:43`.

#### Layer.in_bounds

```python-signature
Layer.in_bounds(self, x, y) -> 'bool'
```

Whether a world position lies within this grid's half-open bounds.

Source: `simworld/layers.py:47`.

#### Layer.get

```python-signature
Layer.get(self, x, y=None, *, default=<sentinel>)
```

Read the cell containing (x, y), or an explicit fallback outside it.

Source: `simworld/layers.py:68`.

#### Layer.set

```python-signature
Layer.set(self, x, y, value=<sentinel>) -> 'None'
```

Write a cell using world coordinates; clamp only bounded float layers.

Source: `simworld/layers.py:76`.

#### Layer.add

```python-signature
Layer.add(self, x, y, amount=<sentinel>) -> 'float'
```

Add to a scalar cell and return its signed change after storage/clamping.

Source: `simworld/layers.py:102`.

#### Layer.take

```python-signature
Layer.take(self, x, y, amount=<sentinel>) -> 'float'
```

Remove up to amount above min (or zero), returning the actual removal.

Source: `simworld/layers.py:109`.

#### Layer.fill

```python-signature
Layer.fill(self, value) -> 'None'
```

Fill all cells in place, then enforce any float-layer limits.

Source: `simworld/layers.py:123`.

#### Layer.clamp

```python-signature
Layer.clamp(self) -> 'None'
```

Clamp float-layer data in place when at least one bound is configured.

Source: `simworld/layers.py:128`.

#### Layer.diffuse

```python-signature
Layer.diffuse(self, rate, mask=None) -> 'None'
```

Exchange mass between adjacent float cells without crossing grid/mask edges.

Source: `simworld/layers.py:133`.

#### Layer.decay

```python-signature
Layer.decay(self, rate=None, dt=1.0) -> 'None'
```

Apply exponential decay to float data using the supplied or stored rate.

Source: `simworld/layers.py:160`.

#### Layer.total

```python-signature
Layer.total(self) -> 'float'
```

Return the sum over every grid and cell dimension.

Source: `simworld/layers.py:170`.

#### Layer.mean

```python-signature
Layer.mean(self) -> 'float'
```

Return the mean over every grid and cell dimension.

Source: `simworld/layers.py:174`.

#### Layer.sample

```python-signature
Layer.sample(self, x, y)
```

Bilinearly sample cell-centered values, extending the nearest grid edge.

Source: `simworld/layers.py:178`.

#### Layer.gradient

```python-signature
Layer.gradient(self, x, y)
```

Return centered differences of samples one world unit to either side.

Source: `simworld/layers.py:192`.

#### Layer.window

```python-signature
Layer.window(self, x, y, radius=1)
```

Return a clipped square cell view and its top-left world cell indices.

Source: `simworld/layers.py:200`.

#### Layer.neighbours

```python-signature
Layer.neighbours(self, x, y, diagonal=True)
```

Yield in-bounds (x, y, value) triples in row order, excluding the center.

Source: `simworld/layers.py:212`.

#### Layer.__getitem__

```python-signature
Layer.__getitem__(self, key)
```

Use raw NumPy indexing in [y, x] order, without coordinate conversion.

Source: `simworld/layers.py:224`.

#### Layer.__setitem__

```python-signature
Layer.__setitem__(self, key, value) -> 'None'
```

Assign with NumPy indexing, bypassing layer range limits.

Source: `simworld/layers.py:228`.

### LayerStore

```python-signature
LayerStore(*args, **kwargs)
```

Keep layers in insertion order and explain missing named lookups.

Bases: `dict[str, Layer]`. Inherited interfaces are documented with their defining base.

Source location: `simworld/layers.py:233`.

## simworld.modules

Source: `simworld/modules/__init__.py`.

Extension definitions and all six built-in simulation modules.

Public re-exports:

| Import name | Defined by / value |
| --- | --- |
| `MODULES` | `simworld.registry.MODULES` |
| `FunctionModule` | `simworld.modules.base.FunctionModule` |
| `Module` | `simworld.modules.base.Module` |
| `ModuleState` | `simworld.modules.base.ModuleState` |
| `module` | `simworld.modules.base.module` |
| `register_module` | `simworld.modules.base.register_module` |
| `resolve_module` | `simworld.modules.base.resolve_module` |
| `Mover` | `simworld.modules.movement.Mover` |
| `Energy` | `simworld.modules.metabolism.Energy` |
| `Metabolism` | `simworld.modules.metabolism.Metabolism` |
| `Age` | `simworld.modules.ageing.Age` |
| `Genome` | `simworld.modules.reproduction.Genome` |
| `Reproduction` | `simworld.modules.reproduction.Reproduction` |
| `BUILTIN_MODULES` | `('terrain', 'resources', 'movement', 'metabolism', 'reproduction', 'ageing')` |

Public constants and aliases:

- `BUILTIN_MODULES = ('terrain', 'resources', 'movement', 'metabolism', 'reproduction', 'ageing')`

## simworld.modules.ageing

Source: `simworld/modules/ageing.py`.

Optional age accumulation and lifespan mortality.

### Age

```python-signature
Age(value: float = 0.0, lifespan: float = 0.0) -> None
```

Elapsed age and lifespan; zero lifespan means immortal.

Source location: `simworld/modules/ageing.py:9`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `value` | `<class 'float'>` | `0.0` |
| `lifespan` | `<class 'float'>` | `0.0` |

Field metadata (hints are not automatic runtime validation):

- `value`: min=0, max=None, tooltip='Elapsed age.', serialize=True
- `lifespan`: min=0, max=None, tooltip='Lifespan; zero means immortal.', serialize=True

### ageing

```python-signature
ageing(world)
```

Source location: `simworld/modules/ageing.py:17`.

### AgeingModule

```python-signature
AgeingModule()
```

Bases: `Module`. Inherited interfaces are documented with their defining base.

Source location: `simworld/modules/ageing.py:25`.

#### AgeingModule.setup

```python-signature
AgeingModule.setup(self, world)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/modules/ageing.py:30`.

## simworld.modules.base

Source: `simworld/modules/base.py`.

Named extension definitions and per-world module state.

Public constants and aliases:

- `MODULES = Registry: ['terrain', 'movement', 'resources', 'metabolism', 'ageing', 'reproduction']`

### Module

```python-signature
Module()
```

An extension whose setup installs services into a world.

Source location: `simworld/modules/base.py:11`.

#### Module.setup

```python-signature
Module.setup(self, world, **options)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/modules/base.py:19`.

### FunctionModule

```python-signature
FunctionModule(name, fn, requires=(), description='')
```

Adapt a setup function into a named extension.

Bases: `Module`. Inherited interfaces are documented with their defining base.

Source location: `simworld/modules/base.py:23`.

Public instance attributes discovered in source assignments: `name`, `fn`, `requires`, `description`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### FunctionModule.setup

```python-signature
FunctionModule.setup(self, world, **options)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/modules/base.py:30`.

### ModuleState

```python-signature
ModuleState(name: 'str', options: 'dict', enabled: 'bool' = True, description: 'str' = '', builtin: 'bool' = False) -> None
```

Loaded options and enablement owned by a single world.

Source location: `simworld/modules/base.py:35`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `options` | `dict` | `required` |
| `enabled` | `bool` | `True` |
| `description` | `str` | `''` |
| `builtin` | `bool` | `False` |

### resolve_module

```python-signature
resolve_module(spec) -> 'Module'
```

Source location: `simworld/modules/base.py:48`.

### register_module

```python-signature
register_module(mod_or_class, *, replace=True)
```

Source location: `simworld/modules/base.py:61`.

### module

```python-signature
module(name, *, requires=(), description='')
```

Register a setup function while keeping it callable as a function.

Source location: `simworld/modules/base.py:67`.

## simworld.modules.metabolism

Source: `simworld/modules/metabolism.py`.

Optional energy expenditure and consumed-resource conversion.

### Energy

```python-signature
Energy(value: float = 50.0, max: float = 100.0) -> None
```

Available energy and its upper bound.

Source location: `simworld/modules/metabolism.py:10`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `value` | `<class 'float'>` | `50.0` |
| `max` | `<class 'float'>` | `100.0` |

Field metadata (hints are not automatic runtime validation):

- `value`: min=0, max=None, tooltip='Available energy.', serialize=True
- `max`: min=0, max=None, tooltip='Maximum energy.', serialize=True

### Metabolism

```python-signature
Metabolism(basal: float = 0.1, diet: dict = <factory>) -> None
```

Basal energy use and energy gained per unit of each resource.

Source location: `simworld/modules/metabolism.py:18`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `basal` | `<class 'float'>` | `0.1` |
| `diet` | `<class 'dict'>` | `factory=dict` |

Field metadata (hints are not automatic runtime validation):

- `basal`: min=0, max=None, tooltip='Energy used per unit of time.', serialize=True
- `diet`: min=None, max=None, tooltip='Resource names mapped to energy per unit.', serialize=True

### basal_burn

```python-signature
basal_burn(world)
```

Source location: `simworld/modules/metabolism.py:26`.

### eat_consumed

```python-signature
eat_consumed(world, event)
```

Source location: `simworld/modules/metabolism.py:36`.

### apply_attack

```python-signature
apply_attack(world, event)
```

Source location: `simworld/modules/metabolism.py:45`.

### MetabolismModule

```python-signature
MetabolismModule()
```

Bases: `Module`. Inherited interfaces are documented with their defining base.

Source location: `simworld/modules/metabolism.py:61`.

#### MetabolismModule.setup

```python-signature
MetabolismModule.setup(self, world)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/modules/metabolism.py:66`.

## simworld.modules.movement

Source: `simworld/modules/movement.py`.

Optional per-entity movement speed and distance costs.

### Mover

```python-signature
Mover(speed: float = 1.0, energy_per_unit: float = 0.0) -> None
```

Movement speed and energy paid per actual world unit travelled.

Source location: `simworld/modules/movement.py:8`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `speed` | `<class 'float'>` | `1.0` |
| `energy_per_unit` | `<class 'float'>` | `0.0` |

Field metadata (hints are not automatic runtime validation):

- `speed`: min=0, max=20, tooltip='Movement speed per unit of time.', serialize=True
- `energy_per_unit`: min=0, max=None, tooltip='Energy cost per unit of distance.', serialize=True

### MovementModule

```python-signature
MovementModule()
```

Bases: `Module`. Inherited interfaces are documented with their defining base.

Source location: `simworld/modules/movement.py:16`.

#### MovementModule.setup

```python-signature
MovementModule.setup(self, world)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/modules/movement.py:22`.

## simworld.modules.reproduction

Source: `simworld/modules/reproduction.py`.

Reproduction eligibility, deferred offspring and independent inheritance.

### Reproduction

```python-signature
Reproduction(threshold: float = 80.0, cost: float = 10.0, offspring_energy: float = 30.0, cooldown: float = 10.0, mutation_rate: float = 0.05, spawn_radius: float = 1.0, auto: bool = True, timer: float = 0.0) -> None
```

Eligibility, offspring investment, mutation and cooldown configuration.

Source location: `simworld/modules/reproduction.py:13`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `threshold` | `<class 'float'>` | `80.0` |
| `cost` | `<class 'float'>` | `10.0` |
| `offspring_energy` | `<class 'float'>` | `30.0` |
| `cooldown` | `<class 'float'>` | `10.0` |
| `mutation_rate` | `<class 'float'>` | `0.05` |
| `spawn_radius` | `<class 'float'>` | `1.0` |
| `auto` | `<class 'bool'>` | `True` |
| `timer` | `<class 'float'>` | `0.0` |

Field metadata (hints are not automatic runtime validation):

- `threshold`: min=0, max=None, tooltip='', serialize=True
- `cost`: min=0, max=None, tooltip='', serialize=True
- `offspring_energy`: min=0, max=None, tooltip='', serialize=True
- `cooldown`: min=0, max=None, tooltip='', serialize=True
- `mutation_rate`: min=0, max=1, tooltip='', serialize=True
- `spawn_radius`: min=0, max=None, tooltip='', serialize=True
- `timer`: min=0, max=None, tooltip='', serialize=True

### Genome

```python-signature
Genome(genes: dict = <factory>) -> None
```

Numeric gene values keyed by Component.field.

Source location: `simworld/modules/reproduction.py:27`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `genes` | `<class 'dict'>` | `factory=dict` |

Field metadata (hints are not automatic runtime validation):

- `genes`: min=None, max=None, tooltip='', serialize=True

### reproduction_timers

```python-signature
reproduction_timers(world)
```

Source location: `simworld/modules/reproduction.py:65`.

### auto_reproduce

```python-signature
auto_reproduce(world)
```

Source location: `simworld/modules/reproduction.py:126`.

### ReproductionModule

```python-signature
ReproductionModule()
```

Bases: `Module`. Inherited interfaces are documented with their defining base.

Source location: `simworld/modules/reproduction.py:133`.

#### ReproductionModule.setup

```python-signature
ReproductionModule.setup(self, world, max_population=None)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/modules/reproduction.py:138`.

## simworld.modules.resources

Source: `simworld/modules/resources.py`.

Scheduled field decay, terrain-weighted regrowth and stable diffusion.

### update_fields

```python-signature
update_fields(world)
```

Evolve only field layers, preserving the specified operation order.

Source location: `simworld/modules/resources.py:13`.

### ResourcesModule

```python-signature
ResourcesModule()
```

Bases: `Module`. Inherited interfaces are documented with their defining base.

Source location: `simworld/modules/resources.py:46`.

#### ResourcesModule.setup

```python-signature
ResourcesModule.setup(self, world)
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/modules/resources.py:52`.

## simworld.modules.terrain

Source: `simworld/modules/terrain.py`.

Opt-in terrain declarations and allocation.

### TerrainModule

```python-signature
TerrainModule()
```

Bases: `Module`. Inherited interfaces are documented with their defining base.

Source location: `simworld/modules/terrain.py:7`.

#### TerrainModule.setup

```python-signature
TerrainModule.setup(self, world, terrains=())
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/modules/terrain.py:12`.

## simworld.pathfinding

Source: `simworld/pathfinding.py`.

Deterministic grid paths, independently verified costs and bounded caching.

Public constants and aliases:

- `Cell = tuple[int, int]`
- `SQRT2 = 1.4142135623730951`
- `ORTHO = ((1, 0), (-1, 0), (0, 1), (0, -1))`
- `DIAG = ((1, 1), (1, -1), (-1, 1), (-1, -1))`

### PathStats

```python-signature
PathStats(searches: 'int' = 0, cache_hits: 'int' = 0, nodes_expanded: 'int' = 0, invalidations: 'int' = 0) -> None
```

Source location: `simworld/pathfinding.py:25`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `searches` | `int` | `0` |
| `cache_hits` | `int` | `0` |
| `nodes_expanded` | `int` | `0` |
| `invalidations` | `int` | `0` |

### cell_of

```python-signature
cell_of(position) -> 'Cell'
```

Source location: `simworld/pathfinding.py:32`.

### terrain_grids

```python-signature
terrain_grids(world)
```

Return fresh passability/cost planes without allocating absent terrain.

Source location: `simworld/pathfinding.py:48`.

### path_cost

```python-signature
path_cost(passable, cost, path)
```

Measure a legal path; absent, blocked or nonadjacent routes cost infinity.

Source location: `simworld/pathfinding.py:62`.

### astar

```python-signature
astar(passable, cost, start, goal, *, diagonal=True, max_nodes=None, stats=None)
```

Find an optimal route with deterministic heap ties and no corner cutting.

Source location: `simworld/pathfinding.py:84`.

### PathFinder

```python-signature
PathFinder(world, *, max_cached=256, diagonal=True, max_nodes=None)
```

Cache routes and failures without keeping the owning world alive.

Treat returned routes as read-only. Terrain APIs invalidate immediately;
direct array edits are detected on the first request in the next tick.

Source location: `simworld/pathfinding.py:149`.

Public instance attributes discovered in source assignments: `max_cached`, `diagonal`, `max_nodes`, `stats`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### PathFinder.invalidate

```python-signature
PathFinder.invalidate(self)
```

Discard grids, routes and failed pairs; retain cumulative statistics.

Source: `simworld/pathfinding.py:192`.

#### PathFinder.find

```python-signature
PathFinder.find(self, start, goal, *, diagonal=None)
```

Floor start/goal pairs or position objects to cells and return a route including both endpoints, or None for no route, invalid/blocked goal, out-of-bounds endpoints or the search budget. Reuse cached routes/suffixes and failures with the requested diagonal mode; treat returned routes as read-only because a new route can be shared with the cache. Terrain APIs invalidate immediately, while direct array edits are checked on a later tick. A collected owning world raises ReferenceError; malformed coordinates or path grids may raise their validation errors.

Source: `simworld/pathfinding.py:215`.

### get_pathfinder

```python-signature
get_pathfinder(world) -> 'PathFinder'
```

Return a world's shared finder, creating it lazily with default options.

Source location: `simworld/pathfinding.py:245`.

### invalidate_paths

```python-signature
invalidate_paths(world) -> 'None'
```

Invalidate existing finders without allocating a service or terrain grid.

Source location: `simworld/pathfinding.py:254`.

### find_path

```python-signature
find_path(world, start, goal, *, diagonal=True, max_nodes=None)
```

Use the shared cache, or perform an independent budget-limited search.

Source location: `simworld/pathfinding.py:260`.

### next_target

```python-signature
next_target(path, goal_xy)
```

Head for the next cell center, then the exact goal within its cell.

Source location: `simworld/pathfinding.py:268`.

## simworld.plugin

Source: `simworld/plugin.py`.

Definition helpers for the world currently accepting module/plugin setup.

### current_world

```python-signature
current_world() -> 'World'
```

Return the innermost loading world, or explain how to define data directly.

Source location: `simworld/plugin.py:17`.

### define_terrain

```python-signature
define_terrain(*args, **kwargs)
```

Forward a terrain definition to the current loading world.

Source location: `simworld/plugin.py:29`.

### define_layer

```python-signature
define_layer(*args, **kwargs)
```

Forward a layer definition to the current loading world.

Source location: `simworld/plugin.py:34`.

### define_field

```python-signature
define_field(*args, **kwargs)
```

Forward a field definition to the current loading world.

Source location: `simworld/plugin.py:39`.

### define_prefab

```python-signature
define_prefab(*args, **kwargs)
```

Forward a prefab definition to the current loading world.

Source location: `simworld/plugin.py:44`.

## simworld.registry

Source: `simworld/registry.py`.

Ordered name registries shared by engine extension points.

Public constants and aliases:

- `T = ~T`
- `COMPONENTS = Registry: ['Position', 'Appearance', 'Parent', 'Brain', 'Mover', 'Energy', 'Metabolism', 'Age', 'Reproduction', 'Genome']`

### active_world

```python-signature
active_world() -> 'World | None'
```

Return the innermost world accepting decorator registrations.

Source location: `simworld/registry.py:28`.

### loading_into

```python-signature
loading_into(world: 'World')
```

Route decorator registrations to a world until this context exits.

Source location: `simworld/registry.py:34`.

### Registry

```python-signature
Registry(kind: 'str', error: 'type[UnknownNameError]' = <class 'simworld.errors.UnknownNameError'>)
```

Store named values with explicit replacement and useful lookup errors.

Bases: `t.Generic[T]`. Inherited interfaces are documented with their defining base.

Source location: `simworld/registry.py:45`.

Public instance attributes discovered in source assignments: `kind`, `error`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### Registry.register

```python-signature
Registry.register(self, name: 'str', item: 'T', *, replace: 'bool' = False) -> 'T'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/registry.py:57`.

#### Registry.unregister

```python-signature
Registry.unregister(self, name: 'str') -> 'T | None'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/registry.py:63`.

#### Registry.get

```python-signature
Registry.get(self, name: 'str') -> 'T'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/registry.py:66`.

#### Registry.__contains__

```python-signature
Registry.__contains__(self, name: 'object') -> 'bool'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/registry.py:72`.

#### Registry.__iter__

```python-signature
Registry.__iter__(self) -> 't.Iterator[str]'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/registry.py:75`.

#### Registry.__len__

```python-signature
Registry.__len__(self) -> 'int'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/registry.py:78`.

#### Registry.names

```python-signature
Registry.names(self) -> 'list[str]'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/registry.py:81`.

#### Registry.items

```python-signature
Registry.items(self) -> 't.ItemsView[str, T]'
```

Uses the owning class contract described above and in the relevant chapter. No additional method docstring is supplied by the source.

Source: `simworld/registry.py:84`.

### FieldInfo

```python-signature
FieldInfo(name: 'str', type: 'str', default: 't.Any' = None, min: 'float | None' = None, max: 'float | None' = None, tooltip: 'str' = '', serialize: 'bool' = True, meta: 'dict[str, t.Any]' = <factory>) -> None
```

A component field's type, default and editor/serialization metadata.

Source location: `simworld/registry.py:89`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `type` | `str` | `required` |
| `default` | `t.Any` | `None` |
| `min` | `float \| None` | `None` |
| `max` | `float \| None` | `None` |
| `tooltip` | `str` | `''` |
| `serialize` | `bool` | `True` |
| `meta` | `dict[str, t.Any]` | `factory=dict` |

### ComponentInfo

```python-signature
ComponentInfo(name: 'str', cls: 'type', category: 'str' = 'general', doc: 'str' = '', fields: 'list[FieldInfo]' = <factory>) -> None
```

A registered data class and its reflected fields.

Source location: `simworld/registry.py:103`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `cls` | `type` | `required` |
| `category` | `str` | `'general'` |
| `doc` | `str` | `''` |
| `fields` | `list[FieldInfo]` | `factory=list` |

### prop

```python-signature
prop(default=<MISSING>, *, default_factory=<MISSING>, min=None, max=None, tooltip='', serialize=True, init=True, **meta) -> 'dc.Field'
```

Declare a dataclass field with editor and serialization hints.

Source location: `simworld/registry.py:116`.

### component

```python-signature
component(cls=None, *, name: 'str | None' = None, category: 'str' = 'general')
```

Register a data component, allowing the same logical class to reload.

Source location: `simworld/registry.py:142`.

### component_name

```python-signature
component_name(obj) -> 'str'
```

Return a registered component name from its name, class, or instance.

Source location: `simworld/registry.py:197`.

### component_to_dict

```python-signature
component_to_dict(comp) -> 'dict'
```

Convert a registered component instance to JSON-compatible field data.

Source location: `simworld/registry.py:228`.

### component_from_dict

```python-signature
component_from_dict(name, data=None)
```

Build a component from serialized data, using dataclass defaults for omissions.

Source location: `simworld/registry.py:245`.

## simworld.render

Source: `simworld/render.py`.

Headless RGB/ASCII rendering and PNG export without graphics libraries.

### render_rgb

```python-signature
render_rgb(world, *, fields=None, scale=1, entities=True, entity_color=None, field_alpha=0.6) -> numpy.ndarray
```

Compose terrain, selected colored fields and one-cell entity markers.

Source location: `simworld/render.py:23`.

### render_ascii

```python-signature
render_ascii(world, max_width=100, entities=True) -> str
```

Return terrain symbols with entity markers, downsampling square cells.

Source location: `simworld/render.py:77`.

### encode_png

```python-signature
encode_png(rgb) -> bytes
```

Encode a nonempty uint8 (height, width, 3) array as 8-bit RGB PNG.

Source location: `simworld/render.py:102`.

### save_png

```python-signature
save_png(path, rgb) -> pathlib.Path
```

Encode pixels before writing, then return the destination Path.

Source location: `simworld/render.py:124`.

### save_frame

```python-signature
save_frame(world, path, **render_options) -> pathlib.Path
```

Render a World using render_rgb options and write its PNG frame.

Source location: `simworld/render.py:132`.

## simworld.serialization

Source: `simworld/serialization.py`.

Version 1 world data, lossless arrays and UTF-8 JSON/gzip persistence.

Public constants and aliases:

- `FORMAT = 'simworld'`
- `VERSION = 1`

### world_to_dict

```python-signature
world_to_dict(world) -> 'dict'
```

Capture the v1 data format; Python definitions and runtime queues are omitted.

Source location: `simworld/serialization.py:102`.

### world_from_dict

```python-signature
world_from_dict(data, plugins=())
```

Restore definitions before ordered data; saved plugin paths never execute.

Source location: `simworld/serialization.py:233`.

### save_world

```python-signature
save_world(world, path)
```

Write compact UTF-8 JSON, compressed when the path ends in .gz.

Source location: `simworld/serialization.py:259`.

### load_world

```python-signature
load_world(path, plugins=())
```

Read a JSON/gzip world; explicit plugin directories are forwarded only.

Source location: `simworld/serialization.py:275`.

## simworld.spatial

Source: `simworld/spatial.py`.

Uniform spatial buckets for deterministic entity-radius searches.

### SpatialHash

```python-signature
SpatialHash(cell_size=8.0)
```

Index entity bucket membership while the caller owns position values.

Source location: `simworld/spatial.py:18`.

Public instance attributes discovered in source assignments: `cell_size`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### SpatialHash.insert

```python-signature
SpatialHash.insert(self, e: 'Entity', x, y) -> 'None'
```

Insert or relocate an entity, removing its previous membership.

Source: `simworld/spatial.py:32`.

#### SpatialHash.remove

```python-signature
SpatialHash.remove(self, e: 'Entity') -> 'None'
```

Discard an entity and remove its bucket if it becomes empty.

Source: `simworld/spatial.py:41`.

#### SpatialHash.clear

```python-signature
SpatialHash.clear(self) -> 'None'
```

Remove all bucket and entity-membership records, returning None. The caller-owned Position objects are unchanged. Reinsert positions or call sync before expecting queries to find those entities again.

Source: `simworld/spatial.py:51`.

#### SpatialHash.sync

```python-signature
SpatialHash.sync(self, positions: 'Mapping[Entity, Position]') -> 'None'
```

Reconcile membership with a complete entity-to-Position mapping.

Source: `simworld/spatial.py:55`.

#### SpatialHash.query

```python-signature
SpatialHash.query(self, x, y, radius, positions: 'Mapping[Entity, Position]') -> 'list[tuple[float, Entity]]'
```

Return (distance, entity) pairs inside an inclusive circular radius.

Source: `simworld/spatial.py:64`.

## simworld.systems

Source: `simworld/systems.py`.

System definitions, registration metadata and stage scheduling.

Public constants and aliases:

- `DEFAULT_STAGES = ('input', 'sense', 'decide', 'act', 'update', 'late')`

### SystemDef

```python-signature
SystemDef(name: 'str', fn: 't.Callable[[World], None]', stage: 'str' = 'update', order: 'float' = 0, reads: 'tuple[str, ...]' = (), writes: 'tuple[str, ...]' = (), module: 'str | None' = None, enabled: 'bool' = True, every: 'int' = 1, doc: 'str' = '', seq: 'int' = 0, base_order: 'float | None' = None) -> None
```

A simulation function and its registration/scheduling metadata.

Source location: `simworld/systems.py:22`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `fn` | `t.Callable[[World], None]` | `required` |
| `stage` | `str` | `'update'` |
| `order` | `float` | `0` |
| `reads` | `tuple[str, ...]` | `()` |
| `writes` | `tuple[str, ...]` | `()` |
| `module` | `str \| None` | `None` |
| `enabled` | `bool` | `True` |
| `every` | `int` | `1` |
| `doc` | `str` | `''` |
| `seq` | `int` | `0` |
| `base_order` | `float \| None` | `None` |

### system

```python-signature
system(fn=None, *, stage='update', order=0, reads=(), writes=(), name=None, every=1)
```

Attach system metadata and register immediately inside a loading context.

Source location: `simworld/systems.py:45`.

### Scheduler

```python-signature
Scheduler(world: 'World')
```

Order systems by stage, priority and registration sequence.

Source location: `simworld/systems.py:62`.

Public instance attributes discovered in source assignments: `stages`, `systems`, `profile`, `timings`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### Scheduler.add_stage

```python-signature
Scheduler.add_stage(self, name, *, after=None, before=None) -> 'None'
```

Insert a new stage immediately after or before an existing anchor, or append when neither anchor is given, and invalidate cached ordering. Returns None. Both anchors raise ValueError; a duplicate name raises DuplicateNameError and an unknown anchor raises UnknownSystemError.

Source: `simworld/systems.py:74`.

#### Scheduler.add

```python-signature
Scheduler.add(self, sd: 'SystemDef', *, replace=False) -> 'None'
```

Store the supplied SystemDef itself, assign a new registration sequence, and invalidate cached ordering. Returns None. The stage must exist; duplicate names raise DuplicateNameError unless replace=True. Unlike World.add_system, this lower-level method does not copy the definition.

Source: `simworld/systems.py:89`.

#### Scheduler.get

```python-signature
Scheduler.get(self, name) -> 'SystemDef'
```

Return the live registered SystemDef for name, or raise UnknownSystemError with available names. Changing its enabled flag is observed at execution; directly changing order or stage does not automatically invalidate cached ordering.

Source: `simworld/systems.py:99`.

#### Scheduler.remove

```python-signature
Scheduler.remove(self, name) -> 'None'
```

Remove a known system definition and invalidate cached ordering. Returns None; an unknown name raises UnknownSystemError. This does not undo effects of earlier executions.

Source: `simworld/systems.py:105`.

#### Scheduler.set_enabled

```python-signature
Scheduler.set_enabled(self, name, enabled) -> 'None'
```

Set a known system's enabled flag to bool(enabled), returning None. Unknown names raise UnknownSystemError. Module enablement and every-N interval checks still apply to enabled systems.

Source: `simworld/systems.py:110`.

#### Scheduler.ordered

```python-signature
Scheduler.ordered(self) -> 'list[SystemDef]'
```

Return systems in execution order, caching the lists within each stage.

Source: `simworld/systems.py:113`.

#### Scheduler.run_step

```python-signature
Scheduler.run_step(self) -> 'None'
```

Execute eligible systems at the current tick without advancing the world clock.

Source: `simworld/systems.py:125`.

## simworld.terrain

Source: `simworld/terrain.py`.

Terrain definitions and per-cell cost, passability and property lookups.

Public constants and aliases:

- `TERRAIN_LAYER = 'terrain'`

### Terrain

```python-signature
Terrain(name: 'str', id: 'int', move_cost: 'float' = 1.0, passable: 'bool' = True, color: 'tuple[int, int, int]' = (128, 128, 128), props: 'dict' = <factory>) -> None
```

The metadata associated with one terrain id stored in grid cells.

Source location: `simworld/terrain.py:21`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `name` | `str` | `required` |
| `id` | `int` | `required` |
| `move_cost` | `float` | `1.0` |
| `passable` | `bool` | `True` |
| `color` | `tuple[int, int, int]` | `(128, 128, 128)` |
| `props` | `dict` | `factory=dict` |

#### Terrain.to_dict

```python-signature
Terrain.to_dict(self) -> 'dict'
```

Copy terrain metadata, using a list for the RGB color.

Source: `simworld/terrain.py:31`.

### TerrainRegistry

```python-signature
TerrainRegistry(world)
```

Associate unique names and ids with terrain records for a grid owner.

Source location: `simworld/terrain.py:38`.

Public instance attributes discovered in source assignments: `by_name`, `by_id`, `move_cost_lut`, `passable_lut`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### TerrainRegistry.define

```python-signature
TerrainRegistry.define(self, name, id, move_cost=1.0, passable=True, color=(128, 128, 128), **props) -> 'Terrain'
```

Validate and publish a terrain, permitting updates of the same name/id.

Source: `simworld/terrain.py:67`.

#### TerrainRegistry.undefine

```python-signature
TerrainRegistry.undefine(self, name) -> 'Terrain'
```

Remove a named definition without rewriting cells that hold its id.

Source: `simworld/terrain.py:103`.

#### TerrainRegistry.get

```python-signature
TerrainRegistry.get(self, key: 'str | int') -> 'Terrain'
```

Find a terrain by registered name or integer id.

Source: `simworld/terrain.py:114`.

#### TerrainRegistry.id_of

```python-signature
TerrainRegistry.id_of(self, name) -> 'int'
```

Return the registered Terrain.id by delegating to get; although named name, the argument can also be a supported integer terrain ID. Unknown values raise UnknownTerrainError and unsupported lookup types raise TypeError. No grid allocation occurs.

Source: `simworld/terrain.py:131`.

#### TerrainRegistry.names

```python-signature
TerrainRegistry.names(self) -> 'list[str]'
```

Return a fresh name list sorted by terrain id.

Source: `simworld/terrain.py:134`.

#### TerrainRegistry.layer

Property (read access).

Read-only property returning the owner's existing layer named "terrain", or None. Unlike ensure_layer, reading this property does not allocate a grid.

Source: `simworld/terrain.py:139`.

#### TerrainRegistry.ensure_layer

```python-signature
TerrainRegistry.ensure_layer(self) -> 'Layer'
```

Create an int16 terrain grid once, preserving any existing layer.

Source: `simworld/terrain.py:142`.

#### TerrainRegistry.at

```python-signature
TerrainRegistry.at(self, x, y) -> 'Terrain'
```

Return the defined record at a floored world coordinate.

Source: `simworld/terrain.py:154`.

#### TerrainRegistry.move_cost_at

```python-signature
TerrainRegistry.move_cost_at(self, x, y) -> 'float'
```

Read a cell's movement cost, defaulting to one for undefined ids.

Source: `simworld/terrain.py:158`.

#### TerrainRegistry.passable_at

```python-signature
TerrainRegistry.passable_at(self, x, y) -> 'bool'
```

Read a cell's passability, defaulting to True for undefined ids.

Source: `simworld/terrain.py:163`.

#### TerrainRegistry.move_cost_grid

```python-signature
TerrainRegistry.move_cost_grid(self) -> 'np.ndarray'
```

Return a fresh floating-point movement-cost array with the terrain plane's shape. Lazily create the terrain layer if absent. Registered IDs use their lookup-table costs; undefined or out-of-range IDs use 1.0. This gather does not turn impassable cells into infinite costs; consult passable_grid separately.

Source: `simworld/terrain.py:178`.

#### TerrainRegistry.passable_grid

```python-signature
TerrainRegistry.passable_grid(self, region=None) -> 'np.ndarray'
```

Gather current passability, optionally restricted by (row, column) slices.

Source: `simworld/terrain.py:181`.

#### TerrainRegistry.prop_grid

```python-signature
TerrainRegistry.prop_grid(self, prop, default=0.0) -> 'np.ndarray'
```

Gather numeric props, caching their id table until definitions change.

Source: `simworld/terrain.py:185`.

#### TerrainRegistry.mask

```python-signature
TerrainRegistry.mask(self, names) -> 'np.ndarray'
```

Select cells belonging to a terrain name or iterable of names.

Source: `simworld/terrain.py:197`.

## simworld.world

Source: `simworld/world.py`.

World settings and the shared state used by simulation services.

### WorldSettings

```python-signature
WorldSettings(width: 'int' = 64, height: 'int' = 64, seed: 'int' = 0, dt: 'float' = 1.0, cell_size: 'float' = 8.0, energy_component: 'str' = 'Energy', default_speed: 'float' = 1.0, shuffle_actions: 'bool' = True, extra: 'dict' = <factory>) -> None
```

Configuration retained by a world and its eventual save data.

Source location: `simworld/world.py:37`.

Data fields:

| Field | Type | Default / construction |
| --- | --- | --- |
| `width` | `int` | `64` |
| `height` | `int` | `64` |
| `seed` | `int` | `0` |
| `dt` | `float` | `1.0` |
| `cell_size` | `float` | `8.0` |
| `energy_component` | `str` | `'Energy'` |
| `default_speed` | `float` | `1.0` |
| `shuffle_actions` | `bool` | `True` |
| `extra` | `dict` | `factory=dict` |

### World

```python-signature
World(width=64, height=64, *, seed=0, dt=1.0, modules=(), cell_size=8.0, extra=None, **settings)
```

Own simulation settings, grid services, entities and scheduled systems.

Source location: `simworld/world.py:51`.

Public instance attributes discovered in source assignments: `settings`, `resources`, `layers`, `terrains`, `spatial`, `commands`, `scheduler`, `modules`, `plugin_dirs`, `events`, `actions`. This is not a type-complete attribute schema. Ownership and editability follow the class contract; direct mutation may bypass services.

#### World.use

```python-signature
World.use(self, module, **options) -> 'World'
```

Load dependencies and setup once; repeated calls preserve loaded options.

Source: `simworld/world.py:118`.

#### World.load_plugins

```python-signature
World.load_plugins(self, directory) -> 'list[str]'
```

Execute direct Python source files in filename order, skipping private files.

Source: `simworld/world.py:149`.

#### World.plugin_names

```python-signature
World.plugin_names(self) -> 'list[str]'
```

Return loaded plugin module names in registration order.

Source: `simworld/world.py:162`.

#### World.reload_plugin

```python-signature
World.reload_plugin(self, name) -> 'list[str]'
```

Replace a plugin's registrations, restoring them if execution fails.

Layer and component registry mappings are backed up; arbitrary in-place
changes to world data performed by plugin code are outside this transaction.

Source: `simworld/world.py:166`.

#### World.module_enabled

```python-signature
World.module_enabled(self, name) -> 'bool'
```

Gate loaded modules; tags without loaded state remain enabled.

Source: `simworld/world.py:308`.

#### World.module_options

```python-signature
World.module_options(self, name) -> 'dict'
```

Return the loaded module's live, editable options mapping.

Source: `simworld/world.py:319`.

#### World.enable_module

```python-signature
World.enable_module(self, name, enabled=True) -> 'None'
```

Set a loaded module's enabled flag to bool(enabled). Returns None and raises UnknownModuleError for an unloaded name. Registrations and component data remain present; execution services consult the flag.

Source: `simworld/world.py:323`.

#### World.disable_module

```python-signature
World.disable_module(self, name) -> 'None'
```

Disable a loaded module by calling enable_module(name, False). Returns None; an unknown loaded-module name raises UnknownModuleError. This does not unload definitions or delete entity data.

Source: `simworld/world.py:326`.

#### World.describe_data

```python-signature
World.describe_data(self) -> 'dict'
```

Return a detached inventory of data and ordered registrations.

Source: `simworld/world.py:329`.

#### World.describe

```python-signature
World.describe(self) -> 'str'
```

Render the world inventory as readable, indented text.

Source: `simworld/world.py:357`.

#### World.to_dict

```python-signature
World.to_dict(self)
```

Capture the version 1 world data format.

Source: `simworld/world.py:363`.

#### World.from_dict

```python-signature
World.from_dict(data, plugins=())
```

Restore registered definitions and ordered data from a world dictionary.

Source: `simworld/world.py:369`.

#### World.save

```python-signature
World.save(self, path)
```

Save UTF-8 JSON, using gzip for a .gz suffix.

Source: `simworld/world.py:374`.

#### World.load

```python-signature
World.load(path, plugins=())
```

Load a saved world without executing saved plugin paths.

Source: `simworld/world.py:380`.

#### World.sync_spatial

```python-signature
World.sync_spatial(self) -> 'None'
```

Refresh bucket membership after direct Position-coordinate changes.

Source: `simworld/world.py:385`.

#### World.nearby

```python-signature
World.nearby(self, pos, radius, *, with_=(), exclude=None, distances=False) -> 'list'
```

Find nearby ids, or (distance, id) pairs; entity centers exclude self.

Source: `simworld/world.py:389`.

#### World.define_layer

```python-signature
World.define_layer(self, name, dtype=<class 'float'>, default=0, *, shape=(), min=None, max=None, decay=0.0, diffusion=0.0, color=None, tooltip='', kind='layer', replace=False, **props) -> 'Layer'
```

Allocate a named grid; replacing an existing name requires opt-in.

Source: `simworld/world.py:410`.

#### World.define_field

```python-signature
World.define_field(self, name, *, initial=0.0, min=0.0, max=None, decay=0.0, diffusion=0.0, regrow=0.0, regrow_by=None, diffuse_on=None, color=None, tooltip='', replace=False, **props) -> 'Layer'
```

Define a float field and validate its future regrowth prerequisites.

Source: `simworld/world.py:437`.

#### World.define_terrain

```python-signature
World.define_terrain(self, name, id, move_cost=1.0, passable=True, color=(128, 128, 128), **props) -> 'Terrain'
```

Define terrain metadata without allocating or repainting the grid.

Source: `simworld/world.py:458`.

#### World.terrain_at

```python-signature
World.terrain_at(self, x, y) -> 'Terrain'
```

Return the registered Terrain record at the floored world coordinate (x, y), lazily creating the terrain layer if absent. Out-of-bounds coordinates raise OutOfBoundsError; an undefined stored terrain ID raises UnknownTerrainError.

Source: `simworld/world.py:464`.

#### World.set_terrain

```python-signature
World.set_terrain(self, x, y, name) -> 'None'
```

Paint one floored cell and notify the path-invalidation hook.

Source: `simworld/world.py:467`.

#### World.fill_terrain

```python-signature
World.fill_terrain(self, name) -> 'None'
```

Paint the whole terrain plane and notify the path-invalidation hook.

Source: `simworld/world.py:473`.

#### World.find_path

```python-signature
World.find_path(self, start, goal)
```

Return a cached grid route between coordinates or Position values.

Source: `simworld/world.py:485`.

#### World.add_system

```python-signature
World.add_system(self, fn_or_SystemDef, **overrides) -> 'SystemDef'
```

Register a world-owned copy of a definition or function's metadata.

Source: `simworld/world.py:491`.

#### World.register

```python-signature
World.register(self, *objs)
```

Register definitions or system/event/action objects decorated outside a context.

Source: `simworld/world.py:510`.

#### World.emit

```python-signature
World.emit(self, name, **data) -> 'None'
```

Queue an event for the next stage-boundary or explicit dispatch.

Source: `simworld/world.py:537`.

#### World.act

```python-signature
World.act(self, entity, action) -> 'None'
```

Submit action requests without executing them immediately.

Source: `simworld/world.py:541`.

#### World.get_energy

```python-signature
World.get_energy(self, entity)
```

Return the configured component's value, or None when absent.

Source: `simworld/world.py:545`.

#### World.add_energy

```python-signature
World.add_energy(self, entity, amount) -> 'None'
```

Adjust configured energy, respecting an optional upper maximum.

Source: `simworld/world.py:550`.

#### World.kill

```python-signature
World.kill(self, entity, cause='unknown', **info) -> 'bool'
```

Queue one death notification and despawn for a live entity this step.

Source: `simworld/world.py:554`.

#### World.on

```python-signature
World.on(self, event, *, order=0)
```

Decorate and register a handler directly into this world.

Source: `simworld/world.py:565`.

#### World.system

```python-signature
World.system(self, *, stage='update', order=0, reads=(), writes=(), name=None, every=1)
```

Decorate and immediately register a system into this world.

Source: `simworld/world.py:572`.

#### World.enable_system

```python-signature
World.enable_system(self, name, enabled=True) -> 'None'
```

Set the named scheduler definition's enabled flag using bool(enabled). Returns None; unknown names raise UnknownSystemError. Enabling does not bypass module or every-N tick gates.

Source: `simworld/world.py:582`.

#### World.disable_system

```python-signature
World.disable_system(self, name) -> 'None'
```

Disable a registered system through enable_system(name, False). Returns None and raises UnknownSystemError for an unknown name; the definition remains registered.

Source: `simworld/world.py:585`.

#### World.step

```python-signature
World.step(self, dt=None) -> 'None'
```

Run one scheduled pass, then advance the clock on success.

Source: `simworld/world.py:588`.

#### World.run

```python-signature
World.run(self, steps, dt=None, callback=None) -> 'World'
```

Run up to steps passes; call callback(world) after each completed step.

Source: `simworld/world.py:601`.

#### World.spawn

```python-signature
World.spawn(self, *components, name=None) -> 'Entity'
```

Validate and attach component instances to a newly allocated entity.

Source: `simworld/world.py:609`.

#### World.despawn

```python-signature
World.despawn(self, e: 'Entity') -> 'None'
```

Remove a live entity's components and name, then release its slot.

Source: `simworld/world.py:651`.

#### World.is_alive

```python-signature
World.is_alive(self, e) -> 'bool'
```

Return whether the positive Python integer ID names an allocated, live slot with the current generation. Invalid types, booleans, dead IDs and stale generations return False. IDs remain relative to their owning world.

Source: `simworld/world.py:662`.

#### World.set_name

```python-signature
World.set_name(self, e: 'Entity', name) -> 'None'
```

Assign a unique name to a live entity, or remove its name with None.

Source: `simworld/world.py:665`.

#### World.entity

```python-signature
World.entity(self, name: 'str') -> 'Entity'
```

Look up an entity by name, suggesting known names on a miss.

Source: `simworld/world.py:684`.

#### World.name_of

```python-signature
World.name_of(self, e: 'Entity') -> 'str | None'
```

Return a live entity's name, or None when it is unnamed.

Source: `simworld/world.py:693`.

#### World.define_prefab

```python-signature
World.define_prefab(self, name, components: 'Mapping') -> 'None'
```

Validate a partial component template before storing an independent copy.

Source: `simworld/world.py:698`.

#### World.prefabs

Property (read access).

Return an independent snapshot of this world's prefab templates.

Source: `simworld/world.py:717`.

#### World.spawn_prefab

```python-signature
World.spawn_prefab(self, name, *, entity_name=None, **overrides) -> 'Entity'
```

Build independent components, apply overrides, then spawn an entity.

Source: `simworld/world.py:721`.

#### World.add

```python-signature
World.add(self, e: 'Entity', *components) -> 'None'
```

Attach or replace component instances after validating all arguments.

Source: `simworld/world.py:769`.

#### World.remove

```python-signature
World.remove(self, e: 'Entity', *components) -> 'None'
```

Remove registered component types; absent components are harmless.

Source: `simworld/world.py:788`.

#### World.get

```python-signature
World.get(self, e: 'Entity', comp)
```

Return a component, distinguishing a missing component from a stale id.

Source: `simworld/world.py:799`.

#### World.try_get

```python-signature
World.try_get(self, e: 'Entity', comp)
```

Return None for a dead entity or an absent registered component.

Source: `simworld/world.py:812`.

#### World.has

```python-signature
World.has(self, e: 'Entity', *comps) -> 'bool'
```

Whether a live entity has every requested registered component.

Source: `simworld/world.py:819`.

#### World.components_of

```python-signature
World.components_of(self, e: 'Entity') -> 'dict'
```

Return a new name-to-instance mapping for a live entity.

Source: `simworld/world.py:826`.

#### World.entities

```python-signature
World.entities(self) -> 'list[Entity]'
```

List live entity ids in allocator slot order, including empty entities.

Source: `simworld/world.py:831`.

#### World.query

```python-signature
World.query(self, *comps, without=()) -> 't.Iterator[tuple]'
```

Snapshot the smallest store now and yield matching components in argument order.

Source: `simworld/world.py:841`.

#### World.count

```python-signature
World.count(self, *comps, without=()) -> 'int'
```

Count matching entities, or all live entities when no components are supplied.

Source: `simworld/world.py:872`.

#### World.width

Property (read access).

Read-only property returning settings.width. Reading does not allocate a grid; mutating the settings object directly does not resize existing layers.

Source: `simworld/world.py:879`.

#### World.height

Property (read access).

Read-only property returning settings.height. Reading does not allocate a grid; mutating the settings object directly does not resize existing layers.

Source: `simworld/world.py:883`.

#### World.dt

Property (read access).

Read-only property returning resources["dt"]. Systems see a temporary World.step(dt=...) override through this property; the prior runtime dt is restored after the pass, including on failure.

Source: `simworld/world.py:887`.

#### World.time

Property (read access).

Read-only property returning resources["time"], the accumulated simulation time. World.step adds its selected dt only after the scheduled pass succeeds; direct Scheduler.run_step does not advance it.

Source: `simworld/world.py:891`.

#### World.tick

Property (read access).

Read-only property returning resources["tick"]. A successful World.step increments this counter after every stage completes; systems in that pass observe its previous value.

Source: `simworld/world.py:895`.

#### World.rng

Property (read access).

Read-only property returning the live NumPy Generator in resources["rng"]. Draws advance that world's RNG state. Matching seeds reproduce sequences only with compatible code and matching random-call order.

Source: `simworld/world.py:899`.

## simworld.worldgen

Source: `simworld/worldgen.py`.

Seeded noise, terrain painting and position sampling for procedural worlds.

### value_noise

```python-signature
value_noise(rng, height, width, scale=32.0, octaves=4, persistence=0.5) -> numpy.ndarray
```

Blend bilinear random lattices and normalize the result into [0, 1].

Scale is the first lattice's spacing in cells, with a minimum of one.
Each octave halves that spacing and multiplies amplitude by persistence.
Empty outputs consume no randomness; constant outputs normalize to zero.

Source location: `simworld/worldgen.py:12`.

### terrain_from_noise

```python-signature
terrain_from_noise(world, bands, scale=40.0, octaves=4) -> numpy.ndarray
```

Paint each cell with its first matching band, falling back to the last.

Source location: `simworld/worldgen.py:61`.

### paint_blobs

```python-signature
paint_blobs(world, terrain, count, radius=(5, 15)) -> None
```

Overlay random ellipses, testing cell centers against each boundary.

Source location: `simworld/worldgen.py:85`.

### random_positions

```python-signature
random_positions(world, n, *, passable_only=True, area=None) -> list[tuple[float, float]]
```

Sample float coordinates inside (x_min, y_min, x_max, y_max).

Bounds are half-open and must lie inside the world. Rejection sampling
shares one budget of 1000*max(n, 1) candidate pairs for the whole request.

Source location: `simworld/worldgen.py:109`.

