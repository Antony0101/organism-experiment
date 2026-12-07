"""Headless edit commands and bounded, LIFO undo history.

Individual commands must validate before mutation and make do() atomic. History
changes only after a successful operation; the stack cannot repair arbitrary
partial mutations inside a failing command.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from copy import copy, deepcopy
from operator import index as integer_index
from inspect import getattr_static
from types import MemberDescriptorType

from ..components import Parent
from ..errors import NotAComponentError
from ..registry import COMPONENTS, FieldInfo, component_from_dict, component_name
from .errors import EditorError, ValidationError
from .fields import coerce_value, widget_kind
from .hierarchy import children_of, descendants, display_name, parent_of, unique_name, would_cycle

__all__ = ["Command", "Composite", "CommandStack", "CreateEntity", "DeleteEntity",
           "DuplicateEntity", "RenameEntity", "ReparentEntity", "delete_entity_command",
           "AddComponent", "RemoveComponent", "SetFields", "SetField"]


class Command:
    """An edit whose do can repeat after exact, strictly LIFO undo."""

    label = "Edit"
    merge_key = None
    noop = False

    def do(self, world):
        raise NotImplementedError

    def undo(self, world):
        raise NotImplementedError

    def merge(self, newer) -> bool:
        """Absorb an applied edit; deterministic, mutating only this receiver.

        Keep the original undo state. Returning False must leave it unchanged.
        """
        return False


class Composite(Command):
    """Run children in order, reversing completed edits if a child fails."""

    def __init__(self, commands, label="Group"):
        self.commands = list(commands)
        self.label = label
        # Transaction groups construct a Composite from already-applied edits.
        self._done = list(self.commands)

    @property
    def merge_key(self):
        keys = tuple(cmd.merge_key for cmd in self.commands)
        return ("composite", keys) if keys and all(key is not None for key in keys) else None

    def do(self, world):
        self._done = []
        self.noop = False
        try:
            for cmd in self.commands:
                cmd.noop = False
                cmd.do(world)
                if not cmd.noop:
                    self._done.append(cmd)
        except BaseException:
            for cmd in reversed(self._done):
                cmd.undo(world)
            self._done = []
            raise
        self.noop = not self._done

    def undo(self, world):
        for cmd in reversed(self._done):
            cmd.undo(world)

    def merge(self, newer):
        if not isinstance(newer, Composite) or len(self.commands) != len(newer.commands):
            return False
        active, incoming_active = {id(cmd) for cmd in self._done}, {id(cmd) for cmd in newer._done}
        if [id(cmd) in active for cmd in self.commands] != [id(cmd) in incoming_active for cmd in newer.commands]:
            return False  # A previously-noop child has no captured undo state.
        if any(type(old) is not type(new) or old.merge_key is None or old.merge_key != new.merge_key
               for old, new in zip(self.commands, newer.commands)):
            return False
        try:
            trial, incoming = deepcopy(self.commands), deepcopy(newer.commands)
            if not all(old.merge(new) for old, new in zip(trial, incoming)):
                return False
        except Exception:
            return False  # Still a valid edit; it can occupy a separate entry.
        # Do not replace real children with copies: undo may retain live instances.
        for old, new in zip(self.commands, newer.commands):
            old.merge(new)
        return True


class CommandStack:
    """Keep the newest limit edits; successful new edits discard redo history."""

    def __init__(self, limit=200):
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("History limit must be a positive integer.")
        self.limit = limit
        self._undo: list[Command] = []
        self._redo: list[Command] = []
        self._sealed = True
        self._versions: dict[int, int] = {}
        self._serial = 0
        self._base_version = 0
        self.revision = 0
        self._group: list[Command] | None = None
        self._transaction_world = None

    def __len__(self):
        return len(self._undo)

    @property
    def can_undo(self):
        return bool(self._undo)

    @property
    def can_redo(self):
        return bool(self._redo)

    @property
    def undo_label(self):
        return self._undo[-1].label if self._undo else ""

    @property
    def redo_label(self):
        return self._redo[-1].label if self._redo else ""

    def labels(self):
        return [cmd.label for cmd in self._undo]

    @property
    def token(self):
        """Identify the current saved-history point, including merged revisions.

        Empty history uses a base version: after truncation its world is no
        longer the original empty-history world. Versions are monotonic so
        recycled Python object ids cannot resurrect a discarded saved token.
        """
        top = self._undo[-1] if self._undo else None
        return (len(self._undo), id(top) if top is not None else None,
                self._versions[id(top)] if top is not None else self._base_version)

    def seal(self):
        self._sealed = True

    def clear(self):
        self._outside_transaction()
        self._undo.clear()
        self._redo.clear()
        self._versions.clear()
        self._base_version += 1
        self.revision += 1
        self.seal()

    def execute(self, world, cmd):
        if self._group is not None and world is not self._transaction_world:
            raise EditorError("A transaction cannot edit another world.")
        cmd.noop = False
        cmd.do(world)
        self.revision += 1
        if not cmd.noop:
            if self._group is not None:
                self._group.append(cmd)
            else:
                self._record(cmd)
        return cmd

    def _outside_transaction(self):
        if self._group is not None:
            raise EditorError("Undo, redo and clear are unavailable inside a transaction.")

    @contextmanager
    def transaction(self, world, label):
        """Group nested edits; a caught inner failure rolls back only its scope."""
        outer = self._group is None
        if not outer and world is not self._transaction_world:
            raise EditorError("A transaction cannot edit another world.")
        if outer:
            self._group = []
            self._transaction_world = world
        start = len(self._group)
        try:
            yield self
        except BaseException:
            try:
                for cmd in reversed(self._group[start:]):
                    cmd.undo(world)
                    self.revision += 1
            finally:
                del self._group[start:]
                self.seal()
            raise
        else:
            if outer and self._group:
                self._record(Composite(self._group, label))
        finally:
            if outer:
                self._group = None
                self._transaction_world = None

    def _record(self, cmd):
        self._redo.clear()
        top = self._undo[-1] if self._undo else None
        self._serial += 1
        if (top is not None and not self._sealed and cmd.merge_key is not None
                and top.merge_key == cmd.merge_key and type(top) is type(cmd) and top.merge(cmd)):
            self._versions[id(top)] = self._serial
        else:
            self._undo.append(cmd)
            self._versions[id(cmd)] = self._serial
            if len(self._undo) > self.limit:
                del self._undo[:-self.limit]
                self._base_version += 1
        retained = {id(item) for item in self._undo}
        self._versions = {key: version for key, version in self._versions.items() if key in retained}
        self._sealed = False

    def undo(self, world):
        self._outside_transaction()
        self.seal()
        if not self._undo:
            return None
        cmd = self._undo[-1]
        cmd.undo(world)
        self.revision += 1
        self._undo.pop()
        self._redo.append(cmd)
        return cmd

    def redo(self, world):
        self._outside_transaction()
        self.seal()
        if not self._redo:
            return None
        cmd = self._redo[-1]
        cmd.noop = False
        cmd.do(world)
        self.revision += 1
        self._redo.pop()
        self._undo.append(cmd)
        return cmd


def _alive(world, entity):
    """Reject stale/dead ids before any private restoration operation."""
    world._alloc.check(entity)


def _insertion_items(store, entity, comp, index):
    if isinstance(index, bool):
        raise TypeError("Store index must be an integer.")
    index = integer_index(index)
    items = [(key, value) for key, value in store.items() if key != entity]
    if not 0 <= index <= len(items):
        raise IndexError(f"Store index {index} is outside [0, {len(items)}].")
    items.insert(index, (entity, comp))
    return items


def _insert_at(store, entity, comp, index):
    """Insert/replace at a precise ordinal, retaining dict and instance identity."""
    items = _insertion_items(store, entity, comp, index)
    store.clear()
    store.update(items)


def _pop_with_index(store, entity):
    """Remove one entry and retain the position needed for exact LIFO undo."""
    comp = store[entity]  # Missing keys fail before any mutation.
    index = next(i for i, key in enumerate(store) if key == entity)
    del store[entity]
    return comp, index


def _put_component(world, entity, name, comp, index=None):
    """Attach an exact instance, optionally at a saved ordinal; update Position."""
    _alive(world, entity)
    name = component_name(name)
    if isinstance(comp, (str, type)) or component_name(comp) != name:
        raise NotAComponentError(f"Expected an instance of component {name!r}.")
    store = world._stores.get(name)
    if store is None:
        store = {}
    items = None if index is None else _insertion_items(store, entity, comp, index)
    # SpatialHash validates coordinates before removing old membership. All
    # potentially failing validation precedes modifying the component store.
    if name == "Position":
        world.spatial.insert(entity, comp.x, comp.y)
    if items is None:
        store[entity] = comp
    else:
        store.clear()
        store.update(items)
    world._stores[name] = store


def _take_component(world, entity, name):
    """Remove a component and return (same instance, saved store ordinal)."""
    _alive(world, entity)
    name = component_name(name)
    world.get(entity, name)  # Reuse the engine's missing-component diagnostic.
    comp, index = _pop_with_index(world._stores[name], entity)
    if name == "Position":
        world.spatial.remove(entity)
    return comp, index


def _make_component(spec, values=None):
    """Construct a named/class template or detach a component instance."""
    component_name(spec)
    if isinstance(spec, (str, type)):
        if values is not None and not isinstance(values, Mapping):
            raise ValidationError("Component field values must be a mapping.")
        return component_from_dict(spec, {} if values is None else deepcopy(dict(values)))
    if values is not None:
        raise ValidationError("Pass field values with a component name or class.")
    return deepcopy(spec)


def _templates(components):
    """Copy instances or a mapping of component names/classes to field mappings."""
    if isinstance(components, Mapping):
        result = []
        for spec, values in components.items():
            if not isinstance(spec, (str, type)) or not isinstance(values, Mapping):
                raise ValidationError("Use {component_name_or_class: {field: value}}.")
            result.append(_make_component(spec, values))
    else:
        result = []
        for comp in components:
            if isinstance(comp, (str, type, tuple)):
                raise NotAComponentError("Use component instances or a mapping, not names/classes/tuple pairs.")
            result.append(_make_component(comp))
    names = [component_name(comp) for comp in result]
    if len(set(names)) != len(names):
        raise ValidationError("An entity cannot contain duplicate component types.")
    return result


class CreateEntity(Command):
    """Spawn detached templates; undo returns the exact allocator state."""

    def __init__(self, components=(), name=None, label="Create entity"):
        self.components = _templates(components)
        self.name, self.label = name, label
        self.entity = None

    def do(self, world):
        components = deepcopy(self.components)
        # Engine spawn attaches before indexing Position. Preflight its only
        # post-allocation validation so invalid coordinates cannot leak an id.
        for comp in components:
            if component_name(comp) == "Position":
                world.spatial._cell(comp.x, comp.y)
        self.entity = world.spawn(*components, name=self.name)

    def undo(self, world):
        world.despawn(self.entity)
        world._alloc.revive(self.entity)
        world._alloc.rollback_alloc(self.entity)


class DeleteEntity(Command):
    """Delete only this entity; retain original instances and each store ordinal."""

    label = "Delete entity"

    def __init__(self, entity):
        self.entity = entity

    def do(self, world):
        _alive(world, self.entity)
        self.name = world.name_of(self.entity)
        self.components = [(name, store[self.entity], list(store).index(self.entity))
                           for name, store in world._stores.items() if self.entity in store]
        for name, comp, _ in self.components:
            if name == "Position":
                world.spatial._cell(comp.x, comp.y)  # Undo must be able to index it again.
        world.despawn(self.entity)

    def undo(self, world):
        world._alloc.revive(self.entity)
        for name, comp, index in self.components:
            _put_component(world, self.entity, name, comp, index)
        world.set_name(self.entity, self.name)


class AddComponent(Command):
    """Attach a detached template, rejecting replacement of an existing component."""

    label = "Add component"

    def __init__(self, entity, comp, values=None):
        self.entity = entity
        self.component = _make_component(comp, values)
        self.name = component_name(self.component)

    def do(self, world):
        _alive(world, self.entity)
        if world.has(self.entity, self.name):
            raise EditorError(f"Entity {self.entity} already has component {self.name!r}.")
        _put_component(world, self.entity, self.name, deepcopy(self.component))

    def undo(self, world):
        _take_component(world, self.entity, self.name)


class RemoveComponent(Command):
    """Remove one component; undo restores its original instance and store ordinal."""

    label = "Remove component"

    def __init__(self, entity, comp):
        self.entity, self.name = entity, component_name(comp)

    def do(self, world):
        comp = world.get(self.entity, self.name)
        if self.name == "Position":
            world.spatial._cell(comp.x, comp.y)  # Undo must be able to index it again.
        self.component, self.index = _take_component(world, self.entity, self.name)

    def undo(self, world):
        _put_component(world, self.entity, self.name, self.component, self.index)


class SetFields(Command):
    """Validate edits at construction; retain the oldest values across merges.

    Brain configuration changes invalidate the policy without running it.
    """

    label = "Edit component fields"

    def __init__(self, entity, comp, values, *, clamp=False):
        self.entity, self.name = entity, component_name(comp)
        if not isinstance(values, Mapping):
            raise ValidationError("Field edits must be a mapping.")
        fields = {fi.name: fi for fi in COMPONENTS.get(self.name).fields}
        unknown = values.keys() - fields.keys()
        if unknown:
            raise ValidationError(f"Unknown fields for {self.name}: {sorted(unknown)!r}.")
        self.new = {key: coerce_value(fields[key], value, clamp=clamp) for key, value in values.items()}
        self.merge_key = ("set", entity, self.name, tuple(sorted(self.new)))
        self._captured = False

    def _apply(self, world, values):
        comp = world.get(self.entity, self.name)
        if type(comp).__setattr__ is not object.__setattr__:
            raise ValidationError("Field edits require ordinary mutable dataclass attributes; custom setters are unsupported.")
        for key in values:
            descriptor = getattr_static(type(comp), key, None)
            if hasattr(descriptor, "__set__") and not isinstance(descriptor, MemberDescriptorType):
                raise ValidationError(f"Custom descriptor setter for {key!r} is unsupported.")
        prepared = deepcopy(values)
        # Ordinary dataclass assignment has no cross-field setter side effects.
        trial = copy(comp)
        for key, value in prepared.items():
            setattr(trial, key, value)
        if self.name == "Position":
            world.spatial._cell(trial.x, trial.y)
            world.spatial._cell(comp.x, comp.y)
        old = {key: getattr(comp, key) for key in prepared}
        try:
            for key, value in prepared.items():
                setattr(comp, key, value)
        except BaseException:
            for key, value in old.items():
                setattr(comp, key, value)
            raise
        if self.name == "Position":
            world.spatial.insert(self.entity, comp.x, comp.y)
        if self.name == "Brain" and any(key in ("kind", "params") for key in prepared):
            comp.policy = None
            comp._policy_configuration = None

    def do(self, world):
        comp = world.get(self.entity, self.name)
        old = deepcopy({key: getattr(comp, key) for key in self.new})
        if self.name == "Brain":
            from ..brains import _same_configuration
            equal = _same_configuration(old, self.new)
        else:
            equal = old == self.new
            if equal:
                fields = {field.name: field for field in COMPONENTS.get(self.name).fields}
                equal = not any(widget_kind(fields[key]) == 'entity' and type(old[key]) is not int
                                for key in self.new)
        if equal:
            self.noop = True
            return
        policy_edit = self.name == "Brain" and bool(self.new.keys() & {"kind", "params"})
        old_policy = deepcopy((comp.policy, comp._policy_configuration)) if policy_edit else None
        new_policy = deepcopy(self.new_policy) if policy_edit and self._captured else None
        self._apply(world, self.new)
        if policy_edit and self._captured and new_policy is not None:
            comp.policy, comp._policy_configuration = new_policy
        if not self._captured:
            self.old, self._captured = old, True
            self.old_policy, self.new_policy = old_policy, None

    def undo(self, world):
        comp = world.get(self.entity, self.name)
        policy_edit = self.name == "Brain" and bool(self.new.keys() & {"kind", "params"})
        policy = deepcopy((comp.policy, comp._policy_configuration)) if policy_edit else None
        restored = deepcopy(self.old_policy) if policy_edit else None
        self._apply(world, self.old)
        if policy_edit:
            self.new_policy = policy
            comp.policy, comp._policy_configuration = restored

    def merge(self, newer):
        if not isinstance(newer, SetFields) or self.merge_key != newer.merge_key:
            return False
        self.new = deepcopy(newer.new)
        self.new_policy = deepcopy(newer.new_policy)
        return True


class SetField(SetFields):
    def __init__(self, entity, comp, field, value, *, clamp=False):
        super().__init__(entity, comp, {field: value}, clamp=clamp)


class DuplicateEntity(CreateEntity):
    """Copy one entity, offset its Position and choose a deterministic name."""

    def __init__(self, entity, offset=(0, 0)):
        super().__init__(label="Duplicate entity")
        self.source = entity
        self.offset = coerce_value(FieldInfo("offset", "tuple", meta={"widget": "vec2"}), offset)
        self._prepared = False

    def do(self, world):
        if not self._prepared:
            _alive(world, self.source)
            self.components = _templates(world.components_of(self.source).values())
            for comp in self.components:
                if component_name(comp) == "Position":
                    comp.x += self.offset[0]
                    comp.y += self.offset[1]
            self.name = unique_name(world, display_name(world, self.source))
        super().do(world)
        self._prepared = True


class RenameEntity(Command):
    """Rename/remove a name, merging repeated edits of the same entity."""

    label = "Rename entity"

    def __init__(self, entity, name):
        self.entity, self.name = entity, name
        self.merge_key = ("rename", entity)
        self._captured = False

    def do(self, world):
        _alive(world, self.entity)
        old = world.name_of(self.entity)
        if old == self.name:
            self.noop = True
            return
        world.set_name(self.entity, self.name)
        if not self._captured:
            self.old = old
            self._captured = True

    def undo(self, world):
        world.set_name(self.entity, self.old)

    def merge(self, newer):
        if not isinstance(newer, RenameEntity) or newer.entity != self.entity:
            return False
        self.name = newer.name
        return True


class ReparentEntity(Command):
    """Add/update/remove Parent while retaining its exact prior object and slot."""

    label = "Reparent entity"

    def __init__(self, entity, parent):
        self.entity, self.parent = entity, parent

    def do(self, world):
        _alive(world, self.entity)
        parent = self.parent
        if parent is not None:
            if not isinstance(parent, int) or isinstance(parent, bool):
                _alive(world, parent)
            if parent == 0:
                parent = None
            else:
                _alive(world, parent)
        if would_cycle(world, self.entity, parent):
            raise EditorError("Reparenting would create or join a hierarchy cycle.")
        old = world.try_get(self.entity, Parent)
        if (old is None and parent is None) or (old is not None and parent is not None and old.entity == parent):
            self.noop = True
            return
        self.old = old
        self.old_value = old.entity if old is not None else None
        self.old_index = list(world._stores["Parent"]).index(self.entity) if old is not None else None
        if parent is None:
            _take_component(world, self.entity, Parent)
        elif old is None:
            _put_component(world, self.entity, Parent, Parent(parent))
        else:
            old.entity = parent

    def undo(self, world):
        _alive(world, self.entity)
        if self.old is None:
            _take_component(world, self.entity, Parent)
        else:
            self.old.entity = self.old_value
            _put_component(world, self.entity, Parent, self.old, self.old_index)


def delete_entity_command(world, entity, *, recursive=False):
    """Group branch deletion or direct-child reparenting into one undo entry."""
    _alive(world, entity)
    if recursive:
        # Reversed pre-order puts each descendant before its ancestor, and the
        # traversal's visited set prevents duplicate deletion in malformed cycles.
        return Composite([DeleteEntity(child) for child in reversed(descendants(world, entity))]
                         + [DeleteEntity(entity)], "Delete hierarchy")
    grandparent = parent_of(world, entity)
    commands = [ReparentEntity(child, grandparent) for child in children_of(world, entity)]
    return Composite([*commands, DeleteEntity(entity)], "Delete entity")
