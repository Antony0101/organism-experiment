"""Validated data-only descriptions of user components; no code is evaluated."""

from __future__ import annotations

from copy import deepcopy
import dataclasses as dc
import json
import keyword
import unicodedata
from pathlib import Path

from ..registry import COMPONENTS, ComponentInfo, FieldInfo, prop
from .errors import SchemaError, ValidationError
from .fields import coerce_value
from .commands import Command

SCHEMA_FORMAT = "simworld-component"
SCHEMA_FORMAT_VERSION = 1
SCHEMA_MODULE = "simworld_user_components"
FIELD_TYPES = ("float", "int", "bool", "str", "vec2", "color", "entity", "choice")
__all__ = ["SCHEMA_FORMAT", "SCHEMA_FORMAT_VERSION", "SCHEMA_MODULE", "FIELD_TYPES", "FieldSchema", "ComponentSchema"]
__all__ += ["SchemaStore"]
__all__ += ["DefineComponentSchema", "RemoveComponentSchema"]


def _identifier(name, *, capital=False):
    if isinstance(name, str) and unicodedata.normalize("NFKC", name) != name:
        raise SchemaError(f"Identifier {name!r} must use normalized Unicode spelling.")
    if (not isinstance(name, str) or not name.isidentifier() or keyword.iskeyword(name)
            or name.startswith("_") or (capital and not name[0].isupper())):
        raise SchemaError(f"Invalid {'component' if capital else 'field'} name {name!r}.")


@dc.dataclass
class FieldSchema:
    name: str
    type: str = "float"
    default: object = None
    min: float | None = None
    max: float | None = None
    tooltip: str = ""
    choices: list = dc.field(default_factory=list)

    def __post_init__(self):
        _identifier(self.name)
        if self.type not in FIELD_TYPES:
            raise SchemaError(f"Unsupported schema type {self.type!r}.")
        if not isinstance(self.tooltip, str):
            raise SchemaError("Tooltip must be text.")
        if not isinstance(self.choices, (list, tuple)):
            raise SchemaError("Choices must be a list of strings.")
        self.choices = list(self.choices)
        if self.type == "choice":
            if (not self.choices or any(not isinstance(v, str) or not v for v in self.choices)
                    or len(set(self.choices)) != len(self.choices)):
                raise SchemaError("Choice fields require distinct, nonempty string choices.")
        elif self.choices:
            raise SchemaError("Only choice fields accept choices.")
        if self.type not in ("float", "int") and (self.min is not None or self.max is not None):
            raise SchemaError("Only numeric fields accept min/max.")
        try:
            for key in ("min", "max"):
                if getattr(self, key) is not None:
                    setattr(self, key, coerce_value(FieldInfo(key, "float"), getattr(self, key)))
            if self.min is not None and self.max is not None and self.min > self.max:
                raise SchemaError("Field min must not exceed max.")
            if self.default is None:
                self.default = {"float": 0.0, "int": 0, "bool": False, "str": "", "vec2": (0., 0.),
                                "color": (255, 255, 255), "entity": 0, "choice": self.choices[0] if self.choices else ""}[self.type]
                if self.type in ("float", "int") and self.min is not None:
                    from math import ceil
                    self.default = max(self.default, ceil(self.min) if self.type == "int" else self.min)
            self.default = coerce_value(self.info(), self.default)
        except ValidationError as exc:
            raise SchemaError(str(exc)) from exc

    def info(self):
        base = {"vec2": "tuple", "color": "tuple", "entity": "int", "choice": "str"}.get(self.type, self.type)
        meta = {"widget": {"str": "text"}.get(self.type, self.type)}
        if self.type == "choice":
            meta["choices"] = list(self.choices)
        return FieldInfo(self.name, base, self.default, self.min, self.max, self.tooltip, meta=meta)

    def to_dict(self):
        return json.loads(json.dumps(dc.asdict(self)))

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict) or data.keys() - {f.name for f in dc.fields(cls)}:
            raise SchemaError("Malformed field schema or unknown keys.")
        try:
            return cls(**deepcopy(data))
        except TypeError as exc:
            raise SchemaError(str(exc)) from exc


