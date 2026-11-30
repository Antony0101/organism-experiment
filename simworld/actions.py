"""Action requests and world-owned handler definitions."""

from __future__ import annotations

import dataclasses as dc
import typing as t
from collections import Counter
from math import hypot

from .errors import ActionError, ActionRejected, UnknownActionError
from .registry import active_world

if t.TYPE_CHECKING:
    from .world import World


class Action:
    """A request to change the simulation through an action handler."""

    kind: t.ClassVar[str] = ""


@dc.dataclass
class Move(Action):
    kind: t.ClassVar[str] = "move"
    dx: float = 0.0
    dy: float = 0.0


@dc.dataclass
class MoveTo(Action):
    kind: t.ClassVar[str] = "move_to"
    x: float
    y: float


@dc.dataclass
class GoTo(Action):
    kind: t.ClassVar[str] = "go_to"
    x: float
    y: float


@dc.dataclass
class Consume(Action):
    kind: t.ClassVar[str] = "consume"
    field: str = ""
    amount: float = 1.0


@dc.dataclass
class Emit(Action):
    kind: t.ClassVar[str] = "emit"
    field: str = ""
    amount: float = 1.0


@dc.dataclass
class Attack(Action):
    kind: t.ClassVar[str] = "attack"
    target: int = 0
    damage: float = 1.0
    range: float = 1.5
    steal: float = 0.0


@dc.dataclass
class Reproduce(Action):
    kind: t.ClassVar[str] = "reproduce"


class Custom(Action):
    """A named user action with arbitrary payload fields."""

    def __init__(self, kind, **data):
        self.kind, self.data = kind, data

    def __getattr__(self, field):
        try:
            return self.data[field]
        except KeyError:
            raise AttributeError(
                f"Action {self.kind!r} has no field {field!r}. "
                f"Available fields: {', '.join(sorted(self.data)) or '(none)'}."
            ) from None

    def __repr__(self):
        return f"Custom({self.kind!r}, {self.data!r})"


Handler = t.Callable[["World", int, Action], bool | None]
CostFn = t.Callable[["World", int, Action], float]
ValidateFn = t.Callable[["World", int, Action], None | bool | str]


@dc.dataclass
class ActionDef:
    name: str
    handler: Handler | None = None
    cost: float | CostFn = 0.0
    validate: ValidateFn | None = None
    cls: type | None = None
    module: str | None = None
    doc: str = ""


