"""Actual scheduler visits remain bounded, version-bound runtime diagnostics."""
from copy import deepcopy
from dataclasses import FrozenInstanceError
import gc
from weakref import ref

import numpy as np
import pytest

from simworld import World
from simworld.systems import SystemDef
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.system_observations import system_observation
import simworld.systems as systems_module


@pytest.fixture
def world():
    result = World(8, 6, seed=86)
    result.scheduler.systems.clear()
    result.scheduler._sorted = None
    return result


def records(world):
    return {record.name: record for record in world.scheduler.last_pass.records}


def test_actual_gates_record_only_real_calls_and_leave_rng_and_clock_behavior_unchanged(world, monkeypatch):
    calls, module_checks = [], []
    world.resources['tick'] = 1
    expected_rng = np.random.default_rng()
    expected_rng.bit_generator.state = deepcopy(world.rng.bit_generator.state)
    expected_draw = expected_rng.random()

    def execute(w):
        calls.append('execute')
        w.resources['draw'] = w.rng.random()

    world.add_system(lambda w: calls.append('disabled'), name='disabled', enabled=False, module='unused')
    world.add_system(lambda w: calls.append('module'), name='module', module='off')
    world.add_system(lambda w: calls.append('frequency'), name='frequency', every=2)
    world.add_system(execute, name='execute', every=0)
    world.module_enabled = lambda name: module_checks.append(name) or False
    monkeypatch.setattr(systems_module, 'perf_counter', lambda: pytest.fail('Unprofiled visits must not read a timer.'))
    world.scheduler.run_step()

    assert calls == ['execute'] and module_checks == ['off']
    assert world.resources['draw'] == expected_draw
    assert world.rng.bit_generator.state == expected_rng.bit_generator.state
    assert world.tick == 1 and world.time == 0
    observed = records(world)
    assert [(item.status, item.reason) for item in observed.values()] == [
        ('skipped', 'system disabled'), ('skipped', 'module disabled'),
        ('skipped', 'frequency skipped'), ('ran', ''),
    ]
    assert all(item.decision_tick == 1 and item.pass_tick == 1 for item in observed.values())
    assert all(item.duration_seconds is None for item in observed.values())
    assert world.scheduler.timings == {} and world.scheduler.last_pass.completed


def test_earlier_system_and_its_commands_change_later_actual_gates_and_decision_tick(world):
    calls = []
    world.modules['core'].enabled = True

    def change(w):
        calls.append(('change', w.tick))
        w.resources['tick'] = 3
        w.commands.defer(lambda w: w.enable_system('enabled_later'))
        w.commands.defer(lambda w: w.disable_module('core'))

    world.add_system(change, name='change', stage='input')
    world.add_system(lambda w: calls.append(('enabled_later', w.tick)), name='enabled_later', enabled=False)
    world.add_system(lambda w: calls.append(('gated_later', w.tick)), name='gated_later', module='core')
    world.add_system(lambda w: calls.append(('frequency', w.tick)), name='frequency', every=2)
    world.scheduler.run_step()

    assert calls == [('change', 0), ('enabled_later', 3)]
    observed = records(world)
    assert world.scheduler.last_pass.tick == 0
    assert observed['change'].decision_tick == 0
    assert observed['enabled_later'].status == 'ran' and observed['enabled_later'].enabled is True
    assert observed['gated_later'].reason == 'module disabled'
    assert observed['frequency'].reason == 'frequency skipped'
    assert all(item.decision_tick == 3 for name, item in observed.items() if name != 'change')
    assert 'decision tick 3' in system_observation(world, 'frequency').description


