"""Authored identity and manual-save receipts survive unrelated UI outcomes."""

from datetime import datetime, timedelta, timezone
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from simworld import World
from simworld.editor import EditorSession, SceneError
from simworld.editor.desktop import DesktopController
from simworld.editor.desktop_model import document_identity
from simworld.editor.recovery import AutosaveScheduler, RecoveryStore, capture_recovery


def test_identity_distinguishes_unsaved_standalone_and_project_sources(tmp_path):
    session = EditorSession(World(3, 2))
    initial = document_identity(session)
    assert initial["kind"] == "unsaved" and initial["scene_path"] is None
    assert initial["project_root"] is None and initial["last_successful_save"] is None
    assert not initial["dirty"]
    session.create_entity()
    assert document_identity(session)["dirty"]
    standalone = tmp_path / "standalone.scene.json"
    session.save_scene(standalone)
    identity = document_identity(session)
    assert identity["kind"] == "standalone" and identity["filename"] == standalone.name
    assert identity["scene_path"] == standalone and str(standalone) in identity["details"]
    assert not identity["dirty"]
    project = session.new_project(tmp_path / "project", name="Identity project")
    unsaved_project = document_identity(session)
    assert unsaved_project["kind"] == "unsaved"
    assert unsaved_project["project_name"] == "Identity project"
    assert unsaved_project["project_root"] == project.root
    project_path = project.scene_path("authored")
    session.save_scene(project_path)
    identity = document_identity(session)
    assert identity["kind"] == "project"
    assert identity["scene_path"] == project_path and identity["filename"] == project_path.name
    assert str(project.root) in identity["details"] and "Identity project" in identity["summary"]


def test_successful_manual_save_receipt_has_aware_utc_time_and_destination(tmp_path):
    session = EditorSession(World(3, 2))
    assert session.last_successful_save is None
    session.create_entity()
    before = datetime.now(timezone.utc)
    path = session.save_scene(tmp_path / "first.scene.json")
    after = datetime.now(timezone.utc)
    receipt = session.last_successful_save
    assert receipt["path"] == path
    assert receipt["saved_at"].utcoffset() == timedelta(0)
    assert before <= receipt["saved_at"] <= after
    assert document_identity(session)["last_successful_save"] == receipt
    second = session.save_scene(tmp_path / "second.scene.json")
    assert session.last_successful_save is not receipt
    assert session.last_successful_save["path"] == second


def test_failed_and_canceled_save_preserve_receipt_of_last_success(tmp_path, monkeypatch):
    from simworld.editor import scenes
    session = EditorSession(World(3, 2))
    good = session.save_scene(tmp_path / "good.scene.json")
    receipt = session.last_successful_save
    session.create_entity()
    def fail(*args, **kwargs):
        raise SceneError("injected save failure")
    monkeypatch.setattr(scenes, "save_scene", fail)
    with pytest.raises(SceneError):
        session.save_scene(tmp_path / "failed.scene.json")
    assert session.last_successful_save is receipt and session.scene_path == good and session.dirty
    identity = document_identity(session)
    assert identity["last_successful_save"] == receipt
    assert "good.scene.json" in identity["last_save"] and "failed" in identity["details"].lower()
    session.report_save("canceled", "Save canceled.")
    assert session.last_successful_save is receipt and session.scene_path == good and session.dirty


def test_autosave_does_not_create_or_replace_manual_save_receipt(tmp_path):
    session = EditorSession(World(3, 2))
    controller = DesktopController(session)
    scheduler = AutosaveScheduler(controller, RecoveryStore(tmp_path / "recovery"), debounce=0)
    try:
        controller.perform(session.create_entity)
        assert scheduler.poll() and session.last_successful_save is None
        controller.perform(session.save_scene, tmp_path / "manual.scene.json")
        receipt = session.last_successful_save
        controller.perform(session.create_entity)
        assert scheduler.poll()
        assert session.last_successful_save is receipt and session.dirty
        assert session.scene_path == receipt["path"]
    finally:
        scheduler.close()
        controller.close()


@pytest.mark.parametrize("replacement", ["new", "scene", "project", "recovery"])
def test_adopting_another_document_resets_session_save_receipt(tmp_path, replacement):
    session = EditorSession(World(3, 2))
    path = session.save_scene(tmp_path / "authored.scene.json")
    assert session.last_successful_save is not None
    if replacement == "new":
        session.new_scene(4, 3)
    elif replacement == "scene":
        session.open_scene(path)
    elif replacement == "project":
        project = session.new_project(tmp_path / "project")
        session.save_scene(project.scene_path("main"))
        assert session.last_successful_save is not None
        session.open_project(project.root)
    else:
        store = RecoveryStore(tmp_path / "recovery")
        identity = session.document_id
        store.write(capture_recovery(session))
        session.restore_recovery(store, identity)
    assert session.last_successful_save is None
    assert document_identity(session)["last_successful_save"] is None
    assert "No successful save" in document_identity(session)["last_save"]


