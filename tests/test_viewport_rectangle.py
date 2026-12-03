"""Rectangle painting previews detached cells and commits exactly one edit."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import numpy as np
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.commands_world import Brush
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    world.define_layer("heat", dtype="int16", default=0).data[:] = np.arange(120, dtype="int16").reshape(10, 12)
    world.spawn(Position(1, 1))
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app.main.show()
    assert app.invoke_action("tool.rectangle")
    app.main.activateWindow()
    app.viewport.setFocus()
    # Showing the main window and changing the visible tool rows schedules
    # nested layouts. Settle them before mapping the gesture to screen pixels.
    QTest.qWait(30)
    app.qt.processEvents()
    app.qt.processEvents()
    app.session.viewport.camera.fit(12, 10)
    yield app
    app.shutdown()


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token)


def point(app, x, y):
    sx, sy = app.session.viewport.camera.world_to_screen(x, y)
    return QPoint(round(sx), round(sy))


def begin_drag(app, start=(2.2, 3.2), end=(5.8, 6.8)):
    first, last = point(app, *start), point(app, *end)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=first)
    QTest.mouseMove(app.viewport, last)
    app.qt.processEvents()
    return first, last


@pytest.mark.parametrize("reverse", [False, True])
@pytest.mark.parametrize("mode", ["set", "add", "erase"])
def test_reverse_rectangle_previews_and_commits_one_exact_undo(desktop, reverse, mode):
    app, session = desktop, desktop.session
    session.brush = Brush("circle", 7, mode, 9)
    before, original = snapshot(session), session.world.layers["heat"].data.copy()
    start, end = ((5.8, 6.8), (2.2, 3.2)) if reverse else ((2.2, 3.2), (5.8, 6.8))
    _, last = begin_drag(app, start, end)
    expected_cells = {(x, y) for y in range(3, 7) for x in range(2, 6)}
    assert set(app.viewport.preview_cells()) == expected_cells
    assert before == snapshot(session) and len(session.history) == 0
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    expected = original.copy()
    expected[3:7, 2:6] = (9 if mode == "set" else original[3:7, 2:6] + 9 if mode == "add" else 0)
    assert np.array_equal(session.world.layers["heat"].data, expected)
    assert len(session.history) == 1 and app.viewport._shape_start is None
    app.call(session.undo)
    assert session.world.layers["heat"].data.tobytes() == original.tobytes()
    assert before == snapshot(session)
    app.call(session.redo)
    assert np.array_equal(session.world.layers["heat"].data, expected)


def test_release_endpoint_is_used_even_without_a_mouse_move(desktop):
    app, session = desktop, desktop.session
    session.brush = Brush("square", 5, "set", 7)
    original = session.world.layers["heat"].data.copy()
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 2.2, 3.2))
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 7.2, 4.2))
    expected = original.copy()
    expected[3:5, 2:8] = 7
    assert np.array_equal(session.world.layers["heat"].data, expected)
    assert len(session.history) == 1


def test_rectangle_clips_outside_release_to_world_bounds(desktop):
    app, session = desktop, desktop.session
    session.brush = Brush("square", 0, "set", 5)
    original = session.world.layers["heat"].data.copy()
    _, last = begin_drag(app, (1.2, 1.2), (-2, -2))
    assert set(app.viewport.preview_cells()) == {(x, y) for y in range(2) for x in range(2)}
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    expected = original.copy()
    expected[:2, :2] = 5
    assert np.array_equal(session.world.layers["heat"].data, expected)
    assert len(session.history) == 1


@pytest.mark.parametrize("cancel", ["escape", "focus", "hide", "resize", "tool", "modal", "play"])
def test_incomplete_rectangle_cancels_without_world_or_history_changes(desktop, cancel):
    app, session = desktop, desktop.session
    before = snapshot(session)
    _, last = begin_drag(app)
    assert app.viewport._shape_start is not None and app.viewport.preview_cells()
    if cancel == "escape":
        QTest.keyClick(app.viewport, Qt.Key.Key_Escape)
    elif cancel == "focus":
        app.open_window("Entities")
    elif cancel == "hide":
        app.viewport.hide()
    elif cancel == "resize":
        app.main.resize(app.main.width() + 50, app.main.height() + 50)
    elif cancel == "tool":
        assert app.invoke_action("tool.select")
    elif cancel == "play":
        app.call(session.play)
    else:
        with app.modal_operation():
            pass
    app.qt.processEvents()
    assert app.viewport._shape_start is None and app.viewport._shape_end is None
    assert not session._pointer_active and app.viewport._gesture is None
    assert before == snapshot(session) and len(session.history) == 0
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert before == snapshot(session) and len(session.history) == 0


def test_rectangle_has_relevant_controls_and_preview_mode_gate(desktop):
    app, session = desktop, desktop.session
    tools = app.context_tools
    assert app.current_tool == "rectangle" and session.tool == "paint"
    assert tools.paint_controls.isVisible()
    assert tools.layers.isVisible() and tools.value.isVisible() and tools.mode.isVisible()
    assert not tools.radius.isVisible() and not tools.shape.isVisible()
    assert not any(label.isVisible() for label in tools.findChildren(QLabel) if label.text() in ("Radius", "Shape"))
    before = snapshot(session)
    app.call(session.play)
    assert not app.invoke_action("tool.rectangle") and not tools.paint_controls.isEnabled()
    app.call(session.stop)
    assert before == snapshot(session)
