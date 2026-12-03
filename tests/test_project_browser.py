"""Project navigation cannot silently replace or mutate authored work."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

from simworld import Position, World
from simworld.editor import EditorSession
from simworld.editor.project import ProjectManager
from simworld.editor.project_browser import project_entries
from simworld.editor.schema import ComponentSchema, SchemaStore
from tests.test_document_preparation import document_state, assert_document_unchanged


def project_files(tmp_path):
    session = EditorSession(World(5, 4))
    project = session.new_project(tmp_path / 'project', name='Browser project')
    session.save_scene(project.scene_path('first'))
    other = World(6, 5, seed=7)
    other.resources['browser_source'] = 'second'
    other.spawn(Position(3, 2), name='second entity')
    project.save_scene(other, 'second', session.schemas)
    project.save_prefab('agent', {'Position': {'x': 1, 'y': 1}})
    (project.schemas_dir / 'BrowserData.json').write_text(ComponentSchema('BrowserData').to_json())
    marker = tmp_path / 'executed.txt'
    (project.plugins_dir / 'browser_plugin.py').write_text(
        f'from pathlib import Path\nPath({str(marker)!r}).write_text("executed")\n')
    return session, project, marker


def test_file_index_groups_supported_files_without_executing_or_reading_definitions(tmp_path):
    session, project, marker = project_files(tmp_path)
    (project.plugins_dir / '_private.py').write_text('raise AssertionError("private source")')
    (project.scenes_dir / 'first.scene.layers.npz').write_bytes(b'not a document')
    entries = project_entries(project)
    assert [entry.kind for entry in entries] == ['scene', 'scene', 'prefab', 'schema', 'plugin']
    assert len({entry.key for entry in entries}) == 5
    assert all(entry.path.is_absolute() and entry.status == 'Available' for entry in entries)
    assert [entry.relative_path for entry in entries if entry.can_open] == [
        'scenes/first.scene.json', 'scenes/second.scene.json']
    assert not marker.exists()


def test_file_index_reports_escaping_and_broken_links_without_opening_them(tmp_path):
    project = ProjectManager.create(tmp_path / 'project')
    outside = tmp_path / 'outside.scene.json'
    outside.write_text('{}')
    (project.scenes_dir / 'escape.scene.json').symlink_to(outside)
    (project.scenes_dir / 'broken.scene.json').symlink_to(tmp_path / 'absent')
    entries = project_entries(project)
    assert len(entries) == 2 and not any(entry.can_open for entry in entries)
    assert any('outside' in entry.status for entry in entries)
    assert any('Missing' in entry.status for entry in entries)


@pytest.fixture
def desktop(tmp_path, clean_components):
    pytest.importorskip('PySide6')
    from PySide6.QtCore import QSettings
    from simworld.editor.gui_qt import DesktopApp
    session, project, marker = project_files(tmp_path)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.open_project_browser()
    yield app, project, marker
    app.shutdown()


def select(browser, relative_path):
    for index in range(browser.tree.topLevelItemCount()):
        row = browser.tree.topLevelItem(index)
        if row.text(2) == relative_path:
            browser.tree.setCurrentItem(row)
            return browser.current_entry()
    pytest.fail(f'Browser has no {relative_path}')


def draft_position(app):
    entity = app.call(app.session.create_entity, position=(1, 1))
    row = app.open_window('Entities').form.rows[f'entity.{entity}.Position.x']
    row.input.setText('4.5')
    return entity, row


def test_refresh_preserves_selected_file_history_world_and_uncommitted_text(desktop):
    app, project, marker = desktop
    browser = app.project_browser
    entity, row = draft_position(app)
    selected = select(browser, 'plugins/browser_plugin.py')
    before = document_state(app.session)
    browser.refresh()
    assert browser.current_entry().key == selected.key
    assert row.pending and row.input.text() == '4.5'
    assert_document_unchanged(app.session, before)
    assert not marker.exists() and not browser.open_button.isEnabled()
    assert str(selected.path) in browser.details.toPlainText()
    assert 'does not execute' in browser.details.toPlainText()


def test_browser_open_uses_global_cancel_then_shared_scene_adoption(desktop, monkeypatch):
    app, project, marker = desktop
    browser = app.project_browser
    entity, row = draft_position(app)
    for role in ('Components', 'Systems', 'World'):
        app.open_window(role)
    select(browser, 'scenes/second.scene.json')
    before = document_state(app.session)
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'cancel')
    assert not browser.open_selected()
    assert_document_unchanged(app.session, before)
    assert row.pending and 'canceled' in browser.message.text()
    assert not marker.exists()
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'discard')
    monkeypatch.setattr(app, 'ask_drafts', lambda drafts: 'discard')
    assert browser.open_selected(), app.last_error
    assert app.session.world is not before['world'] and app.session.world.width == 6
    assert app.session.world.resources['browser_source'] == 'second'
    assert app.session.scene_path == project.scene_path('second')
    assert app.session.project.root == project.root and not app.session.dirty
    assert marker.exists() and not app.pending_drafts()
    for role, window in app.windows.items():
        assert role in window.windowTitle() and 'second' in window.windowTitle()
        assert 'Browser project' in window.windowTitle()
    assert browser.current_entry().relative_path == 'scenes/second.scene.json'


def test_browser_save_before_open_applies_draft_to_original_scene(desktop, monkeypatch):
    app, project, marker = desktop
    entity, row = draft_position(app)
    original_path = app.session.scene_path
    select(app.project_browser, 'scenes/second.scene.json')
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'save')
    monkeypatch.setattr(app, 'ask_drafts', lambda drafts: 'apply')
    assert app.project_browser.open_selected(), app.last_error
    saved, metadata = project.load_scene(original_path, SchemaStore())
    assert saved.get(entity, Position).x == 4.5
    assert app.session.scene_path == project.scene_path('second')


@pytest.mark.parametrize('refresh', [False, True])
def test_deleted_selected_file_has_useful_diagnostic_and_preserves_work(desktop, refresh):
    app, project, marker = desktop
    browser = app.project_browser
    entity, row = draft_position(app)
    selected = select(browser, 'scenes/second.scene.json')
    before = document_state(app.session)
    selected.path.unlink()
    if refresh:
        browser.refresh()
        assert browser.current_entry().key == selected.key
        assert 'Missing' in browser.current_entry().status
        assert not browser.open_button.isEnabled()
        assert 'Missing' in browser.details.toPlainText()
    assert not browser.open_selected()
    assert 'missing' in (browser.message.text() + browser.details.toPlainText()).lower()
    assert row.pending and row.input.text() == '4.5'
    assert_document_unchanged(app.session, before)
    assert not marker.exists()


def test_malformed_scene_validation_does_not_discard_pending_work(desktop, monkeypatch):
    app, project, marker = desktop
    entity, row = draft_position(app)
    selected = select(app.project_browser, 'scenes/second.scene.json')
    selected.path.write_text('{ invalid scene')
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'discard')
    monkeypatch.setattr(app, 'ask_drafts', lambda drafts: 'discard')
    before = document_state(app.session)
    assert not app.project_browser.open_selected()
    assert 'SceneError' in app.project_browser.message.text()
    assert row.pending and row.input.text() == '4.5'
    assert_document_unchanged(app.session, before)


def test_browser_reuses_one_window_and_tracks_new_project_or_standalone_source(desktop, tmp_path):
    app, project, marker = desktop
    browser = app.project_browser
    select(browser, 'prefabs/agent.json')
    before = document_state(app.session)
    browser.close()
    assert app.open_project_browser() is browser
    assert browser.current_entry().relative_path == 'prefabs/agent.json'
    assert_document_unchanged(app.session, before)
    second = app.call(app.session.new_project, tmp_path / 'other', name='Other project')
    assert str(second.root) in browser.identity.text() and 'Other project' in browser.identity.text()
    assert browser.tree.topLevelItemCount() == 0
    app.call(app.session.save_scene, tmp_path / 'standalone.scene.json')
    assert app.session.project is None and browser.tree.topLevelItemCount() == 0
    assert 'No project' in browser.identity.text() and 'Open a project' in browser.message.text()
    assert set(app.windows) == {'Simulation'}


@pytest.mark.parametrize('path', ['prefabs/agent.json', 'schemas/BrowserData.json', 'plugins/browser_plugin.py'])
def test_non_scene_entries_remain_inspection_only(desktop, monkeypatch, path):
    app, project, marker = desktop
    select(app.project_browser, path)
    before = document_state(app.session)
    monkeypatch.setattr(app, 'document_action', lambda *args, **kwargs: pytest.fail('Inspection cannot replace a document'))
    assert not app.project_browser.open_button.isEnabled()
    assert not app.project_browser.open_selected()
    assert_document_unchanged(app.session, before)
    assert not marker.exists()


def test_browser_project_picker_cancel_preserves_pending_work(desktop, monkeypatch):
    app, project, marker = desktop
    entity, row = draft_position(app)
    before = document_state(app.session)
    monkeypatch.setattr(app, 'choose_project', lambda: '')
    assert not app.project_browser.open_project()
    assert 'canceled' in app.project_browser.message.text()
    assert row.pending and row.input.text() == '4.5'
    assert_document_unchanged(app.session, before)
