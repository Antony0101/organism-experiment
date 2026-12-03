"""Interior workspace sizing/visibility never replaces authored scene state."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest

from simworld import World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    app = DesktopApp(EditorSession(World(12, 10, seed=7)),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    yield app
    app.shutdown()


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            tuple(session.selection), session.scene_path)


@pytest.mark.parametrize("role,count", [("Entities", 2), ("Components", 2), ("Systems", 4), ("World", 2)])
def test_each_workspace_has_independent_constrained_splitters(desktop, role, count):
    app = desktop
    app.call(app.session.create_entity)
    before = snapshot(app.session)
    window = app.open_window(role)
    assert window.isWindow() and window.parent() is None
    assert window is not app.main and window.centralWidget() is not app.viewport
    splitter = window.workspace_splitter
    assert splitter.orientation() == Qt.Orientation.Vertical
    assert not splitter.childrenCollapsible()
    assert splitter.count() == count == len(window.workspace_panels)
    assert len(window.workspace_actions) == count
    for panel in window.workspace_panels.values():
        assert panel.parentWidget() is splitter and panel.minimumHeight() > 0
    window.resize(900, 820)
    window.move(30, 45)
    app.qt.processEvents()
    splitter.setSizes([130] + [100] * (count - 1))
    app.qt.processEvents()
    assert all(size > 0 for size in splitter.sizes())
    window.resize(1050, 900)
    app.qt.processEvents()
    assert all(size > 0 for size in splitter.sizes())
    assert before == snapshot(app.session)


def test_hiding_focused_properties_keeps_draft_and_releases_input(desktop):
    app = desktop
    entity = app.call(app.session.create_entity)
    window = app.open_window("Entities")
    row = window.form.rows[f"entity.{entity}.Position.x"]
    window.activateWindow()
    row.input.setFocus()
    app.qt.processEvents()
    row.input.setText("9")
    before = snapshot(app.session)
    label = next(label for label, panel in window.workspace_panels.items() if panel is window.form)
    action = window.workspace_actions[label]
    action.trigger()
    app.qt.processEvents()
    assert not action.isChecked() and not window.form.isVisible()
    focus = app.qt.focusWidget()
    assert focus is not row.input and (focus is None or not window.form.isAncestorOf(focus))
    assert row.pending and row.input.text() == "9"
    assert app.drafts[row.key] is row

    app.main.show()
    app.main.activateWindow()
    app.viewport.setFocus()
    app.qt.processEvents()
    QTest.keyClick(app.viewport, Qt.Key.Key_B)
    QTest.keyClick(app.viewport, Qt.Key.Key_Q)
    assert app.session.tool == "select" and row.input.text() == "9"
    action.trigger()
    app.qt.processEvents()
    assert action.isChecked() and window.form.isVisible()
    assert window.form.rows[row.key] is row and row.pending and row.input.text() == "9"
    assert before == snapshot(app.session)


@pytest.mark.parametrize("role", ["Entities", "Components", "Systems", "World"])
def test_visibility_controls_reject_hiding_the_last_panel(desktop, role):
    app = desktop
    window = app.open_window(role)
    before = snapshot(app.session)
    names = list(window.workspace_panels)
    for name in names[:-1]:
        window.workspace_actions[name].trigger()
        assert not window.workspace_actions[name].isChecked()
        assert not window.workspace_panels[name].isVisible()
    last = names[-1]
    assert not window.set_panel_visible(last, False)
    assert window.workspace_actions[last].isChecked() and window.workspace_panels[last].isVisible()
    window.workspace_actions[last].trigger()
    assert window.workspace_actions[last].isChecked() and window.workspace_panels[last].isVisible()
    assert before == snapshot(app.session)


def test_auxiliary_workspace_resize_keeps_viewport_selection_and_pan_input(desktop):
    app = desktop
    first = app.call(app.session.create_entity, position=(2, 2))
    second = app.call(app.session.create_entity, position=(8, 7))
    app.main.show()
    for role in ("Entities", "Components", "Systems", "World"):
        window = app.open_window(role)
        window.resize(850, 750)
        window.workspace_splitter.setSizes([80] * window.workspace_splitter.count())
    app.main.resize(970, 740)
    app.main.activateWindow()
    app.viewport.setFocus()
    app.qt.processEvents()
    camera = app.session.viewport.camera
    camera.fit(12, 10)
    app.call(app.session.clear_selection)
    token = app.session.history.token
    point = camera.world_to_screen(8, 7)
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=QPoint(round(point[0]), round(point[1])))
    assert app.session.primary == second and app.session.primary != first
    assert app.session.history.token == token and not app.session._pointer_active
    point_before = camera.world_to_screen(8, 7)
    QTest.mousePress(app.viewport, Qt.MouseButton.MiddleButton, pos=QPoint(100, 100))
    QTest.mouseMove(app.viewport, QPoint(145, 125))
    QTest.mouseRelease(app.viewport, Qt.MouseButton.MiddleButton, pos=QPoint(145, 125))
    assert camera.world_to_screen(8, 7) != point_before
    assert app.session.history.token == token and app.session.primary == second
    assert not app.viewport._gesture and not app.session._pointer_active
