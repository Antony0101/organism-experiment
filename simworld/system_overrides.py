"""Portable, validated world-local scheduling overrides; no editor dependency."""
from __future__ import annotations

from copy import deepcopy
from math import isfinite
from numbers import Real

SCHEDULE_VERSION = 1
SCHEDULE_PROPERTIES = ("stage", "order", "every")
__all__ = ["SCHEDULE_VERSION", "system_source_identity", "collect_system_overrides",
           "prepare_system_overrides", "apply_system_overrides"]


def system_source_identity(definition):
    fn = definition.fn
    return {"module": definition.module,
            "python_module": getattr(fn, "__module__", type(fn).__module__),
            "qualname": getattr(fn, "__qualname__", type(fn).__qualname__)}


def _same(property, first, second):
    # JSON retains Python integer references/frequencies exactly. In particular,
    # a bool or float source default cannot impersonate an integer default.
    return first == second and (property == "order" or type(first) is type(second))


def _order(value, label):
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{label}: order must be a finite number.")
    try:
        value = float(value)
        if not isfinite(value):
            raise ValueError()
    except (ValueError, OverflowError):
        raise ValueError(f"{label}: order must be a finite number.") from None
    return value


def _value(world, name, property, value):
    label = f"System {name!r}.{property}"
    if property == "stage":
        if not isinstance(value, str) or value not in world.scheduler.stages:
            raise ValueError(f"{label}: stage {value!r} is missing; register that stage in source or choose an existing stage.")
        return value
    if property == "every":
        if type(value) is not int or value < 1:
            raise ValueError(f"{label}: frequency must be a positive Python integer, not a boolean or fraction.")
        return value
    return _order(value, label)


def _default(name, property, value):
    label = f"System {name!r}.{property} source default"
    if property == "stage":
        if not isinstance(value, str):
            raise ValueError(f"{label}: expected a stage name.")
    elif property == "order":
        _order(value, label)
    elif type(value) not in (int, float, bool) or isinstance(value, float) and not isfinite(value):
        # Source frequency retains legacy <= 1 behavior. Only edited values
        # must satisfy the stricter positive-Python-integer authoring contract.
        raise ValueError(f"{label}: expected a finite scalar frequency.")
    return deepcopy(value)


def collect_system_overrides(world, *, definitions=None):
    """Describe only differences from effective source registration defaults."""
    records = {}
    for name, definition in (world._systems if definitions is None else definitions).items():
        values, defaults = {}, {}
        for property in SCHEDULE_PROPERTIES:
            value, default = getattr(definition, property), getattr(definition, "base_" + property)
            if not _same(property, value, default):
                values[property] = _value(world, name, property, value)
                defaults[property] = _default(name, property, default)
        if values:
            records[name] = {"source": system_source_identity(definition), "defaults": defaults, "values": values}
    return {"version": SCHEDULE_VERSION, "systems": records}


def prepare_system_overrides(world, data):
    """Validate the entire batch and return detached assignments without edits."""
    if (not isinstance(data, dict) or data.keys() != {"version", "systems"} or
            type(data.get("version")) is not int or data["version"] != SCHEDULE_VERSION):
        raise ValueError("Unsupported editor.system_schedule version or keys; expected version 1.")
    records = data["systems"]
    if not isinstance(records, dict) or any(not isinstance(name, str) for name in records):
        raise ValueError("editor.system_schedule.systems must map registered system names to overrides.")
    assignments = []
    for name, record in records.items():
        label = f"System {name!r}"
        if not isinstance(record, dict) or record.keys() != {"source", "defaults", "values"}:
            raise ValueError(f"{label}: schedule override needs exactly source, defaults and values.")
        source, defaults, values = record["source"], record["defaults"], record["values"]
        if (not isinstance(source, dict) or source.keys() != {"module", "python_module", "qualname"} or
                source["module"] is not None and not isinstance(source["module"], str) or
                not isinstance(source["python_module"], str) or not isinstance(source["qualname"], str)):
            raise ValueError(f"{label}: malformed source ownership identity.")
        if (not isinstance(values, dict) or not values or values.keys() - set(SCHEDULE_PROPERTIES) or
                not isinstance(defaults, dict) or defaults.keys() != values.keys()):
            raise ValueError(f"{label}: defaults and values must contain the same supported overridden properties.")
        definition = world._systems.get(name)
        if definition is None:
            raise ValueError(f"{label}: overridden system is missing; restore its source or remove the override.")
        if source != system_source_identity(definition):
            raise ValueError(f"{label}: source ownership changed; review the override against the new source.")
        prepared = {}
        for property, value in values.items():
            prepared[property] = _value(world, name, property, value)
            expected = _default(name, property, defaults[property])
            current = getattr(definition, "base_" + property)
            if not _same(property, expected, current):
                raise ValueError(f"{label}.{property}: source default changed from {expected!r} to {current!r}; review the override.")
            if _same(property, prepared[property], current):
                raise ValueError(f"{label}.{property}: redundant override equals its source default.")
        assignments.append((definition, prepared))
    return tuple(assignments)


def apply_system_overrides(world, data):
    assignments = prepare_system_overrides(world, data)
    for definition, values in assignments:
        for property, value in values.items():
            setattr(definition, property, value)
    if assignments:
        world.scheduler._sorted = None
    return assignments
