"""Extension definitions and all six built-in simulation modules."""

from .base import (
    MODULES, FunctionModule, Module, ModuleState, module, register_module, resolve_module,
)
from . import terrain
from .movement import Mover
from . import resources
from .metabolism import Energy, Metabolism
from .ageing import Age
from .reproduction import Genome, Reproduction

BUILTIN_MODULES = ("terrain", "resources", "movement", "metabolism", "reproduction", "ageing")

__all__ = ["MODULES", "FunctionModule", "Module", "ModuleState", "module", "register_module", "resolve_module", "Mover", "Energy", "Metabolism", "Age", "Genome", "Reproduction", "BUILTIN_MODULES"]
