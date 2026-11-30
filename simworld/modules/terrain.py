"""Opt-in terrain declarations and allocation."""

from .base import Module, register_module


@register_module
class TerrainModule(Module):
    name = "terrain"
    description = "Terrain definitions and the terrain grid."
    builtin = True

    def setup(self, world, terrains=()):
        for definition in terrains:
            world.define_terrain(**definition)
        world.terrains.ensure_layer()
