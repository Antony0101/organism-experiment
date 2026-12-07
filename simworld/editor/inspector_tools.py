"""Detached inspector plans and validated instance-reset command factories."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import dataclasses as dc
from inspect import getattr_static
from types import MemberDescriptorType

from ..registry import COMPONENTS, component_name
from .commands import Composite, ReparentEntity, SetFields
from .errors import ValidationError
from .fields import coerce_value, widget_kind
from .hierarchy import would_cycle

__all__ = ["ResetPlan", "reset_plan", "reset_command"]


@dataclass(frozen=True)
class ResetPlan:
    """Independent registered defaults and readable reasons for exclusions."""

    entity: int
    component: str
    values: dict
    unavailable: dict[str, str]


def reset_plan(world, entity, component, field=None) -> ResetPlan:
    """Describe supported resets without constructing defaults or editing data.

    Factory defaults use the registration-time FieldInfo snapshot. Each reset
    gets a new detached value, while required fields without defaults remain
    unchanged and explain their exclusion. Runtime/readonly fields are excluded.
    """
    world._alloc.check(entity)
    name = component_name(component)
    instance = world.get(entity, name)
    info = COMPONENTS.get(name)
    if type(instance) is not info.cls:
        raise ValidationError(f"{name} has a replacement type; reload or migrate this instance before resetting it.")
    if field is not None and not isinstance(field, str):
        raise ValidationError("Choose a field name or reset the whole component.")
    actual = {item.name: item for item in dc.fields(info.cls)}
    reflected = {item.name: item for item in info.fields}
    requested = tuple(reflected) if field is None else (field,)
    values, unavailable = {}, {}
    for key in requested:
        fi, definition = reflected.get(key), actual.get(key)
        if fi is None or definition is None:
            unavailable[key] = "This field is not part of the registered component definition."
            continue
        if not fi.serialize:
            unavailable[key] = "Runtime fields do not have an editable serialized default."
            continue
        if widget_kind(fi) == "readonly":
            unavailable[key] = "This field is readonly."
            continue
        if definition.default is dc.MISSING and definition.default_factory is dc.MISSING:
            unavailable[key] = "This required field has no registered default."
            continue
        if type(instance).__setattr__ is not object.__setattr__:
            unavailable[key] = "Custom attribute setters are unsupported for reset."
            continue
        descriptor = getattr_static(type(instance), key, None)
        if hasattr(descriptor, "__set__") and not isinstance(descriptor, MemberDescriptorType):
            unavailable[key] = "Custom descriptor setters are unsupported for reset."
            continue
        try:
            # coerce_value validates serializable data before making its own
            # detached copy; unsupported opaque defaults need not be copied.
            value = coerce_value(fi, fi.default, clamp=False, label=f"{name}.{key} default")
            if widget_kind(fi) == "entity" and value != 0 and not world.is_alive(value):
                raise ValidationError(f"Default reference {value} is not a live entity.")
            if name == "Parent" and key == "entity" and would_cycle(world, entity, value or None):
                raise ValidationError("The registered Parent default would create or join a hierarchy cycle.")
        except (ValidationError, TypeError, ValueError, OverflowError, RecursionError) as error:
            unavailable[key] = str(error)
            continue
        values[key] = value
    return ResetPlan(entity, name, values, unavailable)


def reset_command(world, entity, component, field=None):
    """Create one reset edit; hierarchy fields retain reparent validation/undo."""
    plan = reset_plan(world, entity, component, field)
    if not plan.values:
        details = "; ".join(f"{key}: {reason}" for key, reason in plan.unavailable.items())
        raise ValidationError(f"No supported defaults are available for {plan.component}. {details}".strip())
    label = (f"Reset {plan.component}.{field} default" if field is not None
             else f"Reset {plan.component} defaults")
    values = deepcopy(plan.values)
    if plan.component == "Parent" and "entity" in values:
        parent = values.pop("entity")
        commands = []
        if values:
            commands.append(SetFields(entity, plan.component, values))
        commands.append(ReparentEntity(entity, parent or None))
        result = commands[0] if len(commands) == 1 else Composite(commands, label)
    else:
        result = SetFields(entity, plan.component, values)
    result.label = label
    if not isinstance(result, Composite):
        result.merge_key = None
    return result
