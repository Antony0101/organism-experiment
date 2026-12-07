"""EV2-094: reuse, replacement and final disposal share one model owner."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import weakref

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtWidgets import QApplication

from simworld import Position, World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.gui_qt import DesktopApp, ROLES
from simworld.editor.project import ProjectManager
from tests.test_desktop_shutdown import flush_disposal


@pytest.fixture
def desktop(tmp_path):
    app = DesktopApp(EditorSession(World(12, 10, seed=94)),
                     settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.main.show()
    for role in ROLES[1:]:
        app.open_window(role)
    app.qt.processEvents()
    yield app
    app.shutdown()


def test_thirty_reopen_raise_minimize_restore_cycles_keep_one_callback(desktop, monkeypatch):
    app, session = desktop, desktop.session
    windows = dict(app.windows)
    listeners = tuple(map(tuple, (session._listeners, app.controller._listeners)))
    actions = dict(app.qt_actions)
    advances = []
    monkeypatch.setattr(session, 'advance', lambda seconds: advances.append(seconds))
    before = world_fingerprint(session.world)
    for cycle in range(30):
        for role in ROLES[1:]:
            window = app.windows[role]
            assert window.close() and not window.isVisible()
            assert app.open_window(role) is windows[role]
            window.showMinimized()
            app.qt.processEvents()
            assert window.isMinimized()
            window.showNormal()
            window.raise_()
            app.qt.processEvents()
            assert window.isVisible() and not window.isMinimized()
        app.timer.timeout.emit()
        assert len(advances) == cycle + 1
        assert tuple(map(tuple, (session._listeners, app.controller._listeners))) == listeners
        assert app.qt_actions == actions
        timers = [timer for window in app.windows.values() for timer in window.findChildren(QTimer)]
        assert timers == [app.timer] and not app.timer.isActive()
        assert world_fingerprint(session.world) == before
    assert all(window.desktop.session is session for window in windows.values())


def test_cancel_close_and_exit_preserve_pending_text_then_replacement_rejects_old_binding(
        desktop, monkeypatch, tmp_path):
    app, session = desktop, desktop.session
    entity = app.call(session.create_entity, position=(1, 2))
    entities = app.windows['Entities']
    row = entities.form.rows[f'entity.{entity}.Position.x']
    row.input.setText('8.25')
    before, token = world_fingerprint(session.world), session.history.token
    monkeypatch.setattr(app, 'ask_drafts', lambda drafts: 'cancel')
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'discard')
    assert not entities.close() and entities.isVisible()
    assert not app.main.close() and not app._closed
    assert row.pending and row.input.text() == '8.25'
    assert (world_fingerprint(session.world), session.history.token) == (before, token)
    project = ProjectManager.create(tmp_path / 'replacement')
    listeners = tuple(map(tuple, (session._listeners, app.controller._listeners)))
    for index in range(8):
        app.controller.perform(session.open_project, project.root)
        app.qt.processEvents()
        current = world_fingerprint(session.world)
        assert row.pending and row.stale and row.input.text() == '8.25'
        row.commit(force=True)
        assert world_fingerprint(session.world) == current and not session.world.entities()
        assert tuple(map(tuple, (session._listeners, app.controller._listeners))) == listeners
        assert all(window.desktop.session is session for window in app.windows.values())
    # Restore a recorded disconnected-display position; no real second display
    # is claimed by this deterministic geometry check.
    entities.move(100000, 100000)
    app.save_window(entities)
    entities.hide()
    app.restore_window(entities)
    app.open_window('Entities')
    app.qt.processEvents()
    assert any(entities.frameGeometry().intersects(screen.availableGeometry()) for screen in app.qt.screens())
    assert row.pending and row.input.text() == '8.25'


def test_pending_drafts_and_queued_appearance_callbacks_do_not_retain_closed_app(tmp_path):
    qt = QApplication.instance() or QApplication([])
    flush_disposal(qt)
    baseline = len(qt.topLevelWidgets())

    def run():
        app = DesktopApp(EditorSession(World(6, 5)),
                         settings=QSettings(str(tmp_path / 'queued.ini'), QSettings.Format.IniFormat))
        app.main.show()
        entity = app.call(app.session.create_entity)
        window = app.open_window('Entities')
        row = window.form.rows[f'entity.{entity}.Position.x']
        row.input.setText('9')
        row.input.setFocus()
        qt.processEvents()
        # Enqueue context-bound relayout/focus work, then dispose before dispatch.
        app.appearance.apply('high_contrast', 18)
        app.timer.start()
        app.shutdown()
        assert not app.session._listeners and not app.controller._listeners
        return weakref.ref(app), weakref.ref(window), weakref.ref(row)

    for _ in range(4):
        refs = run()
        flush_disposal(qt)
        flush_disposal(qt)
        assert all(ref() is None for ref in refs)
        assert len(qt.topLevelWidgets()) == baseline
