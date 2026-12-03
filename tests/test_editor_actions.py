"""Shared action metadata and native command-search behavior (EV2-044)."""
import os
import subprocess
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest

from simworld import World
from simworld.editor import EditorSession
from simworld.editor.editor_actions import ACTION_CATALOG, action_state, search_actions
from simworld.editor.gui_action_search import ActionSearchDialog
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    app = DesktopApp(EditorSession(World(12, 10, seed=7)),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    yield app
    app.shutdown()


def spec(action_id):
    return next(action for action in ACTION_CATALOG if action.id == action_id)


def test_catalog_metadata_search_and_headless_import():
    assert len({action.id for action in ACTION_CATALOG}) == len(ACTION_CATALOG)
    assert all(action.id and action.label and action.help for action in ACTION_CATALOG)
    assert search_actions("") == ACTION_CATALOG
    assert "stop" in {action.id for action in search_actions("STOP")}
    assert "undo" in {action.id for action in search_actions("undo")}
    assert not search_actions("a command which does not exist anywhere 2481")
    subprocess.run([sys.executable, "-c",
                    "import sys; import simworld.editor.editor_actions; "
                    "assert not any(n.startswith(('PySide6', 'dearpygui', 'pygame')) for n in sys.modules)"],
                   check=True)


def test_availability_explains_history_preview_and_busy_barriers():
    session = EditorSession(World(12, 10))
    unavailable = action_state(spec("undo"), session)
    assert not unavailable.enabled and unavailable.reason.strip()
    session.create_entity()
    assert action_state(spec("undo"), session).enabled
    assert not action_state(spec("undo"), session, busy=True).enabled
    assert action_state(spec("undo"), session, busy=True).reason
    session.play()
    assert not action_state(spec("undo"), session).enabled
    assert action_state(spec("undo"), session).reason
    assert action_state(spec("stop"), session).enabled
    session.stop()
    assert not action_state(spec("stop"), session).enabled


def test_history_menus_toolbar_and_catalog_share_qactions(desktop):
    app = desktop
    app.call(app.session.create_entity)
    for role in ("Simulation", "Entities", "Components", "Systems", "World"):
        window = app.windows[role] if role == "Simulation" else app.open_window(role)
        for action_id in ("undo", "redo"):
            shared = app.qt_actions[action_id]
            assert window.history_actions[action_id] is shared
            assert shared in window.edit_menu.actions()
            assert shared in app.toolbar.actions()
    app.qt_actions["undo"].trigger()
    assert not app.session.world.entities()
    app.qt_actions["redo"].trigger()
    assert len(app.session.world.entities()) == 1


def test_programmatic_invocation_rechecks_live_availability(desktop):
    app = desktop
    assert not app.invoke_action("undo")
    entity = app.call(app.session.create_entity)
    token = app.session.history.token
    with app.modal_operation():
        assert not app.invoke_action("undo")
        assert app.session.history.token == token and app.session.world.is_alive(entity)
    app.call(app.session.play)
    assert not app.invoke_action("undo")
    assert app.session.mode == "play" and app.session.world.is_alive(entity)
    app.call(app.session.stop)
    assert app.invoke_action("undo")
    assert not app.session.world.entities()


def test_viewport_tools_and_fit_are_discoverable_shared_actions(desktop):
    app = desktop
    assert {"tool.select", "tool.paint", "tool.spawn", "fit_world"} <= {s.id for s in app.action_catalog}
    assert "fit_world" in {s.id for s in search_actions("fit world")}
    app.main.show()
    app.viewport.setFocus()
    app.qt.processEvents()
    token = app.session.history.token
    QTest.keyClick(app.viewport, Qt.Key.Key_B)
    assert app.session.tool == "paint"
    assert app.invoke_action("tool.select") and app.session.tool == "select"
    QTest.keyClick(app.viewport, Qt.Key.Key_F)
    assert app.session.history.token == token
    app.call(app.session.play)
    assert not app.invoke_action("tool.paint")
    assert not app.invoke_action("tool.spawn")
    assert app.invoke_action("fit_world")
    assert app.session.mode == "play" and app.session.history.token == token


def test_unavailable_search_result_has_help_and_cannot_execute(desktop):
    app = desktop
    dialog = ActionSearchDialog(app)
    dialog.search.setText("undo")
    rows = [dialog.results.topLevelItem(index) for index in range(dialog.results.topLevelItemCount())]
    item = next(row for row in rows if row.data(0, Qt.ItemDataRole.UserRole) == "undo")
    dialog.results.setCurrentItem(item)
    assert spec("undo").help in dialog.details.text()
    reason = action_state(spec("undo"), app.session).reason
    assert reason in dialog.message.text() or reason in " ".join(item.text(i) for i in range(dialog.results.columnCount()))
    before = app.session.world, app.session.history.token
    dialog.invoke_selected()
    assert before == (app.session.world, app.session.history.token)
    assert dialog.result() != dialog.DialogCode.Accepted
    dialog.reject()


def test_search_enter_executes_shared_workflow_after_modal_guard_exits(desktop):
    app = desktop
    app.call(app.session.create_entity)
    errors = []

    def choose():
        dialog = app.qt.activeModalWidget()
        try:
            assert isinstance(dialog, ActionSearchDialog)
            assert app._modal_depth == 1
            dialog.search.setText("undo")
            rows = [dialog.results.topLevelItem(i) for i in range(dialog.results.topLevelItemCount())]
            dialog.results.setCurrentItem(next(row for row in rows if row.data(0, Qt.ItemDataRole.UserRole) == "undo"))
            QTest.keyClick(dialog.search, Qt.Key.Key_Return)
        except BaseException as error:
            errors.append(error)
            if dialog is not None:
                dialog.reject()

    watchdog = QTimer()
    watchdog.setSingleShot(True)
    watchdog.timeout.connect(lambda: (errors.append(AssertionError("Command search did not accept Enter")),
                                      app.qt.activeModalWidget().reject() if app.qt.activeModalWidget() else None))
    watchdog.start(3000)
    QTimer.singleShot(0, choose)
    app.show_action_search()
    watchdog.stop()
    app.qt.processEvents()
    assert not errors, errors
    assert app._modal_depth == 0 and not app.session.world.entities()


def test_text_focus_keeps_scene_shortcuts_local_and_search_is_reachable(desktop):
    app = desktop
    entity = app.call(app.session.create_entity)
    window = app.open_window("Entities")
    row = window.form.rows[f"entity.{entity}.Position.x"]
    window.activateWindow()
    row.input.setFocus()
    app.qt.processEvents()
    row.input.setText("123")
    before = app.session.history.token, tuple(app.session.world.entities())
    for key in (Qt.Key.Key_Z, Qt.Key.Key_D):
        QTest.keyClick(row.input, key, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(row.input, Qt.Key.Key_Delete)
    assert before == (app.session.history.token, tuple(app.session.world.entities()))

    seen = []

    def cancel():
        dialog = app.qt.activeModalWidget()
        seen.append(isinstance(dialog, ActionSearchDialog))
        if dialog is not None:
            dialog.reject()

    QTimer.singleShot(0, cancel)
    QTest.keyClick(row.input, Qt.Key.Key_P, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert seen == [True]
    assert before == (app.session.history.token, tuple(app.session.world.entities()))


@pytest.mark.parametrize("operation", ["save", "open", "cancel"])
def test_document_dialog_exit_restores_catalog_availability(desktop, tmp_path, monkeypatch, operation):
    app = desktop
    app.call(app.session.create_entity)
    destination = tmp_path / "document.scene.json"
    if operation == "open":
        EditorSession(World(7, 9)).save_scene(destination)
        monkeypatch.setattr(app, "ask_unsaved", lambda: "discard")
        monkeypatch.setattr(app, "choose_scene", lambda **kwargs: str(destination))
        assert app.document_action("open")
        assert (app.session.world.width, app.session.world.height) == (7, 9)
    elif operation == "cancel":
        monkeypatch.setattr(app, "choose_scene", lambda **kwargs: "")
        assert not app.document_action("save_as")
        assert app.session.save_outcome["state"] == "canceled"
    else:
        monkeypatch.setattr(app, "choose_scene", lambda **kwargs: str(destination))
        assert app.document_action("save_as")
        assert destination.is_file()
    assert app._modal_depth == 0
    for action_id, action in app.qt_actions.items():
        assert action.isEnabled() == action_state(spec(action_id), app.session).enabled, action_id
    assert all(app.qt_actions[key].isEnabled() for key in ("new", "open", "save", "search"))
    app.call(app.session.play)
    assert not app.document_action("save")
    assert app.session.mode == "play" and app._modal_depth == 0
    assert not app.qt_actions["undo"].isEnabled() and not app.qt_actions["save"].isEnabled()
    assert app.qt_actions["stop"].isEnabled() and app.qt_actions["step"].isEnabled()


def test_failed_open_keeps_readable_error_after_modal_exit(desktop, tmp_path):
    app = desktop
    before = app.session.world, app.session.history.token
    assert not app.document_action("open", tmp_path / "missing.scene.json")
    assert app.last_error
    assert app.last_error in app.main.statusBar().currentMessage()
    assert before == (app.session.world, app.session.history.token)
    assert app._modal_depth == 0 and app.qt_actions["open"].isEnabled()
