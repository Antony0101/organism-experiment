"""Definition helpers for the world currently accepting module/plugin setup."""

from __future__ import annotations

from typing import TYPE_CHECKING

from .errors import PluginError
from .registry import active_world

if TYPE_CHECKING:
    from .world import World


__all__ = ["current_world", "define_terrain", "define_layer", "define_field", "define_prefab"]


def current_world() -> World:
    """Return the innermost loading world, or explain how to define data directly."""
    world = active_world()
    if world is None:
        raise PluginError(
            "No world is loading. Use definition helpers inside plugin or module setup, "
            "or call world.define_terrain(), world.define_layer(), world.define_field() "
            "or world.define_prefab() directly."
        )
    return world


def define_terrain(*args, **kwargs):
    """Forward a terrain definition to the current loading world."""
    return current_world().define_terrain(*args, **kwargs)


def define_layer(*args, **kwargs):
    """Forward a layer definition to the current loading world."""
    return current_world().define_layer(*args, **kwargs)


def define_field(*args, **kwargs):
    """Forward a field definition to the current loading world."""
    return current_world().define_field(*args, **kwargs)


def define_prefab(*args, **kwargs):
    """Forward a prefab definition to the current loading world."""
    return current_world().define_prefab(*args, **kwargs)
