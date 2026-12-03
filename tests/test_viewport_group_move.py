"""Native selection drags preview a bounded group and commit one atomic move."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Appearance, Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    first = world.spawn(Position(3, 4), Appearance((50, 100, 150), 1), name="first")
    second = world.spawn(Position(5, 6), Appearance((150, 100, 50), 1), name="second")
    outside = world.spawn(Position(9, 8), name="outside")
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app._move_test_entities = first, second, outside
    app.session.select([first, second])
    app.main.show()
    assert app.invoke_action("tool.select")
    app.main.activateWindow()
    app.viewport.setFocus()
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


def positions(session):
    return {entity: (position.x, position.y) for entity, position in session.world.query(Position)}


def component_refs(session):
    return {(entity, name): component for entity in session.world.entities()
            for name, component in session.world.components_of(entity).items()}


def assert_same_refs(session, refs):
    assert refs.keys() == component_refs(session).keys()
    for (entity, name), component in refs.items():
        assert session.world.get(entity, name) is component


def begin_move(app, end=(4.5, 5.5), *, move=True):
    first, last = point(app, 3, 4), point(app, *end)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=first)
    if move:
        QTest.mouseMove(app.viewport, last)
        app.qt.processEvents()
    return first, last


@pytest.mark.parametrize("single", [False, True])
def test_drag_ghost_is_detached_and_commits_one_exact_undo_redo(desktop, single):
    app, session = desktop, desktop.session
    first, second, outside = app._move_test_entities
    if single:
        session.select(first)
    selected = list(session.selection)
    original, refs, before = positions(session), component_refs(session), snapshot(session)
    start, last = begin_move(app)
    assert app.viewport._gesture == "translate"
    ghost = {entity: (x, y) for entity, x, y in app.viewport.moved_positions()}
    assert set(ghost) == set(selected)
    camera = session.viewport.camera
    a, b = camera.screen_to_world(start.x(), start.y()), camera.screen_to_world(last.x(), last.y())
    delta = b[0] - a[0], b[1] - a[1]
    for entity in selected:
        assert ghost[entity] == pytest.approx((original[entity][0] + delta[0], original[entity][1] + delta[1]))
    assert before == snapshot(session) and positions(session) == original
    assert_same_refs(session, refs)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    committed = positions(session)
    for entity in selected:
        assert committed[entity] == pytest.approx(ghost[entity])
    assert committed[outside] == original[outside]
    assert len(session.history) == 1 and session.history.undo_label == "Move selected entities"
    assert app.viewport._gesture is None and app.viewport.moved_positions() == ()
    assert_same_refs(session, refs)
    app.call(session.undo)
    assert before == snapshot(session) and positions(session) == original
    assert_same_refs(session, refs)
    app.call(session.redo)
    assert positions(session) == committed
    assert_same_refs(session, refs)


def test_release_endpoint_controls_final_move_without_a_move_event(desktop):
    app, session = desktop, desktop.session
    original = positions(session)
    start, last = begin_move(app, move=False)
    assert positions(session) == original and len(session.history) == 0
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    camera = session.viewport.camera
    a, b = camera.screen_to_world(start.x(), start.y()), camera.screen_to_world(last.x(), last.y())
    for entity in session.selection:
        assert positions(session)[entity] == pytest.approx((original[entity][0] + b[0] - a[0], original[entity][1] + b[1] - a[1]))
    assert len(session.history) == 1


def test_outside_release_clamps_one_shared_delta_and_preserves_group_offsets(desktop):
    app, session = desktop, desktop.session
    first, second, outside = app._move_test_entities
    original, before = positions(session), snapshot(session)
    _, last = begin_move(app, (-20, 30))
    ghost = {entity: (x, y) for entity, x, y in app.viewport.moved_positions()}
    assert ghost[first] == pytest.approx((0, 8))
    assert ghost[second] == pytest.approx((2, 10))
    assert all(0 <= x < session.world.width and 0 <= y < session.world.height
               for x, y in ghost.values())
    assert before == snapshot(session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    moved = positions(session)
    assert moved[first] == pytest.approx(ghost[first]) and moved[second] == pytest.approx(ghost[second])
    assert (moved[second][0] - moved[first][0], moved[second][1] - moved[first][1]) == pytest.approx((2, 2))
    assert moved[outside] == original[outside] and len(session.history) == 1
    app.call(session.undo)
    assert before == snapshot(session)


def test_click_without_translation_does_not_create_history(desktop):
    app, session = desktop, desktop.session
    before = snapshot(session)
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, 3, 4))
    assert len(session.selection) == 2 and len(session.history) == 0
    assert before == snapshot(session)


def test_shift_point_toggle_and_empty_click_keep_existing_selection_rules(desktop):
    app, session = desktop, desktop.session
    first, second, outside = app._move_test_entities
    before = snapshot(session)
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.ShiftModifier, point(app, 3, 4))
    assert session.selection == [second] and app.viewport.moved_positions() == ()
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.ShiftModifier, point(app, 9, 8))
    assert session.selection == [second, outside]
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, .5, .5))
    assert session.selection == []
    assert before == snapshot(session) and len(session.history) == 0


@pytest.mark.parametrize("cancel", ["escape", "focus", "hide", "resize", "tool", "modal", "mode", "selection"])
def test_cancelled_drag_keeps_world_references_rng_and_redo(desktop, cancel):
    app, session = desktop, desktop.session
    first, second, outside = app._move_test_entities
    app.call(session.rename_entity, outside, "temporary")
    app.call(session.undo)
    assert session.history.can_redo
    before, refs = snapshot(session), component_refs(session)
    _, last = begin_move(app)
    assert app.viewport.moved_positions()
    if cancel == "escape":
        QTest.keyClick(app.viewport, Qt.Key.Key_Escape)
    elif cancel == "focus":
        app.open_window("Entities")
    elif cancel == "hide":
        app.viewport.hide()
    elif cancel == "resize":
        app.main.resize(app.main.width() + 50, app.main.height() + 50)
    elif cancel == "tool":
        assert app.invoke_action("tool.box")
    elif cancel == "mode":
        app.call(session.play)
    elif cancel == "selection":
        app.call(session.select, outside)
    else:
        with app.modal_operation():
            pass
    app.qt.processEvents()
    assert app.viewport._gesture is None and app.viewport.moved_positions() == ()
    assert before == snapshot(session) and session.history.can_redo
    assert_same_refs(session, refs)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert before == snapshot(session) and session.history.can_redo


@pytest.mark.parametrize("invalid", ["stale", "missing_position"])
def test_invalidated_target_rejects_whole_move_before_writing_another_target(desktop, invalid):
    app, session = desktop, desktop.session
    first, second, _ = app._move_test_entities
    _, last = begin_move(app)
    original_first = positions(session)[first]
    if invalid == "stale":
        session.world.despawn(second)
    else:
        session.world.remove(second, Position)
    before, refs = snapshot(session), component_refs(session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert app.last_error and before == snapshot(session)
    assert positions(session)[first] == original_first and len(session.history) == 0
    assert_same_refs(session, refs)


def test_preview_point_selection_changes_selection_without_dragging(desktop):
    app, session = desktop, desktop.session
    app.call(session.play)
    session.select([])
    before = snapshot(session)
    _, last = begin_move(app)
    assert app.viewport._gesture != "translate" and app.viewport.moved_positions() == ()
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert session.selection == [app._move_test_entities[0]]
    assert before == snapshot(session) and len(session.history) == 0


def test_opening_another_document_cancels_group_ghost(desktop, tmp_path):
    app = desktop
    _, last = begin_move(app)
    destination = tmp_path / "replacement.scene.json"
    EditorSession(World(4, 4)).save_scene(destination)
    assert app.document_action("open", destination)
    assert app.viewport._gesture is None and app.viewport.moved_positions() == ()
    before = snapshot(app.session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert before == snapshot(app.session) and app.session.selection == []
