"""Versioned component data for an operating-system clipboard or JSON text."""

from __future__ import annotations

from copy import deepcopy
import json
from math import isfinite

from ..errors import SimWorldError
from ..registry import COMPONENTS, _json_value, component_name
from .commands_inspector import MultiSetFields, _rng_neutral
from .errors import ValidationError
from .fields import coerce_value, widget_kind

__all__ = ["copy_component_data", "parse_component_data", "paste_component_command"]

_FORMAT = "simworld-component"
_VERSION = 1
_MAX_BYTES = 1024 * 1024
_KEYS = {"format", "version", "component", "fields", "source_document_id"}


def _document(value):
    if not isinstance(value, str):
        raise ValidationError("The component clipboard document id must be text.")
    return value


def _name(component):
    try:
        return component_name(component)
    except SimWorldError as error:
        raise ValidationError(f"Cannot use component clipboard data: {error}") from error


def _editable(name, values):
    fields = {field.name: field for field in COMPONENTS.get(name).fields}
    for key in values:
        if key not in fields:
            raise ValidationError(f"Unknown clipboard field {name}.{key}.")
        if not fields[key].serialize:
            raise ValidationError(f"Clipboard field {name}.{key} is a runtime field.")
        if widget_kind(fields[key]) == "readonly":
            raise ValidationError(f"Clipboard field {name}.{key} is readonly.")
    return fields


def _text_size(text):
    if not isinstance(text, str):
        raise ValidationError("Component clipboard data must be JSON text.")
    try:
        size = len(text.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise ValidationError("Component clipboard data must be valid UTF-8 text.") from error
    if size > _MAX_BYTES:
        raise ValidationError("Component clipboard data exceeds the 1 MiB limit.")


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValidationError(f"Duplicate JSON key {key!r} in component clipboard data.")
        result[key] = value
    return result


def _constant(value):
    raise ValidationError(f"Component clipboard data contains non-finite number {value}.")


def _finite(value):
    if isinstance(value, float) and not isfinite(value):
        raise ValidationError("Component clipboard data contains a non-finite number.")
    if isinstance(value, dict):
        for item in value.values():
            _finite(item)
    elif isinstance(value, list):
        for item in value:
            _finite(item)


def copy_component_data(world, entity, component, document_id) -> str:
    """Copy editable serialized fields, without caches or component construction."""
    name = _name(component)
    document_id = _document(document_id)
    world._alloc.check(entity)
    instance = world.get(entity, name)
    info = COMPONENTS.get(name)
    if type(instance) is not info.cls:
        raise ValidationError(f"The {name} instance has an outdated type; refresh it before copying.")
    with _rng_neutral(world):
        try:
            # Match component_to_dict's serialization hook and value conversion,
            # but filter before conversion: an excluded readonly runtime object
            # must not prevent copying the component's editable field data.
            check = getattr(instance, "_check_serializable", None)
            if check is not None:
                check()
            serialized = {field.name: _json_value(getattr(instance, field.name))
                          for field in info.fields
                          if field.serialize and widget_kind(field) != "readonly"}
            payload = {"format": _FORMAT, "version": _VERSION, "component": name,
                       "fields": serialized,
                       "source_document_id": document_id}
            text = json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2)
        except (SimWorldError, TypeError, ValueError, OverflowError, RecursionError) as error:
            raise ValidationError(f"Cannot copy {name} component data: {error}") from error
    _text_size(text)
    return text


def parse_component_data(text, component) -> dict:
    """Validate a strict v1 envelope; return detached raw JSON field values.

    Values are coerced against the target component by paste_component_command.
    Parsing never resolves references, constructs defaults or touches a world.
    """
    name = _name(component)
    _text_size(text)
    try:
        payload = json.loads(text, object_pairs_hook=_pairs, parse_constant=_constant)
        _finite(payload)  # JSON exponent overflow, such as 1e999, is also invalid.
    except (ValueError, TypeError, RecursionError) as error:
        raise ValidationError(f"Invalid component clipboard JSON: {error}") from error
    if not isinstance(payload, dict) or payload.keys() != _KEYS:
        raise ValidationError("Component clipboard data must contain exactly format, version, component, fields and source_document_id.")
    if payload["format"] != _FORMAT or type(payload["version"]) is not int or payload["version"] != _VERSION:
        raise ValidationError("Unsupported component clipboard format or version; expected simworld-component version 1.")
    if not isinstance(payload["component"], str) or payload["component"] != name:
        raise ValidationError(f"Component clipboard data is for {payload['component']!r}, not {name!r}.")
    _document(payload["source_document_id"])
    if not isinstance(payload["fields"], dict):
        raise ValidationError("Component clipboard fields must be a JSON object.")
    _editable(name, payload["fields"])
    return deepcopy(payload)


def paste_component_command(world, entity, component, text, document_id, reference_policy="clear") -> MultiSetFields:
    """Prepare one bound edit, clearing references unless preservation is explicit.

    Preserved ids must come from this document and still be alive. Clearing is
    deliberate even for same-document data; integer ids are never inferred from
    floats or matched across documents. Parent edits use hierarchy-aware commands.
    """
    name = _name(component)
    document_id = _document(document_id)
    if reference_policy not in ("clear", "preserve"):
        raise ValidationError("Choose reference_policy='clear' or 'preserve'.")
    payload = parse_component_data(text, name)
    fields = _editable(name, payload["fields"])
    with _rng_neutral(world):
        values = {}
        for key, raw in payload["fields"].items():
            info = fields[key]
            if widget_kind(info) == "entity":
                if type(raw) is not int or raw < 0:
                    raise ValidationError(f"{name}.{key}: entity references must be non-negative integer ids, never floats or booleans.")
                if reference_policy == "preserve":
                    if payload["source_document_id"] != document_id:
                        raise ValidationError("Entity references can only be preserved within the source document.")
                    if raw and not world.is_alive(raw):
                        raise ValidationError(f"{name}.{key}: referenced entity {raw} is not alive.")
                else:
                    raw = 0
            values[key] = coerce_value(info, raw, clamp=False, label=f"{name}.{key}")
        return MultiSetFields(world, [entity], name, values)
