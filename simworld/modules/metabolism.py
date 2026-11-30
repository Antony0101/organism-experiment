"""Optional energy expenditure and consumed-resource conversion."""

from ..events import on
from ..registry import component, prop
from ..systems import system
from .base import Module, register_module


@component(category="metabolism")
class Energy:
    """Available energy and its upper bound."""

    value: float = prop(50.0, min=0, tooltip="Available energy.")
    max: float = prop(100.0, min=0, tooltip="Maximum energy.")


@component(category="metabolism")
class Metabolism:
    """Basal energy use and energy gained per unit of each resource."""

    basal: float = prop(0.1, min=0, tooltip="Energy used per unit of time.")
    diet: dict = prop(default_factory=dict, tooltip="Resource names mapped to energy per unit.")


@system(stage="update", order=0)
def basal_burn(world):
    for entity, metabolism in world.query(Metabolism):
        if world.get_energy(entity) is None:
            continue
        world.add_energy(entity, -metabolism.basal * world.dt)
        if world.get_energy(entity) <= 0:
            world.kill(entity, "starvation")


@on("consumed")
def eat_consumed(world, event):
    if not world.is_alive(event.entity):
        return
    metabolism = world._stores.get("Metabolism", {}).get(event.entity)
    if metabolism is not None:
        world.add_energy(event.entity, event.amount * metabolism.diet.get(event.field, 0))


@on("attacked")
def apply_attack(world, event):
    if not world.is_alive(event.target) or event.target in world._dying:
        return
    available = world.get_energy(event.target)
    if available is None:
        return
    damage = max(0.0, event.damage)
    taken = min(damage, max(available, 0.0))
    world.add_energy(event.target, -damage)
    if event.steal > 0:
        world.add_energy(event.attacker, taken * event.steal)
    if world.get_energy(event.target) <= 0:
        world.kill(event.target, "killed", killer=event.attacker)


@register_module
class MetabolismModule(Module):
    name = "metabolism"
    description = "Energy use, consumed-resource conversion and attack effects."
    builtin = True

    def setup(self, world):
        world.register(basal_burn, eat_consumed, apply_attack)
