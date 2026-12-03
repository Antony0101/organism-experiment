"""Native box selection updates the shared selection without editing the world."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest

from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    first = world.spawn(Position(3, 4), name="first")
    second = world.spawn(Position(5, 6), name="second")
    outside = world.spawn(Position(9, 8), name="outside")
    stale = world.spawn(Position(4, 5), name="stale")
    world.despawn(stale)
    reused = world.spawn(Position(4, 5), name="reused")
    invisible = world.spawn(Position(-20, -20), name="offscreen")
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app._box_test_entities = first, second, reused, outside, stale, invisible
    app.main.show()
    assert app.invoke_action("tool.box")
    app.main.activateWindow()
    app.viewport.setFocus()
    settle(app)
    yield app
    app.shutdown()


def settle(app):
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


def begin_box(app, first=None, last=None, modifiers=Qt.KeyboardModifier.NoModifier):
    first = point(app, 2.2, 3.2) if first is None else first
    last = point(app, 5.8, 6.8) if last is None else last
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, modifiers, first)
    QTest.mouseMove(app.viewport, last)
    app.qt.processEvents()
    return first, last


@pytest.mark.parametrize("reverse", [False, True])
def test_box_preview_selects_live_full_ids_only_on_release(desktop, reverse):
    app, session = desktop, desktop.session
    first, second, reused, outside, stale, invisible = app._box_test_entities
    before = snapshot(session)
    start, end = point(app, 2.2, 3.2), point(app, 5.8, 6.8)
    if reverse:
        start, end = end, start
    _, end = begin_box(app, start, end)
    assert app.viewport._gesture == "box" and app.viewport._box_start is not None
    assert session.selection == [] and before == snapshot(session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=end)
    assert session.selection == sorted([first, second, reused])
    assert stale not in session.selection and outside not in session.selection and invisible not in session.selection
    assert app.viewport._box_start is None and app.viewport._box_end is None
    assert app.viewport._gesture is None and not session._pointer_active
    assert before == snapshot(session) and len(session.history) == 0


def test_shift_box_unions_existing_selection_and_reselects_primary_once(desktop):
    app, session = desktop, desktop.session
    first, second, reused, outside, *_ = app._box_test_entities
    session.select([outside, first])
    before = snapshot(session)
    _, last = begin_box(app, modifiers=Qt.KeyboardModifier.ShiftModifier)
    assert session.selection == [outside, first]
    # The press modifier defines the gesture, including when Shift is released.
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    expected = [outside] + sorted([first, second, reused])
    assert session.selection == expected and session.primary == expected[-1]
    assert before == snapshot(session)


@pytest.mark.parametrize("shift", [False, True])
def test_empty_box_replaces_or_preserves_selection_according_to_shift(desktop, shift):
    app, session = desktop, desktop.session
    selected = app._box_test_entities[0]
    session.select(selected)
    before = snapshot(session)
    _, last = begin_box(app, point(app, .2, .2), point(app, 1.2, 1.2),
                        Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert session.selection == ([selected] if shift else [])
    assert before == snapshot(session)


def test_release_endpoint_is_used_when_no_final_move_was_delivered(desktop):
    app, session = desktop, desktop.session
    first, second, reused, *_ = app._box_test_entities
    before = snapshot(session)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 2.2, 3.2))
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 5.8, 6.8))
    assert session.selection == sorted([first, second, reused])
    assert before == snapshot(session)


def test_box_clips_to_canvas_and_never_selects_offscreen_entity(desktop):
    app, session = desktop, desktop.session
    first, second, reused, outside, stale, invisible = app._box_test_entities
    before = snapshot(session)
    # QTest treats QPoint(0, 0) as its default center position.
    _, last = begin_box(app, QPoint(1, 1), QPoint(app.viewport.width() + 80, app.viewport.height() + 80))
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert session.selection == sorted([first, second, reused, outside])
    assert stale not in session.selection and invisible not in session.selection
    assert before == snapshot(session)


def test_hidden_entity_display_excludes_all_box_hits(desktop):
    app, session = desktop, desktop.session
    session.viewport.settings.show_entities = False
    session.select(app._box_test_entities[0])
    before = snapshot(session)
    _, last = begin_box(app)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert session.selection == [] and before == snapshot(session)


@pytest.mark.parametrize("mode", ["preview", "paused"])
def test_box_remains_available_while_simulation_state_is_read_only(desktop, mode):
    app, session = desktop, desktop.session
    app.call(session.play)
    if mode == "paused":
        app.call(session.pause)
    assert app.invoke_action("tool.box")
    settle(app)
    before = snapshot(session)
    _, last = begin_box(app)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert len(session.selection) == 3 and before == snapshot(session)
    assert session.mode == ("play" if mode == "preview" else mode) and len(session.history) == 0


def test_visible_canvas_edges_are_half_open_even_when_marquee_extends_beyond_them(desktop):
    app, session = desktop, desktop.session
    camera = session.viewport.camera
    camera.cx = camera.cy = 0
    camera.zoom = 1
    width, height = camera.width, camera.height
    entities = [session.world.spawn(Position(*camera.screen_to_world(x, y)))
                for x, y in ((0, height / 2), (width - 1, height / 2),
                             (width, height / 2), (width / 2, height))]
    before = snapshot(session)
    _, last = begin_box(app, QPoint(-10, -10), QPoint(width + 80, height + 80))
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert entities[0] in session.selection and entities[1] in session.selection
    assert entities[2] not in session.selection and entities[3] not in session.selection
    assert before == snapshot(session)


@pytest.mark.parametrize("cancel", ["escape", "focus", "hide", "resize", "wheel", "tool", "modal"])
def test_incomplete_box_cancels_without_replacing_selection_or_editing_world(desktop, cancel):
    app, session = desktop, desktop.session
    selected = app._box_test_entities[3]
    session.select(selected)
    before = snapshot(session)
    _, last = begin_box(app)
    if cancel == "escape":
        QTest.keyClick(app.viewport, Qt.Key.Key_Escape)
    elif cancel == "focus":
        app.open_window("Entities")
    elif cancel == "hide":
        app.viewport.hide()
    elif cancel == "resize":
        app.main.resize(app.main.width() + 50, app.main.height() + 50)
    elif cancel == "wheel":
        pos = QPointF(last)
        event = QWheelEvent(pos, QPointF(app.viewport.mapToGlobal(last)), QPoint(), QPoint(0, 120),
                            Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                            Qt.ScrollPhase.NoScrollPhase, False)
        app.qt.sendEvent(app.viewport, event)
    elif cancel == "tool":
        assert app.invoke_action("tool.select")
    else:
        with app.modal_operation():
            pass
    app.qt.processEvents()
    assert app.viewport._box_start is None and app.viewport._box_end is None
    assert app.viewport._gesture is None and session.selection == [selected]
    assert before == snapshot(session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert session.selection == [selected] and before == snapshot(session)


def test_document_replacement_cancels_box_and_ignores_old_release(desktop, tmp_path):
    app = desktop
    _, last = begin_box(app)
    destination = tmp_path / "replacement.scene.json"
    EditorSession(World(4, 4)).save_scene(destination)
    assert app.document_action("open", destination)
    assert app.viewport._box_start is None and app.viewport._box_end is None
    assert app.viewport._gesture is None and app.current_tool == "select"
    before = snapshot(app.session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert app.session.selection == [] and before == snapshot(app.session)


def test_m_shortcut_shows_box_instructions_and_hides_paint_controls(desktop):
    app = desktop
    assert app.invoke_action("tool.select")
    settle(app)
    app.viewport.setFocus()
    QTest.keyClick(app.viewport, Qt.Key.Key_M)
    assert app.current_tool == "box" and app.session.tool == "select"
    assert app.context_tools.tool.currentData() == "box"
    assert app.context_tools.selection_help.isVisible()
    assert "box" in app.context_tools.selection_help.text().lower()
    assert not app.context_tools.paint_controls.isVisible()
