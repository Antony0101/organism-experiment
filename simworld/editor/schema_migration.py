"""Detached, exhaustive previews for bounded user-component migrations.

Planning never registers a class or changes scene data. Scene templates are
partial mappings: omitted fields keep using the type default. Persisted project
templates are reported, but editing their files is outside scene-command undo.
"""
from __future__ import annotations

from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from hashlib import sha256
import json

from ..registry import COMPONENTS
from .errors import SchemaError, ValidationError
from .fields import coerce_value
from .schema import ComponentSchema

__all__ = ["ValueChange", "UsageChange", "MigrationPlan", "plan_schema_migration",
           "prepare_schema_migration"]


@dataclass(frozen=True)
class ValueChange:
    field: str
    before: object
    after: object
    reason: str


@dataclass(frozen=True)
class UsageChange:
    kind: str
    identifier: object
    before: dict
    after: dict | None
    changes: tuple[ValueChange, ...] = ()
    effective_before: dict = field(default_factory=dict)
    effective_after: dict | None = None


def _token(value):
    """Preserve mapping order and scalar/sequence types in review signatures."""
    if isinstance(value, Mapping):
        return ["mapping", [[_token(key), _token(item)] for key, item in value.items()]]
    if isinstance(value, (tuple, list)):
        return [type(value).__name__, [_token(item) for item in value]]
    if value is None or type(value) in (str, int, float, bool):
        return [type(value).__name__, value]
    raise ValidationError(f"Unsupported migration data: {type(value).__name__}.")


def _digest(value):
    return sha256(json.dumps(_token(value), ensure_ascii=False, allow_nan=False,
                             separators=(",", ":")).encode("utf-8")).hexdigest()


def _text(value):
    try:
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError, OverflowError, RecursionError):
        return f"<unsupported {type(value).__name__} data>"


@dataclass
class MigrationPlan:
    name: str
    deletion: bool
    schema: ComponentSchema | None
    entity_ids: tuple
    prefab_names: tuple[str, ...]
    project_prefab_names: tuple[str, ...]
    added_fields: tuple[str, ...]
    removed_fields: tuple[str, ...]
    changed_fields: tuple[str, ...]
    default_changes: tuple[ValueChange, ...]
    entity_changes: tuple[UsageChange, ...]
    prefab_changes: tuple[UsageChange, ...]
    diagnostics: tuple[str, ...]
    signature: str
    _store: object = field(repr=False)
    _world: object = field(repr=False)
    _source_schema: ComponentSchema | None = field(repr=False)
    _info: object = field(repr=False)
    _instances: dict = field(repr=False)
    _prefabs: dict = field(repr=False)

    @property
    def supported(self):
        return not self.diagnostics

    def require_supported(self):
        if self.diagnostics:
            raise ValidationError("Migration is unsupported: " + " ".join(self.diagnostics))
        return self

    def validate_current(self, session):
        """Reject a reviewed preview if any affected input has since changed."""
        if session.schemas is not self._store or session.world is not self._world:
            raise ValidationError("Migration preview belongs to a replaced document; preview again.")
        current = plan_schema_migration(session, self._source_schema,
                                        delete=self.name if self.deletion else None)
        current.require_supported()
        if current.signature != self.signature:
            raise ValidationError("Migration usages or definition changed; preview again before applying.")
        self.require_supported()
        return self

    def describe(self):
        lines = [f"{'Delete' if self.deletion else 'Migrate'} user type {self.name}",
                 f"Live instances: {len(self.entity_ids)}; scene prefabs: {len(self.prefab_names)}; "
                 f"persisted project prefabs: {len(self.project_prefab_names)}.",
                 "Added fields: " + (", ".join(self.added_fields) or "(none)"),
                 "Removed fields: " + (", ".join(self.removed_fields) or "(none)"),
                 "Changed fields: " + (", ".join(self.changed_fields) or "(none)"), "", "Type defaults:"]
        if not self.default_changes:
            lines.append("  (unchanged)")
        for change in self.default_changes:
            lines.append(f"  {change.field}: {_text(change.before)} -> {_text(change.after)} ({change.reason})")
        for usage in (*self.entity_changes, *self.prefab_changes):
            lines.extend(["", f"{usage.kind} {usage.identifier}:",
                          f"  Values: {_text(usage.before)} -> " +
                          ("remove component" if usage.after is None else _text(usage.after))])
            if usage.kind == "Scene prefab":
                lines.append(f"  Effective values/defaults: {_text(usage.effective_before)} -> " +
                             ("remove component" if usage.effective_after is None else _text(usage.effective_after)))
                lines.append("  Omitted fields continue to use the type defaults.")
            for change in usage.changes:
                lines.append(f"  {change.field}: {_text(change.before)} -> {_text(change.after)} ({change.reason})")
        if self.project_prefab_names:
            lines.extend(["", "Persisted project prefab usages: " + ", ".join(self.project_prefab_names)])
        if self.deletion:
            lines.extend(["", "Delete removes this type and its component instances/template entries. "
                          "Entities, prefab names and other components remain."])
        lines.extend(["", "Unsupported: " + " ".join(self.diagnostics) if self.diagnostics else
                      "Supported. Apply is one undoable scene edit; this preview changes nothing."])
        return "\n".join(lines)


