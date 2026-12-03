"""Pure placement and shared group snapping calculations."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import dataclasses as dc
from math import ceil, floor
from numbers import Integral

from ..registry import COMPONENTS, FieldInfo
from .commands_authoring import translation_preview
from .errors import ValidationError
from .fields import coerce_value, widget_kind

__all__ = ["placement_point", "snapped_translation_delta", "PrefabPreview", "prefab_preview", "prefab_batch_positions"]


@dataclass(frozen=True)
class PrefabPreview:
    """A detached placement ghost described entirely from stored template data."""

    prefab: str
    position: tuple[float, float]
    color: tuple[int, int, int]
    size: int
    components: tuple[str, ...]
    description: str


def prefab_preview(world, prefab, point, *, snap=False) -> PrefabPreview:
    """Describe prefab placement without constructors, factories or allocation.

    Appearance comes from explicit template values or static registered defaults.
    An omitted factory-backed Appearance value cannot predict the next instance,
    so its template must provide an explicit value before a ghost can be shown.
    Other omitted defaults/factories are left untouched.
    """
    if not isinstance(prefab, str) or prefab not in world._prefabs:
        raise ValidationError(f"Unknown prefab {prefab!r}; choose an existing template.")
    position = placement_point(world, point, snap=snap)
    template = world._prefabs[prefab]
    if not isinstance(template, Mapping):
        raise ValidationError(f"Prefab {prefab!r} must contain a component mapping.")
    for component, values in template.items():
        if not isinstance(component, str) or component not in COMPONENTS:
            raise ValidationError(f"Prefab {prefab!r} references unknown component {component!r}.")
        if not isinstance(values, Mapping):
            raise ValidationError(f"Prefab {prefab!r} values for {component!r} must be a mapping.")
        info = COMPONENTS.get(component)
        definitions = {field.name: field for field in dc.fields(info.cls)}
        reflected = {field.name: field for field in info.fields}
        unknown = set(values) - reflected.keys()
        if unknown:
            raise ValidationError(f"Prefab {prefab!r} has unknown fields for {component}: {sorted(unknown, key=str)!r}.")
        for name, definition in definitions.items():
            if name in values and not definition.init:
                raise ValidationError(f"Prefab field {component}.{name} is not a constructor field.")
            if (definition.init and definition.default is dc.MISSING and definition.default_factory is dc.MISSING
                    and name not in values and not (component == "Position" and name in ("x", "y"))):
                raise ValidationError(f"Prefab {prefab!r} requires field {component}.{name}.")
        for name, value in values.items():
            field = reflected[name]
            if (field.serialize and widget_kind(field) != "readonly"
                    and not (component == "Position" and name in ("x", "y"))):
                coerce_value(field, value, clamp=False, label=f"{component}.{name}")

    color, size = (255, 255, 255), 1
    if "Appearance" in template:
        info = COMPONENTS.get("Appearance")
        reflected = {field.name: field for field in info.fields}
        definitions = {field.name: field for field in dc.fields(info.cls)}
        appearance = template["Appearance"]
        resolved = {}
        for name in ("color", "size"):
            if name not in reflected or name not in definitions:
                raise ValidationError(f"Appearance metadata is missing {name!r}; reload or repair the component.")
            if name in appearance:
                value = appearance[name]
            elif definitions[name].default_factory is not dc.MISSING:
                raise ValidationError(f"Prefab {prefab!r} needs explicit Appearance.{name} to preview a generated default.")
            elif definitions[name].default is dc.MISSING:
                raise ValidationError(f"Prefab {prefab!r} requires Appearance.{name}.")
            else:
                value = reflected[name].default
            resolved[name] = coerce_value(reflected[name], value, clamp=False, label=f"Appearance.{name}")
        color, size = tuple(resolved["color"]), int(resolved["size"])
    components = tuple(template)
    if "Position" not in components:
        components += ("Position",)
    description = (f"{prefab!r} at {position}: {', '.join(components)}; "
                   f"color {color}, size {size}.")
    return PrefabPreview(prefab, position, color, size, components, description)


def placement_point(world, point, *, snap=False) -> tuple[float, float]:
    """Validate a world position and optionally choose its containing cell center.

    Snapping does not turn an outside pointer into an accepted placement. Both
    snapped and unsnapped placement use the world's half-open bounds.
    """
    if hasattr(point, "x") and hasattr(point, "y"):
        point = point.x, point.y
    x, y = coerce_value(FieldInfo("placement", "tuple", meta={"widget": "vec2"}), point)
    if not (0 <= x < world.width and 0 <= y < world.height):
        raise ValidationError("Placement must be inside the world (upper edges are excluded).")
    return (floor(x) + .5, floor(y) + .5) if snap else (x, y)


def prefab_batch_positions(world, point, count=1, spacing=(1., 0.), *, snap=False) -> tuple[tuple[float, float], ...]:
    """Validate a bounded batch, snapping its anchor once and preserving spacing."""
    if isinstance(count, bool) or not isinstance(count, Integral) or not 1 <= count <= 100:
        raise ValidationError("Prefab count must be an integer from 1 to 100.")
    sx, sy = coerce_value(FieldInfo("spacing", "tuple", meta={"widget": "vec2"}), spacing)
    x, y = placement_point(world, point, snap=snap)
    return tuple(placement_point(world, (x + i * sx, y + i * sy)) for i in range(int(count)))


def snapped_translation_delta(world, entities, delta, *, origins=None, primary=None) -> tuple[float, float]:
    """Snap one anchor while retaining every selected entity's relative offset.

    The primary defaults to the last distinct input entity. Its nearest requested
    cell center is constrained to centers that keep the entire group inside the
    world. Continuous edge clamping is deliberately avoided: a group with no
    feasible center must be moved with snapping turned off.
    """
    preview = translation_preview(world, entities, delta, origins=origins)
    if not preview:
        raise ValidationError("Select at least one positioned entity to snap.")
    ids = [entity for entity, _, _ in preview]
    if primary is None:
        primary = ids[-1]
    if isinstance(primary, bool) or primary not in ids:
        raise ValidationError("The snapping primary must belong to the selected group.")
    requested = next((x, y) for entity, x, y in preview if entity == primary)
    positions = [(world.get(entity, "Position").x, world.get(entity, "Position").y) for entity in ids]
    anchor = positions[ids.index(primary)]
    result = []
    for axis, dimension in enumerate((world.width, world.height)):
        offsets = [point[axis] - anchor[axis] for point in positions]
        lower, upper = -min(offsets), dimension - max(offsets)
        # Centers i + .5 must be >= lower and strictly < upper.
        first = max(0, ceil(lower - .5))
        last = min(dimension - 1, ceil(upper - .5) - 1)
        if first > last:
            raise ValidationError("No cell center fits this selected group; turn snapping off to move it.")
        index = max(first, min(last, floor(requested[axis])))
        result.append(index + .5 - anchor[axis])
    snapped = result[0], result[1]
    # Verify the same bounded translation used by the commit still lands on its
    # chosen center; unusual floating-point scales must not silently break snap.
    checked = translation_preview(world, ids, snapped, origins=origins)
    _, x, y = next(row for row in checked if row[0] == primary)
    if x != floor(x) + .5 or y != floor(y) + .5:
        raise ValidationError("A cell center cannot be represented for this group; turn snapping off to move it.")
    return snapped