@dc.dataclass
class ComponentSchema:
    name: str
    fields: list[FieldSchema] = dc.field(default_factory=list)
    category: str = "user"
    doc: str = ""
    version: int = 1

    def __post_init__(self):
        _identifier(self.name, capital=True)
        if not isinstance(self.fields, (list, tuple)):
            raise SchemaError("Schema fields must be a list.")
        self.fields = [FieldSchema.from_dict(f.to_dict()) if isinstance(f, FieldSchema) else FieldSchema.from_dict(f) for f in self.fields]
        names = [f.name for f in self.fields]
        if len(names) != len(set(names)):
            raise SchemaError("Field names must be unique.")
        if not isinstance(self.category, str) or not isinstance(self.doc, str):
            raise SchemaError("Category and doc must be text.")
        if type(self.version) is not int or self.version < 1:
            raise SchemaError("Schema version must be a positive integer.")

    def field(self, name):
        for field in self.fields:
            if field.name == name:
                return field
        raise SchemaError(f"Unknown field {name!r} in {self.name}.")

    def to_dict(self):
        return {"format": SCHEMA_FORMAT, "format_version": SCHEMA_FORMAT_VERSION, "name": self.name,
                "version": self.version, "category": self.category, "doc": self.doc,
                "fields": [f.to_dict() for f in self.fields]}

    @classmethod
    def from_dict(cls, data):
        allowed = {"format", "format_version", "name", "fields", "category", "doc", "version"}
        if not isinstance(data, dict) or data.keys() - allowed:
            raise SchemaError("Malformed component schema or unknown keys.")
        if data.get("format", SCHEMA_FORMAT) != SCHEMA_FORMAT or type(data.get("format_version", 1)) is not int or data.get("format_version", 1) != 1:
            raise SchemaError("Unsupported component schema format/version.")
        try:
            return cls(**{key: deepcopy(value) for key, value in data.items() if key not in ("format", "format_version")})
        except TypeError as exc:
            raise SchemaError(str(exc)) from exc

    def to_json(self):
        return json.dumps(self.to_dict(), indent=2, allow_nan=False)

    @classmethod
    def from_json(cls, text):
        try:
            return cls.from_dict(json.loads(text))
        except (TypeError, ValueError) as exc:
            raise SchemaError(f"Invalid schema JSON: {exc}") from exc

    def same_definition(self, other):
        if not isinstance(other, ComponentSchema):
            return False
        first, second = self.to_dict(), other.to_dict()
        first.pop("version")
        second.pop("version")
        return first == second

    def build_class(self):
        """Build a real slotted dataclass without publishing it in the registry."""
        types = {"float": float, "int": int, "bool": bool, "str": str, "vec2": tuple,
                 "color": tuple, "entity": int, "choice": str}
        fields = [(f.name, types[f.type], prop(deepcopy(f.default), min=f.min, max=f.max,
                                             tooltip=f.tooltip, **f.info().meta)) for f in self.fields]
        cls = dc.make_dataclass(self.name, fields, slots=True,
                                namespace={"__module__": SCHEMA_MODULE, "__doc__": self.doc})
        cls.__module__ = SCHEMA_MODULE  # Python 3.12 supplies its caller module.
        cls.__component_name__ = self.name
        return cls


