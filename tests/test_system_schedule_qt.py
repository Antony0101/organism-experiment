"""Schedule forms commit through history; metadata previews match real passes."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from copy import deepcopy

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings

from simworld import World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.project import ProjectManager
from simworld.editor.system_preview import system_execution


@pytest.mark.parametrize('tick,every', [(0, 3), (1, 3), (3, 3), (1, 0), (1, -2), (1, 1 << 90)])
@pytest.mark.parametrize('enabled,module_enabled', [(True, True), (False, True), (True, False), (False, False)])
def test_preview_matches_actual_gates_without_calls_rng_or_schedule_cache(tick, every, enabled, module_enabled):
    world, calls = World(seed=81), []
    definition = world.add_system(lambda w: calls.append(w.tick), name='preview', module='core', every=every)
    definition.enabled = enabled
    world.modules['core'].enabled = module_enabled
    world.resources['tick'] = tick
    before, rng = world_fingerprint(world), deepcopy(world.rng.bit_generator.state)
    assert world.scheduler._sorted is None
    preview = system_execution(world, 'preview')
    assert not calls and world_fingerprint(world) == before and world.rng.bit_generator.state == rng
    assert world.scheduler._sorted is None
    world.scheduler.run_step()
    assert bool(calls) == (preview.gate == 'eligible')
    if not enabled:
        assert preview.gate == 'system disabled'
    elif not module_enabled:
        assert preview.gate == 'module disabled'
    if preview.gate == 'frequency skipped':
        assert preview.next_due >= tick and preview.next_due % every == 0
    assert f'Next pass at tick {tick}' in preview.description


SOURCE = '''from simworld import system
@system(stage='update', order=4)
def ui_pulse(world):
    world.resources.setdefault('ui_trace', []).append(world.tick)
'''


@pytest.fixture
def desktop(tmp_path):
    project = ProjectManager.create(tmp_path / 'project')
    project.new_plugin_file('ui_schedule', SOURCE)
    session = EditorSession()
    session.open_project(project.root)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    window = app.open_window('Systems')
    for index in range(window.tree.topLevelItemCount()):
        item = window.tree.topLevelItem(index)
        if item.text(1) == 'ui_pulse':
            window.tree.setCurrentItem(item)
            break
    yield app
    app.shutdown()


def apply(window, field, text):
    row = window.form.rows['system.ui_pulse.' + field]
    row.input.setText(text)
    row.apply.click()
    return row


def test_stage_choice_frequency_undo_reopen_and_actual_step_stop(desktop):
    app, session = desktop, desktop.session
    window = app.windows['Systems']
    definition = session.world._systems['ui_pulse']
    seq, before, token = definition.seq, world_fingerprint(session.world), session.history.token
    row = window.form.rows['system.ui_pulse.stage']
    assert [row.stage_choices.itemText(i) for i in range(row.stage_choices.count())] == session.world.scheduler.stages
    row.stage_choices.setCurrentText('late')
    row.stage_choices.textActivated.emit('late')
    assert definition.stage == 'update' and row.pending and session.history.token == token
    assert 'committed values' in window.execution_preview.text()
    row.apply.click()
    apply(window, 'every', '3')
    assert not app.last_error and definition.stage == 'late' and definition.every == 3
    assert session.world._systems['ui_pulse'] is definition and definition.seq == seq
    assert 'eligible' in window.execution_preview.text()
    app.call(session.undo)
    assert definition.every == 1
    app.call(session.undo)
    assert world_fingerprint(session.world) == before
    app.call(session.redo)
    app.call(session.redo)
    path = session.project.scene_path('schedule')
    assert app.document_action('save', path)
    expected = world_fingerprint(session.world)
    for _ in range(4):
        app.call(session.step_once)
    assert session.world.resources['ui_trace'] == [0, 3]
    assert 'frequency skipped' in window.execution_preview.text()  # The NEXT pass at tick4.
    assert not window.form.rows['system.ui_pulse.every'].apply.isEnabled()
    app.call(session.stop)
    assert world_fingerprint(session.world) == expected
    assert app.document_action('open', path)
    restored = session.world._systems['ui_pulse']
    assert (restored.stage, restored.every) == ('late', 3)
    assert world_fingerprint(session.world) == expected


@pytest.mark.parametrize('field,text', [('every', '0'), ('every', '1.5'), ('every', 'true'), ('stage', 'missing')])
def test_invalid_forms_retain_text_without_history_or_world_change(desktop, field, text):
    app, session = desktop, desktop.session
    before, token = world_fingerprint(session.world), session.history.token
    row = apply(app.windows['Systems'], field, text)
    assert row.pending and row.input.text() == text and row.error.text()
    assert session.history.token == token and world_fingerprint(session.world) == before


def test_gate_precedence_and_exact_source_sequence_are_visible(desktop):
    app, session = desktop, desktop.session
    window = app.windows['Systems']
    definition = session.world._systems['ui_pulse']
    assert f'Registration sequence: {definition.seq}' in window.details.toPlainText()
    app.call(session.set_system_every, 'ui_pulse', 2)
    app.call(session.set_system_enabled, 'ui_pulse', False)
    app.call(session.set_module_enabled, 'plugin:ui_schedule', False)
    assert 'system disabled' in window.execution_preview.text()
    assert window.tree.currentItem().text(6) == 'system disabled'
    app.call(session.set_system_enabled, 'ui_pulse', True)
    assert 'module disabled' in window.execution_preview.text()
    app.call(session.set_module_enabled, 'plugin:ui_schedule', True)
    app.call(session.step_once)
    assert session.world.resources['ui_trace'] == [0]
    assert 'frequency skipped' in window.execution_preview.text()
    app.call(session.stop)
    assert 'eligible' in window.execution_preview.text()


def test_new_existing_stage_is_available_without_discarding_a_schedule_draft(desktop):
    app = desktop
    window = app.windows['Systems']
    row = window.form.rows['system.ui_pulse.stage']
    row.input.setText('late')
    app.session.world.scheduler.add_stage('project_stage', before='update')
    app.refresh()
    assert row.pending and row.input.text() == 'late'
    row.stage_choices.textActivated.emit('project_stage')
    row.apply.click()
    assert not app.last_error and app.session.world._systems['ui_pulse'].stage == 'project_stage'
