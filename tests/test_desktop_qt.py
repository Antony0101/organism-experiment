"""Widget/model contracts; real desktop/input evidence has a separate gate."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")

from simworld import World
from simworld.editor import EditorSession
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_qt import frame_image
import numpy as np
from PySide6.QtCore import Qt, QPoint
from PySide6.QtCore import QSettings, QTimer
from PySide6.QtTest import QTest


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    app = DesktopApp(EditorSession(World(12, 10, seed=7)), settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    monkeypatch.setattr(app, 'choose_new_world', lambda: {'width': 12, 'height': 10, 'seed': 7, 'example': False})
    yield app
    app.shutdown()


def test_one_controller_mode_actions_and_timer(desktop):
    app = desktop
    app.actions["play"].trigger()
    assert app.session.mode == "play" and not app.actions["undo"].isEnabled()
    app.actions["step"].trigger()
    assert app.session.mode == "paused" and app.session.world.tick == 1
    app.actions["stop"].trigger()
    assert app.session.mode == "edit" and app.session.world.tick == 0
    assert app.timer.parent() is app.main


def test_shared_decision_blocks_reentrant_local_and_global_closes(desktop, monkeypatch):
    app = desktop
    app.main.show()
    app.call(app.session.create_entity)
    windows = [app.open_window(role) for role in ('Entities', 'Components', 'Systems', 'World')]
    before = app.session.history.token
    def decision():
        assert app._modal_depth == 1
        assert not app.resolve_drafts([])
        assert all(not window.close() for window in windows)
        assert not app.main.close()
        assert all(not app.document_action(op) for op in ('quit', 'new', 'open'))
        assert all(window.isVisible() for window in windows)
        return 'cancel'
    monkeypatch.setattr(app, 'ask_unsaved', decision)
    assert not app.request_quit()
    assert app.main.isVisible() and app.session.history.token == before and app._modal_depth == 0
    # Closing every clean auxiliary preserves the main document and controller.
    assert all(window.close() for window in windows)
    assert app.main.isVisible() and not app._closed


@pytest.mark.parametrize('operation', ['new', 'open', 'quit', 'native_close'])
def test_every_replacement_path_aborts_on_failed_save_and_can_retry(desktop, tmp_path, monkeypatch, operation):
    from simworld.editor import world_fingerprint, store_order
    app, s = desktop, desktop.session
    app.main.show()
    app.call(s.create_entity)
    windows = [app.open_window(role) for role in ('Entities', 'Components', 'Systems', 'World')]
    snapshot = (world_fingerprint(s.world), store_order(s.world), s.history.token, s.scene_path, tuple(s.selection))
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'save')
    monkeypatch.setattr(app, 'choose_scene', lambda **kw: str(tmp_path / 'save.scene.json'))
    real_save = s.save_scene
    monkeypatch.setattr(s, 'save_scene', lambda *a, **kw: (_ for _ in ()).throw(OSError('write failure')))
    result = app.main.close() if operation == 'native_close' else app.document_action(operation, tmp_path / 'open.scene.json' if operation == 'open' else None)
    assert not result and app._modal_depth == 0
    assert snapshot == (world_fingerprint(s.world), store_order(s.world), s.history.token, s.scene_path, tuple(s.selection))
    assert s.dirty and not app._closed and app.main.isVisible() and all(w.isVisible() for w in windows)
    monkeypatch.setattr(s, 'save_scene', real_save)
    # A fresh decision after failure works once; no stale busy barrier survives.
    assert app.document_action('save', tmp_path / 'saved.scene.json')
    assert not s.dirty and s.scene_path.name == 'saved.scene.json'


@pytest.mark.parametrize('operation', ['new', 'open', 'quit', 'native_close'])
def test_every_cancel_preserves_drafts_and_preview(desktop, tmp_path, monkeypatch, operation):
    app, s = desktop, desktop.session
    app.main.show()
    e = app.call(s.create_entity)
    window = app.open_window('Entities')
    row = window.form.rows[f'entity.{e}.Position.x']
    row.input.setText('9')
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'cancel')
    before = (s.world, s.history.token, tuple(s.selection), s.scene_path)
    result = app.main.close() if operation == 'native_close' else app.document_action(operation, tmp_path / 'other.scene.json' if operation == 'open' else None)
    assert not result and row.pending and row.input.text() == '9'
    assert before == (s.world, s.history.token, tuple(s.selection), s.scene_path)
    row.discard()
    app.call(s.play)
    snapshot = s._snapshot
    result = app.main.close() if operation == 'native_close' else app.document_action(operation, tmp_path / 'other.scene.json' if operation == 'open' else None)
    assert not result and s.mode == 'play' and s._snapshot is snapshot
    assert app.main.isVisible() and window.isVisible() and not app._closed


def test_existing_ui_timer_drives_edit_only_recovery(desktop):
    app, s = desktop, desktop.session
    app.call(s.create_entity)
    token = s.history.token
    app.autosave.deadline = 0
    app.tick()
    assert app.autosave.last_bundle is not None and s.dirty and s.history.token == token
    assert 'Recovery capture available' in app.status.text()
    app.call(s.create_entity)
    app.call(s.play)
    app.autosave.deadline = 0
    old = app.autosave.last_bundle
    app.tick()
    assert app.autosave.last_bundle == old


def test_recovery_catalog_ui_shows_identity_and_coverage(desktop):
    from simworld.editor.recovery import capture_recovery
    from simworld.editor.gui_recovery import RecoveryDialog
    app = desktop
    app.session.world.resources['opaque'] = object()
    app.autosave.store.write(capture_recovery(app.session))
    dialog = RecoveryDialog(app)
    assert dialog.tree.topLevelItemCount() == 1
    row = dialog.tree.topLevelItem(0)
    assert 'untitled' in row.text(0) and row.text(2) == '(untitled)'
    assert 'opaque' in dialog.details.toPlainText()
    dialog.reject()


def test_recovery_restore_and_dismiss_are_explicit(desktop, monkeypatch):
    from simworld.editor.recovery import capture_recovery
    from simworld.editor.gui_recovery import RecoveryDialog
    app, s = desktop, desktop.session
    s.create_entity(position=(3, 4))
    capture = capture_recovery(s)
    app.autosave.store.write(capture)
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'cancel')
    before = s.world, s.history.token
    assert not app.document_action('restore', capture.manifest['document_id'])
    assert before == (s.world, s.history.token)
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'discard')
    assert app.document_action('restore', capture.manifest['document_id'])
    assert s.world is not before[0] and s.dirty and len(s.world.entities()) == 1
    dialog = RecoveryDialog(app)
    dialog.dismiss_button.click()
    assert not app.autosave.store.discover()
    assert app.autosave.store.current(capture.manifest['document_id']) is not None
    dialog.reject()


def test_modal_recovery_button_uses_shared_replacement_policy(desktop, monkeypatch):
    from simworld.editor.recovery import capture_recovery
    from simworld.editor.gui_recovery import RecoveryDialog
    app, s = desktop, desktop.session
    s.create_entity()
    original = s.world
    app.autosave.store.write(capture_recovery(s))
    monkeypatch.setattr(app, 'ask_unsaved', lambda: 'discard')
    with app.modal_operation():
        app.recovery_dialog = RecoveryDialog(app)
        app.recovery_dialog.setModal(True)
        app.recovery_dialog.show()
        app.qt.processEvents()
        assert app.qt.activeModalWidget() is app.recovery_dialog
        app.recovery_dialog.restore_button.click()
        assert not app.recovery_dialog.isVisible(), app.recovery_dialog.message.text()
    assert s.world is not original and s.dirty and s.recovery_origin is not None


def test_frame_owns_buffer_color_orientation_and_neutral_resize(desktop):
    pixels = np.array([[[255, 0, 0, 255], [0, 255, 0, 255]],
                       [[0, 0, 255, 255], [255, 255, 0, 255]]], dtype=np.uint8)
    image = frame_image(pixels)
    pixels[:] = 0
    assert image.pixelColor(0, 0).getRgb() == (255, 0, 0, 255)
    assert image.pixelColor(0, 1).getRgb() == (0, 0, 255, 255)
    from simworld.editor import world_fingerprint, store_order
    original = world_fingerprint(desktop.session.world), store_order(desktop.session.world)
    desktop.main.show()
    desktop.main.resize(850, 600)
    desktop.qt.processEvents()
    assert desktop.session.viewport.camera.width == desktop.viewport.width()
    assert (world_fingerprint(desktop.session.world), store_order(desktop.session.world)) == original


def test_pointer_routing_release_escape_and_pan(desktop):
    from simworld import Position
    app, session = desktop, desktop.session
    entity = session.world.spawn(Position(5, 5))
    app.main.show()
    app.qt.processEvents()
    camera = session.viewport.camera
    camera.fit(12, 10)
    x, y = camera.world_to_screen(5, 5)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))
    QTest.mouseMove(app.viewport, QPoint(round(x + 20), round(y)))
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=QPoint(-10, -10))
    assert session.primary == entity and not session._pointer_active
    assert len(session.history) == 1
    app.call(session.undo)
    assert session.world.get(entity, Position) == Position(5, 5)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=QPoint(round(x), round(y)))
    QTest.keyClick(app.viewport, Qt.Key.Key_Escape)
    assert app.viewport._gesture is None and not session._pointer_active


def test_entity_window_full_id_selection_search_and_reopen(desktop):
    app = desktop
    entity = app.call(app.session.create_entity, name="Test entity")
    window = app.open_window("Entities")
    assert window.isWindow() and window.parent() is None
    item = window.tree.topLevelItem(0)
    assert item.data(0, Qt.ItemDataRole.UserRole) == str(entity)
    app.call(app.session.clear_selection)
    item.setSelected(True)
    assert app.session.primary == entity
    window.search.setText(str(entity))
    assert window.tree.topLevelItemCount() == 1
    window.close()
    assert app.open_window("Entities") is window and app.session.primary == entity


def test_entity_lifecycle_buttons_cycle_guard_undo_and_modes(desktop):
    from PySide6.QtCore import QTimer
    app, session = desktop, desktop.session
    window = app.open_window("Entities")
    QTimer.singleShot(0, lambda: app.entity_creator.create_button.click())
    window.edit_buttons["create"].click()
    first = session.primary
    window.edit_buttons["duplicate"].click()
    second = session.primary
    assert second != first and len(session.world.entities()) == 2
    app.call(session.reparent_entity, second, first)
    count = len(session.history)
    app.call(session.reparent_entity, first, second)
    assert app.last_error and len(session.history) == count
    window.edit_buttons["delete"].click()
    assert not session.world.is_alive(second)
    app.actions["undo"].trigger()
    assert session.world.is_alive(second)
    app.actions["play"].trigger()
    assert not any(button.isEnabled() for button in window.edit_buttons.values())


def test_instance_field_enter_validation_undo_and_remove_definition_boundary(desktop):
    from simworld import Position
    from simworld.registry import COMPONENTS
    app, session = desktop, desktop.session
    entity = app.call(session.create_entity, position=(2, 3))
    window = app.open_window("Entities")
    row = window.form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("4.5")
    QTest.keyClick(row.input, Qt.Key.Key_Return)
    assert session.world.get(entity, Position).x == 4.5
    app.actions["undo"].trigger()
    assert session.world.get(entity, Position).x == 2
    row.input.setText("nan")
    row.commit()
    assert app.last_error and session.world.get(entity, Position).x == 2
    assert row.input.text() == "nan"
    assert "finite" in row.error.text()
    app.call(session.remove_component, entity, "Position")
    assert "Position" in COMPONENTS.names() and not session.world.has(entity, Position)


def test_component_catalog_ownership_usages_and_independent_selection(desktop):
    app, session = desktop, desktop.session
    entity = app.call(session.create_entity)
    session.world.define_prefab("marker", {"Position": {"x": 1, "y": 2}})
    window = app.open_window("Components")
    item = next(window.catalog.topLevelItem(i) for i in range(window.catalog.topLevelItemCount())
                if window.catalog.topLevelItem(i).text(0) == "Position")
    window.catalog.setCurrentItem(item)
    assert session.primary == entity
    assert item.text(2) == "1" and item.text(3) == "1"
    assert "type definition" in window.details.toPlainText()
    assert "simworld.components" in window.details.toPlainText()


def test_schema_draft_is_detached_validated_and_cancelable(desktop):
    from simworld.registry import COMPONENTS
    from PySide6.QtWidgets import QTableWidgetItem
    window = desktop.open_window("Components")
    before = dict(COMPONENTS.items())
    dialog = window.edit_schema(new=True)
    dialog.name.setText("DesktopDraft")
    dialog.add_field()
    dialog.fields.setItem(0, 0, QTableWidgetItem("speed"))
    assert dialog.read_schema().field("speed").type == "float"
    dialog.reject()
    assert dict(COMPONENTS.items()) == before and len(desktop.session.history) == 0


def test_schema_apply_live_migration_and_exact_undo(desktop, clean_components):
    from simworld.editor.schema import ComponentSchema, FieldSchema
    from simworld.registry import COMPONENTS
    app, session = desktop, desktop.session
    window = app.open_window("Components")
    dialog = window.edit_schema(new=True)
    dialog.name.setText("NativeHealth")
    dialog.add_field(FieldSchema("value", "float", 5))
    dialog.preview_migration()
    dialog.apply()
    assert "NativeHealth" in session.schemas.schemas
    entity = app.call(session.create_entity, [COMPONENTS.get("NativeHealth").cls(9)])
    candidate = ComponentSchema("NativeHealth", [FieldSchema("value", "float", 5), FieldSchema("limit", "int", 10)])
    item = next(window.catalog.topLevelItem(i) for i in range(window.catalog.topLevelItemCount())
                if window.catalog.topLevelItem(i).text(0) == "NativeHealth")
    window.catalog.setCurrentItem(item)
    dialog = window.edit_schema()
    dialog.add_field(FieldSchema("limit", "int", 10))
    dialog.preview_migration()
    window.apply_schema(dialog, candidate)
    assert session.world.get(entity, "NativeHealth").value == 9
    assert session.world.get(entity, "NativeHealth").limit == 10
    app.call(session.undo)
    assert not hasattr(session.world.get(entity, "NativeHealth"), "limit")


def test_system_view_includes_disabled_order_and_declarations(desktop):
    app, session = desktop, desktop.session
    session.world.add_system(lambda world: None, name="later", order=10)
    session.world.add_system(lambda world: None, name="earlier", order=-2, enabled=False)
    window = app.open_window("Systems")
    rows = [window.tree.topLevelItem(i) for i in range(window.tree.topLevelItemCount())]
    names = [row.text(1) for row in rows]
    assert names.index("earlier") < names.index("later")
    earlier = rows[names.index("earlier")]
    assert earlier.text(6) == "system disabled"
    window.tree.setCurrentItem(earlier)
    assert "declarations" in window.details.toPlainText()


def test_system_order_enabled_forms_match_execution_and_undo(desktop):
    app, session = desktop, desktop.session
    seen = []
    session.world.add_system(lambda world: seen.append("first"), name="first", order=1)
    session.world.add_system(lambda world: seen.append("second"), name="second", order=2)
    window = app.open_window("Systems")
    for i in range(window.tree.topLevelItemCount()):
        item = window.tree.topLevelItem(i)
        if item.text(1) == "second":
            window.tree.setCurrentItem(item)
            break
    row = window.form.rows["system.second.order"]
    row.input.setText("0")
    row.commit()
    session.world.step()
    assert seen == ["second", "first"]
    app.call(session.undo)
    seen.clear()
    session.world.step()
    assert seen == ["first", "second"]
    window.form.rows["system.second.enabled"].input.setText("false")
    window.form.rows["system.second.enabled"].commit()
    seen.clear()
    session.world.step()
    assert seen == ["first"]


def test_system_source_view_does_not_execute_and_failed_reload_has_diagnostics(desktop, tmp_path):
    from PySide6.QtWidgets import QApplication
    from simworld.editor.gui_source_activation import SourceActivationDialog

    app, session = desktop, desktop.session
    source = tmp_path / "native_probe.py"
    source.write_text("from simworld import system\n@system\ndef native_probe(world):\n    world.resources['executed'] = True\n")
    session.world.load_plugins(tmp_path)
    window = app.open_window("Systems")
    for i in range(window.tree.topLevelItemCount()):
        item = window.tree.topLevelItem(i)
        if item.text(1) == "native_probe":
            window.tree.setCurrentItem(item)
            break
    window.view_source()
    assert "executed" not in session.world.resources
    assert app._source_dialog.isVisible()
    app._source_dialog.close()
    source.write_text("this is invalid python !!!\n")
    errors, reviewed = [], []
    timer, watchdog = QTimer(), QTimer()
    timer.setSingleShot(True)
    watchdog.setSingleShot(True)

    def review():
        dialog = QApplication.activeModalWidget()
        try:
            assert isinstance(dialog, SourceActivationDialog)
            assert dialog.plan.path == source and dialog.saved_text.toPlainText() == source.read_text()
            reviewed.append(dialog.plan)
            QTest.mouseClick(dialog.reload_button, Qt.MouseButton.LeftButton)
        except Exception as error:
            errors.append(error)
            if dialog is not None:
                dialog.reject()

    def timeout():
        errors.append(AssertionError('Source activation review did not complete.'))
        dialog = QApplication.activeModalWidget()
        if dialog is not None:
            dialog.reject()

    timer.timeout.connect(review)
    watchdog.timeout.connect(timeout)
    timer.start(0)
    watchdog.start(10000)
    try:
        QTest.mouseClick(window.reload_button, Qt.MouseButton.LeftButton)
        assert reviewed and not errors, errors
    finally:
        timer.stop()
        watchdog.stop()
    assert "invalid syntax" in window.diagnostics.toPlainText()
    assert "native_probe" in session.world._systems


def test_world_settings_json_resources_protected_runtime_and_undo(desktop):
    app, session = desktop, desktop.session
    session.world.resources["notes"] = {"items": [1]}
    window = app.open_window("World")
    assert window.form.rows["setting.width"].input.isReadOnly()
    assert window.form.rows["resource.tick"].input.isReadOnly()
    row = window.form.rows["setting.default_speed"]
    row.input.setText("3")
    row.commit()
    assert session.world.settings.default_speed == 3
    row = window.form.rows["resource.notes"]
    row.input.setText('{"items": [2, 3]}')
    row.commit()
    assert session.world.resources["notes"] == {"items": [2, 3]}
    app.call(session.undo)
    assert session.world.resources["notes"] == {"items": [1]}


def test_world_layers_terrain_brush_overlay_and_invalid_atomic_edit(desktop):
    app, session = desktop, desktop.session
    session.world.define_layer("heat", default=0, min=0, max=10)
    session.world.define_terrain("land", 0)
    window = app.open_window("World")
    row = window.layer_form.rows["layer.heat.diffusion"]
    row.input.setText("0.1")
    row.commit()
    assert session.world.layers["heat"].diffusion_rate == .1
    count = len(session.history)
    row.input.setText("-1")
    row.commit()
    assert app.last_error and len(session.history) == count
    terrain = window.terrain_form.rows["terrain.land.passable"]
    terrain.input.setText("false")
    terrain.commit()
    assert not session.world.terrains.get("land").passable
    window.layers.setCurrentText("heat")
    window.layers.activated.emit(window.layers.currentIndex())
    before = session.history.token
    window.set_overlay(True)
    assert session.history.token == before and session.viewport.settings.overlays["heat"].visible
    window.brush_value.setText("4")
    window.brush_radius.setText("0")
    window.set_brush()
    assert session.tool == "paint" and session.brush.value == 4


def test_palette_sync_custom_overlay_and_partial_offscreen_recovery(desktop):
    from simworld.editor.viewport import Overlay
    app, session = desktop, desktop.session
    session.world.define_terrain("land", 0)
    session.world.define_terrain("water", 4)
    session.world.fill_terrain("land")
    session.world.define_layer("heat", default=0)
    window = app.open_window("World")
    app.call(session.set_active_terrain, "water")
    assert window.brush_value.text() == "4"
    window.set_brush()
    assert session.brush.value == 4
    session.viewport.settings.overlays["heat"] = Overlay("heat", ramp="gray", opacity=.25, vmin=0, vmax=7)
    window.layers.setCurrentText("heat")
    window.set_overlay(False)
    overlay = session.viewport.settings.overlays["heat"]
    assert (overlay.ramp, overlay.opacity, overlay.vmin, overlay.vmax, overlay.visible) == ("gray", .25, 0, 7, False)
    window.move(-window.width()+80, -window.height()+60)
    app.ensure_reachable(window)
    assert app.qt.primaryScreen().availableGeometry().contains(window.frameGeometry().topLeft())


def test_draft_conflict_unrelated_changes_and_reused_entity_guard(desktop):
    app, session = desktop, desktop.session
    entity = app.call(session.create_entity, position=(2, 3))
    window = app.open_window("Entities")
    row = window.form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("9")
    app.call(session.set_setting, "default_speed", 4)
    assert not row.stale and row.input.text() == "9"
    app.call(session.set_field, entity, "Position", "x", 4)
    assert row.stale and not row.apply.isEnabled()
    count = len(session.history)
    row.commit()
    assert app.last_error and len(session.history) == count
    app.call(session.delete_entities, [entity])
    new = app.call(session.create_entity)
    assert new != entity
    row.commit()
    assert app.last_error and session.world.get(new, "Position").x != 9


def test_pending_field_survives_selection_and_global_cancel_apply_save(desktop, tmp_path, monkeypatch):
    app, session = desktop, desktop.session
    first = app.call(session.create_entity, position=(2, 3))
    second = app.call(session.create_entity, position=(4, 5))
    app.call(session.select, first)
    window = app.open_window("Entities")
    key = f"entity.{first}.Position.x"
    row = window.form.rows[key]
    row.input.setText("8")
    app.call(session.select, second)
    app.call(session.select, first)
    assert window.form.rows[key] is row and row.input.text() == "8"
    monkeypatch.setattr(app, "ask_drafts", lambda drafts: "cancel")
    assert not app.document_action("save", tmp_path / "draft.scene.json")
    assert session.world.get(first, "Position").x == 2 and row.pending
    monkeypatch.setattr(app, "ask_drafts", lambda drafts: "apply")
    assert app.document_action("save", tmp_path / "draft.scene.json")
    assert session.world.get(first, "Position").x == 8 and not session.dirty and not app.pending_drafts()


def test_close_and_preview_cancel_preserve_mode_snapshot_and_drafts(desktop, monkeypatch):
    app, session = desktop, desktop.session
    entity = app.call(session.create_entity)
    window = app.open_window("Entities")
    row = window.form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("9")
    monkeypatch.setattr(app, "ask_drafts", lambda drafts: "cancel")
    assert not window.close() and window.isVisible()
    app.actions["step"].trigger()
    assert session.mode == "edit" and row.pending
    row.discard()
    app.actions["play"].trigger()
    snapshot = session._snapshot
    monkeypatch.setattr(app, "ask_unsaved", lambda: "cancel")
    assert not app.request_quit()
    assert session.mode == "play" and session._snapshot is snapshot


def test_failed_save_keeps_prior_dirty_and_invalid_draft_apply_is_atomic(desktop, tmp_path, monkeypatch):
    app, session = desktop, desktop.session
    entity = app.call(session.create_entity, position=(2, 3))
    window = app.open_window("Entities")
    x, y = [window.form.rows[f"entity.{entity}.Position.{a}"] for a in ("x", "y")]
    x.input.setText("8")
    y.input.setText("nan")
    monkeypatch.setattr(app, "ask_drafts", lambda drafts: "apply")
    before = session.history.token
    assert not app.document_action("save", tmp_path / "invalid.scene.json")
    assert session.world.get(entity, "Position").x == 2 and session.history.token == before
    x.discard()
    y.discard()
    monkeypatch.setattr(session, "save_scene", lambda path: (_ for _ in ()).throw(OSError("write failed")))
    assert not app.document_action("save", tmp_path / "failed.scene.json")
    assert session.dirty


def test_window_singletons_reachable_layout_no_scene_dirt_and_text_shortcuts(desktop):
    app, session = desktop, desktop.session
    entity = app.call(session.create_entity, name="Keep")
    window = app.open_window("Entities")
    for role in ("Components", "Systems", "World"):
        assert app.open_window(role) is app.open_window(role)
    assert len(app.windows) == 5 and len(session._listeners) == 1
    window.move(100000, 100000)
    app.ensure_reachable(window)
    assert window.frameGeometry().intersects(app.qt.primaryScreen().availableGeometry())
    token = session.history.token
    row = window.form.rows[f"entity.{entity}.Position.x"]
    row.input.setText("999")
    app.reset_layout()
    assert row.input.text() == "999" and session.history.token == token
    window.show()
    window.activateWindow()
    row.input.setFocus()
    app.qt.processEvents()
    QTest.keyClick(row.input, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(row.input, Qt.Key.Key_Delete)
    assert len(session.world.entities()) == 1 and session.world.is_alive(entity)


def test_dotted_definition_names_and_current_choice_metadata(desktop, clean_components):
    from simworld.editor.schema import ComponentSchema, FieldSchema
    from simworld.registry import COMPONENTS
    app, session = desktop, desktop.session
    session.world.define_layer("heat.grid", default=0)
    session.world.define_terrain("ground.grass", 0)
    session.world.add_system(lambda world: None, name="probe.update")
    world_window = app.open_window("World")
    assert "layer.heat.grid.diffusion" in world_window.layer_form.rows
    assert "terrain.ground.grass.passable" in world_window.terrain_form.rows
    systems = app.open_window("Systems")
    for i in range(systems.tree.topLevelItemCount()):
        item = systems.tree.topLevelItem(i)
        if item.text(1) == "probe.update":
            systems.tree.setCurrentItem(item)
    assert "system.probe.update.enabled" in systems.form.rows
    app.call(session.define_schema, ComponentSchema("NativeChoice", [FieldSchema("state", "choice", "a", choices=["a", "b"])]))
    entity = app.call(session.create_entity, [COMPONENTS.get("NativeChoice").cls()])
    entities = app.open_window("Entities")
    key = f"entity.{entity}.NativeChoice.state"
    row = entities.form.rows[key]
    row.input.setText("b")
    app.call(session.define_schema, ComponentSchema("NativeChoice", [FieldSchema("state", "choice", "a", choices=["a", "b", "c"])]))
    assert row.stale
    row.discard()
    row = entities.form.rows[key]
    row.input.setText("c")
    row.commit()
    assert not app.last_error and session.world.get(entity, "NativeChoice").state == "c"
    app.call(session.define_schema, ComponentSchema("NativeVector", [FieldSchema("axis", "vec2", (1, 2))]))
    entity = app.call(session.create_entity, [COMPONENTS.get("NativeVector").cls()])
    key = f"entity.{entity}.NativeVector.axis"
    row = entities.form.rows[key]
    row.input.setText("4, 5")
    # An external definition replacement can change the value's shape. The
    # native preflight rejects lossy Apply, but stale drafts must still discard.
    app.call(session.define_schema, ComponentSchema("NativeVector", [FieldSchema("axis", "float", 1)]))
    assert row.stale
    row.discard()
    assert entities.form.rows[key].kind == "float" and entities.form.rows[key].input.text() == "1.0"


def test_active_schema_cell_draft_is_detected_by_local_and_global_cancel(desktop, clean_components, monkeypatch):
    from simworld.editor.schema import ComponentSchema, FieldSchema
    from PySide6.QtWidgets import QLineEdit
    app, session = desktop, desktop.session
    app.call(session.define_schema, ComponentSchema("NativeCell", [FieldSchema("value", "float", 1)]))
    window = app.open_window("Components")
    item = next(window.catalog.topLevelItem(i) for i in range(window.catalog.topLevelItemCount())
                if window.catalog.topLevelItem(i).text(0) == "NativeCell")
    window.catalog.setCurrentItem(item)
    assert window.edit_schema_button.isEnabled() and window.delete_schema_button.isEnabled()
    dialog = window.edit_schema()
    dialog.fields.setCurrentCell(0, 2)
    dialog.fields.editItem(dialog.fields.item(0, 2))
    app.qt.processEvents()
    editor = dialog.fields.focusWidget()
    assert isinstance(editor, QLineEdit)
    QTest.keyClick(editor, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(editor, "9")
    assert dialog.fields.item(0, 2).text() != "9"
    assert dialog.pending and dialog.read_schema().field("value").default == 9
    assert dialog in app.pending_drafts()
    token = session.history.token
    monkeypatch.setattr(app, "ask_drafts", lambda drafts: "cancel")
    assert not dialog.close() and dialog.isVisible()
    assert not app.resolve_drafts() and dialog.pending
    assert session.schemas.schemas["NativeCell"].field("value").default == 1
    assert session.history.token == token
