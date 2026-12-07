"""Rule request forms validate data without executing handlers or delegates."""
from copy import deepcopy

import pytest

from simworld import Move, Position, World
from simworld.actions import ActionDef
from simworld.brains import BRAINS, Policy, RuleBrain
from simworld.editor.errors import ValidationError
from simworld.editor.rule_actions import (action_choices, action_fields, validate_rule_spec,
                                          rule_actions, replace_rule_actions, rule_presets, append_preset)


@pytest.fixture
def world():
    world = World(12, 12, seed=9)
    world.define_layer('food', default=3.)
    return world


@pytest.mark.parametrize('name', ['move', 'MoveTo', 'GoTo', 'consume', 'emit', 'attack', 'reproduce'])
def test_builtin_fields_reflect_actual_request_signature_without_construction(world, name):
    infos = action_fields(world, name)
    values = {field.name: field.default for field in infos}
    values.update({field.name: 2. for field in infos if field.meta['required']})
    if 'field' in values:
        values['field'] = 'food'
    spec = validate_rule_spec(world, {'action': name, **values})
    entity = world.spawn(Position(1, 1))
    policy = RuleBrain([{'do': spec}])
    request = policy.decide(world, entity)[0]
    assert request.kind == world.actions.find(name).name


@pytest.mark.parametrize('spec', [
    {}, {'action': 'move', 'brain': 'random_walk'}, {'action': 'missing'},
    {'action': 5}, {'action': 'move', 'bad': 1}, {'action': 'move_to', 'x': 2},
    {'action': 'move', 'dx': float('inf')}, {'action': 'consume', 'field': 'missing'},
    {'action': 'attack', 'target': True}, {'action': 'attack', 'target': 1.0},
    {'action': 'attack', 'target': -1}, {'action': 'attack', 'target': 1},
    {'brain': 'random_walk', 'step': -1}, {'brain': 'seek_field', 'field': 'missing'},
    {'brain': 'rule', 'rules': []},
])
def test_invalid_requests_reject_without_rng_or_world_edits(world, spec):
    from simworld.editor import world_fingerprint
    before, rng = world_fingerprint(world), deepcopy(world.rng.bit_generator.state)
    with pytest.raises(ValidationError):
        validate_rule_spec(world, spec)
    assert before == world_fingerprint(world) and rng == world.rng.bit_generator.state


def test_custom_action_and_delegate_are_advanced_without_calling_them(world):
    calls = []
    class Request:
        def __init__(self, **values):
            calls.append('request')
    class Delegate(Policy):
        def __init__(self, **values):
            calls.append('delegate')
    world.actions.register(ActionDef('custom', cls=Request))
    BRAINS.register('form_custom', Delegate)
    try:
        assert 'custom' not in action_choices(world)
        for spec in ({'action': 'custom'}, {'brain': 'form_custom'}):
            with pytest.raises(ValidationError, match='Advanced'):
                validate_rule_spec(world, spec)
        params = {'rules': [{'when': 'x > 0', 'do': {'action': 'custom'}}]}
        assert replace_rule_actions(world, params, 0, rule_actions(params, 0)) == params
        assert not calls
    finally:
        BRAINS.unregister('form_custom')


def test_full_width_attack_reference_is_exact_and_stale_target_rejects(world):
    world._alloc.generations.append(2**40)
    world._alloc.alive.append(False)
    world._alloc.free.append(0)
    target = world.spawn()
    assert target > 2**64
    assert validate_rule_spec(world, {'action': 'attack', 'target': target})['target'] == target
    world.despawn(target)
    with pytest.raises(ValidationError, match='live'):
        validate_rule_spec(world, {'action': 'attack', 'target': target})


def test_replace_actions_preserves_other_rule_fields_and_envelope(world):
    params = {'rules': {'rules': [{'when': 'x < 4', 'do': {'action': 'move', 'dx': 1}, 'note': [1]}],
                        'aliases': {'horizontal': 'Position.x'}}, 'aliases': None}
    source = deepcopy(params)
    result = replace_rule_actions(world, params, 0, [{'action': 'move', 'dy': 2}, {'brain': 'random_walk', 'step': 0}])
    assert params == source and result['rules']['aliases'] == source['rules']['aliases']
    assert result['rules']['rules'][0]['when'] == 'x < 4'
    assert result['rules']['rules'][0]['note'] == [1]
    entity = world.spawn(Position())
    assert RuleBrain(result['rules']).decide(world, entity)[0] == Move(0, 2)


def test_examples_are_detached_valid_existing_grammar_without_browsing_rng(world):
    before = deepcopy(world.rng.bit_generator.state)
    presets = rule_presets(world)
    assert {'Idle', 'Move right', 'Seek a field when hungry'} <= presets.keys()
    for name in presets:
        original = {'rules': {'rules': [], 'aliases': {'horizontal': 'Position.x'}}}
        result = append_preset(world, original, name)
        assert not original['rules']['rules']
        RuleBrain(result['rules'])
        for rule in result['rules']['rules']:
            for spec in rule['do'] if isinstance(rule['do'], list) else [rule['do']]:
                validate_rule_spec(world, spec)
    assert before == world.rng.bit_generator.state
    assert append_preset(world, {'rules': []}, 'Move right')['rules'][0]['do']['dx'] == .25


def test_registered_replacements_do_not_receive_invented_builtin_forms(world):
    from simworld.actions import Custom
    world.actions.register(ActionDef('move', cls=Custom))
    assert 'move' not in action_choices(world) and 'Move right' not in rule_presets(world)
    with pytest.raises(ValidationError, match='Advanced'):
        validate_rule_spec(world, {'action': 'move'})


def test_retained_advanced_request_can_move_beside_changed_supported_request(world):
    custom = {'action': 'custom_request', 'payload': {'unchanged': [1]}}
    params = {'rules': [{'do': [custom, {'action': 'move', 'dx': 1}]}]}
    result = replace_rule_actions(world, params, 0, [{'action': 'move', 'dx': 2}, custom])
    assert result['rules'][0]['do'][1] == custom
    with pytest.raises(ValidationError):
        replace_rule_actions(world, params, 0, [custom, custom])
