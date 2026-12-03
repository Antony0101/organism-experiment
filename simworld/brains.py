"""Policy registration, lazy Brain caches and scheduled declarative decisions."""

from __future__ import annotations

import ast
from copy import deepcopy
import json
import operator
from pathlib import Path
import re
from math import cos, hypot, sin, tau
import typing as t

import numpy as np

from .actions import Action, Consume, Custom, GoTo, Move, MoveTo
from .errors import ConfigError, SerializationError, UnknownActionError, UnknownBrainError
from .registry import Registry, component, prop

Decision = Action | t.Iterable[Action] | None


class Policy:
    """A decision maker; decide returns requests without mutating the world."""

    name: t.ClassVar[str] = ""

    def __init__(self, **params):
        self.params = params

    def decide(self, world, entity) -> Decision:
        raise NotImplementedError


BRAINS: Registry[type[Policy]] = Registry("brain", UnknownBrainError)
BRAIN_FUNCTIONS: Registry[t.Callable] = Registry("brain function", UnknownBrainError)


def brain(name):
    """Register a policy class, replacing a previous definition of that name."""
    def decorate(cls):
        if not isinstance(cls, type) or not issubclass(cls, Policy):
            raise TypeError("@brain expects a Policy subclass.")
        cls.name = name
        BRAINS.register(name, cls, replace=True)
        return cls
    return decorate


def brain_function(name):
    """Give a decision function a name usable in serialized Brain configuration."""
    def decorate(fn):
        if not callable(fn):
            raise TypeError("@brain_function expects a callable.")
        BRAIN_FUNCTIONS.register(name, fn, replace=True)
        return fn
    return decorate


def make_policy(kind, **params) -> Policy:
    cls = BRAINS.get(kind)
    try:
        return cls(**params)
    except TypeError as exc:
        raise ConfigError(f"Could not construct brain {kind!r}: {exc}") from exc


@component(category="behaviour")
class Brain:
    """Serializable policy configuration plus a nonserialized runtime cache."""

    kind: str = "random_walk"
    params: dict = prop(default_factory=dict)
    policy: t.Any = prop(None, serialize=False, init=False)
    _policy_configuration: t.Any = prop(None, serialize=False, init=False)

    def get_policy(self) -> Policy:
        configuration = (self.kind, self.params)
        if self.policy is not None:
            stamp = self._policy_configuration
            previous = stamp[1] if stamp is not None and stamp[0] is self.policy else configuration
            if not _same_configuration(previous, configuration):
                self.policy = None
        if self.policy is None:
            self.policy = make_policy(self.kind, **self.params)
        self._policy_configuration = (self.policy, _configuration_copy(configuration))
        return self.policy

    def _check_serializable(self):
        if self.kind == "callable":
            fn = self.params.get("fn")
            if not isinstance(fn, str) or fn not in BRAIN_FUNCTIONS:
                raise SerializationError(
                    "Register callable brain functions with @brain_function(name) "
                    "and use that name before serializing."
                )

    @classmethod
    def of(cls, kind, **params):
        if isinstance(kind, str):
            return cls(kind, deepcopy(params))
        if isinstance(kind, Policy):
            if params:
                raise ConfigError("A Policy instance is already configured; pass a kind to override parameters.")
            result = cls(kind.name, deepcopy(kind.params))
            result.policy = deepcopy(kind)
            result._policy_configuration = (result.policy, _configuration_copy((result.kind, result.params)))
            return result
        if callable(kind):
            registered = next((name for name, fn in BRAIN_FUNCTIONS.items() if fn is kind), None)
            return cls("callable", {**deepcopy(params), "fn": registered if registered is not None else kind})
        raise ConfigError("Brain.of expects a policy kind, Policy instance or decision function.")


