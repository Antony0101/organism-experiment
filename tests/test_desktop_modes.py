"""Mode labels explain authoring and reversible simulation in every window."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from simworld import World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.desktop_model import mode_description
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    world.resources["mode_test_counter"] = 0

    def count_tick(world):
        world.resources["mode_test_counter"] += 1
        world.resources["rng"].random()

    world.add_system(count_tick)
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app.main.show()
    for role in ("Entities", "Components", "Systems", "World"):
        app.open_window(role)
    yield app
    app.shutdown()


def assert_labels(app, label, editable):
    description = mode_description(app.session)
    assert description["label"] == label and description["editable"] is editable
    assert description["explanation"].strip()
    assert label.casefold() in app.mode_hint.text().casefold()
    for window in app.windows.values():
        assert label.casefold() in window.mode_banner.text().casefold()
        assert label.casefold() in window.windowTitle().casefold()
        assert window.mode_banner.textFormat() == Qt.TextFormat.PlainText


def test_all_windows_explain_edit_preview_paused_and_restore_exact_state(desktop):
    app, session = desktop, desktop.session
    app.call(session.create_entity)
    before = world_fingerprint(session.world), deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token
    assert_labels(app, "Edit", True)
    assert "Restore Edit state" in app.qt_actions["stop"].text()
    app.qt_actions["play"].trigger()
    assert_labels(app, "Preview", False)
    explanation = mode_description(session)["explanation"].casefold()
    assert "restore" in explanation and "edit" in explanation
    assert not app.qt_actions["undo"].isEnabled() and app.qt_actions["stop"].isEnabled()
    app.qt_actions["step"].trigger()
    assert_labels(app, "Paused preview", False)
    assert session.world.tick == 1 and session.world.resources["mode_test_counter"] == 1
    explanation = mode_description(session)["explanation"].casefold()
    assert "restore" in explanation and ("discard" in explanation or "simulat" in explanation)
    app.qt_actions["play"].trigger()
    assert_labels(app, "Preview", False)
    app.qt_actions["pause"].trigger()
    assert_labels(app, "Paused preview", False)
    assert session.world.tick == 1 and session.world.resources["mode_test_counter"] == 1
    app.qt_actions["stop"].trigger()
    assert_labels(app, "Edit", True)
    assert session.world.tick == 0 and session.world.resources["mode_test_counter"] == 0
    assert before == (world_fingerprint(session.world), session.world.resources["rng"].bit_generator.state, session.history.token)
    assert app.qt_actions["undo"].isEnabled() and not app.qt_actions["stop"].isEnabled()


def test_function_key_semantics_remain_shared_and_typing_does_not_run_preview(desktop):
    app, session = desktop, desktop.session
    entity = app.call(session.create_entity)
    row = app.windows["Entities"].form.rows[f"entity.{entity}.Position.x"]
    app.windows["Entities"].activateWindow()
    row.input.setFocus()
    app.qt.processEvents()
    before = world_fingerprint(session.world), deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token
    for key, modifiers in ((Qt.Key.Key_F5, Qt.KeyboardModifier.NoModifier),
                           (Qt.Key.Key_F10, Qt.KeyboardModifier.NoModifier),
                           (Qt.Key.Key_F5, Qt.KeyboardModifier.ShiftModifier)):
        QTest.keyClick(row.input, key, modifiers)
    assert_labels(app, "Edit", True)
    assert before == (world_fingerprint(session.world), session.world.resources["rng"].bit_generator.state, session.history.token)
    app.main.activateWindow()
    app.viewport.setFocus()
    app.qt.processEvents()
    QTest.keyClick(app.viewport, Qt.Key.Key_F5)
    assert_labels(app, "Preview", False)
    QTest.keyClick(app.viewport, Qt.Key.Key_F5)
    assert_labels(app, "Paused preview", False)
    QTest.keyClick(app.viewport, Qt.Key.Key_F10)
    assert_labels(app, "Paused preview", False)
    assert session.world.tick == 1 and session.world.resources["mode_test_counter"] == 1
    QTest.keyClick(app.viewport, Qt.Key.Key_F5, Qt.KeyboardModifier.ShiftModifier)
    assert_labels(app, "Edit", True)
    assert before == (world_fingerprint(session.world), session.world.resources["rng"].bit_generator.state, session.history.token)


def test_editor_first_opened_during_preview_has_current_mode_immediately(tmp_path):
    session = EditorSession(World(12, 10, seed=7))
    app = DesktopApp(session, settings=QSettings(str(tmp_path / "late-open.ini"), QSettings.Format.IniFormat))
    try:
        assert set(app.windows) == {"Simulation"}
        app.call(session.play)
        before = world_fingerprint(session.world), deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token
        entities = app.open_window("Entities")
        # Assert immediately: correctness must not wait for another publication.
        assert "preview" in entities.windowTitle().casefold()
        assert "preview" in entities.mode_banner.text().casefold()
        assert session.title in entities.windowTitle()
        app.call(session.pause)
        systems = app.open_window("Systems")
        assert "paused preview" in systems.windowTitle().casefold()
        assert "paused preview" in systems.mode_banner.text().casefold()
        assert session.title in systems.windowTitle()
        assert before == (world_fingerprint(session.world), session.world.resources["rng"].bit_generator.state, session.history.token)
        assert session.world.tick == 0
    finally:
        app.shutdown()
