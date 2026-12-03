"""Welcome choices route through one document policy; recents are preferences."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QDialog

from simworld import World
from simworld.editor import EditorSession, world_fingerprint, store_order
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_workspace import WelcomeDialog
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import RecentFiles


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    app = DesktopApp(EditorSession(World(12, 10, seed=7)),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app.recent_projects = RecentFiles(tmp_path / "recent-projects.json")
    monkeypatch.setattr(app, 'choose_new_world', lambda: {'width': 12, 'height': 10, 'seed': 7, 'example': False})
    yield app
    app.shutdown()


@pytest.mark.parametrize("attribute, operation", [("create_button", "new_world"),
                                                   ("open_button", "open_project"),
                                                   ("example_button", "example")])
def test_choices_use_shared_document_workflow(desktop, monkeypatch, attribute, operation):
    calls = []
    def route(op, path=None, **options):
        calls.append((op, path, options))
        return True
    monkeypatch.setattr(desktop, "document_action", route)
    dialog = WelcomeDialog(desktop)
    dialog.show()
    getattr(dialog, attribute).click()
    assert calls == [(operation, None, {"_from_welcome": True})]
    assert dialog.result() == QDialog.DialogCode.Accepted and not dialog.isVisible()


def test_canceled_choice_stays_open_with_readable_feedback(desktop, monkeypatch):
    monkeypatch.setattr(desktop, "document_action", lambda *args, **kwargs: False)
    dialog = WelcomeDialog(desktop)
    dialog.show()
    dialog.create_button.click()
    assert dialog.isVisible() and "canceled" in dialog.message.text()
    desktop.last_error = "The selected project metadata is invalid."
    dialog.open_button.click()
    assert dialog.isVisible() and dialog.message.text() == desktop.last_error
    dialog.reject()


def test_existing_recent_opens_exact_folder_and_refresh_preserves_selection(desktop, tmp_path, monkeypatch):
    first = ProjectManager.create(tmp_path / "first")
    second = ProjectManager.create(tmp_path / "second")
    desktop.recent_projects.add(first.root)
    desktop.recent_projects.add(second.root)
    calls = []
    monkeypatch.setattr(desktop, "document_action", lambda *args, **kwargs: calls.append((args, kwargs)) or True)
    dialog = WelcomeDialog(desktop)
    dialog.recent_tree.setCurrentItem(dialog.recent_tree.topLevelItem(1))
    dialog.refresh()
    assert dialog.selected_path() == str(first.root)
    assert dialog.open_recent_button.isEnabled() and not dialog.locate_button.isEnabled()
    dialog.open_recent_button.click()
    assert calls == [(("open_project", str(first.root)), {"_from_welcome": True})]


def test_missing_recent_locate_cancel_and_remove_preserve_scene_history_and_drafts(desktop, tmp_path, monkeypatch):
    session = desktop.session
    entity = desktop.call(session.create_entity)
    window = desktop.open_window("Entities")
    row = window.form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("8.75")
    before = (session.world, world_fingerprint(session.world), store_order(session.world),
              session.history.token, session.document_id, session.scene_path, tuple(session.selection), session.dirty)
    missing = tmp_path / "moved-project"
    desktop.recent_projects.add(missing)
    monkeypatch.setattr(desktop, "choose_project", lambda: "", raising=False)
    monkeypatch.setattr(desktop, "document_action", lambda *args, **kwargs: pytest.fail("Missing projects cannot be opened"))
    dialog = WelcomeDialog(desktop)
    assert not dialog.open_recent_button.isEnabled() and dialog.locate_button.isEnabled()
    assert "missing" in dialog.message.text() and "moved" in dialog.message.text()
    assert not dialog.open_recent()
    dialog.locate_button.click()
    assert "kept" in dialog.message.text() and desktop.recent_projects.paths == [str(missing)]
    dialog.remove_button.click()
    assert desktop.recent_projects.paths == [] and not missing.exists()
    assert before == (session.world, world_fingerprint(session.world), store_order(session.world),
                      session.history.token, session.document_id, session.scene_path, tuple(session.selection), session.dirty)
    assert row.pending and row.input.text() == "8.75"
    assert "Project files" in dialog.message.text()


def test_locate_rejects_wrong_folder_and_keeps_entry_after_failed_open(desktop, tmp_path, monkeypatch):
    missing = tmp_path / "missing"
    desktop.recent_projects.add(missing)
    monkeypatch.setattr(desktop, "choose_project", lambda: str(tmp_path), raising=False)
    calls = []
    monkeypatch.setattr(desktop, "document_action", lambda *args, **kwargs: calls.append(args) or False)
    dialog = WelcomeDialog(desktop)
    assert not dialog.locate_recent() and "no project.json" in dialog.message.text()
    assert calls == []
    found = ProjectManager.create(tmp_path / "found")
    monkeypatch.setattr(desktop, "choose_project", lambda: str(found.root), raising=False)
    assert not dialog.locate_recent()
    assert calls == [("open_project", str(found.root))]
    assert desktop.recent_projects.paths == [str(missing)]


def test_successful_locate_replaces_only_old_preference(desktop, tmp_path, monkeypatch):
    missing = tmp_path / "old-location"
    found = ProjectManager.create(tmp_path / "new-location")
    desktop.recent_projects.add(missing)
    monkeypatch.setattr(desktop, "choose_project", lambda: str(found.root), raising=False)
    def route(operation, path=None, **kwargs):
        assert operation == "open_project" and kwargs == {"_from_welcome": True}
        desktop.recent_projects.add(path)
        return True
    monkeypatch.setattr(desktop, "document_action", route)
    dialog = WelcomeDialog(desktop)
    dialog.show()
    assert dialog.locate_recent()
    assert desktop.recent_projects.paths == [str(found.root)]
    assert (found.root / "project.json").is_file() and not missing.exists()
    assert not dialog.isVisible()


def test_keep_working_does_not_route_or_replace_document(desktop, monkeypatch):
    before = desktop.session.world, desktop.session.document_id, desktop.session.history.token
    monkeypatch.setattr(desktop, "document_action", lambda *args, **kwargs: pytest.fail("Keep working cannot replace a scene"))
    dialog = WelcomeDialog(desktop)
    dialog.show()
    dialog.keep_button.click()
    assert dialog.result() == QDialog.DialogCode.Rejected and not dialog.isVisible()
    assert before == (desktop.session.world, desktop.session.document_id, desktop.session.history.token)


@pytest.mark.parametrize('operation', ['new_world', 'example', 'open_project'])
def test_real_welcome_routes_adopt_one_shared_document(desktop, tmp_path, operation):
    old = desktop.session.world
    project = ProjectManager.create(tmp_path / 'project') if operation == 'open_project' else None
    assert desktop.document_action(operation, str(project.root) if project else None)
    s = desktop.session
    assert s.world is not old and s.mode == 'edit'
    if operation == 'example':
        assert s.world.count('Brain') == 12 and s.project is None
        before = world_fingerprint(s.world)
        desktop.call(s.step_once)
        assert world_fingerprint(s.world) != before
        desktop.call(s.stop)
        assert world_fingerprint(s.world) == before
    if project:
        assert s.project.root == project.root and desktop.recent_projects.paths[0] == str(project.root)


def test_welcome_modal_button_can_enter_guarded_new_workflow(desktop):
    old = desktop.session.world
    with desktop.modal_operation():
        desktop.welcome_dialog = WelcomeDialog(desktop)
        desktop.welcome_dialog.setModal(True)
        desktop.welcome_dialog.show()
        desktop.qt.processEvents()
        desktop.welcome_dialog.create_button.click()
        assert not desktop.welcome_dialog.isVisible(), desktop.welcome_dialog.message.text()
    assert desktop.session.world is not old


def test_new_world_uses_validated_spec_and_cancel_keeps_drafts(desktop, monkeypatch):
    s = desktop.session
    e = desktop.call(s.create_entity)
    row = desktop.open_window('Entities').form.rows[f'entity.{e}.Position.x']
    row.input.setText('8')
    before = s.world, s.history.token, tuple(s.selection), s.document_id
    monkeypatch.setattr(desktop, 'ask_unsaved', lambda: 'discard')
    monkeypatch.setattr(desktop, 'ask_drafts', lambda drafts: 'discard')
    monkeypatch.setattr(desktop, 'choose_new_world', lambda: None)
    assert not desktop.document_action('new_world')
    assert before == (s.world, s.history.token, tuple(s.selection), s.document_id)
    assert row.pending and row.input.text() == '8'
    monkeypatch.setattr(desktop, 'choose_new_world', lambda: {'width': 7, 'height': 5, 'seed': 12, 'example': True})
    assert desktop.document_action('new_world')
    assert (s.world.width, s.world.height, s.world.settings.seed) == (7, 5, 12)
    assert s.world.count('Brain') == 12 and s.project is None
