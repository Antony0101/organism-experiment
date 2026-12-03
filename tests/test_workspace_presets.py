"""Workspace preferences are independent of authored scenes and pending drafts."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QByteArray, QSettings

from simworld import World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def factory(tmp_path):
    apps = []

    def make():
        app = DesktopApp(EditorSession(World(12, 10, seed=7)),
                         settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
        apps.append(app)
        return app

    yield make
    for app in apps:
        app.shutdown()


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world), session.history.token,
            tuple(session.selection), session.scene_path, session.dirty)


def visible_roles(app):
    return {role for role, window in app.windows.items() if window.isVisible()}


@pytest.mark.parametrize("role", ["Entities", "Components", "Systems", "World"])
def test_window_interior_preferences_roundtrip_without_scene_content(factory, role):
    first = factory()
    window = first.open_window(role)
    screen = first.qt.primaryScreen().availableGeometry()
    window.resize(min(940, screen.width() - 60), min(830, screen.height() - 60))
    window.move(20, 30)
    first.qt.processEvents()
    names = list(window.workspace_panels)
    window.workspace_splitter.setSizes([150] + [230] * (len(names) - 1))
    window.set_panel_visible(names[0], False)
    first.qt.processEvents()
    first.ensure_reachable(window)
    expected_size = window.size()
    before = snapshot(first.session)
    first.save_window(window)
    assert first.settings.contains(role + "/geometry")
    assert first.settings.contains(role + "/splitter")
    assert all(first.settings.contains(role + "/panels/" + name) for name in names)
    assert before == snapshot(first.session)
    first.shutdown()

    second = factory()
    before = snapshot(second.session)
    restored = second.open_window(role)
    second.qt.processEvents()
    assert restored.size() == expected_size
    assert not restored.workspace_actions[names[0]].isChecked()
    assert not restored.workspace_panels[names[0]].isVisible()
    assert any(action.isChecked() for action in restored.workspace_actions.values())
    assert any(size > 0 for size in restored.workspace_splitter.sizes())
    assert restored.frameGeometry().intersects(second.qt.primaryScreen().availableGeometry())
    assert before == snapshot(second.session)


@pytest.mark.parametrize("preset,roles", [
    ("Build", {"Simulation", "Entities", "World"}),
    ("Inspect", {"Simulation", "Entities", "Components", "World"}),
    ("Code", {"Simulation", "Systems", "Components"}),
])
def test_workspace_presets_select_window_sets_without_editing(factory, preset, roles):
    app = factory()
    app.main.show()
    for role in ("Entities", "Components", "Systems", "World"):
        app.open_window(role)
    before = snapshot(app.session)
    app.apply_workspace_preset(preset)
    app.qt.processEvents()
    assert visible_roles(app) == roles
    assert app.settings.value("workspace/preset") == preset
    assert before == snapshot(app.session)
    app.shutdown()
    restarted = factory()
    # Reproduce run()'s visibility restoration without entering its event loop.
    restarted.restore_window(restarted.main)
    restarted.main.show()
    for role in ("Entities", "Components", "Systems", "World"):
        if restarted.settings.value(role + "/visible", False, type=bool):
            restarted.open_window(role)
    assert visible_roles(restarted) == roles
    assert restarted.settings.value("workspace/preset") == preset


def test_preset_keeps_pending_draft_window_visible_and_reset_preserves_text(factory):
    app = factory()
    entity = app.call(app.session.create_entity)
    window = app.open_window("Entities")
    row = window.form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("draft value awaiting validation")
    before = snapshot(app.session)
    app.apply_workspace_preset("Code")
    assert window.isVisible() and row.pending and row.input.text() == "draft value awaiting validation"
    assert "draft" in app.main.statusBar().currentMessage().casefold()
    window.set_panel_visible("Entities", False)
    app.reset_layout()
    assert window.isVisible() and row.pending and row.input.text() == "draft value awaiting validation"
    assert all(action.isChecked() for action in window.workspace_actions.values())
    assert app.settings.value("workspace/preset") == "Build"
    assert before == snapshot(app.session)


@pytest.mark.parametrize("panels", [{"Entities": False, "Instance properties": False},
                                    {"Entities": {"invalid": "boolean"}, "Instance properties": False},
                                    {"unknown panel": False}])
def test_corrupt_layout_settings_fall_back_to_reachable_usable_workspace(factory, panels):
    app = factory()
    app.settings.setValue("Entities/geometry", QByteArray(b"invalid geometry"))
    app.settings.setValue("Entities/splitter", QByteArray(b"invalid splitter"))
    for name, value in panels.items():
        app.settings.setValue("Entities/panels/" + name, value)
    before = snapshot(app.session)
    window = app.open_window("Entities")
    app.qt.processEvents()
    assert window.frameGeometry().intersects(app.qt.primaryScreen().availableGeometry())
    assert any(action.isChecked() for action in window.workspace_actions.values())
    assert any(panel.isVisible() for panel in window.workspace_panels.values())
    assert before == snapshot(app.session)


def test_missing_monitor_geometry_is_clamped_on_restore(factory):
    first = factory()
    window = first.open_window("Entities")
    window.move(100000, 100000)
    first.save_window(window)
    first.shutdown()
    second = factory()
    before = snapshot(second.session)
    restored = second.open_window("Entities")
    second.qt.processEvents()
    assert restored.frameGeometry().intersects(second.qt.primaryScreen().availableGeometry())
    assert before == snapshot(second.session)
