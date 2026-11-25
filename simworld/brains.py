"""Policy registration and lazy, per-component runtime policy caches."""

from __future__ import annotations

from copy import deepcopy
import typing as t

from .actions import Action
from .errors import ConfigError, SerializationError, UnknownBrainError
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

    def get_policy(self) -> Policy:
        if self.policy is None:
            self.policy = make_policy(self.kind, **self.params)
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
            return result
        if callable(kind):
            registered = next((name for name, fn in BRAIN_FUNCTIONS.items() if fn is kind), None)
            return cls("callable", {**deepcopy(params), "fn": registered if registered is not None else kind})
        raise ConfigError("Brain.of expects a policy kind, Policy instance or decision function.")


__all__ = ["Decision", "Policy", "BRAINS", "BRAIN_FUNCTIONS", "brain", "brain_function", "make_policy", "Brain"]
