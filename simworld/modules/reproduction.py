"""Reproduction eligibility, deferred offspring and independent inheritance."""

from copy import deepcopy

from ..actions import ActionDef, Reproduce
from ..errors import ConfigError
from ..registry import COMPONENTS, component, prop
from ..systems import system
from .base import Module, register_module


@component(category="reproduction")
class Reproduction:
    """Eligibility, offspring investment, mutation and cooldown configuration."""

    threshold: float = prop(80.0, min=0)
    cost: float = prop(10.0, min=0)
    offspring_energy: float = prop(30.0, min=0)
    cooldown: float = prop(10.0, min=0)
    mutation_rate: float = prop(0.05, min=0, max=1)
    spawn_radius: float = prop(1.0, min=0)
    auto: bool = True
    timer: float = prop(0.0, min=0)


@component(category="reproduction")
class Genome:
    """Numeric gene values keyed by Component.field."""

    genes: dict = prop(default_factory=dict)


def _reproduction_reason(world, entity):
    if not world.is_alive(entity) or entity in world._dying:
        return "entity not available for reproduction"
    state = world._stores.get("Reproduction", {}).get(entity)
    if state is None:
        return "entity has no Reproduction"
    energy = world.get_energy(entity)
    if energy is None or energy < state.threshold:
        return "reproduction energy threshold not met"
    if state.timer < state.cooldown:
        return "reproduction cooldown not reached"
    cap = world.module_options("reproduction").get("max_population")
    population = len(world._stores.get("Reproduction", {})) + world.resources.get("reproduction_pending", 0)
    if cap is not None and population >= cap:
        return "reproduction population cap reached"
    return None


def _can_reproduce(world, entity):
    return _reproduction_reason(world, entity) is None


def _validate_reproduction(world, entity, action):
    return _reproduction_reason(world, entity)


def _reproduction_cost(world, entity, action):
    state = world.get(entity, Reproduction)
    return state.cost + state.offspring_energy


@system(stage="sense", order=0)
def reproduction_timers(world):
    world.resources["reproduction_pending"] = 0
    for _, state in world.query(Reproduction):
        state.timer += world.dt


def _gene_targets(components):
    """Validate every target before consuming mutation randomness."""
    genome = components.get("Genome")
    targets = []
    for key, value in (genome.genes.items() if genome is not None else ()):
        if not isinstance(key, str) or key.count(".") != 1:
            raise ConfigError(f"Gene {key!r} must name Component.field.")
        name, field = key.split(".")
        if name not in components:
            raise ConfigError(f"Gene {key!r} needs component {name!r} on the parent.")
        metadata = next((item for item in COMPONENTS.get(name).fields if item.name == field), None)
        if metadata is None:
            raise ConfigError(f"Gene {key!r} names an unknown field.")
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ConfigError(f"Gene {key!r} must have a numeric value.") from exc
        targets.append((key, components[name], field, number, metadata))
    return genome, targets


def _reproduce(world, entity, action):
    state = world.get(entity, Reproduction)
    components = deepcopy(world.components_of(entity))
    genome, targets = _gene_targets(components)
    energy = components[world.settings.energy_component]
    energy.value = state.offspring_energy
    maximum = getattr(energy, "max", None)
    if maximum is not None and maximum < state.offspring_energy:
        energy.max = state.offspring_energy
    components["Reproduction"].timer = 0.0
    if "Age" in components:
        components["Age"].value = 0.0
    for key, target, field, value, metadata in targets:
        mutated = value * (1 + float(world.rng.normal(0, state.mutation_rate)))
        if metadata.min is not None:
            mutated = max(metadata.min, mutated)
        if metadata.max is not None:
            mutated = min(metadata.max, mutated)
        setattr(target, field, mutated)
        genome.genes[key] = mutated
    position = components.get("Position")
    if position is not None:
        dx, dy = world.rng.uniform(-state.spawn_radius, state.spawn_radius, 2)
        x = float(max(0, min(world.width - 1e-6, position.x + dx)))
        y = float(max(0, min(world.height - 1e-6, position.y + dy)))
        if world.terrains.passable_at(x, y):
            position.x, position.y = x, y
    child = world.commands.spawn(*components.values())
    world.resources["reproduction_pending"] += 1
    state.timer = 0.0
    world.emit("born", parent=entity, child=child)


@system(stage="decide", order=50)
def auto_reproduce(world):
    for entity, state in list(world._stores.get("Reproduction", {}).items()):
        if state.auto and state.timer >= state.cooldown and _can_reproduce(world, entity):
            world.act(entity, Reproduce())


@register_module
class ReproductionModule(Module):
    name = "reproduction"
    description = "Offspring eligibility, inheritance and population control."
    builtin = True

    def setup(self, world, max_population=None):
        world.resources.setdefault("reproduction_pending", 0)
        world.register(reproduction_timers, auto_reproduce)
        world.actions.register(ActionDef(
            "reproduce", _reproduce, cost=_reproduction_cost, validate=_validate_reproduction,
            cls=Reproduce,
        ))
