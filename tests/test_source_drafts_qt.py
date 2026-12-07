"""Project Python buffers remain detached across native desktop operations."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
from hashlib import sha256

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QDesktopServices, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.project import ProjectManager


SOURCE = '''from simworld import system
@system
def source_buffer_probe(world):
    world.resources['source_buffer_calls'] = world.resources.get('source_buffer_calls', 0) + 1
'''


@pytest.fixture
def desktop(tmp_path):
    project = ProjectManager.create(tmp_path / 'project')
    source = project.new_plugin_file('buffer_a', SOURCE)
    other = project.new_plugin_file('buffer_b', SOURCE.replace('source_buffer_probe', 'other_buffer_probe'))
    session = EditorSession(World(12, 10, seed=82), project=project)
    project.load_plugins(session.world)
    session.select(session.world.spawn(Position(2, 3), name='buffer observer'))
    session.save_scene(project.scene_path('source-buffers'))
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._buffer_source, app._other_source = source, other
    app.main.show()
    app.open_window('Systems')
    app.qt.processEvents()
    yield app
    app.shutdown()


def scene_state(app):
    session, history = app.session, app.session.history
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), history.token, history.revision,
            tuple(map(id, history._undo)), tuple(map(id, history._redo)), history._sealed,
            session.dirty, session._clean_token, session._misc_dirty,
            session.document_id, tuple(session.selection))


def snapshot(app):
    return scene_state(app) + (app._buffer_source.read_bytes(), app._other_source.read_bytes())


def type_comment(dialog, text='# detached buffer'):
    dialog.activateWindow()
    dialog.editor.moveCursor(QTextCursor.MoveOperation.End)
    dialog.editor.setFocus()
    dialog.desktop.qt.processEvents()
    QTest.keyClicks(dialog.editor, text)
    assert dialog.editor.hasFocus()
    assert dialog.draft.pending
    return dialog.editor.toPlainText()


def test_typing_is_detached_and_does_not_seal_scene_history_or_execute(desktop):
    app = desktop
    app.call(app.session.set_setting, 'default_speed', 2)
    dialog = app.open_source_draft('buffer_a')
    dialog.editor.setFocus()
    app.qt.processEvents()  # Settle the viewport's normal focus/gesture boundary.
    # A detached edit must leave even an intentionally open merge boundary alone.
    app.session.history._sealed = False
    before = snapshot(app)
    text = type_comment(dialog)
    assert dialog.draft.text == text and dialog.editor.isUndoRedoEnabled()
    assert snapshot(app) == before and 'source_buffer_calls' not in app.session.world.resources
    assert 'unsaved changes' in dialog.status_label.text()
    assert str(app._buffer_source) in dialog.path_label.text()
    assert 'Buffer SHA-256' in dialog.identity_label.text() and 'Applied SHA-256' in dialog.identity_label.text()
    assert app.source_drafts.values() == (dialog.draft,)
    assert not app.pending_drafts(), 'Python buffers must stay outside scene Apply transactions'


def test_text_undo_and_ctrl_s_stay_local_to_the_source_window(desktop, monkeypatch):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    before, original = snapshot(app), dialog.editor.toPlainText()
    type_comment(dialog, '#local')
    QTest.keyClick(dialog.editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert dialog.editor.toPlainText() == original and not dialog.draft.pending
    calls = []
    monkeypatch.setattr(app, 'document_action', lambda *args, **kwargs: calls.append(args))
    QTest.keyClick(dialog.editor, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert calls == [] and snapshot(app) == before


def test_switching_plugins_and_hide_close_escape_retain_each_buffer(desktop):
    app = desktop
    systems = app.windows['Systems']
    systems.plugins.setCurrentText('plugin:buffer_a')
    systems.source_draft_button.click()
    first = next(iter(app.source_dialogs.values()))
    a = type_comment(first, '#first')
    first.close()
    assert not first.isVisible() and app.source_drafts.get(first.draft.key) is first.draft
    systems.plugins.setCurrentText('plugin:buffer_b')
    systems.source_draft_button.click()
    second = app.source_dialogs[app.source_drafts.values()[1].key]
    b = type_comment(second, '#second')
    second.hide_button.click()
    assert not second.isVisible()
    assert app.open_source_draft('buffer_a') is first and first.editor.toPlainText() == a
    QTest.keyClick(first.editor, Qt.Key.Key_Escape)
    assert not first.isVisible() and first.draft.text == a
    app.show_source_drafts()
    assert first.isVisible() and second.isVisible() and second.editor.toPlainText() == b
    assert all('2 unsaved' in window.source_drafts_button.text() for window in app.windows.values())


def test_external_same_size_same_mtime_changes_are_visible_without_overwriting_buffer(desktop):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    text = type_comment(dialog)
    path = app._buffer_source
    original, stamp = path.read_bytes(), path.stat()
    changed = original.replace(b' + 1', b' + 2')
    assert len(changed) == len(original) and changed != original
    path.write_bytes(changed)
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    before = snapshot(app)
    app.source_drafts_changed()
    status = dialog.refresh_state()
    assert status.disk_changed and status.saved_differs_from_applied
    assert status.disk_digest == sha256(changed).hexdigest()
    assert status.applied_digest == status.base_digest == sha256(original).hexdigest()
    assert 'changed externally' in dialog.status_label.text() and 'differs from disk' in dialog.status_label.text()
    assert dialog.editor.toPlainText() == text and dialog.draft.text == text
    assert snapshot(app) == before


def test_applied_identity_changes_only_after_existing_explicit_reload(desktop):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    typed = type_comment(dialog)
    path = app._buffer_source
    original_digest = dialog.draft.status(app.session).applied_digest
    path.write_bytes(path.read_bytes().replace(b' + 1', b' + 2'))
    app.source_drafts_changed()
    assert dialog.draft.status(app.session).applied_digest == original_digest
    assert 'differs from disk' in dialog.status_label.text()
    systems = app.windows['Systems']
    systems.plugins.setCurrentText('plugin:buffer_a')
    errors = []
    def reload_reviewed_disk():
        from simworld.editor.gui_source_activation import SourceActivationDialog
        review = QApplication.activeModalWidget()
        try:
            assert isinstance(review, SourceActivationDialog)
            QTest.mouseClick(review.reload_button, Qt.MouseButton.LeftButton)
        except Exception as error:
            errors.append(error)
            if review is not None:
                review.reject()
    QTimer.singleShot(0, reload_reviewed_disk)
    systems.reload_button.click()
    assert not errors
    assert not app.last_error
    status = dialog.refresh_state()
    assert status.editable and status.applied_digest == sha256(path.read_bytes()).hexdigest()
    assert not status.saved_differs_from_applied and status.disk_changed
    assert dialog.editor.toPlainText() == typed and dialog.draft.pending
    assert 'source_buffer_calls' not in app.session.world.resources


def test_replacement_and_preview_make_retained_text_readonly_without_retargeting(desktop):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    typed, key, path = type_comment(dialog), dialog.draft.key, dialog.draft.path
    app.call(app.session.step_once)
    assert dialog.editor.isReadOnly() and not dialog.external_button.isEnabled()
    QTest.keyClicks(dialog.editor, 'ignored')
    assert dialog.editor.toPlainText() == typed
    app.call(app.session.stop)
    assert not dialog.editor.isReadOnly() and dialog.editor.toPlainText() == typed
    app.call(app.session.new_scene, 8, 6)
    assert dialog.editor.isReadOnly() and not dialog.external_button.isEnabled()
    assert dialog.reason_label.isVisible() and 'document' in dialog.reason_label.text().lower()
    assert dialog.draft.key == key and dialog.draft.path == path and dialog.draft.text == typed
    fresh = app.open_source_draft('buffer_a')
    assert fresh is not dialog and fresh.draft.key != key and fresh.draft.path == path
    assert not fresh.editor.isReadOnly() and not fresh.draft.pending


@pytest.mark.parametrize('operation', ['save', 'save_all'])
def test_scene_save_and_play_do_not_resolve_save_or_discard_python_buffers(desktop, monkeypatch, operation):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    text = type_comment(dialog)
    before = app._buffer_source.read_bytes()
    scene_asks = []
    monkeypatch.setattr(app, 'ask_drafts', lambda drafts: scene_asks.append(drafts) or 'cancel')
    assert app.document_action(operation)
    assert not scene_asks and not app.session.dirty
    assert app._buffer_source.read_bytes() == before and dialog.draft.pending
    assert dialog.editor.toPlainText() == text
    app.invoke_action('step')
    assert app.session.mode == 'paused' and dialog.draft.pending and dialog.editor.isReadOnly()
    app.invoke_action('stop')
    assert app.session.mode == 'edit' and dialog.draft.pending and not dialog.editor.isReadOnly()
    assert app._buffer_source.read_bytes() == before


def test_external_editor_revalidates_ownership_and_never_saves_or_reloads(desktop, monkeypatch):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    type_comment(dialog)
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toLocalFile()) or True)
    before = snapshot(app)
    dialog.external_button.click()
    assert opened == [str(app._buffer_source)] and snapshot(app) == before
    app._buffer_source.unlink()
    dialog.external_button.click()  # Ownership is rechecked even before the next desktop poll.
    assert opened == [str(app._buffer_source)]
    assert dialog.editor.isReadOnly() and not dialog.external_button.isEnabled()
    assert dialog.action_error.isVisible() and dialog.draft.pending


def test_external_or_builtin_source_cannot_open_an_editable_buffer(desktop, tmp_path):
    app = desktop
    before = snapshot(app)
    assert app.open_source_draft('core') is None and app.last_error
    external = tmp_path / 'external'
    external.mkdir()
    (external / 'outside.py').write_text('# inspected external plugin\n')
    app.session.world.load_plugins(external)
    assert app.open_source_draft('outside') is None and app.last_error
    assert not app.source_drafts.values()
    # Loaded module inventory changed only through the explicit fixture load.
    assert app._buffer_source.read_bytes() == before[-2]


def test_explicit_discard_removes_only_selected_buffer_without_file_or_scene_change(desktop):
    app = desktop
    first, second = app.open_source_draft('buffer_a'), app.open_source_draft('buffer_b')
    type_comment(first, '#first')
    second_text = type_comment(second, '#second')
    before = snapshot(app)
    first.discard_button.click()
    assert app.source_drafts.get(first.draft.key) is None and not first.isVisible()
    assert app.source_drafts.values() == (second.draft,) and second.draft.text == second_text
    assert snapshot(app) == before


@pytest.mark.parametrize('choice', ['keep', 'cancel'])
def test_quit_reviews_python_buffers_separately_and_can_preserve_them(desktop, monkeypatch, choice):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    text = type_comment(dialog)
    dialog.hide()
    before = snapshot(app)
    reviewed = []
    monkeypatch.setattr(app, 'ask_source_quit', lambda drafts: reviewed.extend(drafts) or choice)
    monkeypatch.setattr(app, 'ask_drafts', lambda drafts: pytest.fail('Python text entered the scene Apply review'))
    assert not app.document_action('quit')
    assert reviewed == [dialog.draft] and not app._closed
    assert app.source_drafts.get(dialog.draft.key) is dialog.draft and dialog.draft.text == text
    assert dialog.isVisible() == (choice == 'keep')
    assert snapshot(app) == before


@pytest.mark.parametrize('scene_choice', ['cancel', 'save'])
def test_quit_defers_requested_buffer_discard_until_scene_decision_and_save_succeed(desktop, monkeypatch, scene_choice):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    text = type_comment(dialog)
    app.call(app.session.set_setting, 'default_speed', 3)
    before = snapshot(app)
    monkeypatch.setattr(app, 'ask_source_quit', lambda drafts: 'discard')
    monkeypatch.setattr(app, 'ask_unsaved', lambda: scene_choice)
    if scene_choice == 'save':
        monkeypatch.setattr(app.session, 'save_scene', lambda *args, **kwargs: (_ for _ in ()).throw(OSError('source buffer save guard')))
    assert not app.document_action('quit')
    assert not app._closed and app.session.dirty
    assert app.source_drafts.get(dialog.draft.key) is dialog.draft and dialog.draft.text == text
    assert snapshot(app) == before


def test_document_new_preserves_source_buffer_without_requesting_scene_apply(desktop, monkeypatch):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    text = type_comment(dialog)
    key, before = dialog.draft.key, app._buffer_source.read_bytes()
    monkeypatch.setattr(app, 'choose_new_world', lambda: {'width': 8, 'height': 6, 'seed': 5, 'example': False})
    monkeypatch.setattr(app, 'ask_drafts', lambda drafts: pytest.fail('Python text entered the scene Apply review'))
    assert app.document_action('new_world')
    assert dialog.draft.key == key and dialog.draft.text == text and dialog.editor.isReadOnly()
    assert app.source_drafts.get(key) is dialog.draft
    assert app._buffer_source.read_bytes() == before


def conflict_choice(dialog, choice, *, during_review=None):
    """Drive the actual modal review and inspect its captured text and digest."""
    from simworld.editor.gui_source_editor import SourceConflictDialog
    observed, errors = [], []
    watchdog = QTimer()
    watchdog.setSingleShot(True)

    def handle():
        review = QApplication.activeModalWidget()
        try:
            assert isinstance(review, SourceConflictDialog)
            status = review.reviewed_status
            assert review.disk_text.isReadOnly()
            assert review.disk_text.toPlainText() == status.disk_text
            assert status.disk_digest in review.digest_label.text()
            observed.append((status.disk_digest, status.disk_text))
            if during_review:
                during_review(review)
            {'cancel': review.cancel_button, 'reload': review.reload_button,
             'overwrite': review.overwrite_button}[choice].click()
        except Exception as error:
            errors.append(error)
            if review is not None:
                review.reject()

    def timeout():
        errors.append(AssertionError('Source conflict review did not finish'))
        active = QApplication.activeModalWidget()
        if active is not None:
            active.reject()

    watchdog.timeout.connect(timeout)
    QTimer.singleShot(0, handle)
    watchdog.start(3000)
    try:
        result = dialog.save()
    finally:
        watchdog.stop()
    assert not errors, errors
    assert observed, 'Save did not open the required external-file review'
    return result, observed[0]


def test_syntax_check_never_executes_and_reports_invalid_line_without_changes(desktop):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    before = snapshot(app)
    dialog.editor.setPlainText(SOURCE + "\nraise RuntimeError('must not execute')\n")
    dialog.check_button.click()
    assert 'syntax valid' in dialog.syntax_label.text() and snapshot(app) == before
    assert 'source_buffer_calls' not in app.session.world.resources
    invalid = SOURCE + '\ndef broken(:\n'
    dialog.editor.setPlainText(invalid)
    assert not dialog.check_syntax()
    assert str(app._buffer_source) in dialog.syntax_label.text()
    assert f':{len(SOURCE.splitlines()) + 2}:' in dialog.syntax_label.text() and 'SyntaxError' in dialog.syntax_label.text()
    assert dialog.draft.text == invalid and dialog.draft.pending and snapshot(app) == before


def test_save_invalid_syntax_retains_file_buffer_and_scene_history(desktop):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    dialog.editor.setPlainText(SOURCE + '\ndef broken(:\n')
    before, text = snapshot(app), dialog.draft.text
    assert not dialog.save()
    assert dialog.action_error.isVisible() and 'SyntaxError' in dialog.action_error.text()
    assert str(app._buffer_source) in dialog.action_error.text()
    assert dialog.draft.pending and dialog.editor.toPlainText() == text
    assert snapshot(app) == before


def test_save_changed_source_preserves_dirty_scene_history_and_runs_old_code_until_reload(desktop):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    app.call(app.session.set_setting, 'default_speed', 3)
    changed = SOURCE.replace(' + 1', ' + 7')
    dialog.editor.setPlainText(changed)
    before, applied = scene_state(app), dialog.draft.status(app.session).applied_digest
    assert dialog.save()
    assert app._buffer_source.read_bytes() == changed.encode() and not dialog.draft.pending
    assert scene_state(app) == before and app.session.dirty
    status = dialog.refresh_state()
    assert status.saved_differs_from_applied and status.applied_digest == applied
    assert 'differs from disk' in dialog.status_label.text() and 'No code was executed' in dialog.message_label.text()
    app.call(app.session.step_once)
    assert app.session.world.resources['source_buffer_calls'] == 2, 'Saving activated the changed plugin unexpectedly'
    app.call(app.session.stop)
    assert scene_state(app) == before


def test_ctrl_s_saves_only_source_and_text_undo_after_save_is_an_unsaved_buffer_edit(desktop, monkeypatch):
    app = desktop
    app.call(app.session.set_setting, 'default_speed', 4)
    dialog = app.open_source_draft('buffer_a')
    text = type_comment(dialog, '#save locally')
    before = scene_state(app)
    scene_saves = []
    monkeypatch.setattr(app, 'document_action', lambda *args, **kwargs: scene_saves.append(args))
    QTest.keyClick(dialog.editor, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert not scene_saves and not dialog.draft.pending and app._buffer_source.read_bytes() == text.encode()
    assert scene_state(app) == before and app.session.dirty
    QTest.keyClick(dialog.editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert dialog.editor.toPlainText() == SOURCE and dialog.draft.pending
    assert app._buffer_source.read_bytes() == text.encode() and scene_state(app) == before


@pytest.mark.parametrize('choice', ['cancel', 'reload', 'overwrite'])
def test_external_review_cancel_disk_adoption_and_overwrite_use_captured_content(desktop, choice):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    draft = SOURCE.replace(' + 1', ' + 5')
    external = SOURCE.replace(' + 1', ' + 2')
    dialog.editor.setPlainText(draft)
    app._buffer_source.write_text(external)
    before, applied = scene_state(app), dialog.draft.status(app.session).applied_digest
    result, observed = conflict_choice(dialog, choice)
    assert observed == (sha256(external.encode()).hexdigest(), external)
    assert scene_state(app) == before and dialog.draft.status(app.session).applied_digest == applied
    assert result == (choice != 'cancel')
    if choice == 'cancel':
        assert dialog.draft.pending and dialog.draft.text == draft and app._buffer_source.read_text() == external
    elif choice == 'reload':
        assert not dialog.draft.pending and dialog.editor.toPlainText() == external
        assert app._buffer_source.read_text() == external and 'replaced' in dialog.message_label.text()
    else:
        assert not dialog.draft.pending and dialog.editor.toPlainText() == draft
        assert app._buffer_source.read_text() == draft


@pytest.mark.parametrize('choice', ['reload', 'overwrite'])
def test_changed_review_token_rejects_disk_adoption_and_overwrite(desktop, choice):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    draft = SOURCE.replace(' + 1', ' + 5')
    external, raced = SOURCE.replace(' + 1', ' + 2'), SOURCE.replace(' + 1', ' + 3')
    dialog.editor.setPlainText(draft)
    app._buffer_source.write_text(external)
    before = scene_state(app)
    result, observed = conflict_choice(dialog, choice,
                                       during_review=lambda review: app._buffer_source.write_text(raced))
    assert not result and observed[0] == sha256(external.encode()).hexdigest()
    assert app._buffer_source.read_text() == raced and dialog.draft.text == draft and dialog.draft.pending
    assert dialog.action_error.isVisible() and scene_state(app) == before


def test_document_replacement_during_review_cannot_save_or_retarget_old_buffer(desktop):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    type_comment(dialog)
    app._buffer_source.write_text(SOURCE.replace(' + 1', ' + 2'))
    old_key, disk = dialog.draft.key, app._buffer_source.read_bytes()
    result, _ = conflict_choice(dialog, 'overwrite', during_review=lambda review: app.call(app.session.new_scene, 8, 6))
    assert not result and dialog.draft.key == old_key and dialog.draft.pending
    assert dialog.editor.isReadOnly() and app._buffer_source.read_bytes() == disk


def test_missing_file_and_busy_desktop_reject_save_without_recreating_or_writing(desktop):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    text = type_comment(dialog)
    disk, before = app._buffer_source.read_bytes(), scene_state(app)
    app.controller._busy = True
    try:
        assert not dialog.save()
    finally:
        app.controller._busy = False
    assert 'operation' in dialog.action_error.text() and app._buffer_source.read_bytes() == disk
    app._buffer_source.unlink()
    assert not dialog.save() and not app._buffer_source.exists()
    assert dialog.draft.text == text and dialog.draft.pending and scene_state(app) == before


def test_atomic_write_failure_keeps_file_and_editable_draft(desktop, monkeypatch):
    import simworld.editor.source_drafts as source_drafts
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    text = type_comment(dialog)
    before = snapshot(app)
    monkeypatch.setattr(source_drafts.os, 'replace', lambda *args: (_ for _ in ()).throw(OSError('atomic replacement failed')))
    assert not dialog.save() and 'atomic replacement failed' in dialog.action_error.text()
    assert dialog.editor.toPlainText() == text and dialog.draft.pending and not dialog.editor.isReadOnly()
    assert snapshot(app) == before


def test_quit_save_source_failure_preserves_application_and_valid_save_can_complete(desktop, monkeypatch):
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    dialog.editor.setPlainText(SOURCE + '\ndef broken(:\n')
    before = snapshot(app)
    monkeypatch.setattr(app, 'ask_source_quit', lambda drafts: 'save')
    assert not app.document_action('quit') and not app._closed
    assert dialog.draft.pending and 'SyntaxError' in dialog.action_error.text() and snapshot(app) == before
    valid = SOURCE + '\n# saved explicitly at quit\n'
    dialog.editor.setPlainText(valid)
    assert app.document_action('quit') and app._closed
    assert app._buffer_source.read_bytes() == valid.encode() and not dialog.draft.pending


def test_quit_save_keeps_newer_buffer_text_created_during_atomic_replacement(desktop, monkeypatch):
    import simworld.editor.source_drafts as source_drafts
    app = desktop
    dialog = app.open_source_draft('buffer_a')
    captured = type_comment(dialog, '# captured save')
    newer = captured + '\n# newer unsaved edit\n'
    replace = source_drafts.os.replace

    def edit_during_replace(source, target):
        replace(source, target)
        dialog.draft.text = newer

    monkeypatch.setattr(source_drafts.os, 'replace', edit_during_replace)
    monkeypatch.setattr(app, 'ask_source_quit', lambda drafts: 'save')
    assert not app.document_action('quit') and not app._closed
    assert app._buffer_source.read_bytes() == captured.encode()
    assert dialog.draft.pending and dialog.draft.text == newer and dialog.editor.toPlainText() == newer
    assert app.source_drafts.get(dialog.draft.key) is dialog.draft


def test_quit_source_batch_preserves_explicitly_saved_files_if_later_source_fails(desktop, monkeypatch):
    app = desktop
    first = app.open_source_draft('buffer_a')
    captured = type_comment(first, '# authorized first save')
    second = app.open_source_draft('buffer_b')
    original_second = app._other_source.read_bytes()
    second.editor.setPlainText(second.draft.text + '\ndef broken(:\n')
    monkeypatch.setattr(app, 'ask_source_quit', lambda drafts: 'save')
    assert not app.document_action('quit') and not app._closed
    assert app._buffer_source.read_bytes() == captured.encode() and not first.draft.pending
    assert app._other_source.read_bytes() == original_second and second.draft.pending
    assert 'SyntaxError' in second.action_error.text()
