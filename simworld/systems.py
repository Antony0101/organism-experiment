"""System definitions, registration metadata and stage scheduling."""

from __future__ import annotations

import dataclasses as dc
import typing as t
from time import perf_counter
from weakref import ref

from .registry import active_world
from .errors import DuplicateNameError, UnknownSystemError

if t.TYPE_CHECKING:
    from .world import World


DEFAULT_STAGES = ("input", "sense", "decide", "act", "update", "late")

__all__ = ["DEFAULT_STAGES", "SystemDef", "system", "Scheduler",
           "SystemObservation", "PassObservation"]


@dc.dataclass
class SystemDef:
    """A simulation function and its registration/scheduling metadata."""

    name: str
    fn: t.Callable[[World], None]
    stage: str = "update"
    order: float = 0
    reads: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()
    module: str | None = None
    enabled: bool = True
    every: int = 1
    doc: str = ""
    seq: int = 0
    base_order: float | None = None
    base_stage: str | None = None
    base_every: int | None = None

    def __post_init__(self):
        self.reads = tuple(self.reads)
        self.writes = tuple(self.writes)
        if self.base_order is None:
            self.base_order = self.order
        if self.base_stage is None:
            self.base_stage = self.stage
        if self.base_every is None:
            self.base_every = self.every


def system(fn=None, *, stage="update", order=0, reads=(), writes=(), name=None, every=1):
    """Attach system metadata and register immediately inside a loading context."""
    def decorate(fn):
        definition = SystemDef(
            name=fn.__name__ if name is None else name, fn=fn, stage=stage,
            order=order, reads=reads, writes=writes, every=every,
            doc=(fn.__doc__ or "").strip(),
        )
        fn.__sim_system__ = definition
        world = active_world()
        if world is not None:
            world.add_system(definition)
        return fn

    return decorate if fn is None else decorate(fn)


def _diagnostic_value(value):
    # Runtime diagnostics must not invoke user conversion/formatting hooks.
    kind = type(value)
    return value if value is None or kind is str or kind is int or kind is float or kind is bool else "<unsupported metadata>"


def _error_details(error):
    """Describe primitive exception arguments without calling its str/repr."""
    parts = []
    for value in BaseException.args.__get__(error)[:4]:
        if type(value) is str:
            parts.append(value[:512])
        elif value is None or type(value) is bool or type(value) is float:
            parts.append(str(value))
        elif type(value) is int:
            parts.append(str(value) if value.bit_length() <= 256 else "<large integer>")
        else:
            parts.append("<non-primitive error detail>")
    return type.__dict__["__name__"].__get__(type(error)), "; ".join(parts)


def _weak_identity(value):
    try:
        return ref(value)
    except TypeError:
        return None


@dc.dataclass(frozen=True)
class SystemObservation:
    """One actual visit, or an unvisited slot, from a scheduler attempt.

    Stage is the stage slot captured for this pass. Other metadata is captured
    at the decision, without formatting arbitrary legacy values. Weak identity
    checks prevent reused object ids from attributing old work to new code.
    """

    name: str
    version: tuple[int, int, int | None]
    stage: str
    order: object
    module: str | None
    every: object
    enabled: object
    pass_id: int
    pass_tick: int
    decision_tick: int | None
    status: str
    reason: str = ""
    phase: str = ""
    error_type: str = ""
    error_text: str = ""
    duration_seconds: float | None = None
    _definition_ref: object = dc.field(default=None, repr=False, compare=False)
    _function_ref: object = dc.field(default=None, repr=False, compare=False)

    def matches(self, definition):
        """Whether this record belongs to the current exact callable/version."""
        return (definition is not None and self._definition_ref is not None
                and self._function_ref is not None and self._definition_ref() is definition
                and self._function_ref() is definition.fn
                and type(definition.seq) is int
                and self.version == (id(definition), id(definition.fn), definition.seq))


@dc.dataclass(frozen=True)
class PassObservation:
    """Bounded runtime history: only the most recently finished pass is kept.

    Attempt ids increase on entry, including direct calls at the same tick.
    These diagnostics, like profiling totals, are not serialized or rewound by
    the editor's Stop / Restore operation.
    """

    pass_id: int
    tick: int
    records: tuple[SystemObservation, ...]
    completed: bool
    failure_phase: str = ""
    failure_stage: str | None = None
    failure_system: str | None = None
    error_type: str = ""
    error_text: str = ""


def _observation(definition, stage, pass_id, pass_tick, decision_tick=None, *, status="not reached", reason=""):
    return SystemObservation(
        _diagnostic_value(definition.name),
        (id(definition), id(definition.fn), definition.seq if type(definition.seq) is int else None),
        _diagnostic_value(stage), _diagnostic_value(definition.order), _diagnostic_value(definition.module),
        _diagnostic_value(definition.every), _diagnostic_value(definition.enabled),
        pass_id, pass_tick, decision_tick, status, reason,
        _definition_ref=_weak_identity(definition), _function_ref=_weak_identity(definition.fn),
    )