@pytest.mark.parametrize('failure', ['system', 'system commands', 'events', 'stage commands'])
@pytest.mark.parametrize('profile', [False, True])
def test_failures_keep_original_exception_phase_and_unvisited_slots(world, monkeypatch, failure, profile):
    error = ValueError('original failure')
    called, timer_reads = [], []
    elapsed = [0.]
    world.scheduler.profile = profile

    def clock():
        timer_reads.append(elapsed[0])
        return elapsed[0]

    monkeypatch.setattr(systems_module, 'perf_counter', clock)

    def fail(w):
        elapsed[0] += 3
        raise error

    def first(w):
        called.append('first')
        elapsed[0] += 2
        if failure == 'system':
            raise error
        if failure == 'system commands':
            w.commands.defer(fail)
        else:
            w.emit('failure')

    @world.on('failure')
    def handler(w, event):
        if failure == 'events':
            raise error
        w.commands.defer(fail)

    world.add_system(first, name='first', stage='input')
    world.add_system(lambda w: called.append('second'), name='second', stage='input')
    world.add_system(lambda w: called.append('later'), name='later', stage='late')
    with pytest.raises(ValueError) as caught:
        world.scheduler.run_step()
    assert caught.value is error
    attempt, observed = world.scheduler.last_pass, records(world)
    assert not attempt.completed and attempt.failure_phase == failure and attempt.failure_stage == 'input'
    assert attempt.error_type == 'ValueError' and attempt.error_text == 'original failure'
    assert observed['later'].status == 'not reached' and observed['later'].decision_tick is None
    if failure in ('system', 'system commands'):
        assert called == ['first'] and attempt.failure_system == 'first'
        assert observed['first'].status == 'failed' and observed['first'].phase == failure
        assert observed['second'].status == 'not reached'
        assert timer_reads == ([0., 2. if failure == 'system' else 5.] if profile else [])
    else:
        assert called == ['first', 'second'] and attempt.failure_system is None
        assert observed['first'].status == observed['second'].status == 'ran'
        assert timer_reads == ([0., 2., 2., 2.] if profile else [])
    assert world.tick == 0 and world.time == 0
    assert 'Pass stopped during ' + failure in system_observation(world, 'later').description


@pytest.mark.parametrize('gate', ['module gate', 'frequency gate'])
def test_gate_errors_are_observed_without_calling_a_system_or_timer(world, monkeypatch, gate):
    error = RuntimeError('gate failure')
    visits = []

    class InvalidFrequency:
        def __gt__(self, other):
            visits.append('frequency')
            raise error

        def __repr__(self):
            pytest.fail('Observation must not format opaque scheduling metadata.')

    world.add_system(lambda w: pytest.fail('Gate failure must stop before execution.'), name='gated',
                     module='checked' if gate == 'module gate' else None,
                     every=InvalidFrequency() if gate == 'frequency gate' else 1)

    def check(name):
        visits.append('module')
        raise error

    world.module_enabled = check
    monkeypatch.setattr(systems_module, 'perf_counter', lambda: pytest.fail('A failed gate has no timing.'))
    with pytest.raises(RuntimeError) as caught:
        world.scheduler.run_step()
    assert caught.value is error and visits == ['module' if gate == 'module gate' else 'frequency']
    observed = records(world)['gated']
    assert observed.status == 'failed' and observed.phase == gate and observed.duration_seconds is None
    assert world.scheduler.last_pass.failure_system == 'gated'


def test_diagnostics_invoke_no_exception_formatting_or_metaclass_hooks(world):
    hooks = []

    class HostileMeta(type):
        @property
        def __name__(cls):
            hooks.append('name')
            raise AssertionError('Metaclass name hook must not run.')

        def __eq__(cls, other):
            hooks.append('class equality')
            raise AssertionError('Metaclass equality must not run.')

    class Detail(metaclass=HostileMeta):
        def __str__(self):
            hooks.append('detail str')
            raise AssertionError('Opaque error details must not be formatted.')

        __repr__ = __str__

    class OriginalFailure(Exception, metaclass=HostileMeta):
        def __str__(self):
            hooks.append('exception str')
            world.rng.random()
            raise AssertionError('Exception formatting changes failed-pass behavior.')

        __repr__ = __str__

    error = OriginalFailure('safe message', Detail())

    def fail(w):
        raise error

    world.add_system(fail, name='failed')
    before = deepcopy(world.rng.bit_generator.state)
    with pytest.raises(BaseException) as caught:
        world.scheduler.run_step()
    assert caught.value is error and not hooks
    assert world.rng.bit_generator.state == before
    observed = records(world)['failed']
    assert observed.error_type == 'OriginalFailure'
    assert observed.error_text == 'safe message; <non-primitive error detail>'
    assert 'OriginalFailure' in system_observation(world, 'failed').description and not hooks


