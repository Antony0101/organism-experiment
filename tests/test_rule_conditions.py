"""Compile declarative conditions without executing arbitrary Python."""

from copy import deepcopy

import numpy as np
import pytest

from simworld import Position, World, make_policy
from simworld.errors import ConfigError


def evaluate(when, world, entity, aliases=None):
    from simworld.brains import DEFAULT_ALIASES, _compile_when
    return all(condition(world, entity) for condition in
               _compile_when(when, {**DEFAULT_ALIASES, **(aliases or {})}))


@pytest.mark.parametrize('when', ['x >= 2 and y < 4', ['Position.x == 2', {'lhs': 'y', 'op': '!=', 'rhs': 9}],
                                 {'lhs': 2, 'op': '<=', 'rhs': 'x'}, None])
def test_string_list_dict_and_unconditional_forms(when):
    world = World()
    entity = world.spawn(Position(2, 3))
    assert evaluate(when, world, entity)
    assert not evaluate('x > 2', world, entity)


def test_component_field_terrain_alias_and_missing_component_operands(clean_components):
    from simworld import Energy

    world = World(3, 3)
    world.define_terrain('wet and cold', 0)
    world.fill_terrain('wet and cold')
    world.define_field('food', initial=0.5)
    entity = world.spawn(Position(1, 1), Energy(7, 10))
    assert evaluate("energy == 7 and field:food > 0.1 and terrain == 'wet and cold'", world, entity)
    assert evaluate('level == 7', world, entity, {'level': 'nested', 'nested': 'Energy.value'})
    assert not evaluate('Age.value != 0', world, entity)
    assert not evaluate('Energy.missing == 0', world, entity)
    assert not evaluate('x == 0', world, world.spawn())


def test_random_operand_draws_only_on_evaluation_and_and_short_circuits():
    world = World(seed=9)
    entity = world.spawn(Position())
    before = deepcopy(world.rng.bit_generator.state)
    from simworld.brains import _compile_when
    compiled = _compile_when('random < 1', {})
    assert world.rng.bit_generator.state == before
    assert compiled[0](world, entity)
    expected = np.random.default_rng(9)
    expected.random()
    assert world.rng.bit_generator.state == expected.bit_generator.state
    state = deepcopy(world.rng.bit_generator.state)
    assert not evaluate('x < 0 and random < 1', world, entity)
    assert world.rng.bit_generator.state == state


@pytest.mark.parametrize('when', ['x = 3', 'x <', 'unknown > 1', "__import__('os') == 1", 'x > 1 or x < 0',
                                 {'lhs': 'x', 'op': 'contains', 'rhs': 1}, {'lhs': 'x'}, 7, ['x > 0', None]])
def test_bad_conditions_raise_at_policy_construction(when):
    with pytest.raises(ConfigError):
        make_policy('rule', rules=[{'when': when, 'do': {'action': 'move'}}])


def test_rule_schema_alias_cycles_and_excess_depth_raise_at_construction():
    for rules in [[{}], [{'do': {}}], [{'do': {'action': 'move'}, 'when': 'a > 0'}]]:
        with pytest.raises(ConfigError):
            make_policy('rule', rules=rules, aliases={'a': 'b', 'b': 'a'})
    with pytest.raises(ConfigError, match='alias|Alias'):
        make_policy('rule', rules=[{'when': 'a0 > 0', 'do': {'action': 'move'}}],
                    aliases={f'a{i}': f'a{i+1}' for i in range(7)})


def test_conjunction_keyword_in_field_name_and_five_alias_expansions_are_valid():
    world = World(3, 3)
    world.define_field('and', initial=1)
    entity = world.spawn(Position(2, 1))
    assert evaluate('field:and > 0 and x == 2', world, entity)
    aliases = {f'a{i}': f'a{i+1}' for i in range(4)}
    aliases['a4'] = 'Position.x'
    assert evaluate('a0 == 2', world, entity, aliases)
