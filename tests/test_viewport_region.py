"""A native region selection is a preference; an explicit fill is one edit."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import numpy as np
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.commands_world import Brush
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    world.define_layer("heat", dtype="int16", default=0).data[:] = np.arange(120, dtype="int16").reshape(10, 12)
    world.define_layer("flow", dtype="float32", default=(0, 0), shape=(2,)).data[:] = [2.5, -1.25]
    world.spawn(Position(1, 1))
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app.call(app.session.set_active_layer, "heat")
    app.main.show()
    assert app.invoke_action("tool.region")
    app.main.activateWindow()
    app.viewport.setFocus()
    settle(app)
    yield app
    app.shutdown()


def settle(app):
    # Tool rows trigger nested layouts; only map world positions afterwards.
    QTest.qWait(30)
    app.qt.processEvents()
    app.qt.processEvents()
    app.session.viewport.camera.fit(12, 10)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token)


def point(app, x, y):
    sx, sy = app.session.viewport.camera.world_to_screen(x, y)
    return QPoint(round(sx), round(sy))


def select_region(app, start=(2.2, 3.2), end=(5.8, 6.8), *, move=True):
    first, last = point(app, *start), point(app, *end)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=first)
    if move:
        QTest.mouseMove(app.viewport, last)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    app.qt.processEvents()


@pytest.mark.parametrize("reverse", [False, True])
def test_region_selection_and_persistent_ghost_do_not_edit_world(desktop, reverse):
    app, session = desktop, desktop.session
    before = snapshot(session)
    start, end = ((5.8, 6.8), (2.2, 3.2)) if reverse else ((2.2, 3.2), (5.8, 6.8))
    select_region(app, start, end)
    assert app.viewport.region_bounds == (2, 3, 6, 7)
    assert app.viewport._region_layer == "heat"
    assert set(app.viewport.preview_cells()) == {(x, y) for y in range(3, 7) for x in range(2, 6)}
    assert app.viewport._shape_start is None and app.viewport._gesture is None
    assert app.context_tools.region_controls.isVisible() and app.context_tools.fill_button.isEnabled()
    assert before == snapshot(session) and len(session.history) == 0
    QTest.mouseMove(app.viewport, point(app, 9, 8))
    assert app.viewport.region_bounds == (2, 3, 6, 7)
    assert before == snapshot(session)


@pytest.mark.parametrize("layer,value", [("heat", 9), ("flow", [4, 3])])
@pytest.mark.parametrize("mode", ["set", "add", "erase"])
def test_fill_uses_selected_layer_and_mode_as_one_exact_undo(desktop, layer, value, mode):
    app, session = desktop, desktop.session
    app.call(session.set_active_layer, layer)
    session.brush = Brush("circle", 5, mode, value)
    app.refresh()
    select_region(app)
    before, original = snapshot(session), session.world.layers[layer].data.copy()
    QTest.mouseClick(app.context_tools.fill_button, Qt.MouseButton.LeftButton)
    assert not app.last_error
    expected = original.copy()
    expected[3:7, 2:6] = (value if mode == "set" else original[3:7, 2:6] + value if mode == "add" else 0)
    assert np.array_equal(session.world.layers[layer].data, expected)
    assert len(session.history) == 1 and app.viewport.region_bounds == (2, 3, 6, 7)
    app.call(session.undo)
    assert session.world.layers[layer].data.tobytes() == original.tobytes()
    assert before == snapshot(session)
    app.call(session.redo)
    assert np.array_equal(session.world.layers[layer].data, expected)


def test_region_release_endpoint_clips_to_world_without_requiring_move(desktop):
    app, session = desktop, desktop.session
    before = snapshot(session)
    select_region(app, (1.2, 1.2), (-3.2, -2.2), move=False)
    assert app.viewport.region_bounds == (0, 0, 2, 2)
    assert set(app.viewport.preview_cells()) == {(0, 0), (1, 0), (0, 1), (1, 1)}
    assert before == snapshot(session)


def test_invalid_fill_preserves_redo_world_rng_and_selection(desktop):
    app, session = desktop, desktop.session
    select_region(app)
    session.brush = Brush("square", 0, "set", 7)
    assert app.invoke_action("fill_region")
    app.call(session.undo)
    assert session.history.can_redo
    before = snapshot(session)
    session.brush = Brush("square", 0, "set", [1, 2])
    assert not app.invoke_action("fill_region")
    assert app.last_error and before == snapshot(session)
    assert session.history.can_redo and app.viewport.region_bounds == (2, 3, 6, 7)
    app.call(session.redo)
    assert np.all(session.world.layers["heat"].data[3:7, 2:6] == 7)


@pytest.mark.parametrize("cancel", ["escape", "clear"])
def test_cancel_or_clear_does_not_apply_fill(desktop, cancel):
    app, session = desktop, desktop.session
    before = snapshot(session)
    if cancel == "clear":
        select_region(app)
        QTest.mouseClick(app.context_tools.clear_region, Qt.MouseButton.LeftButton)
    else:
        QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 2.2, 3.2))
        QTest.mouseMove(app.viewport, point(app, 5.8, 6.8))
        QTest.keyClick(app.viewport, Qt.Key.Key_Escape)
        QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 5.8, 6.8))
    assert app.viewport.region_bounds is None and app.viewport._shape_start is None
    assert not app.context_tools.fill_button.isEnabled()
    assert before == snapshot(session)
    assert not app.invoke_action("fill_region") and app.last_error
    assert before == snapshot(session)


def test_preview_mode_blocks_region_fill_and_restores_edit_snapshot(desktop):
    app, session = desktop, desktop.session
    select_region(app)
    before = snapshot(session)
    app.call(session.play)
    assert not app.invoke_action("tool.region")
    assert not app.invoke_action("fill_region") and not app.context_tools.fill_button.isEnabled()
    assert not app.viewport.preview_cells()
    app.call(session.stop)
    assert before == snapshot(session)


def test_layer_and_document_changes_clear_region_instead_of_retargeting_it(desktop, tmp_path):
    app, session = desktop, desktop.session
    select_region(app)
    app.call(session.set_active_layer, "flow")
    assert app.viewport.region_bounds is None and app.viewport._region_layer is None
    assert not app.context_tools.fill_button.isEnabled()
    select_region(app)
    destination = tmp_path / "replacement.scene.json"
    EditorSession(World(4, 4)).save_scene(destination)
    assert app.document_action("open", destination)
    assert app.viewport.region_bounds is None and app.viewport._region_layer is None
    assert app.current_tool == app.session.tool == "select"
    assert not app.context_tools.fill_button.isEnabled()


def test_g_shortcut_exposes_only_relevant_region_controls(desktop):
    app = desktop
    assert app.invoke_action("tool.select")
    settle(app)
    app.viewport.setFocus()
    QTest.keyClick(app.viewport, Qt.Key.Key_G)
    assert app.current_tool == "region" and app.session.tool == "paint"
    assert app.context_tools.tool.currentData() == "region"
    assert app.context_tools.region_controls.isVisible() and app.context_tools.paint_controls.isVisible()
    assert not app.context_tools.radius.isVisible() and not app.context_tools.shape.isVisible()
    assert not app.context_tools.field_labels["Radius"].isVisible()
    assert not app.context_tools.field_labels["Shape"].isVisible()