class SchemaStore:
    """Own schema descriptions; generated classes remain process-global."""

    def __init__(self):
        self.schemas = {}

    def check_name_free(self, name):
        info = COMPONENTS._items.get(name)
        if info is not None and info.cls.__module__ != SCHEMA_MODULE:
            raise SchemaError(f"Component {name!r} belongs to Python code.")

    def _prepare(self, schema, *, define=False):
        schema = ComponentSchema.from_dict(schema.to_dict()) if isinstance(schema, ComponentSchema) else ComponentSchema.from_dict(schema)
        self.check_name_free(schema.name)
        old = self.schemas.get(schema.name)
        if define and old is not None:
            schema.version = old.version if old.same_definition(schema) else old.version + 1
        info = ComponentInfo(schema.name, schema.build_class(), schema.category, schema.doc,
                             [f.info() for f in schema.fields])
        return schema, info

    def register(self, schema):
        schema, info = self._prepare(schema)
        self.schemas[schema.name] = schema
        COMPONENTS.register(schema.name, info, replace=True)
        return schema

    def define(self, schema):
        schema, info = self._prepare(schema, define=True)
        self.schemas[schema.name] = schema
        COMPONENTS.register(schema.name, info, replace=True)
        return schema

    def remove(self, name):
        if name not in self.schemas:
            raise SchemaError(f"Unknown schema {name!r}.")
        self.check_name_free(name)
        schema = self.schemas.pop(name)
        COMPONENTS.unregister(name)
        return schema

    def to_list(self):
        return [self.schemas[name].to_dict() for name in sorted(self.schemas)]

    def load_list(self, items):
        if not isinstance(items, list):
            raise SchemaError("Schema list must be a list.")
        prepared = [self._prepare(item) for item in items]
        names = [schema.name for schema, _ in prepared]
        if len(names) != len(set(names)):
            raise SchemaError("Duplicate schemas in one load.")
        for schema, info in prepared:
            self.schemas[schema.name] = schema
            COMPONENTS.register(schema.name, info, replace=True)
        return self

    def load_dir(self, folder):
        from .save_transaction import read_guard
        try:
            with read_guard(folder, directory=True):
                items = [json.loads(path.read_text(encoding="utf-8")) for path in sorted(Path(folder).glob("*.json"))]
                return self.load_list(items)
        except (OSError, ValueError) as exc:
            raise SchemaError(f"Cannot load schema directory: {exc}") from exc

    def save_payloads(self, folder):
        """Prepare schema writes/deletions without changing any destination."""
        folder = Path(folder).resolve()
        changes = {folder / f"{schema.name}.json": (schema.to_json() + "\n").encode("utf-8")
                   for schema in self.schemas.values()}
        for path in folder.glob("*.json"):
            if path.stem not in self.schemas:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(data, dict) and data.get("format") == SCHEMA_FORMAT and data.get("name") == path.stem:
                    changes[path] = None
        return changes

    def save_dir(self, folder):
        from .save_transaction import read_guard, commit
        with read_guard(folder, directory=True) as root:
            commit(root, self.save_payloads(folder))


class _SchemaCommand(Command):
    def _plan(self, world):
        from .schema_migration import prepare_schema_migration
        return prepare_schema_migration(self.store, world, self.schema,
                                        delete=self.name if self.schema is None else None,
                                        project=self.project)

    def do(self, world):
        plan = self._plan(world).require_supported()
        if not self._prepared:
            # Everything that can fail is prepared before publishing any state.
            self._world, self._signature = world, plan.signature
            self.name = plan.name
            self.old_schemas = dict(self.store.schemas)
            self.old_registry = dict(COMPONENTS.items())
            self.old_instances = dict(world._stores.get(self.name, {}))
            self.old_values = {usage.identifier: deepcopy(usage.before) for usage in plan.entity_changes}
            self.old_prefabs = dict(world._prefabs)
            self.new_schemas, self.new_registry = dict(self.old_schemas), dict(self.old_registry)
            if plan.deletion:
                self.new_schemas.pop(self.name)
                self.new_registry.pop(self.name)
            else:
                self.new_schemas[self.name] = plan.schema
                self.new_registry[self.name] = plan._info
            self.new_instances, self.new_prefabs = plan._instances, plan._prefabs
            self.new_values = {usage.identifier: deepcopy(usage.after) for usage in plan.entity_changes}
            self._prepared = True
        elif world is not self._world or plan.signature != self._signature:
            raise ValidationError("Schema migration inputs changed before redo.")
        self._write(world, self.new_schemas, self.new_registry, self.new_instances,
                    self.new_values, self.new_prefabs)

    def _write(self, world, schemas, registry, instances, values, prefabs):
        for entity, instance in instances.items():
            for name, value in values[entity].items():
                setattr(instance, name, deepcopy(value))
        for target, saved in ((self.store.schemas, schemas), (COMPONENTS._items, registry),
                              (world._stores.setdefault(self.name, {}), instances),
                              (world._prefabs, prefabs)):
            target.clear()
            target.update(saved)

    def undo(self, world):
        self._write(world, self.old_schemas, self.old_registry, self.old_instances,
                    self.old_values, self.old_prefabs)


class DefineComponentSchema(_SchemaCommand):
    label = "Define component schema"

    def __init__(self, store, schema, *, project=None):
        self.store, self.project = store, project
        self.schema = ComponentSchema.from_dict(schema.to_dict()) if isinstance(schema, ComponentSchema) else ComponentSchema.from_dict(schema)
        self._prepared = False


class RemoveComponentSchema(_SchemaCommand):
    label = "Remove component schema"

    def __init__(self, store, name, *, project=None):
        self.store, self.name, self.project = store, name, project
        self.schema = None
        self._prepared = False
