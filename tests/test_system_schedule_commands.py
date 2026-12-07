"""World-local stage/frequency commands change execution without registration."""
from copy import deepcopy

import numpy as np
import pytest

from simworld import World, system
from simworld.editor import (CommandStack, EditorModeError, EditorSession, RenameEntity,
                             SetSystemEvery, SetSystemOrder, SetSystemStage,
                             ValidationError, WorldSnapshot, world_fingerprint)
from simworld.errors import UnknownSystemError
from tests.editor_helpers import state


def scheduled_world(*, every=2):
    world, trace = World(seed=79), []
    first = world.add_system(lambda w: trace.append((w.tick, "first")), name="first", order=3, every=every)
    world.add_system(lambda w: trace.append((w.tick, "second")), name="second", order=3)
    world.add_system(lambda w: trace.append((w.tick, "anchor")), name="anchor", stage="decide")
    return world, trace, first


def registration(world):
    return (world._systems, list(world._systems), world.scheduler._seq,
            [(name, id(sd), id(sd.fn), sd.seq, sd.module, sd.base_stage, sd.base_order, sd.base_every)
             for name, sd in world._systems.items()])


def execute_at(world, trace, ticks):
    tick = world.tick
    trace.clear()
    for current in ticks:
        world.resources["tick"] = current
        world.scheduler.run_step()
    world.resources["tick"] = tick
    return list(trace)


def test_stage_changes_execution_with_cached_order_and_preserves_definition_and_ties():
    world, trace, first = scheduled_world(every=1)
    stack, registered, rng = CommandStack(), registration(world), deepcopy(world.rng.bit_generator.state)
    before = state(world)
    assert execute_at(world, trace, [0]) == [(0, "anchor"), (0, "first"), (0, "second")]
    stack.execute(world, SetSystemStage("first", "late"))
    assert world.scheduler._sorted is None and world._systems["first"] is first
    after = state(world)
    assert execute_at(world, trace, [0]) == [(0, "anchor"), (0, "second"), (0, "first")]
    for _ in range(3):
        stack.undo(world)
        assert world.scheduler._sorted is None and state(world) == before
        assert execute_at(world, trace, [0]) == [(0, "anchor"), (0, "first"), (0, "second")]
        stack.redo(world)
        assert world.scheduler._sorted is None and state(world) == after
        assert execute_at(world, trace, [0]) == [(0, "anchor"), (0, "second"), (0, "first")]
        assert registration(world) == registered and world.rng.bit_generator.state == rng


def test_stage_accepts_existing_custom_stage_but_does_not_add_stages():
    world, trace, first = scheduled_world(every=1)
    world.scheduler.add_stage("between", before="update")
    stages, registered = list(world.scheduler.stages), registration(world)
    CommandStack().execute(world, SetSystemStage("second", "between"))
    assert execute_at(world, trace, [0]) == [(0, "anchor"), (0, "second"), (0, "first")]
    assert world.scheduler.stages == stages and registration(world) == registered


def test_frequency_controls_actual_ticks_and_repeated_undo_redo_preserves_order_and_objects():
    world, trace, first = scheduled_world()
    stack, registered, before = CommandStack(), registration(world), state(world)
    ticks = range(7)
    assert [tick for tick, name in execute_at(world, trace, ticks) if name == "first"] == [0, 2, 4, 6]
    stack.execute(world, SetSystemEvery("first", 3))
    assert world.scheduler._sorted is None and world._systems["first"] is first
    after = state(world)
    assert [tick for tick, name in execute_at(world, trace, ticks) if name == "first"] == [0, 3, 6]
    for _ in range(3):
        stack.undo(world)
        assert state(world) == before and world.scheduler._sorted is None
        assert [tick for tick, name in execute_at(world, trace, ticks) if name == "first"] == [0, 2, 4, 6]
        stack.redo(world)
        assert state(world) == after and world.scheduler._sorted is None
        assert [tick for tick, name in execute_at(world, trace, ticks) if name == "first"] == [0, 3, 6]
        assert registration(world) == registered


@pytest.mark.parametrize("legacy", [0, -3])
def test_legacy_source_frequency_runs_each_tick_and_undo_restores_it(legacy):
    world, trace, first = scheduled_world(every=legacy)
    stack = CommandStack()
    assert first.every == first.base_every == legacy
    assert [tick for tick, name in execute_at(world, trace, range(4)) if name == "first"] == [0, 1, 2, 3]
    stack.execute(world, SetSystemEvery("first", 2))
    assert first.base_every == legacy
    assert [tick for tick, name in execute_at(world, trace, range(4)) if name == "first"] == [0, 2]
    stack.undo(world)
    assert first.every == first.base_every == legacy
    assert [tick for tick, name in execute_at(world, trace, range(4)) if name == "first"] == [0, 1, 2, 3]


def test_frequency_keeps_full_python_integer_and_does_not_bypass_module_or_enabled_gates():
    world, trace, first = scheduled_world()
    stack = CommandStack()
    first.module = "core"
    stack.execute(world, SetSystemEvery("first", 1 << 100))
    assert first.every == 1 << 100 and type(first.every) is int
    assert [row for row in execute_at(world, trace, [0, 1]) if row[1] == "first"] == [(0, "first")]
    world.modules["core"].enabled = False
    assert not [row for row in execute_at(world, trace, [0]) if row[1] == "first"]
    world.modules["core"].enabled, first.enabled = True, False
    assert not [row for row in execute_at(world, trace, [0]) if row[1] == "first"]


