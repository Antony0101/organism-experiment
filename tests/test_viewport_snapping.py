"""Snapping is an explicit workspace preference shared by ghosts and commits."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
from math import floor
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def factory(tmp_path):
    apps = []

    def make():
        world = World(12, 10, seed=7)
        first = world.spawn(Position(3.1, 4.2), name="first")
        second = world.spawn(Position(5.35, 6.9), name="second")
        world.define_prefab("marker", {"Position": {"x": 1, "y": 1}, "Appearance": {}})
        app = DesktopApp(EditorSession(world),
                         settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
        apps.append(app)
        app._snap_test_entities = first, second
        app.session.select([first, second])
        app.main.show()
        app.main.activateWindow()
        app.viewport.setFocus()
        settle(app)
        return app

    yield make
    for app in apps:
        app.shutdown()


def settle(app):
    QTest.qWait(30)
    app.qt.processEvents()
    app.qt.processEvents()
    app.session.viewport.camera.fit(12, 10)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token, session.dirty)


def point(app, x, y):
    sx, sy = app.session.viewport.camera.world_to_screen(x, y)
    return QPoint(round(sx), round(sy))


def positions(session):
    return {entity: (pos.x, pos.y) for entity, pos in session.world.query(Position)}


def enable_snap(app, enabled=True):
    checkbox = app.context_tools.snap
    if checkbox.isChecked() != enabled:
        QTest.mouseClick(checkbox, Qt.MouseButton.LeftButton)
    assert checkbox.isChecked() is enabled and app.viewport.snap_enabled is enabled
    app.viewport.setFocus()
    app.qt.processEvents()


def begin_move(app, endpoint=(4.6, 5.3)):
    first = app._snap_test_entities[0]
    position = app.session.world.get(first, Position)
    start, last = point(app, position.x, position.y), point(app, *endpoint)
    QTest.mousePress(app.viewport, Qt.MouseButton.LeftButton, pos=start)
    QTest.mouseMove(app.viewport, last)
    app.qt.processEvents()
    return start, last


def test_snap_starts_unchecked_and_persists_without_scene_metadata_or_edits(factory):
    app = factory()
    assert not app.viewport.snap_enabled and not app.context_tools.snap.isChecked()
    assert app.context_tools.snap.isVisible() and "cell center" in app.context_tools.snap.text().lower()
    before, metadata = snapshot(app.session), deepcopy(app.session.editor_meta())
    enable_snap(app)
    assert before == snapshot(app.session) and metadata == app.session.editor_meta()
    assert app.settings.value("tools/snap", False, type=bool)
    app.shutdown()
    restarted = factory()
    assert restarted.viewport.snap_enabled and restarted.context_tools.snap.isChecked()
    assert "snap" not in restarted.session.editor_meta()
    before = snapshot(restarted.session)
    enable_snap(restarted, False)
    assert before == snapshot(restarted.session)


@pytest.mark.parametrize("snapped", [False, True])
def test_group_ghost_and_commit_agree_with_fractional_relative_offsets(factory, snapped):
    app = factory()
    session = app.session
    enable_snap(app, snapped)
    first, second = app._snap_test_entities
    before, original = snapshot(session), positions(session)
    start, last = begin_move(app)
    ghost = {entity: (x, y) for entity, x, y in app.viewport.moved_positions()}
    assert set(ghost) == {first, second} and before == snapshot(session)
    assert (ghost[second][0] - ghost[first][0], ghost[second][1] - ghost[first][1]) == pytest.approx((2.25, 2.7))
    if snapped:
        assert ghost[second][0] % 1 == pytest.approx(.5)
        assert ghost[second][1] % 1 == pytest.approx(.5)
    else:
        camera = session.viewport.camera
        a, b = camera.screen_to_world(start.x(), start.y()), camera.screen_to_world(last.x(), last.y())
        assert ghost[first] == pytest.approx((original[first][0] + b[0] - a[0], original[first][1] + b[1] - a[1]))
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    for entity in ghost:
        assert positions(session)[entity] == pytest.approx(ghost[entity])
    assert len(session.history) == 1
    app.call(session.undo)
    assert before == snapshot(session)
    app.call(session.redo)
    for entity in ghost:
        assert positions(session)[entity] == pytest.approx(ghost[entity])


def test_snapped_group_edge_preserves_offsets_and_uses_feasible_primary_center(factory):
    app = factory()
    enable_snap(app)
    first, second = app._snap_test_entities
    before = snapshot(app.session)
    _, last = begin_move(app, (30, 30))
    ghost = {entity: (x, y) for entity, x, y in app.viewport.moved_positions()}
    assert ghost[second] == pytest.approx((11.5, 9.5))
    assert ghost[first] == pytest.approx((9.25, 6.8))
    assert before == snapshot(app.session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    for entity in ghost:
        assert positions(app.session)[entity] == pytest.approx(ghost[entity])
    assert len(app.session.history) == 1


def test_group_with_no_feasible_primary_cell_center_rejects_atomically(factory):
    app = factory()
    session = app.session
    first, second = app._snap_test_entities
    session.world.get(first, Position).x = .1
    session.world.get(second, Position).x = 11.8
    enable_snap(app)
    before = snapshot(session)
    _, last = begin_move(app, (1.1, 5.2))
    assert before == snapshot(session)
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert app.last_error and before == snapshot(session) and len(session.history) == 0
    assert app.viewport._gesture is None


@pytest.mark.parametrize("snapped", [False, True])
def test_prefab_placement_commits_center_or_unsnapped_pointer_and_exact_undo(factory, snapped):
    app = factory()
    session = app.session
    enable_snap(app, snapped)
    app.call(session.set_active_prefab, "marker")
    settle(app)
    assert app.context_tools.snap.isVisible()
    before, original = snapshot(session), set(session.world.entities())
    click = point(app, 7.2, 2.3)
    raw = session.viewport.camera.screen_to_world(click.x(), click.y())
    expected = (floor(raw[0]) + .5, floor(raw[1]) + .5) if snapped else raw
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=click)
    created = set(session.world.entities()) - original
    assert len(created) == 1
    entity = next(iter(created))
    position = session.world.get(entity, Position)
    assert (position.x, position.y) == pytest.approx(expected)
    assert len(session.history) == 1
    app.call(session.undo)
    assert before == snapshot(session)
    app.call(session.redo)
    position = session.world.get(entity, Position)
    assert (position.x, position.y) == pytest.approx(expected)


@pytest.mark.parametrize("location", [(-.2, 1.2), (12.1, 3.2), (3.2, -.1)])
def test_negative_and_outside_prefab_clicks_allocate_nothing(factory, location):
    app = factory()
    enable_snap(app)
    app.call(app.session.set_active_prefab, "marker")
    settle(app)
    before = snapshot(app.session)
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=point(app, *location))
    assert before == snapshot(app.session) and len(app.session.history) == 0


def test_changing_snap_cancels_pending_drag_and_preserves_redo(factory):
    app = factory()
    session = app.session
    app.call(session.rename_entity, app._snap_test_entities[0], "temporary")
    app.call(session.undo)
    before = snapshot(session)
    _, last = begin_move(app)
    assert app.viewport.moved_positions()
    enable_snap(app)
    assert app.viewport._gesture is None and app.viewport.moved_positions() == ()
    assert before == snapshot(session) and session.history.can_redo
    QTest.mouseRelease(app.viewport, Qt.MouseButton.LeftButton, pos=last)
    assert before == snapshot(session) and session.history.can_redo


def test_snap_checkbox_is_hidden_for_paint_tools(factory):
    app = factory()
    assert app.invoke_action("tool.paint")
    app.qt.processEvents()
    assert not app.context_tools.snap.isVisible()
