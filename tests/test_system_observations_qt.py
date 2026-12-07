"""Observed execution and profiler controls are separate from schedule authoring."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
from dataclasses import replace

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from simworld import World
from simworld.modules.base import ModuleState
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_system_observations import SystemObservationsWidget


@pytest.fixture
def desktop(tmp_path):
    world, calls = World(12, 10, seed=86), []
    world.modules['observed_gate'] = ModuleState('observed_gate', {}, enabled=False)
    world.add_system(lambda w: calls.append(('pulse', w.tick)), name='observed_pulse', stage='input', order=1)
    world.add_system(lambda w: calls.append(('frequency', w.tick)), name='observed_frequency', stage='input', order=2, every=2)
    disabled = world.add_system(lambda w: calls.append(('disabled', w.tick)), name='observed_disabled', stage='input', order=3)
    disabled.enabled = False
    world.add_system(lambda w: calls.append(('module', w.tick)), name='observed_module', stage='input', order=4, module='observed_gate')
    def fail(world):
        raise RuntimeError('observed failure')
    failing = world.add_system(fail, name='observed_failure', stage='input', order=5)
    failing.enabled = False
    world.add_system(lambda w: calls.append(('later', w.tick)), name='observed_later', stage='late')
    app = DesktopApp(EditorSession(world), settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._observed_calls = calls
    app.main.show()
    app.open_window('Systems')
    app.qt.processEvents()
    yield app
    app.shutdown()


def snapshot(app):
    session, history = app.session, app.session.history
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), history.token,
            history.revision, tuple(map(id, history._undo)), tuple(map(id, history._redo)),
            history._sealed, session.dirty, tuple(app._observed_calls),
            session.world.tick, session.mode, session._accumulator)


def widget(app):
    result = SystemObservationsWidget(app)
    result.resize(880, 200)
    result.show()
    app.qt.processEvents()
    return result


def test_refresh_no_observations_never_executes_or_warms_schedule_cache(desktop):
    app = desktop
    panel = widget(app)
    app.session.world.scheduler._sorted = None
    before = snapshot(app)
    for name in ('observed_pulse', 'observed_frequency', None, 'missing'):
        view = panel.refresh(name)
        assert view.record is None and view.last_pass is None
        assert 'no sample' in panel.timing_label.text()
    assert app.session.world.scheduler._sorted is None
    assert not panel.profile_checkbox.isChecked() and not panel.reset_button.isEnabled()
    assert snapshot(app) == before
    panel.close()


def test_actual_run_skip_gates_and_next_tick_are_distinct(desktop):
    app = desktop
    panel = widget(app)
    app.call(app.session.step_once)
    assert app.session.world.tick == 1
    expected = {'observed_pulse': ('ran', ''), 'observed_frequency': ('ran', ''),
                'observed_disabled': ('skipped', 'system disabled'),
                'observed_module': ('skipped', 'module disabled')}
    for name, (status, reason) in expected.items():
        view = panel.refresh(name)
        assert view.current and view.record.status == status
        assert view.last_pass.tick == 0 and view.record.pass_tick == 0
        assert status in panel.status_label.text()
        if reason:
            assert reason in panel.status_label.text()
    app.call(app.session.step_once)
    view = panel.refresh('observed_frequency')
    assert view.record.status == 'skipped' and view.record.reason == 'frequency skipped'
    assert view.record.pass_tick == 1 and app.session.world.tick == 2
    assert 'frequency skipped' in panel.status_label.text()
    assert 'not timed' in panel.timing_label.text()
    panel.close()


def test_failed_attempt_and_not_reached_have_failure_context(desktop):
    app = desktop
    app.session.world._systems['observed_failure'].enabled = True
    app.call(app.session.step_once)
    assert app.session.world.tick == 0 and app.session.mode == 'paused'
    panel = widget(app)
    failed = panel.refresh('observed_failure')
    assert failed.record.status == 'failed' and not failed.last_pass.completed
    assert 'failed' in panel.status_label.text() and 'observed failure' in panel.status_label.text()
    later = panel.refresh('observed_later')
    assert later.record.status == 'not reached'
    assert 'not reached' in panel.status_label.text() and 'observed_failure' in panel.status_label.text()
    panel.close()


def test_long_multiline_failure_has_bounded_summary_and_complete_accessible_details(desktop):
    app = desktop
    message = 'failure lead\n' + 'long diagnostic line\n' * 1000
    def fail(world):
        raise RuntimeError(message)
    definition = app.session.world._systems['observed_failure']
    definition.fn, definition.enabled = fail, True
    app.call(app.session.step_once)
    panel = widget(app)
    view = panel.refresh('observed_failure')
    summary = panel.status_label.text()
    assert 'failed' in summary and 'failure lead' in summary
    assert '\n' not in summary and len(summary) < 400
    assert panel.status_label.toolTip() == view.description
    assert panel.status_label.accessibleDescription() == view.description
    assert view.record.error_text in panel.status_label.toolTip()
    panel.close()


def test_profile_toggle_changes_no_scene_history_clock_rng_or_extra_calls(desktop):
    app = desktop
    panel = widget(app)
    app.session.history._sealed = False
    before = snapshot(app)
    panel.refresh('observed_pulse')
    QTest.mouseClick(panel.profile_checkbox, Qt.MouseButton.LeftButton)
    assert app.session.world.scheduler.profile and panel.profile_checkbox.isChecked()
    assert snapshot(app) == before
    QTest.mouseClick(panel.profile_checkbox, Qt.MouseButton.LeftButton)
    assert not app.session.world.scheduler.profile
    assert snapshot(app) == before
    assert 'overhead' in panel.scope_label.text()
    assert 'failed attempts' in panel.scope_label.text()
    assert 'stage events' in panel.scope_label.text()
    assert 'earlier implementations' in panel.scope_label.text()
    panel.close()


def test_available_profile_samples_and_reset_preserve_last_observation(desktop, monkeypatch):
    app = desktop
    scheduler = app.session.world.scheduler
    for name, definition in scheduler.systems.items():
        definition.enabled = name == 'observed_pulse'
    clock = [0.]
    def now():
        clock[0] += .025
        return clock[0]
    monkeypatch.setattr('simworld.systems.perf_counter', now)
    panel = widget(app)
    QTest.mouseClick(panel.profile_checkbox, Qt.MouseButton.LeftButton)
    app.call(app.session.step_once)
    view = panel.refresh('observed_pulse')
    assert view.cumulative_seconds == pytest.approx(.025)
    assert view.record.duration_seconds == pytest.approx(.025)
    assert '0.025000 s' in panel.timing_label.text()
    assert 'Last observed duration' in panel.timing_label.text()
    last_pass, before = scheduler.last_pass, snapshot(app)
    QTest.mouseClick(panel.reset_button, Qt.MouseButton.LeftButton)
    assert not scheduler.timings and scheduler.last_pass is last_pass
    assert snapshot(app) == before and 'no sample' in panel.timing_label.text()
    assert '0.025000 s' in panel.timing_label.text(), 'Reset totals must not erase the last measured attempt'
    panel.close()


def test_stop_retains_runtime_diagnostics_and_profiling_while_restoring_edit_state(desktop):
    app = desktop
    panel = widget(app)
    QTest.mouseClick(panel.profile_checkbox, Qt.MouseButton.LeftButton)
    before = world_fingerprint(app.session.world)
    app.call(app.session.step_once)
    app.call(app.session.step_once)
    scheduler = app.session.world.scheduler
    last_pass, timings = scheduler.last_pass, dict(scheduler.timings)
    app.call(app.session.stop)
    assert world_fingerprint(app.session.world) == before
    assert scheduler.last_pass is last_pass and scheduler.timings == timings and scheduler.profile
    view = panel.refresh('observed_pulse')
    assert view.current and view.last_pass.tick == 1 and app.session.world.tick == 0
    assert 'retained' in panel.status_label.text().lower() or 'remain' in panel.status_label.text().lower()
    assert 'Stop / Restore' in panel.scope_label.text()
    panel.close()


def test_replaced_version_is_not_presented_as_current_execution(desktop):
    app = desktop
    app.call(app.session.step_once)
    app.call(app.session.stop)
    scheduler = app.session.world.scheduler
    scheduler.timings['observed_pulse'] = .5
    original = app.session.world._systems['observed_pulse']
    scheduler.add(replace(original, fn=lambda world: None), replace=True)
    panel = widget(app)
    view = panel.refresh('observed_pulse')
    assert not view.current and view.record.version != (id(scheduler.systems['observed_pulse']), id(scheduler.systems['observed_pulse'].fn), scheduler.systems['observed_pulse'].seq)
    assert view.record.version[0] == id(original)
    assert view.cumulative_seconds == .5
    assert 'Last observed duration' not in panel.timing_label.text()
    assert 'earlier implementations' in panel.scope_label.text()
    scheduler.remove('observed_pulse')
    view = panel.refresh('observed_pulse')
    assert not view.current and view.record is not None
    panel.close()


def test_refresh_and_profiler_controls_preserve_pending_schedule_row_and_local_focus(desktop):
    app = desktop
    systems = app.windows['Systems']
    for index in range(systems.tree.topLevelItemCount()):
        item = systems.tree.topLevelItem(index)
        if item.text(1) == 'observed_pulse':
            systems.tree.setCurrentItem(item)
            break
    panel = systems.observed_execution
    row = systems.form.rows['system.observed_pulse.every']
    row.input.setText('3')
    row.input.setFocus()
    app.qt.processEvents()
    focused = QApplication.focusWidget()
    before = snapshot(app)
    for _ in range(3):
        panel.refresh('observed_pulse')
    assert QApplication.focusWidget() is focused
    assert systems.form.rows['system.observed_pulse.every'] is row
    assert row.pending and row.input.text() == '3' and snapshot(app) == before
    QTest.mouseClick(panel.profile_checkbox, Qt.MouseButton.LeftButton)
    assert systems.form.rows['system.observed_pulse.every'] is row and row.pending and row.input.text() == '3'
    assert snapshot(app) == before


def test_runtime_profiler_controls_remain_diagnostics_in_paused_preview(desktop):
    app = desktop
    panel = widget(app)
    app.call(app.session.step_once)
    before = snapshot(app)
    QTest.mouseClick(panel.profile_checkbox, Qt.MouseButton.LeftButton)
    assert panel.profile_checkbox.isEnabled() and app.session.world.scheduler.profile
    assert snapshot(app) == before
    panel.close()