class Scheduler:
    """Order systems by stage, priority and registration sequence."""

    def __init__(self, world: World):
        self._world = world
        self.stages: list[str] = list(DEFAULT_STAGES)
        self.systems: dict[str, SystemDef] = {}
        self.profile = False
        self.timings: dict[str, float] = {}
        self._seq = 0
        self._sorted: dict[str, list[SystemDef]] | None = None
        self._pass_id = 0
        self.last_pass: PassObservation | None = None

    def add_stage(self, name, *, after=None, before=None) -> None:
        if after is not None and before is not None:
            raise ValueError("Specify either after or before for a stage, not both.")
        if name in self.stages:
            raise DuplicateNameError(f"A stage named {name!r} already exists.")
        anchor = after if after is not None else before
        if anchor is not None:
            if anchor not in self.stages:
                raise UnknownSystemError(anchor, self.stages, "stage")
            index = self.stages.index(anchor) + (1 if after is not None else 0)
            self.stages.insert(index, name)
        else:
            self.stages.append(name)
        self._sorted = None

    def add(self, sd: SystemDef, *, replace=False) -> None:
        if sd.stage not in self.stages:
            raise UnknownSystemError(sd.stage, self.stages, "stage")
        if sd.name in self.systems and not replace:
            raise DuplicateNameError(f"A system named {sd.name!r} is already registered.")
        sd.seq = self._seq
        self._seq += 1
        self.systems[sd.name] = sd
        self._sorted = None

    def get(self, name) -> SystemDef:
        try:
            return self.systems[name]
        except KeyError:
            raise UnknownSystemError(name, self.systems) from None

    def remove(self, name) -> None:
        self.get(name)
        del self.systems[name]
        self._sorted = None

    def set_enabled(self, name, enabled) -> None:
        self.get(name).enabled = bool(enabled)

    def ordered(self) -> list[SystemDef]:
        """Return systems in execution order, caching the lists within each stage."""
        if self._sorted is None:
            self._sorted = {
                stage: sorted(
                    (sd for sd in self.systems.values() if sd.stage == stage),
                    key=lambda sd: (sd.order, sd.seq),
                )
                for stage in self.stages
            }
        return [sd for stage in self.stages for sd in self._sorted[stage]]

    def run_step(self) -> None:
        """Execute eligible systems at the current tick without advancing the world clock."""
        world = self._world
        self._pass_id += 1
        pass_id, pass_tick = self._pass_id, _diagnostic_value(world.tick)
        records = []
        completed = False
        phase, stage, current = "ordering", None, None
        failure_phase, failure_stage, failure_system = "", None, None
        error_type, error_text = "", ""
        try:
            self.ordered()
            stages = [(stage, tuple(self._sorted[stage])) for stage in self.stages]
            records = [_observation(sd, stage, pass_id, pass_tick)
                       for stage, systems in stages for sd in systems]
            ordinal = 0
            for stage, systems in stages:
                for sd in systems:
                    current, ordinal = ordinal, ordinal + 1
                    tick = _diagnostic_value(world.tick)
                    records[current] = _observation(sd, stage, pass_id, pass_tick, tick)
                    phase = "enabled gate"
                    if not sd.enabled:
                        records[current] = dc.replace(records[current], status="skipped", reason="system disabled")
                        continue
                    # Preserve the actual gate calls and their original order.
                    phase = "module gate"
                    module_enabled = getattr(world, "module_enabled", None)
                    if sd.module is not None and module_enabled is not None and not module_enabled(sd.module):
                        records[current] = _observation(sd, stage, pass_id, pass_tick, tick,
                                                        status="skipped", reason="module disabled")
                        continue
                    phase = "frequency gate"
                    tick = _diagnostic_value(world.tick)
                    if sd.every > 1 and world.tick % sd.every != 0:
                        records[current] = _observation(sd, stage, pass_id, pass_tick, tick,
                                                        status="skipped", reason="frequency skipped")
                        continue
                    records[current] = _observation(sd, stage, pass_id, pass_tick, tick, status="ran")
                    phase = "system"
                    if not self.profile:
                        sd.fn(world)
                        phase = "system commands"
                        world.commands.apply(world)
                        continue
                    started = perf_counter()
                    try:
                        sd.fn(world)
                        phase = "system commands"
                        world.commands.apply(world)
                    finally:
                        finished = perf_counter()
                        self.timings[sd.name] = self.timings.get(sd.name, 0.0) + finished - started
                        records[current] = dc.replace(records[current], duration_seconds=finished - started)
                current = None
                phase = "events"
                world.events.dispatch()
                phase = "stage commands"
                world.commands.apply(world)
            completed = True
        except BaseException as error:
            error_type, error_text = _error_details(error)
            failure_phase, failure_stage = phase, _diagnostic_value(stage)
            if current is not None:
                failure_system = records[current].name
                records[current] = dc.replace(records[current], status="failed", phase=phase,
                                              error_type=error_type, error_text=error_text)
            raise
        finally:
            self.last_pass = PassObservation(pass_id, pass_tick, tuple(records), completed,
                                             failure_phase, failure_stage, failure_system, error_type, error_text)