def _same_configuration(a, b):
    """Compare detached parameters without ambiguous ndarray truth values."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_same_configuration(a[k], b[k]) for k in a)
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return type(a) is type(b) and len(a) == len(b) and all(map(_same_configuration, a, b))
    if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
        return np.array_equal(a, b)
    return type(a) is type(b) and bool(a == b)


def _configuration_copy(value):
    """Detach editable containers; retain opaque runtime parameter identities.

    Callable objects can own locks or other uncopyable runtime state. Ordinary
    decisions must not deep-copy those objects; Preview still checks deepcopy
    support when capturing the complete world. Opaque internals are not editable
    configuration: replace the object to change that parameter.
    """
    if isinstance(value, dict):
        return {k: _configuration_copy(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_configuration_copy(v) for v in value]
    if isinstance(value, tuple):
        return tuple(_configuration_copy(v) for v in value)
    if isinstance(value, np.ndarray):
        return value.copy()
    return value


@brain("random_walk")
class RandomWalk(Policy):
    """Request one random-direction move using the world's generator."""

    def __init__(self, step=None):
        super().__init__(step=step)
        self.step = step

    def decide(self, world, entity) -> Decision:
        if world.try_get(entity, "Position") is None:
            return None
        mover = world.try_get(entity, "Mover") if "Mover" in world._stores else None
        length = self.step if self.step is not None else (
            getattr(mover, "speed", world.settings.default_speed) * world.dt
        )
        angle = world.rng.uniform(0, tau)
        return Move(float(cos(angle) * length), float(sin(angle) * length))


@brain("seek_field")
class SeekField(Policy):
    """Eat locally when hungry, otherwise seek a stronger nearby signal."""

    def __init__(self, field, radius=3, bite=1.0, eat_threshold=0.05,
                 min_signal=1e-3, avoid_impassable=True, eat=True):
        super().__init__(field=field, radius=radius, bite=bite,
                         eat_threshold=eat_threshold, min_signal=min_signal,
                         avoid_impassable=avoid_impassable, eat=eat)
        self.field, self.radius, self.bite = field, radius, bite
        self.eat_threshold, self.min_signal = eat_threshold, min_signal
        self.avoid_impassable, self.eat = avoid_impassable, eat

    def decide(self, world, entity) -> Decision:
        position = world.try_get(entity, "Position")
        if position is None:
            return None
        layer = world.layers[self.field]
        here = layer.get(position, default=0.0)
        energy = world._stores.get(world.settings.energy_component, {}).get(entity)
        maximum = getattr(energy, "max", None)
        hungry = energy is None or maximum is None or energy.value < maximum
        if self.eat and here >= self.eat_threshold and hungry:
            return Consume(self.field, min(self.bite, here))
        window, x0, y0 = layer.window(position.x, position.y, self.radius)
        scores = window.astype(float, copy=True)
        if self.avoid_impassable and scores.size:
            mask = world.terrains.passable_grid((slice(y0, y0 + scores.shape[0]),
                                                slice(x0, x0 + scores.shape[1])))
            scores[~mask] = -1
        scores += world.rng.random(scores.shape) * 1e-6
        if scores.size:
            y, x = np.unravel_index(scores.argmax(), scores.shape)
            if scores[y, x] > max(here, 0) + self.min_signal:
                return MoveTo(float(x0 + x + 0.5), float(y0 + y + 0.5))
        return RandomWalk().decide(world, entity)


@brain("go_to")
class GoToBrain(Policy):
    """Request navigation, pausing failed searches until a retry tick."""

    def __init__(self, x, y, arrive=0.1, retry=20):
        super().__init__(x=x, y=y, arrive=arrive, retry=retry)
        self.x, self.y, self.arrive, self.retry = x, y, arrive, retry
        self.state, self._retry_at = "idle", 0

    def decide(self, world, entity) -> Decision:
        position = world.try_get(entity, "Position")
        if position is None:
            return None
        if hypot(self.x - position.x, self.y - position.y) <= self.arrive:
            self.state = "arrived"
            return None
        if world.tick < self._retry_at:
            return None
        if world.find_path(position, (self.x, self.y)) is None:
            self.state = "no_path"
            self._retry_at = world.tick + self.retry
            return None
        self.state = "moving"
        return GoTo(self.x, self.y)


