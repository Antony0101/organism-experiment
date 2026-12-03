"""Metadata-only entity forms and one explicitly committed guided creation."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
import dataclasses as dc

from ..registry import COMPONENTS, FieldInfo
from .commands import CreateEntity
from .errors import ValidationError
from .fields import coerce_value, widget_kind
from .placement_tools import placement_point

__all__ = ["CreationField", "CreationSpec", "creation_fields", "creator_components",
           "creation_spec", "create_from_spec"]


@dataclass(frozen=True)
class CreationField:
    component: str
    info: FieldInfo
    required: bool
    factory: bool


@dataclass(frozen=True)
class CreationSpec:
    components: dict
    name: str | None
    position: tuple[float, float]


def _names(component_names):
    if isinstance(component_names, str):
        component_names = [component_names]
    try:
        names = tuple(component_names)
    except TypeError as error:
        raise ValidationError("Choose registered component names.") from error
    seen = set()
    for name in names:
        if not isinstance(name, str) or name not in COMPONENTS:
            raise ValidationError(f"Unknown component {name!r}.")
        if name in seen:
            raise ValidationError(f"Component {name!r} was selected more than once.")
        seen.add(name)
    return names


def creation_fields(component_names) -> tuple[CreationField, ...]:
    """Describe editable constructor fields without constructing a component.

    Reflected factory defaults are registration-time examples; this function
    never calls factories or post-init hooks. Runtime and init=False fields are
    omitted. Each returned FieldInfo is detached from the global registry.
    """
    result = []
    for name in _names(component_names):
        info = COMPONENTS.get(name)
        actual = {field.name: field for field in dc.fields(info.cls)}
        for field in info.fields:
            definition = actual[field.name]
            if not definition.init or not field.serialize or widget_kind(field) == "readonly":
                continue
            result.append(CreationField(name, deepcopy(field),
                                        definition.default is dc.MISSING and definition.default_factory is dc.MISSING,
                                        definition.default_factory is not dc.MISSING))
    return tuple(result)


def creator_components(preset) -> tuple[str, ...]:
    presets = {"marker": ("Position", "Appearance"),
               "organism": ("Position", "Appearance", "Brain", "Mover", "Energy"),
               "advanced": ("Position",)}
    if not isinstance(preset, str) or preset.casefold() not in presets:
        raise ValidationError("Choose Marker, Organism or Advanced.")
    return _names(presets[preset.casefold()])


def _mapping(value, label):
    """Accept mappings or explicit key/value pairs while detecting duplicates."""
    if isinstance(value, Mapping):
        items = list(value.items())
    elif isinstance(value, (tuple, list)):
        items = value
    else:
        raise ValidationError(f"{label} must be a mapping.")
    result = {}
    for pair in items:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise ValidationError(f"{label} must contain key/value pairs.")
        key, item = pair
        if not isinstance(key, str):
            raise ValidationError(f"{label} keys must be text.")
        if key in result:
            raise ValidationError(f"Duplicate {label} key {key!r}.")
        result[key] = item
    return result


def _entity_reference(world, field, value):
    if widget_kind(field) == "entity" and value != 0 and not world.is_alive(value):
        raise ValidationError(f"{field.name}: referenced entity {value} is not alive.")


def creation_spec(world, component_names, values=None, *, name=None, position=None) -> CreationSpec:
    """Validate a detached creation draft without constructors or allocation.

    Only edited values are supplied to constructors; untouched defaults and
    factories remain omitted. Explicit placement overrides Position.x/y. When
    placement is absent, edited/static Position defaults determine it; a draft
    without Position uses the world center, as the session adds Position itself.
    """
    names = _names(component_names)
    if name is not None:
        if not isinstance(name, str):
            raise ValidationError("Entity name must be text or None.")
        if name in world._names:
            raise ValidationError(f"An entity named {name!r} already exists.")
    supplied = _mapping({} if values is None else values, "component values")
    unknown = supplied.keys() - set(names)
    if unknown:
        raise ValidationError(f"Values were supplied for unselected components: {sorted(unknown)!r}.")
    fields = creation_fields(names)
    editable = {(field.component, field.info.name): field for field in fields}
    components = {component: {} for component in names}
    for component, raw_values in supplied.items():
        for field, value in _mapping(raw_values, f"{component} fields").items():
            definition = editable.get((component, field))
            if definition is None:
                raise ValidationError(f"{component}.{field} is not an editable constructor field.")
            value = coerce_value(definition.info, value, clamp=False, label=f"{component}.{field}")
            _entity_reference(world, definition.info, value)
            components[component][field] = value
    if position is not None:
        point = placement_point(world, position)
        if "Position" not in components:
            _names(("Position",))
            components["Position"] = {}
        components["Position"].update(x=point[0], y=point[1])
    elif "Position" in components:
        definitions = {field.name: field for field in dc.fields(COMPONENTS.get("Position").cls)}
        coordinates = []
        for axis in ("x", "y"):
            if axis in components["Position"]:
                coordinates.append(components["Position"][axis])
            else:
                definition = definitions[axis]
                if definition.default is dc.MISSING:
                    raise ValidationError("Specify placement coordinates for required or generated Position defaults.")
                coordinates.append(definition.default)
        point = placement_point(world, coordinates)
    else:
        point = placement_point(world, (world.width / 2, world.height / 2))
    for component in components:
        info = COMPONENTS.get(component)
        for definition in dc.fields(info.cls):
            if (definition.init and definition.default is dc.MISSING and definition.default_factory is dc.MISSING
                    and definition.name not in components[component]):
                raise ValidationError(f"{component}.{definition.name} is required before creating an entity.")
    return CreationSpec(deepcopy(components), name, point)


@contextmanager
def _preserve_rng(world):
    rng = world.rng
    state = deepcopy(rng.bit_generator.state)
    try:
        yield
    finally:
        world.resources["rng"] = rng
        rng.bit_generator.state = deepcopy(state)


def create_from_spec(session, spec) -> int:
    """Create once through the session, preserving the simulation RNG.

    Component constructors/factories run only after explicit Create. Their
    template values are captured once, so undo/redo does not invoke them again.
    Both successful and rejected guided creation leave the live simulation RNG
    unchanged; ordinary engine/CreateEntity behavior is unaffected.
    """
    session._require_edit("create entities")
    if not isinstance(spec, CreationSpec):
        raise ValidationError("Create requires a validated CreationSpec.")
    checked = creation_spec(session.world, tuple(spec.components), spec.components,
                            name=spec.name, position=spec.position)
    with _preserve_rng(session.world):
        components = CreateEntity(checked.components, name=checked.name).components
        for component in components:
            name = component.__component_name__
            for field in creation_fields((name,)):
                value = coerce_value(field.info, getattr(component, field.info.name), clamp=False,
                                     label=f"{name}.{field.info.name}")
                _entity_reference(session.world, field.info, value)
    with _preserve_rng(session.world):
        return session.create_entity(components, name=checked.name, position=checked.position)
