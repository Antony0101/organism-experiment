"""Native line gestures use previews, single commits and explicit cancellation."""
import numpy as np
import pytest

pytest.importorskip('PySide6')
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from simworld.editor import Brush
from tests.test_viewport_rectangle import desktop, snapshot, point


def line_tool(app):
    assert app.invoke_action('tool.line')
    app.qt.processEvents()
    app.qt.processEvents()
    app.session.viewport.camera.fit(12, 10)


@pytest.mark.parametrize('shape', ['circle', 'square'])
@pytest.mark.parametrize('mode', ['set', 'add', 'erase'])
def test_single_motion_line_matches_ghost_and_exact_one_undo(desktop, shape, mode):
    app, session = desktop, desktop.session
    session.brush = Brush(shape, .8, mode, 9)
    line_tool(app)
    before, original = snapshot(session), session.world.layers['heat'].data.copy()
    first, last = point(app, .8, 8.2), point(app, 10.8, 1.2)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=first)
    QTest.mouseMove(app.viewport, last)
    app.qt.processEvents()
    cells = app.viewport.preview_cells()
    assert cells and (0, 8) in cells and (10, 1) in cells
    assert before == snapshot(session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    expected = original.copy()
    for x, y in cells:
        expected[y, x] = 9 if mode == 'set' else original[y, x] + 9 if mode == 'add' else 0
    assert np.array_equal(session.world.layers['heat'].data, expected)
    assert len(session.history) == 1 and session.history.undo_label == 'Paint line'
    app.call(session.undo)
    assert before == snapshot(session)
    app.call(session.redo)
    assert np.array_equal(session.world.layers['heat'].data, expected)


def test_release_without_move_uses_actual_endpoint_and_context_fields(desktop):
    app, session = desktop, desktop.session
    session.brush = Brush(radius=0, value=5)
    line_tool(app)
    assert app.context_tools.radius.isVisible() and app.context_tools.shape.isVisible()
    assert session.tool == 'paint' and app.current_tool == 'line'
    first, last = point(app, 2.5, 4.5), point(app, 9.5, 4.5)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=first)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert np.all(session.world.layers['heat'].data[4, 2:10] == 5)
    assert len(session.history) == 1


@pytest.mark.parametrize('cancel', ['escape', 'focus', 'hide', 'resize', 'tool', 'modal', 'play', 'layer', 'brush'])
def test_line_cancel_preserves_world_rng_history_and_redo(desktop, cancel):
    app, session = desktop, desktop.session
    session.paint_at(1.5, 1.5)
    session.pointer_up()
    app.call(session.undo)
    line_tool(app)
    before, redo = snapshot(session), tuple(session.history._redo)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 2.5, 2.5))
    QTest.mouseMove(app.viewport, point(app, 8.5, 6.5))
    app.qt.processEvents()
    assert app.viewport.preview_cells()
    if cancel == 'escape':
        QTest.keyClick(app.viewport, Qt.Key.Key_Escape)
    elif cancel == 'focus':
        app.open_window('Entities')
    elif cancel == 'hide':
        app.viewport.hide()
    elif cancel == 'resize':
        app.main.resize(app.main.width() + 50, app.main.height() + 50)
    elif cancel == 'tool':
        app.invoke_action('tool.select')
    elif cancel == 'play':
        app.call(session.play)
    elif cancel == 'layer':
        session.active_layer = 'absent'
        app.refresh()
    elif cancel == 'brush':
        session.brush = Brush(value=8)
        app.refresh()
    else:
        with app.modal_operation():
            pass
    app.qt.processEvents()
    assert app.viewport._gesture is None and app.viewport._shape_start is None
    assert before == snapshot(session) and tuple(session.history._redo) == redo
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 8.5, 6.5))
    assert before == snapshot(session)


def test_line_action_is_blocked_in_preview_and_transient_tool_does_not_serialize(desktop):
    app, session = desktop, desktop.session
    line_tool(app)
    assert session.editor_meta()['tool'] == 'paint'
    before = snapshot(session)
    app.call(session.play)
    assert not app.invoke_action('tool.line')
    assert not app.context_tools.paint_controls.isEnabled()
    app.call(session.stop)
    assert before == snapshot(session)