def _values(info, supplied, world, *, partial, label):
    if not isinstance(supplied, Mapping):
        raise ValidationError(f"{label} component data must be a mapping.")
    fields = {item.name: item for item in info.fields}
    if any(key not in fields for key in supplied):
        raise ValidationError(f"{label} contains unknown component fields.")
    if not partial and set(supplied) != set(fields):
        raise ValidationError(f"{label} is missing component fields.")
    result = {}
    for name, value in supplied.items():
        fi = fields[name]
        result[name] = coerce_value(fi, value, label=f"{label}.{name}")
        if fi.meta.get("widget") == "entity" and result[name] and not world.is_alive(result[name]):
            raise ValidationError(f"{label}.{name} has stale entity reference {result[name]}.")
    return result


def _migrated_values(before, info, world, *, partial):
    fields = {item.name: item for item in info.fields}
    after, changes = {}, []
    # Partial templates retain their explicit key order and omissions.
    names = [name for name in before if name in fields] if partial else list(fields)
    for name in names:
        fi = fields[name]
        if name not in before:
            after[name] = deepcopy(fi.default)
            changes.append(ValueChange(name, None, deepcopy(after[name]), "added field uses its default"))
            continue
        try:
            value = coerce_value(fi, before[name])
            reason = "supported conversion"
        except ValidationError as error:
            value = deepcopy(fi.default)
            reason = f"replaced with default: {error}"
        if fi.meta.get("widget") == "entity" and value and not world.is_alive(value):
            raise ValidationError(f"{name} would contain stale entity reference {value}.")
        after[name] = value
        if _token(before[name]) != _token(value):
            changes.append(ValueChange(name, deepcopy(before[name]), deepcopy(value), reason))
    for name in before:
        if name in fields:
            continue
        changes.append(ValueChange(name, deepcopy(before[name]), None, "field removed"))
    return after, tuple(changes)


