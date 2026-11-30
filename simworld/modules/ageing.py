"""Optional age accumulation and lifespan mortality."""

from ..registry import component, prop
from ..systems import system
from .base import Module, register_module


@component(category="ageing")
class Age:
    """Elapsed age and lifespan; zero lifespan means immortal."""

    value: float = prop(0.0, min=0, tooltip="Elapsed age.")
    lifespan: float = prop(0.0, min=0, tooltip="Lifespan; zero means immortal.")


@system(stage="update", order=10)
def ageing(world):
    for entity, age in world.query(Age):
        age.value += world.dt
        if age.lifespan > 0 and age.value >= age.lifespan:
            world.kill(entity, "old_age")


@register_module
class AgeingModule(Module):
    name = "ageing"
    description = "Age accumulation and lifespan mortality."
    builtin = True

    def setup(self, world):
        world.register(ageing)