def test_failed_open_keeps_previous_document_receipt(tmp_path):
    session = EditorSession(World(3, 2))
    good = session.save_scene(tmp_path / "good.scene.json")
    receipt = session.last_successful_save
    with pytest.raises(SceneError):
        session.open_scene(tmp_path / "missing.scene.json")
    assert session.last_successful_save is receipt and session.scene_path == good
    assert document_identity(session)["last_successful_save"] == receipt


def test_save_as_keeps_project_inside_and_detaches_only_after_outside_success(tmp_path, monkeypatch):
    from simworld.editor import scenes
    session = EditorSession(World(3, 2))
    project = session.new_project(tmp_path / "project", name="Identity project")
    first = session.save_scene(project.scene_path("first"))
    session.create_entity()
    inside = session.save_scene(project.scene_path("second"))
    assert session.project is project and document_identity(session)["kind"] == "project"
    assert session.scene_path == inside and first.exists()
    receipt = session.last_successful_save
    session.create_entity()
    outside = tmp_path / "outside.scene.json"
    with monkeypatch.context() as patch:
        def fail(*args, **kwargs):
            raise SceneError("outside save failed")
        patch.setattr(scenes, "save_scene", fail)
        with pytest.raises(SceneError):
            session.save_scene(outside)
    assert session.project is project and session.scene_path == inside
    assert session.last_successful_save is receipt and session.dirty

    session.save_scene(outside)

    identity = document_identity(session)
    assert session.project is None and identity["kind"] == "standalone"
    assert identity["project_name"] is None and identity["project_root"] is None
    assert identity["scene_path"] == outside and identity["last_successful_save"]["path"] == outside
    assert not session.dirty and project.root.exists() and inside.exists()


@pytest.fixture
def desktop(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings
    from simworld.editor.gui_qt import DesktopApp
    app = DesktopApp(EditorSession(World(4, 3)),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    yield app
    app.shutdown()


def test_each_native_window_shares_project_scene_dirty_and_full_source_details(desktop, tmp_path):
    app, session = desktop, desktop.session
    project = app.call(session.new_project, tmp_path / "project", name="Identity project")
    for role in ("Entities", "Components", "Systems", "World"):
        app.open_window(role)
    path = project.scene_path("authored")
    app.call(session.save_scene, path)
    app.call(session.create_entity)

    for role, window in app.windows.items():
        title = window.windowTitle()
        assert role in title and "Identity project" in title and "authored" in title and "*" in title
        details = window.statusBar().toolTip()
        assert str(project.root) in details and str(path) in details
        assert "Last saved" in details and "Unsaved changes" in details
    assert str(path) in app.status.toolTip()
    assert "Identity project" in app.status.text() and "authored.scene.json" in app.status.text()
    app.call(session.save_scene, tmp_path / "standalone.scene.json")
    for window in app.windows.values():
        assert "Identity project" not in window.windowTitle()
        assert "standalone" in window.windowTitle() and "*" not in window.windowTitle()


def test_canceled_native_save_as_keeps_last_success_visible(desktop, monkeypatch, tmp_path):
    app, session = desktop, desktop.session
    path = tmp_path / "last-success.scene.json"
    app.call(session.save_scene, path)
    receipt = session.last_successful_save
    app.call(session.create_entity)
    monkeypatch.setattr(app, "choose_scene", lambda **kwargs: "")

    assert not app.document_action("save_as")

    assert session.last_successful_save is receipt and session.dirty and session.scene_path == path
    assert "last-success.scene.json" in app.status.text() and "Save canceled" in app.status.text()


def test_long_source_identity_does_not_force_main_window_beyond_normal_width(desktop, tmp_path):
    app, session = desktop, desktop.session
    project = app.call(session.new_project, tmp_path / ("long-project-" + "p" * 100),
                       name="Project " + "long name " * 20)
    path = project.scene_path("scene-" + "s" * 180)
    app.call(session.save_scene, path)
    assert not app.last_error
    app.main.resize(1000, 760)
    app.main.show()
    app.qt.processEvents()

    assert app.status.wordWrap()
    assert app.main.minimumSizeHint().width() <= 1000
    assert app.main.width() <= 1000
    assert app.status.width() <= app.main.contentsRect().width()
    assert str(path) in app.status.toolTip() and str(project.root) in app.status.toolTip()


def test_recovery_catalog_retains_full_identity_beside_elided_columns(desktop, tmp_path):
    from simworld.editor.gui_recovery import RecoveryDialog
    app, session = desktop, desktop.session
    project = app.call(session.new_project, tmp_path / "project", name="Recovery identity")
    path = app.call(session.save_scene, project.scene_path("authored"))
    capture = capture_recovery(session)
    app.autosave.store.write(capture)
    dialog = RecoveryDialog(app)
    try:
        row = dialog.tree.topLevelItem(0)
        assert row is not None
        details = dialog.details.toPlainText()
        assert capture.manifest["document_id"] in details
        assert str(path) in details and str(project.root) in details
        assert row.toolTip(2) == str(path) and row.toolTip(3) == str(project.root)
        assert capture.manifest["captured_at"] in details
    finally:
        dialog.reject()

