"""Named extension definitions and per-world module state."""

from __future__ import annotations

from dataclasses import dataclass

from ..errors import ConfigError, UnknownModuleError
from ..registry import Registry


class Module:
    """An extension whose setup installs services into a world."""

    name: str = ""
    requires: tuple[str, ...] = ()
    description: str = ""
    builtin: bool = False

    def setup(self, world, **options):
        raise NotImplementedError


class FunctionModule(Module):
    """Adapt a setup function into a named extension."""

    def __init__(self, name, fn, requires=(), description=""):
        self.name, self.fn = name, fn
        self.requires, self.description = tuple(requires), description

    def setup(self, world, **options):
        return self.fn(world, **options)


@dataclass
class ModuleState:
    """Loaded options and enablement owned by a single world."""

    name: str
    options: dict
    enabled: bool = True
    description: str = ""
    builtin: bool = False
    # Exact bytes last successfully executed, separate from serialized options.
    applied_source_digest: str | None = None


MODULES: Registry[Module] = Registry("module", UnknownModuleError)


def resolve_module(spec) -> Module:
    if isinstance(spec, str):
        return MODULES.get(spec)
    if isinstance(spec, type) and issubclass(spec, Module):
        try:
            spec = spec()
        except TypeError as exc:
            raise ConfigError(f"Could not construct module {spec.__name__!r}: {exc}") from exc
    if not isinstance(spec, Module) or not isinstance(spec.name, str) or not spec.name:
        raise ConfigError("A module must be a registered name, Module instance or no-argument Module class with a name.")
    return spec


def register_module(mod_or_class, *, replace=True):
    definition = resolve_module(mod_or_class)
    MODULES.register(definition.name, definition, replace=replace)
    return mod_or_class


def module(name, *, requires=(), description=""):
    """Register a setup function while keeping it callable as a function."""
    def decorate(fn):
        if not callable(fn):
            raise TypeError("@module expects a setup function.")
        register_module(FunctionModule(name, fn, requires, description))
        return fn
    return decorate


__all__ = ["Module", "FunctionModule", "ModuleState", "MODULES", "register_module", "module", "resolve_module"]
