"""Atomic, bound edits of fields shared by a selection."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from copy import deepcopy
from inspect import getattr_static
from types import MemberDescriptorType

from ..registry import COMPONENTS, component_name
from .commands import Command, ReparentEntity, SetFields
from .errors import ValidationError
from .fields import coerce_value, widget_kind
from .hierarchy import would_cycle
from .selection_tools import _equal, _selection_ids

__all__ = ["MultiSetFields"]


@contextmanager
def _rng_neutral(world):
    rng = world.rng
    state = deepcopy(rng.bit_generator.state)
    try:
        yield
    finally:
        world.resources["rng"] = rng
        rng.bit_generator.state = state


def _mutable(instance, keys):
    if type(instance).__setattr__ is not object.__setattr__:
        raise ValidationError("Shared field edits require ordinary mutable dataclass attributes; custom setters are unsupported.")
    for key in keys:
        descriptor = getattr_static(type(instance), key, None)
        if hasattr(descriptor, "__set__") and not isinstance(descriptor, MemberDescriptorType):
            raise ValidationError(f"Custom descriptor setter for {key!r} is unsupported.")


class MultiSetFields(Command):
    """Edit every bound target, or leave every target unchanged on failure.

    Construction captures the selected instances and edited base values. Do
    rejects an obsolete form instead of applying its draft to replacement data.
    Each target receives its own data, while normal SetFields commands retain
    Brain policy history and ReparentEntity retains hierarchy/store semantics.
    """

    label = "Edit fields on selected entities"

    def __init__(self, world, entities, component, values):
        self._world = world
        self.entities = _selection_ids(world, entities)
        if not self.entities:
            raise ValidationError("Select at least one entity to edit shared fields.")
        self.component = component_name(component)
        self._info = COMPONENTS.get(self.component)
        self._class = self._info.cls
        if not isinstance(values, Mapping):
            raise ValidationError("Shared field edits must be a mapping.")
        fields = {field.name: field for field in self._info.fields}
        unknown = values.keys() - fields.keys()
        if unknown:
            raise ValidationError(f"Unknown fields for {self.component}: {sorted(unknown, key=str)!r}.")
        for key in values:
            if not fields[key].serialize:
                raise ValidationError(f"{self.component}.{key}: runtime fields cannot be edited in the inspector.")
            if widget_kind(fields[key]) == "readonly":
                raise ValidationError(f"{self.component}.{key}: field is readonly.")
        with _rng_neutral(world):
            self._new = {key: coerce_value(fields[key], value, clamp=False,
                                           label=f"{self.component}.{key}")
                         for key, value in values.items()}
            self._fields = {key: deepcopy(fields[key]) for key in values}
            self._store = world._stores.get(self.component)
            self._instances = tuple(world.get(entity, self.component) for entity in self.entities)
            self._before = self._capture(world)
            self._preflight(world, self._before, self._new)
        self._prepared = False

    @property
    def values(self):
        return deepcopy(self._new)

    def _capture(self, world):
        store = world._stores.get(self.component, {})
        return tuple(None if entity not in store else
                     (store[entity], deepcopy({key: getattr(store[entity], key) for key in self._new}))
                     for entity in self.entities)

    def _preflight(self, world, expected, targets, *, restoring=False):
        if world is not self._world:
            raise ValidationError("This shared field edit belongs to another world.")
        if COMPONENTS.get(self.component).cls is not self._class:
            raise ValidationError(f"The {self.component} definition changed; refresh the selection before editing.")
        registered = {field.name: field for field in COMPONENTS.get(self.component).fields}
        if any(key not in registered or not _equal(registered[key], field)
               for key, field in self._fields.items()):
            raise ValidationError(f"The {self.component} field definitions changed; refresh the selection before editing.")
        if world._stores.get(self.component) is not self._store:
            raise ValidationError(f"The {self.component} store changed outside the expected history state.")
        for entity, original, state in zip(self.entities, self._instances, expected):
            world._alloc.check(entity)
            current = self._store.get(entity)
            if state is None:
                if current is not None:
                    raise ValidationError(f"Entity {entity}'s {self.component} was added outside history.")
            else:
                instance, base = state
                if current is not instance or current is not original or type(current) is not self._class:
                    raise ValidationError(f"Entity {entity}'s {self.component} instance changed; refresh the selection.")
                if not _equal({key: getattr(current, key) for key in base}, base):
                    raise ValidationError(f"Entity {entity}'s {self.component} fields changed outside the expected history state.")
            _mutable(original, self._new)
            # Restore intentionally retains the exact old values, including
            # numeric types and references that a repair edit originally fixed.
            desired = targets if isinstance(targets, dict) else targets[self.entities.index(entity)]
            if not restoring:
                for key, value in desired.items():
                    field = self._fields[key]
                    coerce_value(field, value, clamp=False, label=f"{self.component}.{key}")
                    if widget_kind(field) == "entity" and value and not world.is_alive(value):
                        raise ValidationError(f"{self.component}.{key}: referenced entity {value} is not alive.")
                if self.component == "Parent" and "entity" in desired:
                    parent = desired["entity"] or None
                    if would_cycle(world, entity, parent):
                        raise ValidationError("Reparenting the selected entities would create a hierarchy cycle.")
            deepcopy(desired)
            if self.component == "Position":
                try:
                    world.spatial._cell(original.x, original.y)
                    world.spatial._cell(desired.get("x", original.x), desired.get("y", original.y))
                except (TypeError, ValueError, OverflowError) as error:
                    raise ValidationError(f"Position cannot be indexed spatially: {error}") from error
            if (self.component == "Brain" and self._new.keys() & {"kind", "params"}
                    and current is not None):
                from ..brains import _same_configuration
                old = {key: getattr(current, key) for key in desired}
                if not _same_configuration(old, desired):
                    deepcopy((current.policy, current._policy_configuration))

    def _children(self):
        result = []
        for entity in self.entities:
            values = deepcopy(self._new)
            parent = values.pop("entity", None) if self.component == "Parent" else None
            if values:
                result.append(SetFields(entity, self.component, values))
            if self.component == "Parent" and "entity" in self._new:
                result.append(ReparentEntity(entity, parent))
        return result

    def _atomic(self, world, children, *, undo=False):
        # This failure guard also covers a failing child after it assigned a
        # Position or removed Parent. Normal undo uses the sparse child commands.
        items = tuple(self._store.items())
        keys = set(self._new)
        if self.component == "Brain" and keys & {"kind", "params"}:
            keys.update(("policy", "_policy_configuration"))
        originals = tuple((instance, {key: getattr(instance, key) for key in keys})
                          for instance in self._instances)
        where, cells = world.spatial._where, world.spatial._cells
        old_where = dict(where)
        old_cells = {cell: set(bucket) for cell, bucket in cells.items()}
        command_states = [(child, dict(vars(child))) for child in children]
        active = []
        try:
            with _rng_neutral(world):
                for child in reversed(children) if undo else children:
                    if undo:
                        child.undo(world)
                    else:
                        child.noop = False
                        child.do(world)
                        if not child.noop:
                            active.append(child)
                after = None if undo else self._capture(world)
        except BaseException:
            for instance, attributes in originals:
                for key, value in attributes.items():
                    object.__setattr__(instance, key, value)
            world._stores[self.component] = self._store
            self._store.clear()
            self._store.update(items)
            world.spatial._where, world.spatial._cells = where, cells
            where.clear()
            where.update(old_where)
            cells.clear()
            cells.update(old_cells)
            for child, state in command_states:
                vars(child).clear()
                vars(child).update(state)
            raise
        return active, after

    def do(self, world):
        with _rng_neutral(world):
            self._preflight(world, self._before, self._new)
            children = self._commands if self._prepared else self._children()
            if self._prepared:
                for child in children:
                    if isinstance(child, SetFields) and child.name == "Brain" and child._captured:
                        deepcopy(child.new_policy)
            active, after = self._atomic(world, children)
            self._commands = children
            self._active = active
            self._after = after
            self._prepared = True
            self.noop = not active

    def undo(self, world):
        with _rng_neutral(world):
            old_values = tuple(state[1] for state in self._before)
            self._preflight(world, self._after, old_values, restoring=True)
            # Undo's cache restoration is also preflighted for every target.
            for child in self._active:
                if isinstance(child, SetFields) and child.name == "Brain":
                    deepcopy(child.old_policy)
            self._atomic(world, self._active, undo=True)