def test_unsupported_metadata_stays_primitive_and_does_not_run_equality_or_formatting(world):
    hooks = []

    class Meta(type):
        def __eq__(cls, other):
            hooks.append('equality')
            raise AssertionError('No conversion hooks in diagnostic capture.')

    class Opaque(metaclass=Meta):
        def __repr__(self):
            hooks.append('repr')
            raise AssertionError('No conversion hooks in diagnostic capture.')

    value = Opaque()
    definition = world.add_system(lambda w: None, name='disabled', enabled=False, order=value, every=value)
    definition.seq = value
    world.scheduler.run_step()
    observed = records(world)['disabled']
    assert observed.order == observed.every == '<unsupported metadata>' and observed.version[2] is None
    assert not system_observation(world, 'disabled').current and hooks == []


def test_snapshot_membership_keeps_removed_or_replaced_callable_and_defers_new_registrations(world):
    calls = []
    original = world.add_system(lambda w: calls.append('original'), name='later')

    def replace(w):
        w.scheduler.remove('later')
        w.add_system(lambda w: calls.append('replacement'), name='later')
        w.add_system(lambda w: calls.append('new'), name='new')

    world.add_system(replace, name='replace', stage='input')
    world.scheduler.run_step()
    assert calls == ['original']
    observed = records(world)['later']
    assert observed.status == 'ran' and observed.matches(original)
    assert not system_observation(world, 'later').current and system_observation(world, 'new').record is None
    world.scheduler.remove('replace')
    world.scheduler.run_step()
    assert calls == ['original', 'replacement', 'new']
    assert system_observation(world, 'later').current and system_observation(world, 'new').current


def test_frozen_last_pass_replaces_previous_diagnostics_and_retains_no_removed_function(world):
    function = lambda w: None
    definition = world.add_system(function, name='temporary')
    function_ref, definition_ref = ref(function), ref(definition)
    world.scheduler.run_step()
    first = world.scheduler.last_pass
    with pytest.raises(FrozenInstanceError):
        first.completed = False
    with pytest.raises(FrozenInstanceError):
        first.records[0].status = 'skipped'
    assert isinstance(first.records, tuple)
    first_ref = ref(first)
    world.scheduler.run_step()
    assert world.scheduler.last_pass.pass_id == first.pass_id + 1 and world.scheduler.last_pass.tick == first.tick == 0
    del first
    gc.collect()
    assert first_ref() is None
    world.scheduler.remove('temporary')
    del function, definition
    gc.collect()
    assert function_ref() is None and definition_ref() is None
    historical = system_observation(world, 'temporary')
    assert historical.record.status == 'ran' and not historical.current


def test_in_place_function_replacement_cannot_match_a_reused_numeric_identity(world, monkeypatch):
    monkeypatch.setattr(systems_module, 'id', lambda value: 86, raising=False)
    function = lambda w: None
    definition = world.add_system(function, name='same')
    old_function = ref(function)
    world.scheduler.run_step()
    captured = records(world)['same']
    definition.fn = lambda w: None
    del function
    gc.collect()
    assert old_function() is None
    assert captured.version == (86, 86, definition.seq)
    assert not captured.matches(definition) and not system_observation(world, 'same').current