@brain("callable")
class CallableBrain(Policy):
    """Adapt a named or direct decision function without changing its result."""

    def __init__(self, fn):
        super().__init__(fn=fn)
        if isinstance(fn, str):
            try:
                fn = BRAIN_FUNCTIONS.get(fn)
            except UnknownBrainError as exc:
                raise ConfigError(f"Unknown callable brain function: {exc}") from exc
        if not callable(fn):
            raise ConfigError("A callable brain requires a decision function or registered function name.")
        self.fn = fn

    def decide(self, world, entity) -> Decision:
        return self.fn(world, entity)


DEFAULT_ALIASES = {
    "energy": "Energy.value", "energy_max": "Energy.max", "age": "Age.value",
    "x": "Position.x", "y": "Position.y",
}
_OPERATORS = {"<": operator.lt, "<=": operator.le, ">": operator.gt,
              ">=": operator.ge, "==": operator.eq, "!=": operator.ne}
_QUOTED = r"'(?:\\.|[^'\\])*'|\"(?:\\.|[^\"\\])*\""
_CLAUSE = re.compile(rf"^\s*({_QUOTED}|[^<>=!]+?)\s*(<=|>=|==|!=|<|>)\s*(.+?)\s*$")


def _compile_operand(value, aliases, depth=0):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return lambda world, entity: value
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"Invalid rule operand: {value!r}.")
    value = value.strip()
    if value in aliases:
        if depth >= 5:
            raise ConfigError(f"Rule alias {value!r} exceeds five nested aliases (possibly a cycle).")
        return _compile_operand(aliases[value], aliases, depth + 1)
    if re.fullmatch(_QUOTED, value):
        try:
            literal = ast.literal_eval(value)
        except (ValueError, SyntaxError) as exc:
            raise ConfigError(f"Invalid quoted rule string {value!r}.") from exc
        return lambda world, entity: literal
    if re.fullmatch(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", value):
        number = float(value)
        return lambda world, entity: number
    if value == "random":
        return lambda world, entity: world.rng.random()
    if value == "terrain":
        def terrain(world, entity):
            position = world.try_get(entity, "Position")
            return None if position is None else world.terrain_at(position.x, position.y).name
        return terrain
    if value.startswith("field:") and len(value) > 6 and not any(c.isspace() for c in value):
        name = value[6:]
        def field(world, entity):
            position = world.try_get(entity, "Position")
            return None if position is None else world.layers[name].get(position, default=None)
        return field
    if re.fullmatch(r"[A-Za-z_]\w*\.[A-Za-z_]\w*", value):
        name, attribute = value.split(".")
        return lambda world, entity: getattr(world._stores.get(name, {}).get(entity), attribute, None)
    raise ConfigError(f"Unknown rule operand: {value!r}.")


def _split_clauses(expression):
    """Split conjunctions outside quoted string literals."""
    start, clauses = 0, []
    for match in re.finditer(rf"{_QUOTED}|(?P<and>(?<!\S)and(?!\S))", expression):
        if match.group("and") is not None:
            clauses.append(expression[start:match.start()].strip())
            start = match.end()
    clauses.append(expression[start:].strip())
    return clauses


def _compile_when(when, aliases):
    if when is None:
        return []
    clauses = when if isinstance(when, list) else [when]
    compiled = []
    for clause in clauses:
        if isinstance(clause, str):
            parts = _split_clauses(clause)
            if len(parts) > 1:
                compiled.extend(_compile_when(parts, aliases))
                continue
            match = _CLAUSE.fullmatch(clause)
            if match is None:
                raise ConfigError(f"Cannot parse rule clause {clause!r}.")
            lhs, op, rhs = match.groups()
        elif isinstance(clause, dict) and set(clause) == {"lhs", "op", "rhs"}:
            lhs, op, rhs = clause["lhs"], clause["op"], clause["rhs"]
        else:
            raise ConfigError(f"Invalid rule clause {clause!r}.")
        if not isinstance(op, str) or op not in _OPERATORS:
            raise ConfigError(f"Unknown rule operator {op!r}.")
        left, right = _compile_operand(lhs, aliases), _compile_operand(rhs, aliases)
        compare = _OPERATORS[op]
        def condition(world, entity, left=left, right=right, compare=compare):
            a, b = left(world, entity), right(world, entity)
            if a is None or b is None:
                return False
            try:
                return bool(compare(a, b))
            except TypeError:
                return False
        compiled.append(condition)
    return compiled


@brain("rule")
class RuleBrain(Policy):
    """Return actions from the first matching rule, retaining delegated policies."""

    def __init__(self, rules, aliases=None):
        if isinstance(rules, dict):
            aliases = aliases if aliases is not None else rules.get("aliases")
            rules = rules.get("rules", [])
        if not isinstance(rules, list) or (aliases is not None and not isinstance(aliases, dict)):
            raise ConfigError("Rule rules must be a list and aliases must be a dictionary.")
        rules, aliases = deepcopy(rules), deepcopy(aliases or {})
        super().__init__(rules=rules, aliases=aliases)
        self._delegates = {}
        self._rules = []
        for i, rule in enumerate(rules):
            if not isinstance(rule, dict) or "do" not in rule:
                raise ConfigError(f"Rule {i} needs a do specification.")
            specs = rule["do"] if isinstance(rule["do"], list) else [rule["do"]]
            if any(not isinstance(spec, dict) or (('action' in spec) == ('brain' in spec)) for spec in specs):
                raise ConfigError(f"Rule {i} do specifications need exactly one action or brain.")
            conditions = _compile_when(rule.get("when"), {**DEFAULT_ALIASES, **aliases})
            self._rules.append((conditions, [(f"{i}.{j}", spec) for j, spec in enumerate(specs)]))

    @classmethod
    def from_json(cls, path):
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Invalid rule JSON in {path}: {exc}") from exc
        return cls(data)

    def _run_spec(self, world, entity, spec, key):
        if "action" in spec:
            name = spec["action"]
            try:
                definition = world.actions.find(name)
                kwargs = {k: v for k, v in spec.items() if k != "action"}
                if definition.cls is None or definition.cls is Custom:
                    return Custom(definition.name, **kwargs)
                return definition.cls(**kwargs)
            except (UnknownActionError, TypeError, AttributeError) as exc:
                raise ConfigError(f"Invalid rule action {name!r}: {exc}") from exc
        if key not in self._delegates:
            try:
                self._delegates[key] = make_policy(
                    spec["brain"], **{k: v for k, v in spec.items() if k != "brain"},
                )
            except (UnknownBrainError, TypeError) as exc:
                raise ConfigError(f"Invalid delegated brain {spec['brain']!r}: {exc}") from exc
        return self._delegates[key].decide(world, entity)

    def decide(self, world, entity) -> Decision:
        for conditions, specs in self._rules:
            if all(condition(world, entity) for condition in conditions):
                actions = []
                for key, spec in specs:
                    result = self._run_spec(world, entity, spec, key)
                    if result is None:
                        continue
                    if isinstance(result, Action):
                        actions.append(result)
                    else:
                        try:
                            values = list(result)
                        except TypeError as exc:
                            raise ConfigError("Delegated brains must return actions or None.") from exc
                        if any(not isinstance(value, Action) for value in values):
                            raise ConfigError("Delegated brains must return actions or None.")
                        actions.extend(values)
                return actions
        return None


def brain_system(world):
    """Snapshot Brain membership and queue decisions for the act stage."""
    for entity, configuration in list(world._stores.get("Brain", {}).items()):
        if world.is_alive(entity):
            world.actions.submit(entity, configuration.get_policy().decide(world, entity))


__all__ = ["Decision", "Policy", "BRAINS", "BRAIN_FUNCTIONS", "brain", "brain_function", "make_policy", "Brain", "RandomWalk", "SeekField", "GoToBrain", "CallableBrain", "RuleBrain", "brain_system"]
