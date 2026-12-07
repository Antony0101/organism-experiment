"""The custom-system dialog previews source and creates only a selected file."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from simworld import World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.errors import ValidationError
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_system_template import SystemTemplateDialog
from simworld.editor.project import ProjectManager


@pytest.fixture
def desktop(tmp_path):
    project = ProjectManager.create(tmp_path / 'project')
    session = EditorSession(World(12, 10, seed=84), project=project)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.main.show()
    app.open_window('Systems')
    app.qt.processEvents()
    yield app
    app.shutdown()


def state(app):
    session, history = app.session, app.session.history
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), history.token,
            history.revision, tuple(map(id, history._undo)),
            tuple(map(id, history._redo)), history._sealed,
            session.dirty, session._clean_token, session._misc_dirty,
            tuple(session.world._systems), tuple(session.world.modules))


def type_name(dialog, name):
    dialog.show()
    dialog.name_input.setFocus()
    dialog.name_input.selectAll()
    QTest.keyClick(dialog.name_input, Qt.Key.Key_Backspace)
    QTest.keyClicks(dialog.name_input, name)
    dialog.desktop.qt.processEvents()


def test_preview_typing_is_detached_and_uses_public_api(desktop):
    app = desktop
    app.session.history._sealed = False
    before = state(app)
    files = tuple(app.session.project.plugin_files())
    dialog = SystemTemplateDialog(app)
    type_name(dialog, 'typed_system')
    assert dialog.source_preview.isReadOnly()
    assert dialog.plan.name == 'typed_system'
    assert str(dialog.plan.path) in dialog.path_label.text()
    assert dialog.source_preview.toPlainText() == dialog.plan.source
    assert 'from simworld import system' in dialog.plan.source
    compile(dialog.plan.source, str(dialog.plan.path), 'exec')
    assert state(app) == before and tuple(app.session.project.plugin_files()) == files
    assert 'typed_system' not in app.session.world._systems
    assert 'plugin:typed_system' not in app.session.world.modules
    dialog.reject()


def test_stage_choice_replaces_reviewed_preview_without_publishing(desktop):
    dialog = SystemTemplateDialog(desktop)
    first = dialog.plan
    dialog.stage_input.setCurrentText('late')
    assert dialog.plan is not first and dialog.plan.stage == 'late'
    assert dialog.source_preview.toPlainText() == dialog.plan.source
    assert "'late'" in dialog.plan.source or '"late"' in dialog.plan.source
    assert not dialog.plan.path.exists()
    dialog.reject()


@pytest.mark.parametrize('cancel', ['button', 'escape', 'close'])
def test_cancel_creates_no_file_or_registration(desktop, cancel):
    before = state(desktop)
    dialog = SystemTemplateDialog(desktop)
    path = dialog.plan.path
    dialog.show()
    if cancel == 'button':
        QTest.mouseClick(dialog.cancel_button, Qt.MouseButton.LeftButton)
    elif cancel == 'escape':
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
    else:
        dialog.close()
    assert dialog.result() == QDialog.DialogCode.Rejected
    assert not path.exists() and dialog.created_plan is None
    assert state(desktop) == before


def test_create_publishes_exact_reviewed_file_without_world_or_history_edit(desktop):
    app = desktop
    before = state(app)
    dialog = SystemTemplateDialog(app)
    type_name(dialog, 'created_system')
    reviewed = dialog.plan
    QTest.mouseClick(dialog.create_button, Qt.MouseButton.LeftButton)
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.created_plan is reviewed
    assert dialog.created_path == reviewed.path and dialog.created_plugin == reviewed.plugin
    assert reviewed.path.read_text() == reviewed.source
    assert state(app) == before
    assert dialog.create() and reviewed.path.read_text() == reviewed.source


@pytest.mark.parametrize('name', ['bad-name', 'class', '_hidden', '../escape', ''])
def test_invalid_name_remains_visible_and_creates_nothing(desktop, name):
    dialog = SystemTemplateDialog(desktop)
    type_name(dialog, name)
    assert not dialog.create_button.isEnabled()
    assert not dialog.create() and dialog.name_input.text() == name
    assert dialog.error_label.text() and not desktop.session.project.plugin_files()
    assert dialog.created_plan is None
    dialog.reject()


def test_file_created_after_preview_rejects_without_overwriting_or_retargeting(desktop):
    dialog = SystemTemplateDialog(desktop)
    type_name(dialog, 'raced_system')
    reviewed = dialog.plan
    reviewed.path.write_text('# external owner\n')
    before = state(desktop)
    assert not dialog.create()
    assert dialog.plan is reviewed and dialog.name_input.text() == 'raced_system'
    assert reviewed.path.read_text() == '# external owner\n'
    assert dialog.source_preview.toPlainText() == reviewed.source
    assert dialog.error_label.text() and state(desktop) == before
    dialog.reject()


def test_publish_failure_keeps_dialog_input_and_scene_unchanged(desktop, monkeypatch):
    dialog = SystemTemplateDialog(desktop)
    type_name(dialog, 'write_failure')
    reviewed = dialog.plan
    before = state(desktop)
    def fail(*args):
        raise ValidationError('test write failure')
    monkeypatch.setattr(type(reviewed), 'publish', fail)
    assert not dialog.create()
    assert dialog.name_input.text() == 'write_failure'
    assert dialog.source_preview.toPlainText() == reviewed.source
    assert 'test write failure' in dialog.error_label.text()
    assert not reviewed.path.exists() and state(desktop) == before
    dialog.reject()


@pytest.mark.parametrize('change', ['document', 'project', 'preview', 'busy'])
def test_create_rechecks_opening_document_project_mode_and_busy(desktop, tmp_path, change):
    app = desktop
    dialog = SystemTemplateDialog(app)
    reviewed = dialog.plan
    if change == 'document':
        app.session.document_id = 'replacement-document'
    elif change == 'project':
        app.session.project = ProjectManager.create(tmp_path / 'other-project')
    elif change == 'preview':
        app.session.play()
    else:
        app.controller._busy = True
    before = state(app)
    try:
        assert not dialog.create()
        assert dialog.plan is reviewed and not reviewed.path.exists()
        assert dialog.error_label.text() and state(app) == before
    finally:
        app.controller._busy = False
        dialog.reject()


def test_missing_project_has_no_valid_candidate(desktop):
    desktop.session.project = None
    dialog = SystemTemplateDialog(desktop)
    assert dialog.plan is None and not dialog.create_button.isEnabled()
    assert not dialog.create() and 'project' in dialog.error_label.text().lower()
    dialog.reject()


def test_systems_create_opens_unloaded_editable_buffer_without_activation(desktop):
    app = desktop
    before = state(app)
    errors = []
    def create_in_modal():
        try:
            dialog = QApplication.activeModalWidget()
            assert isinstance(dialog, SystemTemplateDialog)
            type_name(dialog, 'from_systems')
            QTest.mouseClick(dialog.create_button, Qt.MouseButton.LeftButton)
        except Exception as error:
            errors.append(error)
            modal = QApplication.activeModalWidget()
            if modal is not None:
                modal.reject()
    QTimer.singleShot(0, create_in_modal)
    QTest.mouseClick(app.windows['Systems'].create_system_button, Qt.MouseButton.LeftButton)
    assert not errors
    drafts = app.source_drafts.values()
    assert len(drafts) == 1
    draft = drafts[0]
    assert draft.plugin == 'plugin:from_systems' and not draft.pending
    dialog = app.source_dialogs[draft.key]
    assert dialog.isVisible() and not dialog.editor.isReadOnly()
    assert draft.path.read_text() == dialog.editor.toPlainText()
    assert draft.status(app.session).applied_digest is None
    assert 'from_systems' not in app.session.world._systems
    assert state(app) == before


def test_created_unloaded_buffer_external_editor_uses_its_published_authority(desktop, monkeypatch):
    app = desktop
    template = SystemTemplateDialog(app)
    assert template.create()
    draft = app.source_drafts.open_created(app.session, template.created_plan)
    app.show_source_buffer(draft)
    dialog = app.source_dialogs[draft.key]
    opened = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', lambda url: opened.append(url.toLocalFile()) or True)
    before = state(app)
    assert dialog.external_button.isEnabled() and draft.plugin not in app.session.world.modules
    QTest.mouseClick(dialog.external_button, Qt.MouseButton.LeftButton)
    assert opened == [str(draft.path)] and not dialog.action_error.text()
    assert not draft.pending and state(app) == before