def prepare_schema_migration(store, world, schema=None, *, delete=None, project=None):
    """Plan from headless owners, with no registration or scene mutation."""
    if (schema is None) == (delete is None):
        raise SchemaError("Provide a component schema or a type name to delete.")
    source = (ComponentSchema.from_dict(schema.to_dict()) if isinstance(schema, ComponentSchema)
              else ComponentSchema.from_dict(schema)) if schema is not None else None
    name = delete if delete is not None else source.name
    store.check_name_free(name)
    old_schema, old_info = store.schemas.get(name), COMPONENTS._items.get(name)
    if delete is not None and old_schema is None:
        raise SchemaError(f"Unknown schema {name!r}.")
    candidate, info = store._prepare(source, define=True) if source else (None, None)
    diagnostics = []
    if old_schema is not None and (old_info is None or old_info.fields != [f.info() for f in old_schema.fields]):
        diagnostics.append(f"{name} registration no longer matches its owned schema.")
    if old_schema is None and old_info is not None:
        diagnostics.append(f"{name} is registered outside this schema store.")
    old_fields = {item.name: item for item in old_schema.fields} if old_schema else {}
    new_fields = {item.name: item for item in candidate.fields} if candidate else {}
    added = tuple(key for key in new_fields if key not in old_fields)
    removed = tuple(key for key in old_fields if key not in new_fields)
    changed = tuple(key for key in new_fields if key in old_fields and
                    new_fields[key].to_dict() != old_fields[key].to_dict())
    defaults = tuple(ValueChange(key, deepcopy(old_fields[key].default) if key in old_fields else None,
                                deepcopy(new_fields[key].default) if key in new_fields else None,
                                "removed default" if key not in new_fields else
                                "added default" if key not in old_fields else "changed default")
                     for key in (*old_fields, *added)
                     if key not in old_fields or key not in new_fields or
                     _token(old_fields[key].default) != _token(new_fields[key].default))
    for item in new_fields.values():
        if item.type == "entity" and item.default:
            diagnostics.append(f"{item.name}: nonzero entity-reference defaults are unsupported.")
    entity_changes, prefab_changes, migrated = [], [], {}
    instances = world._stores.get(name, {})
    if not isinstance(instances, Mapping):
        diagnostics.append(f"{name} component store must be a mapping.")
        instances = {}
    instance_signature = []
    for entity, instance in instances.items():
        label = f"Entity {entity}"
        try:
            if old_info is None or type(instance) is not old_info.cls or not world.is_alive(entity):
                raise ValidationError(f"{label} has a stale component class or entity identity.")
            before = {item.name: deepcopy(getattr(instance, item.name)) for item in old_info.fields}
            _values(old_info, before, world, partial=False, label=label)
            instance_signature.append((entity, id(instance), before))
            after, changes = _migrated_values(before, info, world, partial=False) if info else (None, ())
            entity_changes.append(UsageChange("Entity", entity, before, after, changes))
            if info:
                migrated[entity] = info.cls(**deepcopy(after))
        except (ValidationError, AttributeError, TypeError, ValueError) as error:
            diagnostics.append(f"{label}: {error}")
            instance_signature.append((entity, id(instance), "unsupported"))
    prefab_names, prefabs = [], dict(world._prefabs)
    for prefab, spec in world._prefabs.items():
        if not isinstance(spec, Mapping):
            diagnostics.append(f"Scene prefab {prefab} must contain a component mapping.")
            continue
        if name not in spec:
            continue
        prefab_names.append(prefab)
        label = f"Scene prefab {prefab}"
        try:
            if old_info is None:
                raise ValidationError(f"{label} refers to a type with no owned definition.")
            before = deepcopy(spec[name])
            normalized = _values(old_info, before, world, partial=True, label=label)
            after, changes = _migrated_values(normalized, info, world, partial=True) if info else (None, ())
            effective_before = {item.name: deepcopy(normalized.get(item.name, item.default)) for item in old_info.fields}
            effective_after = ({item.name: deepcopy(after.get(item.name, item.default)) for item in info.fields}
                               if info else None)
            prefab_changes.append(UsageChange("Scene prefab", prefab, before, after, changes,
                                              effective_before, effective_after))
            updated = dict(spec)
            if after is None:
                updated.pop(name)
            else:
                updated[name] = deepcopy(after)
            prefabs[prefab] = updated
        except (ValidationError, TypeError, ValueError) as error:
            diagnostics.append(f"{label}: {error}")
    project_names, project_signature = [], []
    if project is not None:
        try:
            disk_names = project.prefab_names()
        except OSError as error:
            diagnostics.append(f"Cannot inspect all project prefab usages: {error}")
            disk_names = ()
        for prefab in disk_names:
            try:
                path = project.prefabs_dir / (prefab + ".json")
                if path.is_symlink():
                    raise ValidationError(f"Project prefab {prefab} is a symbolic link.")
                payload = path.read_bytes()
                project_signature.append((prefab, sha256(payload).hexdigest()))
                data = json.loads(payload)
                if (not isinstance(data, dict) or data.get("format") != "simworld-prefab" or
                        data.get("name") != prefab or not isinstance(data.get("components"), dict)):
                    raise ValidationError(f"Malformed project prefab {prefab}.")
                if name in data["components"]:
                    project_names.append(prefab)
            except (OSError, ValueError, UnicodeError, ValidationError) as error:
                diagnostics.append(f"Cannot inspect all project prefab usages ({prefab}): {error}")
        if project_names:
            diagnostics.append("Persisted project prefab migration is unsupported: " + ", ".join(project_names) +
                               ". Their files are separate from scene undo/save; no files will be changed.")
    try:
        signature = _digest((id(store), id(world), name, delete is not None,
                             source.to_dict() if source else None,
                             old_schema.to_dict() if old_schema else None, id(old_info),
                             id(old_info.cls) if old_info else None,
                             [(key, id(value), value.to_dict()) for key, value in store.schemas.items()],
                             [(key, id(value), id(value.cls)) for key, value in COMPONENTS.items()],
                             instance_signature,
                             world._prefabs, str(project.root) if project else None, project_signature))
    except (ValidationError, TypeError, ValueError, OverflowError, RecursionError) as error:
        diagnostics.append(f"Malformed migration data: {error}")
        signature = "unsupported"
    return MigrationPlan(name, delete is not None, candidate, tuple(instances), tuple(prefab_names),
                         tuple(project_names), added, removed, changed, defaults,
                         tuple(entity_changes), tuple(prefab_changes), tuple(diagnostics), signature,
                         store, world, source, info, migrated, prefabs)


def plan_schema_migration(session, schema=None, *, delete=None):
    return prepare_schema_migration(session.schemas, session.world, schema, delete=delete,
                                    project=session.project)
