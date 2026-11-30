"""A general-purpose 2D simulation engine, built incrementally."""

from .errors import (
    ActionError,
    ActionRejected,
    ConfigError,
    DuplicateNameError,
    MissingComponentError,
    NotAComponentError,
    OutOfBoundsError,
    PluginError,
    SerializationError,
    SimWorldError,
    StaleEntityError,
    UnknownActionError,
    UnknownBrainError,
    UnknownComponentError,
    UnknownLayerError,
    UnknownModuleError,
    UnknownNameError,
    UnknownPrefabError,
    UnknownSystemError,
    UnknownTerrainError,
)
from .errors import __all__ as _error_names
from .components import Appearance, Position
from .registry import COMPONENTS, component, prop
from .ecs import entity_generation, entity_index
from .world import World, WorldSettings
from .systems import DEFAULT_STAGES, system
from .events import Event, on
from .actions import Action, Move, MoveTo, GoTo, Consume, Emit, Attack, Reproduce, Custom, action
from .brains import Brain, Policy, RandomWalk, SeekField, GoToBrain, CallableBrain, RuleBrain, BRAINS, BRAIN_FUNCTIONS, brain, brain_function, make_policy
from .modules import Age, BUILTIN_MODULES, Energy, Genome, Metabolism, Module, Mover, Reproduction, module
from .pathfinding import PathFinder, find_path, get_pathfinder
from .plugin import define_terrain, define_layer, define_field, define_prefab
from .config import world_from_config
from .layers import Layer
from .terrain import Terrain
from .spatial import SpatialHash
from .render import render_rgb, render_ascii, save_png, save_frame, encode_png
from . import worldgen

__version__ = "0.1.0"

__all__ = [
    *_error_names, "COMPONENTS", "component", "prop", "Position", "Appearance",
    "entity_index", "entity_generation",
    "World", "WorldSettings", "world_from_config",
    "system", "Event", "on",
    "DEFAULT_STAGES",
    "Action", "Move", "MoveTo", "GoTo", "Consume", "Emit", "Attack", "Reproduce", "Custom",
    "action",
    "Brain", "Policy", "RandomWalk", "SeekField", "CallableBrain", "RuleBrain", "BRAINS", "BRAIN_FUNCTIONS", "brain", "brain_function", "make_policy",
    "Module", "Mover", "Energy", "Metabolism", "Age", "Genome", "Reproduction", "BUILTIN_MODULES", "module",
    "PathFinder", "find_path", "get_pathfinder", "GoToBrain",
    "define_terrain", "define_layer", "define_field", "define_prefab",
    "Layer", "Terrain", "SpatialHash", "worldgen",
    "render_rgb", "render_ascii", "save_png", "save_frame", "encode_png",
    "__version__",
]
