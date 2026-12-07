"""Detached, read-only descriptions of common and mixed selection data."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import dataclasses as dc
from math import isnan
from numbers import Integral

import numpy as np

from ..errors import SimWorldError
from ..registry import COMPONENTS, FieldInfo
from .errors import ValidationError
from .fields import widget_kind

__all__ = ["SelectionField", "SelectionComponent", "ExcludedComponent", "SelectionInspector", "inspect_selection"]


@dataclass(frozen=True)
class SelectionField:
    component: str
    name: str
    info: FieldInfo
    values: tuple
    mixed: bool
    value: object

    @property
    def kind(self):
        return widget_kind(self.info)


@dataclass(frozen=True)
class SelectionComponent:
    name: str
    fields: tuple[SelectionField, ...]


@dataclass(frozen=True)
class ExcludedComponent:
    name: str
    present: int
    total: int


@dataclass(frozen=True)
class SelectionInspector:
    entities: tuple[int, ...]
    components: tuple[SelectionComponent, ...]
    excluded: tuple[ExcludedComponent, ...]

    @property
    def fields(self) -> tuple[SelectionField, ...]:
        return tuple(field for component in self.components for field in component.fields)


def _equal(first, second, active=None):
    """Compare field data by type and value without ambiguous array truth tests."""
    if type(first) is not type(second):
        return False
    if first is second:
        return True
    if isinstance(first, np.ndarray):
        if first.dtype != second.dtype or first.shape != second.shape:
            return False
        try:
            return bool(np.array_equal(first, second, equal_nan=True))
        except TypeError:
            return bool(np.array_equal(first, second))
    if first is None or isinstance(first, (str, bool, int, float, np.generic)):
        if isinstance(first, float) and isnan(first) and isnan(second):
            return True
        return bool(first == second)
    active = set() if active is None else active
    pair = id(first), id(second)
    if pair in active:
        return True
    active.add(pair)
    try:
        if isinstance(first, dict):
            if first.keys() != second.keys():
                return False
            for key in first:
                matches = [other for other in second if type(other) is type(key) and other == key]
                if not matches or not _equal(first[key], second[matches[0]], active):
                    return False
            return True
        if isinstance(first, (list, tuple)):
            return len(first) == len(second) and all(_equal(a, b, active) for a, b in zip(first, second))
        if dc.is_dataclass(first) and not isinstance(first, type):
            return all(_equal(getattr(first, field.name), getattr(second, field.name), active)
                       for field in dc.fields(first))
        # Unsupported opaque values have no reliable editable comparison. Shared
        # identity was handled above; never invoke arbitrary custom equality here.
        return False
    finally:
        active.remove(pair)


def _detached(value):
    copied = deepcopy(value)
    if isinstance(copied, np.ndarray):
        copied.setflags(write=False)
    return copied


def _selection_ids(world, entities):
    if isinstance(entities, Integral) and not isinstance(entities, bool):
        entities = [entities]
    elif isinstance(entities, (set, frozenset)):
        entities = sorted(entities)
    try:
        entities = tuple(entities)
    except TypeError as error:
        raise ValidationError("Choose an iterable of entity ids to inspect.") from error
    result, seen = [], set()
    for entity in entities:
        if isinstance(entity, bool) or not isinstance(entity, Integral) or entity <= 0:
            raise ValidationError(f"Invalid selection id {entity!r}; expected a positive integer entity id.")
        entity = int(entity)
        try:
            world._alloc.check(entity)
        except SimWorldError as error:
            raise ValidationError(f"Cannot inspect selected entity {entity}: {error}") from error
        if entity not in seen:
            seen.add(entity)
            result.append(entity)
    return tuple(result)


def _component_order(name):
    priority = {"Position": 0, "Appearance": 1, "Brain": 2, "Energy": 3, "Mover": 4}
    if name in priority:
        return 0, priority[name], name
    info = COMPONENTS.get(name)
    return 1, info.category, name


def inspect_selection(world, entities) -> SelectionInspector:
    """Describe every target explicitly; mixed fields never borrow a primary value.

    Components present on only part of the selection are listed with counts.
    Runtime fields remain hidden. Values and metadata are independent copies;
    this model exposes no edit commands and calls no constructors or factories.
    """
    entities = _selection_ids(world, entities)
    if not entities:
        return SelectionInspector((), (), ())
    present = [world.components_of(entity) for entity in entities]
    union = set().union(*(set(items) for items in present))
    for name in union:
        if name not in COMPONENTS:
            raise ValidationError(f"Selected component {name!r} is no longer registered; reload its definition.")
    shared = set.intersection(*(set(items) for items in present))
    excluded = tuple(ExcludedComponent(name, sum(name in items for items in present), len(entities))
                     for name in sorted(union - shared, key=_component_order))
    components = []
    for name in sorted(shared, key=_component_order):
        info = COMPONENTS.get(name)
        for entity, items in zip(entities, present):
            if type(items[name]) is not info.cls:
                raise ValidationError(f"Entity {entity} has an outdated {name} instance; reload or migrate it before inspecting shared fields.")
        fields = []
        for field in info.fields:
            if not field.serialize:
                continue
            try:
                raw = tuple(getattr(items[name], field.name) for items in present)
                mixed = any(not _equal(raw[0], value) for value in raw[1:])
                values = tuple(_detached(value) for value in raw)
                common = None if mixed else _detached(raw[0])
                fields.append(SelectionField(name, field.name, deepcopy(field), values, mixed, common))
            except (AttributeError, TypeError, ValueError, RuntimeError, RecursionError) as error:
                raise ValidationError(f"Cannot describe shared field {name}.{field.name}: {error}") from error
        components.append(SelectionComponent(name, tuple(fields)))
    return SelectionInspector(entities, tuple(components), excluded)
