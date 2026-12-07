"""Pure descriptions of actual scheduler diagnostics, separate from predictions."""
from dataclasses import dataclass

from ..systems import PassObservation, SystemObservation

__all__ = ['SystemObservationView', 'system_observation']

_RUNTIME_NOTE = 'Runtime observations and profiling totals are retained after Stop / Restore.'


@dataclass(frozen=True)
class SystemObservationView:
    last_pass: PassObservation | None
    record: SystemObservation | None
    current: bool
    cumulative_seconds: float | None
    profiling_enabled: bool

    @property
    def description(self):
        attempt, record = self.last_pass, self.record
        if attempt is None:
            return 'No scheduler pass has been observed. ' + _RUNTIME_NOTE
        prefix = f'Last observed attempt #{attempt.pass_id} at tick {attempt.tick}: '
        if record is None:
            text = prefix + 'no observation for this system in that pass.'
        else:
            text = prefix + ('' if self.current else 'earlier or unavailable implementation identity; historical result: ')
            text += record.status
            if record.reason:
                text += ' (' + record.reason + ')'
            if record.decision_tick is not None and record.decision_tick != attempt.tick:
                text += f' at decision tick {record.decision_tick}'
            if record.error_type:
                text += f' during {record.phase}: {record.error_type}'
                if record.error_text:
                    text += ': ' + record.error_text
            text += '.'
        if not attempt.completed:
            text += f' Pass stopped during {attempt.failure_phase}'
            if attempt.failure_stage is not None:
                text += f' in stage {attempt.failure_stage}'
            if attempt.failure_system is not None:
                text += f' at system {attempt.failure_system}'
            text += f' ({attempt.error_type}).'
        return text + ' ' + _RUNTIME_NOTE


def system_observation(world, name) -> SystemObservationView:
    """Read current or removed names without executing, sorting, or warming caches.

    Cumulative seconds are the existing profiler total by name; that total may
    include earlier implementations. No sample count or average is inferred.
    """
    scheduler = world.scheduler
    attempt = scheduler.last_pass
    record = next((item for item in attempt.records if item.name == name), None) if attempt else None
    definition = scheduler.systems.get(name)
    return SystemObservationView(attempt, record, bool(record and record.matches(definition)),
                                 scheduler.timings.get(name), scheduler.profile)
