"""Poison damage from a spreading field, for entities carrying Toxin."""

from simworld import component, define_field, prop, system


@component(category="hazard")
class Toxin:
    """Energy lost per toxin unit in the entity's cell, per time unit."""

    damage_per_unit: float = prop(2.0, min=0.0, tooltip="energy lost per toxin unit")


define_field("toxin", max=5.0, decay=0.02, diffusion=0.05, color=(190, 60, 220),
             tooltip="spreading poison that slowly decays")


@system(stage="update", order=5, reads=("Toxin", "Position"), writes=("Energy",))
def toxin_damage(world):
    """Apply local dose; the next metabolism update handles exhausted energy."""
    layer = world.layers["toxin"]
    for entity, toxin, position, energy in world.query("Toxin", "Position", "Energy"):
        energy.value -= toxin.damage_per_unit * layer.get(position.x, position.y) * world.dt
