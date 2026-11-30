"""Scheduled field decay, terrain-weighted regrowth and stable diffusion."""

from math import ceil

import numpy as np

from ..errors import ConfigError
from ..systems import system
from .base import Module, register_module


@system(stage="update", order=-10)
def update_fields(world):
    """Evolve only field layers, preserving the specified operation order."""
    for layer in world.layers.values():
        if layer.kind != "field":
            continue
        regrow = layer.props.get("regrow", 0.0)
        regrow_by = layer.props.get("regrow_by")
        if regrow and layer.max is None:
            raise ConfigError(f"Field {layer.name!r} needs max when regrow is nonzero.")
        if regrow_by is not None and not any(
            regrow_by in terrain.props for terrain in world.terrains.by_id.values()
        ):
            raise ConfigError(f"Field {layer.name!r} regrow_by property {regrow_by!r} is not defined by any terrain.")
        if layer.decay_rate:
            layer.decay(dt=world.dt)
        if regrow:
            rate = regrow * world.dt
            if regrow_by is not None:
                fertility = world.terrains.prop_grid(regrow_by)
                rate = rate * fertility.reshape(fertility.shape + (1,) * len(layer.shape))
            rate = np.clip(rate, 0, 1)
            layer.data += np.maximum(layer.max - layer.data, 0) * rate
        if layer.diffusion_rate:
            total = layer.diffusion_rate * world.dt
            count = max(1, ceil(total / 0.25))
            names = layer.props.get("diffuse_on")
            mask = world.terrains.mask(names) if names is not None else None
            for _ in range(count):
                layer.diffuse(total / count, mask)
        layer.clamp()


@register_module
class ResourcesModule(Module):
    name = "resources"
    requires = ("terrain",)
    description = "Field decay, terrain-weighted regrowth and diffusion."
    builtin = True

    def setup(self, world):
        world.register(update_fields)
