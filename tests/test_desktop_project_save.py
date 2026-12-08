"""Project commands share desktop decisions while preserving scene workflows."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import json
from pathlib import Path

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QDialog, QMessageBox

from simworld import Position, World
from simworld.editor import EditorSession
from simworld.editor import save_transaction as tx
from simworld.editor.editor_actions import ACTION_CATALOG, action_state
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_project_save import ProjectDestinationDialog, ProjectSettingsDialog
from simworld.editor.gui_workspace import WelcomeDialog
from simworld.editor.scenes import RecentFiles, save_scene
from tests.test_document_preparation import document_state, assert_document_unchanged


@pytest.fixture
def desktop(tmp_path):
    session = EditorSession(World(8, 6, seed=7), recent=RecentFiles(tmp_path / 'recent.json'))
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'settings.ini'), QSettings.Format.IniFormat),
                     recovery_root=tmp_path / 'recovery')
    app.recent_projects = RecentFiles(tmp_path / 'recent-projects.json')
    yield app
    app.shutdown()


def test_scene_and_project_commands_are_both_discoverable(desktop):
    actions = {spec.id for spec in ACTION_CATALOG}
    assert {'new', 'save', 'save_as', 'save_all', 'new_project', 'save_project',
            'save_project_as', 'project_settings'} <= actions
    menu = next(action.menu() for action in desktop.main.menuBar().actions() if action.text() == 'File')
    for key in ('save', 'save_as', 'save_all', 'new_project', 'save_project', 'save_project_as', 'project_settings'):
        assert desktop.qt_actions[key] in menu.actions()
    assert not desktop.qt_actions['project_settings'].isEnabled()


@pytest.mark.parametrize('operation', ['new_project', 'save_project', 'save_project_as'])
def test_cancel_destination_keeps_document_and_pending_fields(desktop, monkeypatch, operation):
    entity = desktop.call(desktop.session.create_entity)
    row = desktop.open_window('Entities').form.rows[f'entity.{entity}.Position.x']
    row.input.setText('4.5')
    before = document_state(desktop.session)
    monkeypatch.setattr(desktop, 'choose_project_destination', lambda **kwargs: None)
    monkeypatch.setattr(desktop, 'ask_drafts', lambda *args: pytest.fail('Cancel must precede draft resolution'))
    assert not desktop.document_action(operation)
    assert_document_unchanged(desktop.session, before)
    assert row.pending and row.input.text() == '4.5' and desktop._modal_depth == 0


def test_save_project_from_standalone_applies_drafts_then_updates_same_project(desktop, monkeypatch, tmp_path):
    s = desktop.session
    entity = desktop.call(s.create_entity)
    row = desktop.open_window('Entities').form.rows[f'entity.{entity}.Position.x']
    row.input.setText('4.5')
    root = tmp_path / 'project'
    monkeypatch.setattr(desktop, 'choose_project_destination', lambda **kwargs: {'folder': root, 'name': 'Habitat'})
    monkeypatch.setattr(desktop, 'ask_drafts', lambda drafts: 'apply')
    world, timer = s.world, desktop.timer
    assert desktop.document_action('save_project'), desktop.last_error
    assert s.world is world and desktop.timer is timer and s.world.tick == 0
    assert not s.dirty and s.project.name == 'Habitat' and s.world.get(entity, Position).x == 4.5
    assert desktop.recent_projects.paths == [str(root)]
    assert desktop.qt_actions['project_settings'].isEnabled()
    row.input.setText('2')
    s.world.define_prefab('marker', {'Position': {}})
    assert desktop.document_action('save_project')
    assert s.world.get(entity, Position).x == 2 and (root / 'prefabs/marker.json').is_file()
    data = json.loads(s.scene_path.read_text())
    assert data['world']['components']['Position'][0][1]['x'] == 2


@pytest.mark.parametrize('operation', ['save_project_as', 'new_project'])
def test_failed_destination_write_keeps_discarded_drafts_and_document(desktop, monkeypatch, tmp_path, operation):
    entity = desktop.call(desktop.session.create_entity)
    row = desktop.open_window('Entities').form.rows[f'entity.{entity}.Position.x']
    row.input.setText('5')
    before = document_state(desktop.session)
    monkeypatch.setattr(desktop, 'choose_new_world', lambda: {'width': 4, 'height': 3, 'seed': 2})
    monkeypatch.setattr(desktop, 'ask_unsaved', lambda: 'discard')
    monkeypatch.setattr(desktop, 'ask_drafts', lambda drafts: 'discard')
    def fail(event, *args):
        if event == 'apply.0':
            raise OSError('injected project write failure')
    monkeypatch.setattr(tx, 'checkpoint', fail)
    assert not desktop.document_action(operation, tmp_path / 'new-project')
    assert 'injected' in desktop.last_error
    assert_document_unchanged(desktop.session, before)
    assert row.pending and row.input.text() == '5'
    assert not (tmp_path / 'new-project').exists()


def test_new_project_saves_old_scene_before_adopting_fresh_world(desktop, monkeypatch, tmp_path):
    old = desktop.session.world
    desktop.call(desktop.session.create_entity, name='Original')
    old_scene = tmp_path / 'old.scene.json'
    monkeypatch.setattr(desktop, 'choose_new_world', lambda: {'width': 4, 'height': 3, 'seed': 29})
    monkeypatch.setattr(desktop, 'ask_unsaved', lambda: 'save')
    monkeypatch.setattr(desktop, 'choose_scene', lambda **kwargs: str(old_scene))
    assert desktop.document_action('new_project', tmp_path / 'new-project'), desktop.last_error
    assert old_scene.is_file() and old.entity('Original')
    assert desktop.session.world is not old and desktop.session.world.width == 4
    assert desktop.session.world.entities() == [] and not desktop.session.dirty
    assert desktop.session.scene_path.is_file()


def test_existing_destination_rejection_precedes_draft_decisions(desktop, monkeypatch, tmp_path):
    desktop.call(desktop.session.create_entity)
    before = document_state(desktop.session)
    existing = tmp_path / 'existing'
    existing.mkdir()
    monkeypatch.setattr(desktop, 'ask_drafts', lambda *args: pytest.fail('No valid destination'))
    assert not desktop.document_action('save_project_as', existing)
    assert 'already exists' in desktop.last_error
    assert_document_unchanged(desktop.session, before)


def test_destination_dialog_validates_name_folder_and_cancel(desktop, tmp_path):
    dialog = ProjectDestinationDialog(desktop)
    dialog.name.clear()
    dialog.save_button.click()
    assert dialog.result() == QDialog.DialogCode.Rejected and 'name' in dialog.message.text()
    dialog.name.setText('Habitat')
    dialog.folder.setText(str(tmp_path))
    dialog.save_button.click()
    assert 'already exists' in dialog.message.text()
    dialog.folder.setText(str(tmp_path / 'my project'))
    dialog.save_button.click()
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.specification() == {'folder': tmp_path / 'my project', 'name': 'Habitat'}
    assert not (tmp_path / 'my project').exists(), 'Accepting a destination must not create files yet.'


def test_real_project_destination_dialog_can_cancel(desktop):
    QTimer.singleShot(0, lambda: desktop.qt.activeModalWidget().reject())
    assert desktop.choose_project_destination() is None


def test_project_settings_dialog_updates_name_and_startup_scene(desktop, tmp_path):
    desktop.call(desktop.session.save_project_as, tmp_path / 'project')
    p = desktop.session.project
    save_scene(World(3, 2), p.scene_path('other'))
    before = document_state(desktop.session)
    dialog = ProjectSettingsDialog(desktop)
    dialog.name.setText('Renamed')
    dialog.startup.setCurrentIndex(dialog.startup.findData('scenes/other.scene.json'))
    assert dialog.save()
    assert p.name == 'Renamed' and p.meta['main_scene'] == 'scenes/other.scene.json'
    assert desktop.session.world is before['world'] and desktop.session.scene_path == before['path']
    assert desktop.session.history.token == before['history']
    stale = ProjectSettingsDialog(desktop)
    desktop.call(desktop.session.new_scene)
    stale.name.setText('Wrong document')
    assert not stale.save() and 'project changed' in stale.message.text()


def test_welcome_new_project_uses_shared_workflow(desktop, monkeypatch, tmp_path):
    monkeypatch.setattr(desktop, 'choose_project_destination', lambda **kwargs: {'folder': tmp_path / 'project', 'name': 'Welcome'})
    monkeypatch.setattr(desktop, 'choose_new_world', lambda: {'width': 4, 'height': 3, 'seed': 2})
    with desktop.modal_operation():
        desktop.welcome_dialog = WelcomeDialog(desktop)
        desktop.welcome_dialog.setModal(True)
        desktop.welcome_dialog.show()
        desktop.qt.processEvents()
        desktop.welcome_dialog.project_button.click()
        assert not desktop.welcome_dialog.isVisible(), desktop.welcome_dialog.message.text()
    assert desktop.session.project.name == 'Welcome'
    assert desktop.session.scene_path.is_file()


@pytest.mark.parametrize('mode', ['play', 'paused'])
def test_project_authoring_is_unavailable_during_preview(desktop, tmp_path, mode):
    desktop.call(desktop.session.play)
    if mode == 'paused':
        desktop.call(desktop.session.pause)
    before = document_state(desktop.session)
    for operation in ('new_project', 'save_project', 'save_project_as', 'project_settings'):
        spec = next(item for item in ACTION_CATALOG if item.id == operation)
        assert not action_state(spec, desktop.session).enabled
        assert not desktop.document_action(operation, tmp_path / 'project')
        assert_document_unchanged(desktop.session, before)


def test_save_all_keeps_its_existing_scene_save_behavior(desktop, monkeypatch, tmp_path):
    desktop.call(desktop.session.create_entity)
    path = tmp_path / 'standalone.scene.json'
    monkeypatch.setattr(desktop, 'choose_scene', lambda **kwargs: str(path))
    assert desktop.document_action('save_all')
    assert path.is_file() and desktop.session.project is None and not desktop.session.dirty


def test_project_copy_reviews_unsaved_source_and_retains_original_buffer(desktop, monkeypatch, tmp_path):
    app, s = desktop, desktop.session
    app.call(s.save_project_as, tmp_path / 'original')
    original = s.project
    plugin = original.plugins_dir / 'buffer_copy.py'
    saved_text = 'def setup(world):\n    world.resources["buffer_copy"] = 1\n'
    plugin.write_text(saved_text)
    app.call(s.world.load_plugins, original.plugins_dir)
    draft = app.source_drafts.open(s, 'buffer_copy')
    draft.text = saved_text.replace('= 1', '= 2')
    app.source_drafts_changed()
    assert app.document_action('save_project')
    assert draft.pending and draft.status(s).editable and plugin.read_text() == saved_text
    before = document_state(s)
    monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Cancel)
    assert not app.document_action('save_project_as', tmp_path / 'copy')
    assert_document_unchanged(s, before)
    assert not (tmp_path / 'copy').exists()
    monkeypatch.setattr(QMessageBox, 'question', lambda *args, **kwargs: QMessageBox.StandardButton.Yes)
    assert app.document_action('save_project_as', tmp_path / 'copy'), app.last_error
    assert draft.pending and not draft.status(s).editable
    assert draft in app.source_drafts.values() and '= 2' in draft.text
    assert plugin.read_text() == saved_text
    assert (s.project.plugins_dir / plugin.name).read_text() == saved_text
    assert s.world.resources['buffer_copy'] == 1


def test_existing_empty_project_can_update_its_name_before_first_scene_save(desktop, tmp_path):
    desktop.call(desktop.session.new_project, tmp_path / 'empty')
    dialog = ProjectSettingsDialog(desktop)
    assert dialog.startup.currentData() == ''
    dialog.name.setText('Renamed empty project')
    assert dialog.save()
    assert desktop.session.project.name == 'Renamed empty project'
    assert desktop.session.project.main_scene_path() is None
    assert desktop.document_action('save_project')
    assert desktop.session.project.main_scene_path().is_file()
