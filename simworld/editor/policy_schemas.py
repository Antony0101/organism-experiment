"""Versioned editor descriptions for supported policy configuration.

These are parameter forms, separate from component data schemas. Validation is
metadata-only for custom policies: browsing or checking configuration never
constructs their classes, executes a delegate or draws the simulation RNG.
Nonnegative numeric bounds below are editor authoring restrictions; the engine
constructors themselves intentionally accept a broader runtime API.
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass
from math import isfinite
from numbers import Integral

from ..brains import (BRAINS, BRAIN_FUNCTIONS, CallableBrain, GoToBrain, RandomWalk,
                      RuleBrain, SeekField)
from ..errors import ConfigError
from ..registry import FieldInfo
from .errors import ValidationError
from .fields import coerce_value

__all__ = ['POLICY_SCHEMA_VERSION', 'PolicyParameter', 'PolicySchema',
           'policy_schema', 'validate_policy_params']

POLICY_SCHEMA_VERSION = 1
_BUILTINS = {'random_walk': RandomWalk, 'seek_field': SeekField, 'go_to': GoToBrain,
             'callable': CallableBrain, 'rule': RuleBrain}


@dataclass(frozen=True)
class PolicyParameter:
    """A detached field description, default and optional dynamic choices."""

    info: FieldInfo
    required: bool = False
    default: object = None
    nullable: bool = False
    choices_source: str | None = None
    choices: tuple = ()


@dataclass(frozen=True)
class PolicySchema:
    """A versioned built-in parameter form, never a user component definition."""

    kind: str
    params: tuple[PolicyParameter, ...]
    doc: str = ''
    version: int = POLICY_SCHEMA_VERSION


def _parameter(name, type_name, default=None, *, required=False, nullable=False,
               minimum=None, tooltip='', choices_source=None, choices=()):
    info = FieldInfo(name, type_name, deepcopy(default), min=minimum, tooltip=tooltip)
    return PolicyParameter(info, required, deepcopy(default), nullable, choices_source, tuple(choices))


def _layer_choices(world):
    if world is None:
        return ()
    return tuple(sorted(name for name, layer in world.layers.items()
                        if layer.shape == () and layer.dtype.kind in 'biuf'))


def policy_schema(kind, world=None) -> PolicySchema | None:
    """Describe an unchanged built-in class; custom/unknown kinds return None.

    Registered replacements of a built-in name are custom policies. Describing
    them as the original constructor would invent unsupported parameters.
    Choices are resolved afresh without reading cells or constructing a policy.
    """
    if not isinstance(kind, str) or kind not in _BUILTINS or kind not in BRAINS:
        return None
    if BRAINS.get(kind) is not _BUILTINS[kind]:
        return None
    if kind == 'random_walk':
        params = (_parameter('step', 'float', None, nullable=True, minimum=0,
                             tooltip='Automatic uses Mover speed or world default speed times dt.'),)
    elif kind == 'seek_field':
        params = (
            _parameter('field', 'str', required=True, choices_source='layers', choices=_layer_choices(world),
                       tooltip='An existing scalar boolean or real numeric layer, including numeric terrain.'),
            _parameter('radius', 'int', 3, minimum=0, tooltip='Whole nonnegative cell radius.'),
            _parameter('bite', 'float', 1., minimum=0),
            _parameter('eat_threshold', 'float', .05, minimum=0),
            _parameter('min_signal', 'float', .001, minimum=0),
            _parameter('avoid_impassable', 'bool', True),
            _parameter('eat', 'bool', True),
        )
    elif kind == 'go_to':
        params = (
            _parameter('x', 'float', required=True, tooltip='World coordinate; unreachable/outside destinations are allowed.'),
            _parameter('y', 'float', required=True, tooltip='World coordinate; unreachable/outside destinations are allowed.'),
            _parameter('arrive', 'float', .1, minimum=0),
            _parameter('retry', 'int', 20, minimum=0, tooltip='Whole nonnegative retry interval in ticks.'),
        )
    elif kind == 'callable':
        params = (_parameter('fn', 'str', required=True, choices_source='brain_functions',
                             choices=tuple(sorted(BRAIN_FUNCTIONS.names())),
                             tooltip='A registered function name; choosing it does not run it.'),)
    else:
        params = (
            _parameter('rules', 'list', required=True, tooltip='Existing rule list or rules/aliases envelope.'),
            _parameter('aliases', 'dict', None, nullable=True, tooltip='Optional operand aliases.'),
        )
    return PolicySchema(kind, params, (_BUILTINS[kind].__doc__ or '').strip())


def _json_copy(value, label, active=None):
    """Detach finite JSON values without calling arbitrary __deepcopy__ hooks."""
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) is float:
        if not isfinite(value):
            raise ValidationError(f'{label}: JSON numbers must be finite.')
        return value
    if type(value) not in (list, dict):
        raise ValidationError(f'{label}: use finite JSON values; {type(value).__name__} is unsupported.')
    active = set() if active is None else active
    identity = id(value)
    if identity in active:
        raise ValidationError(f'{label}: JSON containers cannot contain cycles.')
    active.add(identity)
    try:
        if type(value) is list:
            return [_json_copy(item, f'{label}[{index}]', active) for index, item in enumerate(value)]
        if any(type(key) is not str for key in value):
            raise ValidationError(f'{label}: JSON object keys must be text.')
        return {key: _json_copy(item, f'{label}.{key}', active) for key, item in value.items()}
    finally:
        active.remove(identity)


def validate_policy_params(world, kind, params) -> dict:
    """Return detached validated parameters, filling built-in defaults.

    Custom registered classes retain an Advanced finite-JSON fallback and are
    not instantiated. Rule validation compiles the existing grammar using the
    original built-in class, but never evaluates conditions or delegates.
    """
    if not isinstance(kind, str) or kind not in BRAINS:
        raise ValidationError(f'Unknown policy {kind!r}; choose a registered policy.')
    if not isinstance(params, Mapping):
        raise ValidationError('Policy parameters must be a mapping.')
    if any(not isinstance(key, str) for key in params):
        raise ValidationError('Policy parameter names must be text.')
    schema = policy_schema(kind, world)
    if schema is None:
        return _json_copy(dict(params), f'{kind} parameters')
    definitions = {parameter.info.name: parameter for parameter in schema.params}
    unknown = params.keys() - definitions.keys()
    if unknown:
        raise ValidationError(f'Unknown parameters for {kind}: {sorted(unknown)!r}.')
    prepared = {}
    for name, parameter in definitions.items():
        if name not in params and parameter.required:
            raise ValidationError(f'{kind}.{name}: a value is required.')
        value = params[name] if name in params else deepcopy(parameter.default)
        if value is None:
            if not parameter.nullable:
                raise ValidationError(f'{kind}.{name}: a value is required.')
            prepared[name] = None
            continue
        if parameter.info.type == 'bool' and type(value) is not bool:
            raise ValidationError(f'{kind}.{name}: expected true or false.')
        if parameter.info.type == 'int' and (isinstance(value, bool) or not isinstance(value, Integral)):
            raise ValidationError(f'{kind}.{name}: expected a whole integer, not a decimal or boolean.')
        if kind == 'rule':
            prepared[name] = _json_copy(value, f'{kind}.{name}')
        else:
            prepared[name] = coerce_value(parameter.info, value, clamp=False, label=f'{kind}.{name}')
    if kind == 'seek_field':
        if world is None or prepared['field'] not in _layer_choices(world):
            raise ValidationError('seek_field.field: choose an existing scalar boolean or real numeric layer.')
    elif kind == 'callable':
        if prepared['fn'] not in BRAIN_FUNCTIONS:
            raise ValidationError('callable.fn: choose a registered brain function name.')
    elif kind == 'rule':
        rules, aliases = prepared['rules'], prepared['aliases']
        if not isinstance(rules, (list, dict)):
            raise ValidationError('rule.rules: expected a list or rules/aliases envelope.')
        if aliases is not None and not isinstance(aliases, dict):
            raise ValidationError('rule.aliases: expected a dictionary or null.')
        if isinstance(rules, dict):
            unknown_envelope = rules.keys() - {'rules', 'aliases'}
            if unknown_envelope:
                raise ValidationError(f'rule.rules: unsupported envelope keys {sorted(unknown_envelope)!r}; no data was discarded.')
        try:
            RuleBrain(rules, aliases=aliases)
        except (ConfigError, TypeError, ValueError, RecursionError) as error:
            raise ValidationError(f'Invalid rule configuration: {error}') from error
    return prepared
