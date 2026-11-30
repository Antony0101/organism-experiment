"""First-match decisions, action construction and retained delegated policy state."""

import json

import pytest

from simworld import Brain, Consume, Custom, Move, MoveTo, Policy, Position, World, brain, make_policy
from simworld.actions import ActionDef
from simworld.brains import BRAINS
from simworld.errors import ActionError, ConfigError
from simworld.registry import component_to_dict


def test_first_match_builds_action_lists_via_case_insensitive_class_names():
    world = World()
    entity = world.spawn(Position(1, 2))
    policy = make_policy('rule', rules=[
        {'when': 'x < 0', 'do': {'action': 'move', 'dx': -1}},
        {'when': 'x == 1', 'do': [{'action': 'MOVE_TO', 'x': 3, 'y': 4}, {'action': 'Consume', 'field': 'food', 'amount': 2}]},
        {'do': {'action': 'Move', 'dy': 99}},
    ])
    assert policy.decide(world, entity) == [MoveTo(3, 4), Consume('food', 2)]
    assert world.get(entity, Position) == Position(1, 2) and not world.actions.queue
    assert make_policy('rule', rules=[{'when': 'x < 0', 'do': {'action': 'move'}}]).decide(world, entity) is None


def test_rule_json_dict_and_component_configuration_agree(tmp_path):
    from simworld.brains import RuleBrain
    data = {'aliases': {'horizontal': 'Position.x'}, 'rules': [
        {'when': 'horizontal < 5', 'do': {'action': 'move', 'dx': 1}},
    ]}
    path = tmp_path / 'rules.json'
    path.write_text(json.dumps(data))
    world = World()
    entity = world.spawn(Position())
    direct, loaded = RuleBrain(data), RuleBrain.from_json(path)
    assert direct.decide(world, entity) == loaded.decide(world, entity) == [Move(1, 0)]
    configuration = Brain.of(direct)
    encoded = component_to_dict(configuration)
    assert encoded['params'] == data
    world.add(entity, Brain(**encoded))
    world.step()
    assert world.get(entity, Position).x == 1


def test_delegated_policy_state_is_retained_and_instances_are_independent():
    @brain('rule_counter')
    class Counter(Policy):
        def __init__(self, step=1):
            super().__init__(step=step)
            self.n, self.step = 0, step

        def decide(self, world, entity):
            self.n += 1
            return Move(self.n * self.step, 0)

    try:
        world = World()
        entity = world.spawn()
        first = make_policy('rule', rules=[{'do': {'brain': 'rule_counter', 'step': 2}}])
        second = make_policy('rule', **first.params)
        assert first.decide(world, entity) == [Move(2, 0)]
        assert first.decide(world, entity) == [Move(4, 0)]
        assert second.decide(world, entity) == [Move(2, 0)]
    finally:
        BRAINS.unregister('rule_counter')


@pytest.mark.parametrize('spec', [{'action': 'unknown'}, {'action': 'move', 'bad': 1}, {'action': 'MoveTo', 'x': 1},
                                 {'brain': 'unknown'}, {'brain': 'random_walk', 'bad': 1}])
def test_bad_action_or_delegation_names_and_arguments_raise_config_errors(spec):
    policy = make_policy('rule', rules=[{'do': spec}])
    world = World()
    with pytest.raises(ConfigError):
        policy.decide(world, world.spawn())


def test_function_custom_actions_construct_payloads_and_goto_is_submitted():
    world = World()
    world.actions.register(ActionDef('remember', lambda w, e, a: w.resources.update(value=a.value), cls=Custom))
    entity = world.spawn()
    policy = make_policy('rule', rules=[{'do': {'action': 'remember', 'value': 7}}])
    world.act(entity, policy.decide(world, entity))
    world.step()
    assert world.resources['value'] == 7
    requests = make_policy('rule', rules=[{'do': {'action': 'GoTo', 'x': 2, 'y': 3}}]).decide(world, entity)
    world.act(entity, requests)
    world.step()
    assert world.actions.rejected['go_to', 'blocked'] == 1  # Entity has no Position.