class ActionSystem:
    """World-local action definitions and lookup by kind or request class name."""

    def __init__(self, world: World):
        self._world = world
        self.defs: dict[str, ActionDef] = {}
        self.queue: list[tuple[int, Action]] = []
        self.applied: Counter[str] = Counter()
        self.rejected: Counter[tuple[str, str]] = Counter()
        for cls in (Move, MoveTo, GoTo, Consume, Emit, Attack, Reproduce):
            self.register(ActionDef(cls.kind, cls=cls))
        for kind in ("move", "move_to", "go_to"):
            self.set_handler(kind, _move, cost=_move_cost)
        self.set_handler("consume", _consume)
        self.set_handler("emit", _emit)
        self.set_handler("attack", _attack, validate=_validate_attack)

    def register(self, ad: ActionDef) -> None:
        definition = dc.replace(ad)
        if self._world._current_module is not None:
            definition.module = self._world._current_module
        self.defs[definition.name] = definition

    def get(self, kind) -> ActionDef:
        try:
            return self.defs[kind]
        except KeyError:
            raise UnknownActionError(kind, self.defs) from None

    def find(self, name) -> ActionDef:
        normalized = name.replace("_", "").casefold()
        for definition in self.defs.values():
            names = [definition.name]
            if definition.cls is not None:
                names.append(definition.cls.__name__)
            if any(value.replace("_", "").casefold() == normalized for value in names):
                return definition
        raise UnknownActionError(name, self.defs)

    def set_handler(self, kind, handler, *, cost=None, validate=None) -> None:
        definition = self.get(kind)
        if self._world._current_module is not None:
            definition.module = self._world._current_module
        definition.handler = handler
        if cost is not None:
            definition.cost = cost
        if validate is not None:
            definition.validate = validate

    def submit(self, entity, act) -> None:
        """Validate availability now; retain requests in submission order."""
        if act is None:
            return
        if isinstance(act, Action):
            definition = self.get(act.kind)
            if definition.handler is None:
                hint = " Load the reproduction module with world.use('reproduction')." if act.kind == "reproduce" else " Load the module that provides it or register a handler."
                raise ActionError(f"Action {act.kind!r} has no handler.{hint}")
            self.queue.append((entity, act))
            return
        if isinstance(act, (str, bytes)):
            raise TypeError("submit() expects an Action, an iterable of actions or None.")
        try:
            items = iter(act)
        except TypeError:
            raise TypeError("submit() expects an Action, an iterable of actions or None.") from None
        for item in items:
            self.submit(entity, item)

    def _run_one(self, w, entity, act, ad) -> str | None:
        if not w.is_alive(entity):
            return "entity not alive"
        enabled = getattr(w, "module_enabled", None)
        if ad.module is not None and enabled is not None and not enabled(ad.module):
            return f"module {ad.module!r} disabled"
        try:
            if ad.validate is not None:
                result = ad.validate(w, entity, act)
                if result is False or isinstance(result, str):
                    return result if isinstance(result, str) else "validation failed"
            cost = ad.cost(w, entity, act) if callable(ad.cost) else ad.cost
            if cost:
                have = w.get_energy(entity)
                if have is not None and have < cost:
                    return "insufficient energy"
            ok = ad.handler(w, entity, act)
        except ActionRejected as exc:
            return str(exc) or "rejected"
        if ok is False:
            return "handler returned False"
        if cost:
            w.add_energy(entity, -cost)
        return None

    def process(self) -> None:
        queue, self.queue = self.queue, []
        if not queue:
            return
        if self._world.settings.shuffle_actions and len(queue) > 1:
            order = self._world.rng.permutation(len(queue))
            queue = [queue[i] for i in order]
        notify = self._world.events.has_handlers("action_rejected")
        for entity, act in queue:
            definition = self.get(act.kind)
            reason = self._run_one(self._world, entity, act, definition)
            if reason is None:
                self.applied[definition.name] += 1
            else:
                self.rejected[(definition.name, reason)] += 1
                if notify:
                    self._world.emit("action_rejected", entity=entity, action=act, reason=reason)


def action(name, *, cost=0.0, validate=None):
    """Describe a function handler or an Action subclass with instance methods."""
    def decorate(obj):
        action_cost, action_validate = cost, validate
        if isinstance(obj, type):
            if not issubclass(obj, Action) or not callable(getattr(obj, "apply", None)):
                raise TypeError("An @action class must inherit Action and define apply().")
            obj.kind = name
            handler = lambda w, e, a: a.apply(w, e)
            if cost == 0 and callable(getattr(obj, "cost", None)):
                action_cost = lambda w, e, a: a.cost(w, e)
            if validate is None and callable(getattr(obj, "validate", None)):
                action_validate = lambda w, e, a: a.validate(w, e)
            cls = obj
        else:
            handler, cls = obj, Custom
        definition = ActionDef(name, handler, action_cost, action_validate,
                               cls=cls, doc=(obj.__doc__ or "").strip())
        obj.__sim_action__ = definition
        world = active_world()
        if world is not None:
            world.actions.register(definition)
        return obj
    return decorate


def _energy_component(world, entity):
    return world._stores.get(world.settings.energy_component, {}).get(entity)


def _add_energy(world, entity, amount):
    energy = _energy_component(world, entity)
    if energy is not None:
        value = energy.value + amount
        maximum = getattr(energy, "max", None)
        energy.value = min(value, maximum) if maximum is not None else value


def action_system(world):
    """Execute the queued batch in the act stage."""
    world.actions.process()


