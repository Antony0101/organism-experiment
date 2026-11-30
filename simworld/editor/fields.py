"""Describe editable values without importing a GUI toolkit."""

from __future__ import annotations

import types
import typing as t
from copy import deepcopy
import json
from math import ceil, floor, isfinite
from numbers import Integral, Real

from ..registry import FieldInfo
from .errors import ValidationError

WIDGET_KINDS = ("float", "int", "bool", "text", "color", "vec2", "tuple",
                "entity", "choice", "list", "json", "readonly")
_WIDGETS = {"float": "float", "int": "int", "bool": "bool", "str": "text",
            "tuple": "tuple", "list": "list", "dict": "json",
            "Entity": "entity", "any": "json"}

__all__ = ["WIDGET_KINDS", "normalize_type", "register_field_widget",
           "widget_kind", "field_choices", "coerce_value"]


def normalize_type(tp) -> str:
    """Reduce reflected/forward type names to their editable base type.

    Optional/union annotations use their first non-None member. Unknown custom
    names retain their case so applications can register a matching widget kind.
    """
    origin = t.get_origin(tp)
    if origin in (t.Union, types.UnionType):
        return normalize_type(next((arg for arg in t.get_args(tp) if arg is not type(None)), "any"))
    if origin is not None:
        tp = origin
    name = (tp if isinstance(tp, str) else getattr(tp, "__name__", str(tp))).strip()
    name = name.strip("'\"").strip()
    base, bracket, arguments = name.partition("[")
    if bracket and base.rsplit(".", 1)[-1] in ("Optional", "Union"):
        return normalize_type(next((part for part in arguments.rstrip("]").split(",")
                                    if part.strip() not in ("None", "NoneType")), "any"))
    if "|" in name:
        return normalize_type(next((part for part in name.split("|")
                                    if part.strip() not in ("None", "NoneType")), "any"))
    name = base.rsplit(".", 1)[-1].strip("'\"")
    lower = name.casefold()
    if lower in ("float", "int", "bool", "str", "tuple", "list", "dict", "any"):
        return lower
    return "Entity" if lower == "entity" else name


def register_field_widget(type_name, kind) -> None:
    """Map a type name to a supported description; no widgets are constructed."""
    if kind not in WIDGET_KINDS:
        raise ValidationError(f"Unknown widget kind {kind!r}; expected one of {WIDGET_KINDS}.")
    _WIDGETS[normalize_type(type_name)] = kind


def field_choices(fi: FieldInfo) -> tuple:
    """Return immutable choice descriptions, or an empty tuple."""
    choices = fi.meta.get("choices")
    return () if choices is None else tuple(choices)


def widget_kind(fi: FieldInfo) -> str:
    """Apply explicit widget metadata, choices, then the normalized type map."""
    explicit = fi.meta.get("widget")
    if explicit is not None:
        if explicit not in WIDGET_KINDS:
            raise ValidationError(f"Unknown widget kind {explicit!r} for {fi.name}.")
        return explicit
    if fi.meta.get("choices") is not None:
        return "choice"
    return _WIDGETS.get(normalize_type(fi.type), "json")


def coerce_value(fi: FieldInfo, value, *, clamp=False, label=None):
    """Validate an edit and return detached data before a command mutates state.

    Input is already parsed Python data; numeric strings and JSON text are not
    parsed here. Colors use Python's round() for channels. Integer tuple defaults
    require whole items. Integer bounds round inward, retaining integer results.
    """
    label = fi.name if label is None else label

    def fail(message):
        raise ValidationError(f"{label}: {message}")

    def number(item, *, integer=False, minimum=None, maximum=None):
        if isinstance(item, bool) or not isinstance(item, Real):
            fail("expected a finite number (booleans are not numbers for edits).")
        # Preserve all bits of large entity ids; float(int) loses precision.
        if isinstance(item, Integral):
            result = int(item)
        else:
            if not isfinite(item):
                fail("expected a finite number.")
            result = float(item)
        if integer:
            if result != int(result):
                fail("expected a whole number.")
            result = int(result)
        else:
            try:
                result = float(result)
            except OverflowError:
                fail("number is too large for a float.")
            if not isfinite(result):
                fail("expected a finite number.")
        lower = fi.min if minimum is None else max(minimum, fi.min) if fi.min is not None else minimum
        upper = fi.max if maximum is None else min(maximum, fi.max) if fi.max is not None else maximum
        if integer:
            lower = ceil(lower) if lower is not None else None
            upper = floor(upper) if upper is not None else None
        if lower is not None and upper is not None and lower > upper:
            fail("bounds contain no valid value.")
        if lower is not None and result < lower:
            if not clamp:
                fail(f"must be at least {lower}.")
            result = lower
        if upper is not None and result > upper:
            if not clamp:
                fail(f"must be at most {upper}.")
            result = upper
        return int(result) if integer else float(result)

    try:
        kind = widget_kind(fi)
        if kind in ("int", "entity", "float"):
            result = number(value, integer=kind != "float", minimum=0 if kind == "entity" else None)
        elif kind == "bool":
            if not isinstance(value, Real) or value not in (0, 1):
                fail("expected True, False, 0 or 1.")
            result = bool(value)
        elif kind == "text":
            if not isinstance(value, str):
                fail("expected text.")
            result = value
        elif kind in ("tuple", "vec2", "color"):
            if not isinstance(value, (tuple, list)):
                fail("expected a sequence.")
            length = 3 if kind == "color" else 2 if kind == "vec2" else (
                len(fi.default) if isinstance(fi.default, tuple) else None
            )
            if length is not None and len(value) != length:
                fail(f"expected {length} items.")
            integers = kind == "tuple" and isinstance(fi.default, tuple) and all(
                type(item) is int for item in fi.default
            )
            if kind == "color":
                result = tuple(number(round(number(item, minimum=0, maximum=255)),
                                      integer=True, minimum=0, maximum=255) for item in value)
            else:
                result = tuple(number(item, integer=integers) for item in value)
        elif kind == "readonly":
            fail("field is readonly.")
        elif kind == "choice":
            # Choices select a widget, while the underlying scalar type still
            # governs validation (including finite numbers, bounds and bools).
            scalar_kind = _WIDGETS.get(normalize_type(fi.type))
            if scalar_kind in ("float", "int", "entity", "bool", "text"):
                typed = FieldInfo(fi.name, fi.type, fi.default, fi.min, fi.max,
                                  meta={"widget": scalar_kind})
                result = coerce_value(typed, value, clamp=clamp, label=label)
            else:
                result = deepcopy(value)
        else:
            if kind == "list":
                if not isinstance(value, (list, tuple)):
                    fail("expected a list.")
                value = list(value)
            if normalize_type(fi.type) == "dict" and not isinstance(value, dict):
                fail("expected a dictionary.")
            json.dumps(value, allow_nan=False)
            result = deepcopy(value)
        if fi.meta.get("choices") is not None and result not in field_choices(fi):
            fail(f"expected one of {field_choices(fi)!r}.")
        return result
    except (TypeError, ValueError, OverflowError, RecursionError) as exc:
        fail(str(exc))
