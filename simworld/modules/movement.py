"""Optional per-entity movement speed and distance costs."""

from ..registry import component, prop
from .base import Module, register_module


@component(category="movement")
class Mover:
    """Movement speed and energy paid per actual world unit travelled."""

    speed: float = prop(1.0, min=0, max=20, tooltip="Movement speed per unit of time.")
    energy_per_unit: float = prop(0.0, min=0, tooltip="Energy cost per unit of distance.")


@register_module
class MovementModule(Module):
    name = "movement"
    requires = ("terrain",)
    description = "Per-entity movement speed and distance costs."
    builtin = True

    def setup(self, world):
        # Core movement reads Mover when present; no extra system is required.
        pass
