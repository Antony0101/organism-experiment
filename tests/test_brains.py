"""Policy registration, lazy caches and serializable Brain configuration."""

from copy import deepcopy
import dataclasses as dc

import pytest

from simworld import Move
from simworld.brains import (
    BRAINS, BRAIN_FUNCTIONS, Brain, Policy, brain, brain_function, make_policy,
)
from simworld.errors import ConfigError, SerializationError, UnknownBrainError
from simworld.registry import COMPONENTS, component_to_dict


@pytest.fixture(autouse=True)
def restore_policy_registries():
    snapshots = [(registry, dict(registry.items())) for registry in (BRAINS, BRAIN_FUNCTIONS)]
    yield
    for registry, snapshot in snapshots:
        for name in registry.names():
            registry.unregister(name)
        for name, value in snapshot.items():
            registry.register(name, value, replace=True)


def test_brain_defaults_are_independent_and_runtime_policy_is_not_serialized():
    first, second = Brain(), Brain()
    assert first.kind == "random_walk" and first.policy is None
    first.params["changed"] = 1
    assert second.params == {}
    field = next(field for field in COMPONENTS.get("Brain").fields if field.name == "policy")
    assert not field.serialize
    assert not next(field for field in dc.fields(Brain) if field.name == "policy").init
    assert component_to_dict(second) == {"kind": "random_walk", "params": {}}


def test_custom_policy_builds_lazily_and_rebuilds_after_config_edits():
    built = []

    @brain("test_walk")
    class Walk(Policy):
        def __init__(self, step=1):
            super().__init__(step=step)
            self.step = step
            built.append(step)

        def decide(self, world, entity):
            return Move(self.step, 0)

    component = Brain.of("test_walk", step=2)
    assert built == []
    policy = component.get_policy()
    assert built == [2] and policy.decide(None, 0) == Move(2, 0)
    component.params["step"] = 9
    assert component.get_policy() is not policy and built == [2, 9]
    assert component.get_policy().decide(None, 0) == Move(9, 0)
    assert component_to_dict(component) == {"kind": "test_walk", "params": {"step": 9}}


def test_bad_policy_constructors_are_config_errors_and_unknown_names_are_helpful():
    @brain("strict")
    class Strict(Policy):
        def __init__(self, required):
            super().__init__(required=required)

    with pytest.raises(ConfigError, match="strict"):
        make_policy("strict", unknown=3)
    with pytest.raises(UnknownBrainError, match="strict"):
        make_policy("strcit")


def test_policy_instances_and_component_deepcopies_keep_independent_state():
    @brain("stateful")
    class Stateful(Policy):
        def __init__(self):
            super().__init__()
            self.visited = []

    original = Stateful()
    first, second = Brain.of(original), Brain.of(original)
    first.get_policy().visited.append(1)
    copied = deepcopy(first)
    copied.get_policy().visited.append(2)
    assert original.visited == [] and second.get_policy().visited == []
    assert first.get_policy().visited == [1] and copied.get_policy().visited == [1, 2]


def test_callable_names_are_registered_and_unregistered_functions_cannot_serialize():
    @brain_function("choose")
    def choose(world, entity):
        return Move(1, 0)

    assert BRAIN_FUNCTIONS.get("choose") is choose
    registered = Brain.of(choose)
    assert component_to_dict(registered) == {"kind": "callable", "params": {"fn": "choose"}}
    unregistered = Brain.of(lambda w, e: None)
    with pytest.raises(SerializationError, match="register|Register"):
        unregistered._check_serializable()
    with pytest.raises(SerializationError):
        component_to_dict(Brain("callable", {"fn": None}))


def test_policy_decorator_replaces_registrations_and_of_rejects_invalid_inputs():
    @brain("replaceable")
    class First(Policy):
        pass

    @brain("replaceable")
    class Second(Policy):
        pass

    assert BRAINS.get("replaceable") is Second and Second.name == "replaceable"
    with pytest.raises(ConfigError):
        Brain.of(123)
