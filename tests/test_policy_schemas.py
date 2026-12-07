"""Editor policy descriptions match constructors without executing behavior."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
import inspect

import numpy as np
import pytest

from simworld import Brain, Position, World
from simworld.brains import (BRAINS, BRAIN_FUNCTIONS, CallableBrain, GoToBrain, Policy,
                             RandomWalk, RuleBrain, SeekField, brain, brain_function)
from simworld.editor import ValidationError
from simworld.editor.policy_schemas import (POLICY_SCHEMA_VERSION, PolicyParameter, PolicySchema,
                                           policy_schema, validate_policy_params)
from tests.editor_helpers import state


@pytest.fixture(autouse=True)
def restore_policy_registries():
    snapshots = [(registry, dict(registry.items())) for registry in (BRAINS, BRAIN_FUNCTIONS)]
    yield
    for registry, snapshot in snapshots:
        for name in registry.names():
            registry.unregister(name)
        for name, value in snapshot.items():
            registry.register(name, value)


@pytest.fixture
def world():
    instance = World(8, 6, seed=71)
    instance.define_terrain('land', 0)
    instance.fill_terrain('land')
    instance.define_layer('food', dtype='float32', default=.5)
    instance.define_layer('count', dtype='uint64', default=1)
    instance.define_layer('mask', dtype='bool', default=True)
    instance.define_layer('vector', dtype='float32', shape=(2,), default=(1, 2))
    instance.define_layer('complex', dtype='complex64')
    instance.define_layer('objects', dtype='object')
    return instance


@pytest.mark.parametrize('kind,cls', [
    ('random_walk', RandomWalk), ('seek_field', SeekField), ('go_to', GoToBrain),
    ('callable', CallableBrain), ('rule', RuleBrain),
])
def test_parameter_names_order_required_flags_and_defaults_match_actual_constructors(kind, cls):
    schema = policy_schema(kind)
    assert isinstance(schema, PolicySchema) and schema.version == POLICY_SCHEMA_VERSION == 1
    assert schema.kind == kind and schema.doc
    signature = inspect.signature(cls)
    assert tuple(parameter.info.name for parameter in schema.params) == tuple(signature.parameters)
    for parameter in schema.params:
        assert isinstance(parameter, PolicyParameter)
        original = signature.parameters[parameter.info.name]
        assert parameter.required == (original.default is inspect.Parameter.empty)
        if not parameter.required:
            assert parameter.default == original.default
            assert parameter.info.default == original.default


def test_schema_records_are_frozen_but_fresh_metadata_does_not_alias():
    first, second = policy_schema('random_walk'), policy_schema('random_walk')
    with pytest.raises(FrozenInstanceError):
        first.kind = 'changed'
    with pytest.raises(FrozenInstanceError):
        first.params[0].nullable = False
    first.params[0].info.meta['changed'] = ['draft']
    assert second.params[0].info.meta == {}
    assert first.params[0].nullable and first.params[0].default is None


def test_dynamic_choices_include_scalar_real_layers_and_registered_functions_without_execution(world):
    calls = []

    @brain_function('schema_rest')
    def rest(world, entity):
        calls.append('called')
        raise RuntimeError('Browsing must not execute a brain function')

    before = state(world)
    field = policy_schema('seek_field', world).params[0]
    function = policy_schema('callable', world).params[0]
    assert field.choices_source == 'layers'
    assert field.choices == ('count', 'food', 'mask', 'terrain')
    assert function.choices_source == 'brain_functions' and 'schema_rest' in function.choices
    assert validate_policy_params(world, 'callable', {'fn': 'schema_rest'}) == {'fn': 'schema_rest'}
    assert not calls and state(world) == before
    world.layers.pop('food')
    assert 'food' not in policy_schema('seek_field', world).params[0].choices


def test_full_normalized_defaults_automatic_step_and_outside_navigation_destination(world):
    assert validate_policy_params(world, 'random_walk', {}) == {'step': None}
    assert validate_policy_params(world, 'random_walk', {'step': 0}) == {'step': 0.}
    assert validate_policy_params(world, 'seek_field', {'field': 'food'}) == {
        'field': 'food', 'radius': 3, 'bite': 1., 'eat_threshold': .05,
        'min_signal': .001, 'avoid_impassable': True, 'eat': True,
    }
    assert validate_policy_params(world, 'go_to', {'x': -10, 'y': 999}) == {
        'x': -10., 'y': 999., 'arrive': .1, 'retry': 20,
    }
    assert validate_policy_params(world, 'go_to', {'x': 1, 'y': 2, 'retry': 0, 'arrive': 0})['retry'] == 0


@pytest.mark.parametrize('kind,params,match', [
    ('seek_field', {}, 'field'), ('go_to', {'x': 1}, 'y'), ('go_to', {'y': 1}, 'x'),
    ('callable', {}, 'fn'), ('rule', {}, 'rules'),
    ('random_walk', {'speed': 1}, 'Unknown parameters'),
    ('seek_field', {'field': 'food', 'wrong': 2}, 'Unknown parameters'),
    ('random_walk', [], 'mapping'), ('random_walk', {1: 2}, 'names'),
    ('missing', {}, 'Unknown policy'), (True, {}, 'Unknown policy'),
])
def test_missing_unknown_and_malformed_parameters_fail_before_live_changes(world, kind, params, match):
    before = state(world)
    with pytest.raises(ValidationError, match=match):
        validate_policy_params(world, kind, params)
    assert state(world) == before


@pytest.mark.parametrize('kind,params', [
    ('random_walk', {'step': -1}), ('random_walk', {'step': True}),
    ('random_walk', {'step': '1'}), ('random_walk', {'step': float('nan')}),
    ('random_walk', {'step': float('inf')}),
    ('seek_field', {'field': 'food', 'radius': 1.}),
    ('seek_field', {'field': 'food', 'radius': True}),
    ('seek_field', {'field': 'food', 'radius': -1}),
    ('seek_field', {'field': 'food', 'bite': -1}),
    ('seek_field', {'field': 'food', 'eat_threshold': -1}),
    ('seek_field', {'field': 'food', 'min_signal': -1}),
    ('seek_field', {'field': 'food', 'avoid_impassable': 1}),
    ('seek_field', {'field': 'food', 'eat': 0}),
    ('seek_field', {'field': 'food', 'eat': None}),
    ('go_to', {'x': float('nan'), 'y': 1}),
    ('go_to', {'x': 1, 'y': float('inf')}),
    ('go_to', {'x': True, 'y': 1}),
    ('go_to', {'x': 1, 'y': 2, 'arrive': -1}),
    ('go_to', {'x': 1, 'y': 2, 'retry': 1.}),
    ('go_to', {'x': 1, 'y': 2, 'retry': True}),
    ('go_to', {'x': 1, 'y': 2, 'retry': -1}),
])
def test_editor_numeric_and_boolean_restrictions_reject_invalid_values_without_mutation(world, kind, params):
    before = state(world)
    with pytest.raises(ValidationError):
        validate_policy_params(world, kind, params)
    assert state(world) == before


def test_strict_integer_accepts_numpy_integer_without_losing_integer_type(world):
    result = validate_policy_params(world, 'seek_field', {'field': 'food', 'radius': np.int64(4)})
    assert result['radius'] == 4 and type(result['radius']) is int


@pytest.mark.parametrize('field', ['vector', 'complex', 'objects', 'missing', None, 1])
def test_field_choice_must_exist_and_be_scalar_real_numeric(world, field):
    before = state(world)
    with pytest.raises(ValidationError):
        validate_policy_params(world, 'seek_field', {'field': field})
    assert state(world) == before


def test_numeric_terrain_is_a_supported_seek_layer(world):
    assert validate_policy_params(world, 'seek_field', {'field': 'terrain'})['field'] == 'terrain'
    assert validate_policy_params(world, 'seek_field', {'field': 'mask'})['field'] == 'mask'
    with pytest.raises(ValidationError, match='scalar boolean or real numeric'):
        validate_policy_params(None, 'seek_field', {'field': 'terrain'})


@pytest.mark.parametrize('fn', ['missing', None, 42, lambda world, entity: None])
def test_callable_authoring_requires_a_serializable_registered_name(world, fn):
    before = state(world)
    with pytest.raises(ValidationError):
        validate_policy_params(world, 'callable', {'fn': fn})
    assert state(world) == before


@pytest.mark.parametrize('kind', ['random_walk', 'seek_field', 'go_to', 'callable', 'rule'])
def test_replaced_builtin_classes_have_advanced_fallback_instead_of_wrong_schema(world, kind):
    calls = []

    @brain(kind)
    class Replacement(Policy):
        def __init__(self, **params):
            calls.append(params)
            raise RuntimeError('No custom policy construction during validation')

    assert policy_schema(kind, world) is None
    supplied = {'custom': {'items': [None, True, 2**63 + 1, 1.25]}}
    result = validate_policy_params(world, kind, supplied)
    assert result == supplied and result is not supplied
    result['custom']['items'].append(9)
    assert len(supplied['custom']['items']) == 4 and not calls


def test_custom_fallback_and_schema_lookup_never_construct_policies_or_invoke_copy_hooks(world, monkeypatch):
    calls = []

    @brain('schema_custom')
    class CustomPolicy(Policy):
        def __init__(self, required):
            calls.append('constructor')
            raise RuntimeError('Do not execute custom constructors')

    class Opaque:
        def __deepcopy__(self, memo):
            calls.append('copy')
            raise RuntimeError('Do not execute opaque hooks')

    def forbidden(*args, **kwargs):
        calls.append('builtin constructor')
        raise RuntimeError('No need to instantiate this policy')

    monkeypatch.setattr(RandomWalk, '__init__', forbidden)
    before = state(world)
    assert policy_schema('schema_custom') is None and policy_schema('unknown') is None
    assert validate_policy_params(world, 'schema_custom', {'arbitrary': [1, False]}) == {'arbitrary': [1, False]}
    assert validate_policy_params(world, 'random_walk', {'step': 3}) == {'step': 3.}
    with pytest.raises(ValidationError, match='unsupported'):
        validate_policy_params(world, 'schema_custom', {'opaque': Opaque()})
    assert state(world) == before and not calls


@pytest.mark.parametrize('value', [float('nan'), float('inf'), {1: 'nontext key'}, (1, 2), object()])
def test_custom_advanced_parameters_are_finite_json_only(world, value):
    @brain('schema_json')
    class CustomPolicy(Policy):
        pass

    with pytest.raises(ValidationError):
        validate_policy_params(world, 'schema_json', {'value': value})


def test_custom_cyclic_parameters_reject_cleanly_without_deepcopy_execution(world):
    @brain('schema_cycle')
    class CustomPolicy(Policy):
        pass

    values = []
    values.append(values)
    with pytest.raises(ValidationError, match='cycles'):
        validate_policy_params(world, 'schema_cycle', {'value': values})


def test_rule_list_and_envelope_preserve_conditions_actions_alias_precedence_and_detach(world):
    rules = [{'when': [{'lhs': 'x', 'op': '>=', 'rhs': 2}, "terrain != 'wet and cold'"],
              'do': [{'action': 'move', 'dx': 1}, {'brain': 'random_walk', 'step': 0}],
              'label': 'Retained metadata'}]
    result = validate_policy_params(world, 'rule', {'rules': rules})
    assert result == {'rules': rules, 'aliases': None}
    result['rules'][0]['do'][0]['dx'] = 99
    assert rules[0]['do'][0]['dx'] == 1
    envelope = {'rules': [{'when': 'level > 0', 'do': {'action': 'move'}}],
                'aliases': {'level': 'Energy.value'}}
    result = validate_policy_params(world, 'rule', {'rules': envelope})
    assert result == {'rules': envelope, 'aliases': None}
    # Explicit aliases override an envelope's aliases, exactly as RuleBrain does.
    override = {'level': 'Position.x'}
    result = validate_policy_params(world, 'rule', {'rules': envelope, 'aliases': override})
    assert result['rules'] == envelope and result['aliases'] == override


def test_rule_empty_aliases_and_none_are_distinct_without_silently_dropping_envelope_data(world):
    envelope = {'rules': [{'when': 'level > 0', 'do': {'action': 'move'}}],
                'aliases': {'level': 'Energy.value'}}
    assert validate_policy_params(world, 'rule', {'rules': envelope})['aliases'] is None
    with pytest.raises(ValidationError, match='operand'):
        validate_policy_params(world, 'rule', {'rules': envelope, 'aliases': {}})
    with pytest.raises(ValidationError, match='unsupported envelope keys.*no data was discarded'):
        validate_policy_params(world, 'rule', {'rules': {**envelope, 'future': {'retained': True}}})


@pytest.mark.parametrize('params', [
    {'rules': 3}, {'rules': None}, {'rules': [], 'aliases': []},
    {'rules': [{}]}, {'rules': [{'do': {}}]},
    {'rules': [{'when': 'x = 2', 'do': {'action': 'move'}}]},
    {'rules': [{'when': 'x > 1 or x < 0', 'do': {'action': 'move'}}]},
    {'rules': [{'when': {'lhs': 'terrain', 'op': '==', 'rhs': 'land'}, 'do': {'action': 'move'}}]},
    {'rules': [{'when': 'a > 0', 'do': {'action': 'move'}}], 'aliases': {'a': 'b', 'b': 'a'}},
])
def test_rule_configuration_uses_existing_parser_and_rejects_invalid_grammar(world, params):
    before = state(world)
    with pytest.raises(ValidationError):
        validate_policy_params(world, 'rule', params)
    assert state(world) == before


def test_rule_validation_compiles_without_rng_draws_delegate_constructors_or_action_execution(world):
    calls = []

    @brain('schema_delegate')
    class Delegate(Policy):
        def __init__(self):
            calls.append('delegate constructor')
            raise RuntimeError('Only compilation is permitted')

        def decide(self, world, entity):
            calls.append('decision')
            raise RuntimeError('Only compilation is permitted')

    before = state(world)
    params = {'rules': [
        {'when': "random < 1 and terrain == 'land'", 'do': {'brain': 'schema_delegate'}},
        {'when': None, 'do': {'action': 'missing_lazy_action', 'opaque_payload': 2}},
    ]}
    result = validate_policy_params(world, 'rule', params)
    assert result['rules'] == params['rules'] and result['aliases'] is None
    assert state(world) == before and not calls


def test_schema_browsing_and_validation_preserve_warmed_policy_cache_and_live_rng(world):
    entity = world.spawn(Position(2, 2), Brain.of('go_to', x=5, y=4))
    configuration = world.get(entity, Brain)
    cache = configuration.get_policy()
    cache.state, cache._retry_at = 'no_path', 99
    world.rng.random(7)
    before = state(world)
    for kind in ('random_walk', 'seek_field', 'go_to', 'callable', 'rule'):
        policy_schema(kind, world)
    validate_policy_params(world, 'random_walk', {'step': None})
    validate_policy_params(world, 'seek_field', {'field': 'food'})
    validate_policy_params(world, 'rule', {'rules': [{'when': 'random < 1', 'do': {'action': 'move'}}]})
    assert configuration.policy is cache and cache._retry_at == 99 and cache.state == 'no_path'
    assert state(world) == before
