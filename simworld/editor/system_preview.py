"""Read the scheduler's next-pass gates without executing simulation code."""
from dataclasses import dataclass

__all__ = ['SystemExecution', 'system_execution']


@dataclass(frozen=True)
class SystemExecution:
    tick: int
    gate: str
    every: int
    next_due: int | None

    @property
    def description(self):
        text = f'Next pass at tick {self.tick}: {self.gate}.'
        if self.gate == 'frequency skipped' and self.next_due is not None:
            text += f' Next frequency tick: {self.next_due}.'
        if self.gate == 'eligible':
            text += ' Earlier systems can still interrupt execution or change gates.'
        return text + ' This preview uses committed values; draft text is unapplied.'


def system_execution(world, name) -> SystemExecution:
    definition = world.scheduler.get(name)
    every, tick = definition.every, world.tick
    next_due = tick + (-tick % every) if type(every) is int and every > 1 else tick
    if not definition.enabled:
        gate = 'system disabled'
    elif definition.module is not None and not world.module_enabled(definition.module):
        gate = 'module disabled'
    elif every > 1 and tick % every != 0:
        gate = 'frequency skipped'
        if type(every) is not int:
            next_due = None  # Legacy source intervals need not be whole ticks.
    else:
        gate = 'eligible'
    return SystemExecution(tick, gate, every, next_due)