def test_unweakrefable_callable_runs_without_claiming_a_proven_current_identity(world):
    calls = []

    class Callable:
        __slots__ = ()

        def __call__(self, w):
            calls.append(w.tick)

    world.add_system(SystemDef('callable', Callable()))
    world.scheduler.run_step()
    assert calls == [0] and records(world)['callable'].status == 'ran'
    assert not system_observation(world, 'callable').current
    assert 'unavailable implementation identity' in system_observation(world, 'callable').description


def test_profile_totals_keep_original_clock_calls_boundaries_and_cumulative_name_semantics(world, monkeypatch):
    elapsed, timer_reads, applies = [0.], [], []

    def clock():
        timer_reads.append(elapsed[0])
        return elapsed[0]

    monkeypatch.setattr(systems_module, 'perf_counter', clock)
    original_apply = world.commands.apply

    def apply(*args, **kwargs):
        applies.append('apply')
        return original_apply(*args, **kwargs)

    monkeypatch.setattr(world.commands, 'apply', apply)

    def system_command(w):
        elapsed[0] += 3

    def handler_command(w):
        elapsed[0] += 11

    def produce(w):
        elapsed[0] += 2
        w.commands.defer(system_command)
        w.emit('ready')

    @world.on('ready')
    def receive(w, event):
        elapsed[0] += 7
        w.commands.defer(handler_command)

    world.add_system(produce, name='produce', stage='input')
    world.scheduler.profile = True
    world.scheduler.timings['produce'] = 10.
    world.scheduler.run_step()
    assert elapsed == [23.] and timer_reads == [0., 5.]
    assert len(applies) == 1 + len(world.scheduler.stages)
    assert records(world)['produce'].duration_seconds == 5.
    assert world.scheduler.timings == {'produce': 15.}
    world.scheduler.get('produce').fn = lambda w: None
    view = system_observation(world, 'produce')
    assert not view.current and view.cumulative_seconds == 15.
    last = world.scheduler.last_pass
    world.scheduler.timings.clear()
    assert system_observation(world, 'produce').cumulative_seconds is None and world.scheduler.last_pass is last


def test_query_is_cache_rng_history_and_world_neutral_for_missing_or_replaced_names(world):
    session = EditorSession(world)
    world.add_system(lambda w: None, name='observed')
    assert system_observation(world, None).last_pass is None
    world.scheduler.run_step()
    world.scheduler.remove('observed')
    world.scheduler._sorted = None
    session.history._sealed = False
    before = (world_fingerprint(world), store_order(world), deepcopy(world.rng.bit_generator.state),
              session.history.token, session.history.revision, session.history._sealed, session.dirty)
    last = world.scheduler.last_pass
    for name in ('observed', 'missing', None):
        view = system_observation(world, name)
        assert view.last_pass is last and not view.current
        assert 'retained after Stop / Restore' in view.description
    assert world.scheduler._sorted is None
    assert before == (world_fingerprint(world), store_order(world), deepcopy(world.rng.bit_generator.state),
                      session.history.token, session.history.revision, session.history._sealed, session.dirty)


def test_stop_restores_authored_state_but_retains_explicit_runtime_observations_and_profile(world, monkeypatch):
    world.add_system(lambda w: w.resources.update(preview_only=True), name='preview')
    world.scheduler.profile = True
    clock = iter([1., 1.25])
    monkeypatch.setattr(systems_module, 'perf_counter', lambda: next(clock))
    session = EditorSession(world)
    before = world_fingerprint(world), store_order(world), session.history.token, session.dirty
    session.step_once()
    last = world.scheduler.last_pass
    assert last.completed and last.tick == 0 and world.tick == 1
    session.stop()
    assert before == (world_fingerprint(world), store_order(world), session.history.token, session.dirty)
    assert world.scheduler.last_pass is last and world.scheduler.timings == {'preview': .25}
    assert 'retained after Stop / Restore' in system_observation(world, 'preview').description
