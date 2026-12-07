"""Detached forms for existing rule actions; no handlers/delegates execute here."""
from dataclasses import fields, MISSING

from ..actions import Move, MoveTo, GoTo, Consume, Emit, Attack, Reproduce
from ..registry import FieldInfo
from .errors import ValidationError
from .fields import coerce_value
from .policy_schemas import _json_copy, policy_schema, validate_policy_params
from .rule_conditions import rule_data
from .selection_tools import _equal

__all__ = ['action_choices', 'action_fields', 'validate_rule_spec', 'rule_actions',
           'replace_rule_actions', 'rule_presets', 'append_preset']

_ACTIONS = {cls.kind: cls for cls in (Move, MoveTo, GoTo, Consume, Emit, Attack, Reproduce)}


def action_choices(world):
    return tuple(name for name, cls in _ACTIONS.items()
                 if name in world.actions.defs and world.actions.defs[name].cls is cls)


def action_fields(world, name):
    """Reflect only known data requests, never custom action constructors."""
    try:
        definition = world.actions.find(name)
    except (AttributeError, TypeError, ValueError, LookupError) as error:
        raise ValidationError(f'Unknown action {name!r}.') from error
    cls = _ACTIONS.get(definition.name)
    if cls is None or definition.cls is not cls:
        raise ValidationError('This custom action has no typed form; retain it in Advanced JSON.')
    result = []
    layers = [key for key, layer in world.layers.items() if not layer.shape and layer.dtype.kind in 'biuf']
    for field in fields(cls):
        required = field.default is MISSING
        default = None if required else field.default
        kind = 'entity' if field.name == 'target' else 'str' if field.name == 'field' else 'float'
        meta = {'required': required}
        if kind == 'entity':
            meta['widget'] = 'entity'
        if field.name == 'field':
            meta.update(widget='choice', choices=layers)
        minimum = 0 if field.name in ('amount', 'damage', 'range', 'steal') and cls is not Emit else None
        result.append(FieldInfo(field.name, kind, default, min=minimum, meta=meta))
    return tuple(result)


def validate_rule_spec(world, spec):
    """Validate a supported request or delegation without instantiating it."""
    spec = _json_copy(spec, 'Rule action')
    if not isinstance(spec, dict) or (('action' in spec) == ('brain' in spec)):
        raise ValidationError('Each request needs exactly one action or brain name.')
    if 'brain' in spec:
        kind = spec['brain']
        if kind == 'rule' or policy_schema(kind, world) is None:
            raise ValidationError('This delegate requires Advanced JSON; choose a supported built-in policy.')
        values = validate_policy_params(world, kind, {key: value for key, value in spec.items() if key != 'brain'})
        return {'brain': kind, **values}
    name = spec['action']
    definitions = action_fields(world, name)
    unknown = spec.keys() - {'action', *(field.name for field in definitions)}
    if unknown:
        raise ValidationError(f'Unknown action parameters: {sorted(unknown)}.')
    result = {'action': world.actions.find(name).name}
    for field in definitions:
        if field.meta['required'] and field.name not in spec:
            raise ValidationError(f'{name}.{field.name}: a value is required.')
        value = spec.get(field.name, field.default)
        if field.name == 'target':
            if type(value) is not int or value < 0 or (value and not world.is_alive(value)):
                raise ValidationError('Attack target must be zero or an exact live entity ID.')
        result[field.name] = coerce_value(field, value, label=f'{name}.{field.name}')
    return result


def rule_actions(params, index):
    rules, _ = rule_data(params)
    if type(index) is not int or not 0 <= index < len(rules):
        raise ValidationError('Choose an existing rule.')
    raw = rules[index]['do']
    result = raw if isinstance(raw, list) else [raw]
    if any(not isinstance(spec, dict) or (('action' in spec) == ('brain' in spec)) for spec in result):
        raise ValidationError('Unsupported actions remain available in Advanced JSON.')
    return tuple(result)


def replace_rule_actions(world, params, index, specs):
    copied = _json_copy(params, 'Rule parameters')
    old = rule_actions(copied, index)
    if isinstance(specs, (str, bytes, dict)):
        raise ValidationError('Actions must be an ordered sequence of requests.')
    proposed = _json_copy(list(specs), 'Rule actions')
    if _equal(list(old), proposed):
        return copied
    remaining, prepared = list(old), []
    for spec in proposed:
        match = next((i for i, previous in enumerate(remaining) if _equal(previous, spec)), None)
        if match is not None:
            # An untouched custom/stale request stays readable and may move;
            # only changed/new requests need a supported authoring form.
            prepared.append(remaining.pop(match))
        else:
            prepared.append(validate_rule_spec(world, spec))
    target = copied['rules']
    if isinstance(target, dict):
        target = target['rules']
    target[index]['do'] = prepared
    return copied


def rule_presets(world):
    """Small examples of the existing first-match grammar, returned detached."""
    presets = {'Idle': [{'do': []}]}
    if 'move' in action_choices(world):
        presets['Move right'] = [{'do': {'action': 'move', 'dx': .25, 'dy': 0.}}]
    schema = policy_schema('seek_field', world)
    if schema is not None and policy_schema('random_walk', world) is not None:
        layers = schema.params[0].choices
        if layers:
            field = 'food' if 'food' in layers else layers[0]
            presets['Seek a field when hungry'] = [
                {'when': 'energy < 20', 'do': {'brain': 'seek_field', 'field': field}},
                {'do': {'brain': 'random_walk'}},
            ]
    return presets


def append_preset(world, params, name):
    copied = _json_copy(params, 'Rule parameters')
    rule_data(copied)
    presets = rule_presets(world)
    if name not in presets:
        raise ValidationError('Choose an available rule example.')
    for rule in presets[name]:
        for spec in rule['do'] if isinstance(rule['do'], list) else [rule['do']]:
            validate_rule_spec(world, spec)
    target = copied['rules']
    if isinstance(target, dict):
        target.setdefault('rules', []).extend(presets[name])
    else:
        target.extend(presets[name])
    return copied
