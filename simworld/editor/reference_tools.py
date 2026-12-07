"""Read-only entity-reference descriptions and validated repair commands."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite

from ..registry import COMPONENTS, component_name
from .commands_inspector import MultiSetFields
from .errors import ValidationError
from .fields import widget_kind
from .hierarchy import display_name

__all__ = ["ReferenceState", "describe_reference", "reference_candidates", "set_reference_command"]


@dataclass(frozen=True)
class ReferenceState:
    value: object
    status: str
    label: str
    can_frame: bool


def _integer(value):
    return type(value) is int and value >= 0


def _label(world, entity):
    return f"{display_name(world, entity)} [{entity}]"


def describe_reference(world, value) -> ReferenceState:
    """Keep absent, missing and invalid values visible without repairing them.

    Browsing does not resolve a stale slot to a replacement generation. Framing
    is offered only for a live target with finite Position coordinates. Invalid
    opaque objects are reported by type without invoking their repr or copying.
    """
    if not _integer(value):
        description = repr(value) if value is None or type(value) in (bool, float, str) else type(value).__name__
        return ReferenceState(value, "invalid", f"Invalid entity reference: {description}", False)
    if value == 0:
        return ReferenceState(0, "none", "(none)", False)
    if not world.is_alive(value):
        return ReferenceState(value, "missing", f"Missing entity [{value}]", False)
    position = world.try_get(value, "Position")
    can_frame = False
    if position is not None:
        try:
            can_frame = (not isinstance(position.x, bool) and not isinstance(position.y, bool)
                         and isfinite(position.x) and isfinite(position.y))
        except (TypeError, ValueError, OverflowError):
            pass
    return ReferenceState(value, "live", _label(world, value), can_frame)


def reference_candidates(world, query="", exclude=None) -> tuple[tuple[int, str], ...]:
    """List live targets by full id, filtered by name or decimal id substring.

    Clear is a separate action represented by describe_reference(world, 0).
    Empty entities are valid references even when they cannot be framed.
    """
    if not isinstance(query, str):
        raise ValidationError("Search entity references by name or full id text.")
    if exclude is not None and not _integer(exclude):
        raise ValidationError("The excluded reference must be a non-negative integer entity id.")
    query = query.strip().casefold()
    result = []
    for entity in sorted(world.entities()):
        if entity == exclude:
            continue
        label = _label(world, entity)
        if not query or query in label.casefold():
            result.append((int(entity), label))
    return tuple(result)


def set_reference_command(world, entity, component, field, value) -> MultiSetFields:
    """Prepare one bound entity-field edit; zero explicitly clears the reference."""
    name = component_name(component)
    fields = {info.name: info for info in COMPONENTS.get(name).fields}
    if not isinstance(field, str) or field not in fields:
        raise ValidationError(f"Unknown entity-reference field {name}.{field}.")
    if widget_kind(fields[field]) != "entity":
        raise ValidationError(f"{name}.{field} is not an entity-reference field.")
    if not _integer(value):
        raise ValidationError(f"{name}.{field}: expected a non-negative Python integer entity id, never a float or boolean.")
    if value and not world.is_alive(value):
        raise ValidationError(f"{name}.{field}: referenced entity {value} is not alive.")
    return MultiSetFields(world, [entity], name, {field: value})
