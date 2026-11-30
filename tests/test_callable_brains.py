"""Named and direct functions share the policy interface and action stage."""

import pytest

from simworld import Brain, Move, Position, World, brain_function, make_policy
from simworld.brains import BRAIN_FUNCTIONS
from simworld.errors import ConfigError, SerializationError
from simworld.registry import component_to_dict


@pytest.fixture(autouse=True)
def restore_functions():
    before = dict(BRAIN_FUNCTIONS.items())
    yield
    for name in BRAIN_FUNCTIONS.names():
        BRAIN_FUNCTIONS.unregister(name)
    for name, function in before.items():
        BRAIN_FUNCTIONS.register(name, function)


def test_named_and_direct_callable_policies_decide_without_mutating_world():
    @brain_function('callable_test')
    def choose(world, entity):
        return [Move(1, 0), Move(0, 1)]

    world = World(shuffle_actions=False)
    entity = world.spawn(Position())
    for fn in ('callable_test', choose):
        policy = make_policy('callable', fn=fn)
        assert policy.decide(world, entity) == [Move(1, 0), Move(0, 1)]
        assert world.get(entity, Position) == Position()
    world.add(entity, Brain.of(choose))
    world.step()
    assert world.get(entity, Position) == Position(1, 1)


def test_unregistered_callable_executes_but_cannot_serialize():
    world = World()
    configuration = Brain.of(lambda w, e: Move(1, 0))
    entity = world.spawn(Position(), configuration)
    world.step()
    assert world.get(entity, Position).x == 1
    with pytest.raises(SerializationError):
        component_to_dict(configuration)


def test_named_callable_roundtrip_rebuilds_without_runtime_policy():
    @brain_function('rest')
    def rest(world, entity):
        return None

    configuration = Brain.of(rest)
    assert configuration.get_policy().decide(None, 1) is None
    data = component_to_dict(configuration)
    assert data == {'kind': 'callable', 'params': {'fn': 'rest'}}
    rebuilt = Brain(**data)
    assert rebuilt.policy is None
    assert rebuilt.get_policy().decide(None, 1) is None


@pytest.mark.parametrize('fn', [None, 42, 'unknown_function'])
def test_invalid_callable_configuration_fails_at_construction(fn):
    with pytest.raises(ConfigError, match='callable|function'):
        make_policy('callable', fn=fn)