def plan_move(world, entity, dx, dy):
    """Return a bounded terrain-aware (x, y, distance) plan without mutating Position."""
    position = world.try_get(entity, "Position")
    length = hypot(dx, dy)
    if position is None or length <= 1e-12 or world.width <= 0 or world.height <= 0:
        return None
    if not (0 <= position.x < world.width and 0 <= position.y < world.height):
        return None
    mover = world._stores.get("Mover", {}).get(entity)
    speed = getattr(mover, "speed", world.settings.default_speed)
    cost = world.terrains.move_cost_at(position.x, position.y)
    distance = min(length, speed * world.dt / (cost if cost > 0 else 1))
    if distance <= 1e-12:
        return None
    sx, sy = dx * distance / length, dy * distance / length
    slides = [(sx, 0), (0, sy)] if abs(sx) >= abs(sy) else [(0, sy), (sx, 0)]
    for ox, oy in [(sx, sy), *slides]:
        nx = max(0, min(world.width - 1e-6, position.x + ox))
        ny = max(0, min(world.height - 1e-6, position.y + oy))
        moved = hypot(nx - position.x, ny - position.y)
        if moved > 1e-12 and world.terrains.passable_at(nx, ny):
            return nx, ny, moved
    return None


def _movement_plan(world, entity, act):
    if act.kind in ("move_to", "go_to"):
        position = world.try_get(entity, "Position")
        if position is None:
            raise ActionRejected("blocked")
        target = act.x, act.y
        if act.kind == "go_to":
            from .pathfinding import next_target
            if hypot(act.x - position.x, act.y - position.y) <= 1e-9:
                raise ActionRejected("arrived")
            target = next_target(world.find_path(position, target), target)
            if target is None:
                raise ActionRejected("no path")
        dx, dy = target[0] - position.x, target[1] - position.y
    else:
        dx, dy = act.dx, act.dy
    plan = plan_move(world, entity, dx, dy)
    if plan is None:
        raise ActionRejected("blocked")
    return plan


def _move_cost(world, entity, act):
    _, _, distance = _movement_plan(world, entity, act)
    mover = world._stores.get("Mover", {}).get(entity)
    return getattr(mover, "energy_per_unit", 0) * distance


def _move(world, entity, act):
    nx, ny, _ = _movement_plan(world, entity, act)
    position = world.get(entity, "Position")
    position.x, position.y = nx, ny


def _resource_cell(world, entity, field):
    layer = world.layers[field]
    position = world.try_get(entity, "Position")
    if position is None:
        raise ActionRejected("entity has no Position")
    return layer, position


def _consume(world, entity, act):
    layer, position = _resource_cell(world, entity, act.field)
    if act.amount <= 0 or not layer.in_bounds(position.x, position.y):
        raise ActionRejected("nothing to consume")
    taken = layer.take(position.x, position.y, act.amount)
    if taken <= 0:
        raise ActionRejected("field empty here")
    world.emit("consumed", entity=entity, field=act.field, amount=taken)


def _emit(world, entity, act):
    layer, position = _resource_cell(world, entity, act.field)
    if not layer.in_bounds(position.x, position.y):
        raise ActionRejected("outside the world")
    added = layer.add(position.x, position.y, act.amount)
    world.emit("emitted", entity=entity, field=act.field, amount=added)


def _validate_attack(world, entity, act):
    if not world.is_alive(act.target):
        return "target not alive"
    attacker = world.try_get(entity, "Position")
    target = world.try_get(act.target, "Position")
    if attacker is None or target is None:
        return "attacker or target has no Position"
    if hypot(attacker.x - target.x, attacker.y - target.y) > act.range:
        return "target out of range"


def _attack(world, entity, act):
    world.emit("attacked", attacker=entity, target=act.target, damage=act.damage, steal=act.steal)


__all__ = ["Action", "Move", "MoveTo", "GoTo", "Consume", "Emit", "Attack",
           "Reproduce", "Custom", "ActionDef", "ActionSystem", "action", "plan_move", "action_system"]