@pytest.mark.parametrize("factory", [
    *[lambda value=value: SetSystemEvery("first", value) for value in
      (True, False, 0, -1, 1., 1.5, "2", None, np.int64(2))],
    *[lambda value=value: SetSystemStage("first", value) for value in (None, 1, True, [], "", "missing", " update")],
    lambda: SetSystemStage("missing", "update"),
    lambda: SetSystemEvery("missing", 2),
])
def test_invalid_schedule_changes_preserve_world_registration_cache_and_existing_redo(factory):
    world, _, first = scheduled_world()
    stack = CommandStack()
    entity = world.spawn(name="original")
    stack.execute(world, RenameEntity(entity, "temporary"))
    stack.undo(world)
    world.scheduler.ordered()
    before, cached, registered = state(world), world.scheduler._sorted, registration(world)
    history = stack.token, stack.revision, stack.can_undo, stack.can_redo, stack.redo_label
    with pytest.raises((ValidationError, UnknownSystemError)):
        stack.execute(world, factory())
    assert state(world) == before and registration(world) == registered
    assert world.scheduler._sorted is cached
    assert (stack.token, stack.revision, stack.can_undo, stack.can_redo, stack.redo_label) == history


@pytest.mark.parametrize("command", [SetSystemStage("first", "update"), SetSystemEvery("first", 2)])
def test_schedule_noop_keeps_redo_and_cached_scheduler(command):
    world, _, _ = scheduled_world()
    stack = CommandStack()
    entity = world.spawn(name="original")
    stack.execute(world, RenameEntity(entity, "temporary"))
    stack.undo(world)
    world.scheduler.ordered()
    before, cached, token = state(world), world.scheduler._sorted, stack.token
    stack.execute(world, command)
    assert command.noop and state(world) == before and stack.token == token and stack.can_redo
    assert world.scheduler._sorted is cached


@pytest.mark.parametrize("command,first,second,attribute", [
    (SetSystemStage, "act", "late", "stage"), (SetSystemEvery, 3, 5, "every")])
def test_merged_edits_keep_first_undo_value_and_final_redo_value(command, first, second, attribute):
    world, _, definition = scheduled_world()
    stack, before = CommandStack(), state(world)
    stack.execute(world, command("first", first))
    stack.execute(world, command("first", second))
    assert len(stack) == 1 and getattr(definition, attribute) == second
    stack.undo(world)
    assert state(world) == before
    stack.redo(world)
    assert getattr(definition, attribute) == second


@pytest.mark.parametrize("mode", ["play", "paused"])
def test_session_frequency_and_stage_edits_are_edit_only(mode):
    session = EditorSession(World())
    session.play()
    if mode == "paused":
        session.pause()
    before, token = state(session.world), session.history.token
    for operation in (lambda: session.set_system_stage("brain_system", "late"),
                      lambda: session.set_system_every("brain_system", 2)):
        with pytest.raises(EditorModeError):
            operation()
    assert state(session.world) == before and session.history.token == token


def test_step_stop_restores_authored_schedule_and_original_registration_after_runtime_changes():
    world, trace, target = scheduled_world()
    def change_schedule(current):
        target.stage, target.order, target.every = "input", -25, 99
        current.scheduler._sorted = None
    world.add_system(change_schedule, name="mutator", stage="act")
    session = EditorSession(world)
    session.set_system_stage("first", "late")
    session.set_system_every("first", 3)
    session.set_system_order("first", 5)
    registered, before, token = registration(world), state(world), session.history.token
    session.step_once()
    assert (target.stage, target.order, target.every) == ("input", -25, 99) and world.tick == 1
    session.stop()
    assert (target.stage, target.order, target.every) == ("late", 5., 3)
    assert state(world) == before and registration(world) == registered and session.history.token == token
    assert world.scheduler._sorted is None
    assert [sd.name for sd in world.scheduler.ordered()].index("first") > [sd.name for sd in world.scheduler.ordered()].index("second")


def test_snapshot_schedule_is_detached_repeatable_and_frequency_changes_fingerprint():
    world, _, target = scheduled_world(every=0)
    before, registered = world_fingerprint(world), registration(world)
    snapshot = WorldSnapshot.capture(world)
    for _ in range(2):
        target.stage, target.order, target.every = "late", 99, 7
        world.scheduler.ordered()
        assert world_fingerprint(world) != before
        snapshot.restore(world)
        assert world_fingerprint(world) == before and registration(world) == registered
        assert (target.stage, target.order, target.every) == ("update", 3, 0)
        assert world.scheduler._sorted is None


def test_world_owned_source_baselines_include_effective_overrides_without_touching_decorator():
    @system(stage="act", order=7, every=0)
    def probe(world):
        pass
    source = probe.__sim_system__
    first, second = World(), World()
    one = first.add_system(probe, stage="late", order=9, every=3)
    two = second.add_system(probe)
    assert (one.base_stage, one.base_order, one.base_every) == ("late", 9, 3)
    assert (two.base_stage, two.base_order, two.base_every) == ("act", 7, 0)
    assert (source.stage, source.order, source.every) == ("act", 7, 0)
    stack = CommandStack()
    stack.execute(first, SetSystemStage("probe", "sense"))
    stack.execute(first, SetSystemEvery("probe", 5))
    stack.execute(first, SetSystemOrder("probe", 11))
    assert (one.base_stage, one.base_order, one.base_every) == ("late", 9, 3)
    assert (two.stage, two.order, two.every) == ("act", 7, 0)
