"""Explicit activation reviews exact saved bytes and preserves unrelated drafts."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
from hashlib import sha256

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from simworld import Position, World
from simworld.registry import COMPONENTS
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.errors import ValidationError
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_source_activation import SourceActivationDialog
from simworld.editor.gui_source_editor import SourceConflictDialog
from simworld.editor.project import ProjectManager
from simworld.editor.source_activation import prepare_plugin_activation
from simworld.editor.system_templates import prepare_system_template


SOURCE = '''from simworld import system
@system(name='activation_probe')
def activation_probe(world):
    world.resources['activation_runs'] = world.resources.get('activation_runs', 0) + 1
'''
COMPONENT_SOURCE = '''from simworld import component, system
@component
class ActivationWidgetData:
    value: int = 1
@system(name='activation_component_probe')
def activation_component_probe(world):
    pass
'''


@pytest.fixture
def desktop(tmp_path, clean_components):
    project = ProjectManager.create(tmp_path / 'project')
    path = project.new_plugin_file('activation', SOURCE)
    component_path = project.new_plugin_file('activation_components', COMPONENT_SOURCE)
    session = EditorSession(World(12, 10, seed=85), project=project)
    project.load_plugins(session.world)
    entity = session.world.spawn(Position(2, 3), COMPONENTS.get('ActivationWidgetData').cls(7))
    session.select(entity)
    session.save_scene(project.scene_path('activation'))
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._source_path, app._component_path, app._entity = path, component_path, entity
    app.main.show()
    app.open_window('Entities')
    app.open_window('Components')
    app.open_window('Systems')
    app.qt.processEvents()
    yield app
    app.shutdown()


def snapshot(app):
    session, history = app.session, app.session.history
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), history.token,
            tuple(map(id, history._undo)), tuple(map(id, history._redo)),
            session.dirty, session._reload_serial,
            tuple((name, id(definition), id(definition.fn)) for name, definition in session.world._systems.items()),
            tuple((name, id(state), state.applied_source_digest) for name, state in session.world.modules.items()))


def edit_source(dialog, source):
    dialog.show()
    dialog.editor.setFocus()
    dialog.editor.selectAll()
    QTest.keyClick(dialog.editor, Qt.Key.Key_Backspace)
    # QTest.keyClicks does not accept embedded newlines.
    for index, line in enumerate(source.split('\n')):
        if index:
            QTest.keyClick(dialog.editor, Qt.Key.Key_Return)
        QTest.keyClicks(dialog.editor, line)
    dialog.desktop.qt.processEvents()
    assert dialog.draft.text == source


def review(app, choice='disk', *, mutate=None, trigger=None, plugin='activation', path=None, draft=None):
    errors = []
    seen = []
    def choose():
        try:
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, SourceActivationDialog)
            seen.append(dialog)
            if mutate is not None:
                mutate(dialog)
            button = {'disk': dialog.reload_button, 'save': dialog.save_reload_button,
                      'cancel': dialog.cancel_button}[choice]
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        except Exception as error:
            errors.append(error)
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.reject()
    QTimer.singleShot(0, choose)
    result = trigger() if trigger is not None else app.activate_plugin(plugin, path=path, draft=draft)
    assert not errors, errors
    assert seen
    return result, seen[0]


def choose_system(app, name):
    tree = app.windows['Systems'].tree
    for index in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(index)
        if item.text(1) == name:
            tree.setCurrentItem(item)
            return
    raise AssertionError(name)


def test_review_is_readonly_exact_and_cancel_is_default(desktop):
    app = desktop
    editor = app.open_source_draft('activation')
    text = SOURCE + '# retained pending text\n'
    edit_source(editor, text)
    plan = prepare_plugin_activation(app.session, 'activation')
    before, payload = snapshot(app), app._source_path.read_bytes()
    dialog = SourceActivationDialog(app, plan, editor.draft)
    assert dialog.choice == 'cancel' and dialog.cancel_button.isDefault()
    assert dialog.saved_text.isReadOnly() and dialog.pending_text.isReadOnly()
    assert dialog.saved_text.toPlainText() == SOURCE
    assert dialog.pending_text.toPlainText() == dialog.draft_text == text
    assert plan.disk_digest in dialog.identity_label.text()
    assert plan.applied_digest in dialog.identity_label.text()
    assert 'trusted Python' in dialog.warning_label.text()
    editor.draft.text += '# later text\n'
    assert dialog.draft_text == text
    dialog.reject()
    assert snapshot(app) == before and app._source_path.read_bytes() == payload
    assert editor.draft.pending


@pytest.mark.parametrize('pending', [False, True])
def test_cancel_changes_no_file_world_history_or_buffer(desktop, pending):
    app = desktop
    editor = app.open_source_draft('activation')
    if pending:
        edit_source(editor, SOURCE + '# retained\n')
    before, payload, text = snapshot(app), app._source_path.read_bytes(), editor.draft.text
    result, dialog = review(app, 'cancel', draft=editor.draft)
    assert not result and dialog.choice == 'cancel'
    assert snapshot(app) == before and app._source_path.read_bytes() == payload
    assert editor.draft.text == text and editor.draft.pending == pending


def test_reload_saved_disk_retains_pending_text_and_uses_new_code(desktop):
    app = desktop
    editor = app.open_source_draft('activation')
    edit_source(editor, SOURCE.replace('+ 1', '+ 99'))
    pending = editor.draft.text
    saved = SOURCE.replace('+ 1', '+ 4')
    app._source_path.write_text(saved)
    app.call(app.session.set_setting, 'default_speed', 2)
    history = tuple(map(id, app.session.history._undo))
    old = app.session.world._systems['activation_probe'].fn
    result, dialog = review(app, 'disk', trigger=editor.reload_plugin)
    assert result and dialog.pending_text.toPlainText() == pending
    assert editor.draft.pending and editor.draft.text == pending
    assert app._source_path.read_text() == saved
    assert app.session.world._systems['activation_probe'].fn is not old
    assert tuple(map(id, app.session.history._undo)) == history
    assert editor.draft.status(app.session).applied_digest == sha256(saved.encode()).hexdigest()
    assert 'retained' in editor.message_label.text()
    app.call(app.session.step_once)
    assert app.session.world.resources['activation_runs'] == 4
    app.call(app.session.stop)
    assert 'activation_runs' not in app.session.world.resources


def test_save_and_reload_activates_reviewed_pending_text_without_saving_scene(desktop):
    app = desktop
    editor = app.open_source_draft('activation')
    pending = SOURCE.replace('+ 1', '+ 7')
    edit_source(editor, pending)
    app.call(app.session.set_setting, 'default_speed', 3)
    clean = app.session._clean_token
    result, dialog = review(app, 'save', trigger=editor.reload_plugin)
    assert result and dialog.draft_text == pending
    assert not editor.draft.pending and app._source_path.read_text() == pending
    assert app.session.dirty and app.session._clean_token == clean
    assert editor.draft.status(app.session).applied_digest == sha256(pending.encode()).hexdigest()
    app.call(app.session.step_once)
    assert app.session.world.resources['activation_runs'] == 7
    app.call(app.session.stop)


@pytest.mark.parametrize('source', ['not valid Python !!!\n', SOURCE + '\ndef setup(world):\n    raise RuntimeError("activation setup failed")\n'])
def test_failed_saved_activation_retains_live_state_digest_history_and_pending_text(desktop, source):
    app = desktop
    editor = app.open_source_draft('activation')
    edit_source(editor, SOURCE + '# pending survives\n')
    text = editor.draft.text
    app._source_path.write_text(source)
    app.call(app.session.set_setting, 'default_speed', 2)
    before = snapshot(app)
    result, _ = review(app, trigger=editor.reload_plugin)
    assert not result and snapshot(app) == before
    assert editor.draft.text == text and editor.draft.pending
    assert app._source_path.read_text() == source
    assert app.last_error and editor.action_error.text()
    assert 'failed' in app.activation_message.lower()
    assert app.windows['Systems'].diagnostics.toPlainText()


@pytest.mark.parametrize('failure', ['syntax', 'write', 'new-text'])
def test_save_failure_or_new_pending_text_aborts_before_activation(desktop, monkeypatch, failure):
    app = desktop
    editor = app.open_source_draft('activation')
    text = 'def broken(:\n' if failure == 'syntax' else SOURCE.replace('+ 1', '+ 8')
    edit_source(editor, text)
    payload = app._source_path.read_bytes()
    old_fn = app.session.world._systems['activation_probe'].fn
    old_digest = editor.draft.status(app.session).applied_digest
    if failure == 'write':
        def fail(*args, **kwargs):
            raise ValidationError('test source write failed')
        monkeypatch.setattr(editor.draft, 'save', fail)
    elif failure == 'new-text':
        save = editor.save
        def save_and_type():
            result = save()
            editor.draft.text += '# typed while saving\n'
            return result
        monkeypatch.setattr(editor, 'save', save_and_type)
    result, _ = review(app, 'save', trigger=editor.reload_plugin)
    assert not result and app.session.world._systems['activation_probe'].fn is old_fn
    assert editor.draft.status(app.session).applied_digest == old_digest
    assert editor.draft.pending
    assert app._source_path.read_bytes() == (text.encode() if failure == 'new-text' else payload)
    assert editor.draft.text.startswith(text)


@pytest.mark.parametrize('change', ['disk', 'document', 'preview', 'path', 'busy'])
def test_review_token_and_authority_are_rechecked_after_modal(desktop, change):
    app = desktop
    editor = app.open_source_draft('activation')
    old_fn = app.session.world._systems['activation_probe'].fn
    old_digest = editor.draft.status(app.session).applied_digest
    def mutate(dialog):
        if change == 'disk':
            app._source_path.write_text(SOURCE.replace('+ 1', '+ 5'))
        elif change == 'document':
            app.session.document_id = 'replacement-document'
        elif change == 'preview':
            app.session.play()
        elif change == 'path':
            other = app.session.project.plugins_dir / 'other.py'
            other.write_text(SOURCE)
            app.session.world.modules['plugin:activation'].options['file'] = str(other)
        else:
            app.controller._busy = True
    try:
        result, _ = review(app, mutate=mutate, draft=editor.draft)
        assert not result and app.last_error
        assert app.session.world._systems['activation_probe'].fn is old_fn
        assert app.session.world.modules['plugin:activation'].applied_source_digest == old_digest
    finally:
        app.controller._busy = False


def test_pending_text_changed_during_review_is_not_saved_or_activated(desktop):
    app = desktop
    editor = app.open_source_draft('activation')
    edit_source(editor, SOURCE.replace('+ 1', '+ 6'))
    before, payload = snapshot(app), app._source_path.read_bytes()
    result, _ = review(app, 'save', draft=editor.draft,
                       mutate=lambda dialog: setattr(editor.draft, 'text', editor.draft.text + '# newer\n'))
    assert not result and snapshot(app) == before
    assert app._source_path.read_bytes() == payload and editor.draft.text.endswith('# newer\n')


@pytest.mark.parametrize('change', ['world', 'project', 'module', 'schedule', 'function'])
def test_binding_changed_during_source_save_aborts_activation(desktop, monkeypatch, change):
    app = desktop
    editor = app.open_source_draft('activation')
    pending = SOURCE.replace('+ 1', '+ 8')
    edit_source(editor, pending)
    original_world = app.session.world
    old_digest = original_world.modules['plugin:activation'].applied_source_digest
    save = editor.save
    def save_and_change_binding():
        result = save()
        if change == 'world':
            app.session.world = World(12, 10, seed=85)
        elif change == 'project':
            app.session.project = ProjectManager.open(app.session.project.root)
        elif change == 'module':
            from copy import copy
            original_world.modules['plugin:activation'] = copy(original_world.modules['plugin:activation'])
        elif change == 'schedule':
            original_world._systems['activation_probe'].every = 3
        else:
            original_world._systems['activation_probe'].fn = lambda world: None
        return result
    monkeypatch.setattr(editor, 'save', save_and_change_binding)
    calls = []
    monkeypatch.setattr(app.session, 'activate_plugin', lambda plan: calls.append(plan) or [])
    result, _ = review(app, 'save', draft=editor.draft)
    assert not result and not calls
    assert app.last_error and app._source_path.read_text() == pending
    assert not editor.draft.pending
    assert original_world.modules['plugin:activation'].applied_source_digest == old_digest


@pytest.mark.parametrize('resolution', ['cancel', 'reload', 'overwrite'])
def test_save_and_reload_external_conflict_cannot_activate_an_unreviewed_buffer_version(desktop, resolution):
    app = desktop
    editor = app.open_source_draft('activation')
    pending, external = SOURCE.replace('+ 1', '+ 7'), SOURCE.replace('+ 1', '+ 4')
    edit_source(editor, pending)
    app._source_path.write_text(external)
    old_fn = app.session.world._systems['activation_probe'].fn
    errors = []
    def resolve_file_review():
        try:
            modal = QApplication.activeModalWidget()
            assert isinstance(modal, SourceConflictDialog)
            button = {'cancel': modal.cancel_button, 'reload': modal.reload_button,
                      'overwrite': modal.overwrite_button}[resolution]
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        except Exception as error:
            errors.append(error)
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.reject()
    result, _ = review(app, 'save', trigger=editor.reload_plugin,
                       mutate=lambda modal: QTimer.singleShot(0, resolve_file_review))
    assert not errors
    assert result is (resolution == 'overwrite')
    if resolution == 'overwrite':
        assert app._source_path.read_text() == pending and not editor.draft.pending
        assert app.session.world._systems['activation_probe'].fn is not old_fn
    else:
        assert app._source_path.read_text() == external
        assert app.session.world._systems['activation_probe'].fn is old_fn
        assert editor.draft.text == (external if resolution == 'reload' else pending)
        assert editor.draft.pending is (resolution == 'cancel')


def test_first_activation_loads_only_selected_project_file_and_binds_created_buffer(desktop):
    app = desktop
    prepared = prepare_system_template(app.session, 'activation_created')
    prepared.publish(app.session)
    draft = app.source_drafts.open_created(app.session, prepared)
    editor = app.show_source_buffer(draft)
    unrelated = app.session.project.plugins_dir / 'unselected.py'
    unrelated.write_text('raise AssertionError("unselected source must not run")\n')
    app.refresh()
    systems = app.windows['Systems']
    systems.plugins.setCurrentText(prepared.plugin)
    assert systems.plugins.currentText() == prepared.plugin
    assert systems.reload_button.isEnabled()
    result, dialog = review(app, trigger=lambda: systems.reload_plugin())
    # Systems callbacks need not return the shared workflow's bool.
    assert dialog.plan.is_loaded is False
    assert prepared.plugin in app.session.world.modules
    assert prepared.name in app.session.world._systems
    assert 'plugin:unselected' not in app.session.world.modules
    assert draft.status(app.session).applied_digest == sha256(prepared.path.read_bytes()).hexdigest()
    assert not editor.editor.isReadOnly() and not draft.pending


def test_systems_edit_reopens_same_created_unloaded_buffer(desktop):
    app = desktop
    prepared = prepare_system_template(app.session, 'retained_created')
    prepared.publish(app.session)
    draft = app.source_drafts.open_created(app.session, prepared)
    editor = app.show_source_buffer(draft)
    text = draft.text + '# retained before activation\n'
    edit_source(editor, text)
    editor.hide()
    app.refresh()
    systems = app.windows['Systems']
    systems.plugins.setCurrentText(prepared.plugin)
    assert systems.source_draft_button.isEnabled()
    QTest.mouseClick(systems.source_draft_button, Qt.MouseButton.LeftButton)
    assert app.source_dialogs[draft.key] is editor and editor.isVisible()
    assert editor.draft.text == text and editor.draft.pending
    assert prepared.plugin not in app.session.world.modules


def test_reload_class_replacement_retains_visible_field_drafts_and_explains_history_boundary(desktop):
    app = desktop
    app.call(app.session.set_setting, 'default_speed', 2)
    entity_row = app.windows['Entities'].form.rows[f'entity.{app._entity}.ActivationWidgetData.value']
    entity_row.input.setText('9')
    choose_system(app, 'activation_component_probe')
    system_row = app.windows['Systems'].form.rows['system.activation_component_probe.order']
    system_row.input.setText('-5')
    app._component_path.write_text(COMPONENT_SOURCE.replace('    value: int = 1', '    value: int = 1\n    extra: int = 2'))
    result, _ = review(app, plugin='activation_components')
    assert result and not app.session.history.can_undo
    assert entity_row.pending and entity_row.stale and entity_row.input.text() == '9'
    assert system_row.pending and system_row.stale and system_row.input.text() == '-5'
    assert not entity_row.apply.isEnabled() and not system_row.apply.isEnabled()
    assert app.main.conflict_button.isVisible()
    assert 'history was cleared' in app.activation_message


def test_incompatible_schedule_override_rejects_activation_without_losing_override(desktop):
    app = desktop
    app.call(app.session.set_system_every, 'activation_probe', 3)
    app._source_path.write_text(SOURCE.replace("@system(name='activation_probe')", "@system(name='activation_probe', every=2)"))
    before = snapshot(app)
    result, _ = review(app)
    assert not result and snapshot(app) == before
    assert app.session.world._systems['activation_probe'].every == 3
    assert 'every' in app.last_error.lower()


def test_removed_system_clears_incompatible_history_and_retains_its_stale_draft(desktop):
    app = desktop
    app.call(app.session.set_system_enabled, 'activation_probe', False)
    choose_system(app, 'activation_probe')
    row = app.windows['Systems'].form.rows['system.activation_probe.order']
    row.input.setText('5')
    assert row.pending and app.session.history.can_undo
    app._source_path.write_text('# This saved plugin no longer registers a system.\n')
    result, dialog = review(app)
    assert result and 'activation_probe' not in app.session.world._systems
    assert not app.session.history.can_undo
    assert row.pending and row.stale and row.input.text() == '5'
    assert not row.apply.isEnabled() and app.main.conflict_button.isVisible()
    assert 'removed systems' in dialog.warning_label.text()
    assert 'removed' in app.activation_message.lower() and 'cleared' in app.activation_message.lower()


@pytest.mark.parametrize('guard', ['document', 'preview', 'busy'])
def test_source_reload_button_guard_cannot_activate_old_or_readonly_buffer(desktop, guard):
    app = desktop
    editor = app.open_source_draft('activation')
    calls = []
    monkey = pytest.MonkeyPatch()
    monkey.setattr(app, 'activate_plugin', lambda *args, **kwargs: calls.append((args, kwargs)) or True)
    if guard == 'document':
        app.session.document_id = 'new-document'
    elif guard == 'preview':
        app.session.play()
    else:
        app.controller._busy = True
    try:
        assert not editor.reload_plugin() and not calls
        editor.refresh_state()
        if guard != 'busy':
            assert not editor.reload_button.isEnabled()
    finally:
        app.controller._busy = False
        monkey.undo()
