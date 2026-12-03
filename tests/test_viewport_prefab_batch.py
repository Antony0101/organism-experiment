"""Count and spacing preview a bounded prefab batch committed as one edit."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
from math import floor
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Position, World
from simworld.errors import SimWorldError
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    existing = world.spawn(Position(1, 1), name="existing")
    calls = {"factory": 0, "constructor": 0, "fail_at": None}

    def factory():
        calls["factory"] += 1
        world.resources["rng"].random()
        return [7, 8]

    @component(name="PrefabBatchCounter", category="tests")
    class PrefabBatchCounter:
        trail: list = prop(default_factory=factory)

        def __post_init__(self):
            calls["constructor"] += 1
            world.resources["rng"].random()
            if calls["constructor"] == calls["fail_at"]:
                raise ValueError("deliberate second constructor failure")

    world.define_prefab("markers", {"Position": {}, "Appearance": {}, "PrefabBatchCounter": {}})
    calls["factory"] = calls["constructor"] = 0
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app._batch_test_calls = calls
    app._batch_existing = existing
    app.session.select(existing)
    app.main.show()
    app.call(app.session.set_active_prefab, "markers")
    app.main.activateWindow()
    app.viewport.setFocus()
    settle(app)
    yield app
    app.shutdown()
    COMPONENTS._items.pop("PrefabBatchCounter", None)


def settle(app):
    QTest.qWait(30)
    app.qt.processEvents()
    app.qt.processEvents()
    app.session.viewport.camera.fit(12, 10)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token,
            deepcopy(session.world._alloc.to_dict()), session.dirty)


def configure(app, count=3, spacing=(1, 0), snap=False):
    app.context_tools.count.setValue(count)
    app.context_tools.spacing_x.setValue(spacing[0])
    app.context_tools.spacing_y.setValue(spacing[1])
    app.context_tools.snap.setChecked(snap)
    app.viewport.setFocus()
    settle(app)


def hover(app, x=3.2, y=4.3):
    sx, sy = app.session.viewport.camera.world_to_screen(x, y)
    point = QPoint(round(sx), round(sy))
    QTest.mouseMove(app.viewport, QPoint(1, 1))
    QTest.mouseMove(app.viewport, point)
    QTest.qWait(20)
    app.qt.processEvents()
    return point


def test_count_spacing_controls_are_bounded_and_scene_neutral(desktop):
    app, session = desktop, desktop.session
    tools = app.context_tools
    assert tools.count.value() == app.viewport.placement_count == 1
    assert app.viewport.placement_spacing == (1, 0)
    assert tools.count.minimum() == 1 and tools.count.maximum() == 100
    assert not tools.spacing_controls.isVisible()
    before, metadata = snapshot(session), deepcopy(session.editor_meta())
    tools.count.setValue(101)
    tools.spacing_x.setValue(-.25)
    tools.spacing_y.setValue(.6)
    app.qt.processEvents()
    assert app.viewport.placement_count == tools.count.value() == 100
    assert app.viewport.placement_spacing == (-.25, .6)
    assert tools.spacing_controls.isVisible()
    assert tools.spacing_x.minimum() < 0 and tools.spacing_y.minimum() < 0
    assert before == snapshot(session) and metadata == session.editor_meta()
    assert app._batch_test_calls["factory"] == app._batch_test_calls["constructor"] == 0
    tools.count.setValue(0)
    assert app.viewport.placement_count == 1 and not tools.spacing_controls.isVisible()


@pytest.mark.parametrize("snap,spacing", [(False, (1.25, .4)), (True, (-.25, .6)), (True, (0, 0))])
def test_batch_ghost_matches_all_created_positions_with_one_exact_undo_redo(desktop, snap, spacing):
    app, session = desktop, desktop.session
    configure(app, spacing=spacing, snap=snap)
    before, existing_ref = snapshot(session), session.world.get(app._batch_existing, Position)
    point = hover(app, 5.2, 4.3)
    ghosts = app.viewport.placement_previews()
    assert len(ghosts) == 3 and app.viewport.placement_preview() == ghosts[0]
    raw = session.viewport.camera.screen_to_world(point.x(), point.y())
    anchor = (floor(raw[0]) + .5, floor(raw[1]) + .5) if snap else raw
    expected = [(anchor[0] + index * spacing[0], anchor[1] + index * spacing[1]) for index in range(3)]
    for ghost, position in zip(ghosts, expected):
        assert ghost.position == pytest.approx(position)
    if snap and spacing == (-.25, .6):
        assert ghosts[1].position[0] % 1 != pytest.approx(.5)  # Only the anchor snaps.
    assert "Batch of 3" in app.context_tools.message.text()
    assert before == snapshot(session)
    assert app._batch_test_calls["factory"] == app._batch_test_calls["constructor"] == 0
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=point)
    assert not app.last_error
    created = list(session.selection)
    assert len(created) == 3 and app._batch_existing not in created
    assert len(session.history) == 1 and session.history.undo_label == "Place prefab batch"
    for entity, position in zip(created, expected):
        actual = session.world.get(entity, Position)
        assert (actual.x, actual.y) == pytest.approx(position)
    assert session.world.get(app._batch_existing, Position) is existing_ref
    assert app._batch_test_calls["factory"] == app._batch_test_calls["constructor"] == 3
    assert before[2] == session.world.resources["rng"].bit_generator.state
    app.call(session.undo)
    assert before == snapshot(session)
    app.call(session.redo)
    assert app._batch_test_calls["factory"] == app._batch_test_calls["constructor"] == 3
    assert all(session.world.is_alive(entity) for entity in created)
    for entity, position in zip(created, expected):
        actual = session.world.get(entity, Position)
        assert (actual.x, actual.y) == pytest.approx(position)


@pytest.mark.parametrize("anchor,spacing", [((3.2, 4.3), (4.5, 0)), ((.2, 4.3), (-.4, 0)), ((3.2, .2), (0, -.4))])
def test_one_outside_member_rejects_whole_batch_before_any_factory(desktop, anchor, spacing):
    app, session = desktop, desktop.session
    configure(app, spacing=spacing)
    before, selection = snapshot(session), list(session.selection)
    point = hover(app, *anchor)
    with pytest.raises(SimWorldError):
        app.viewport.placement_previews()
    assert app.context_tools.message.text()
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=point)
    assert app.last_error and before == snapshot(session) and session.selection == selection
    assert app._batch_test_calls["factory"] == app._batch_test_calls["constructor"] == 0


def test_late_constructor_failure_restores_allocator_stores_rng_selection_and_redo(desktop):
    app, session = desktop, desktop.session
    configure(app)
    app.call(session.rename_entity, app._batch_existing, "temporary")
    app.call(session.undo)
    assert session.history.can_redo
    app._batch_test_calls["fail_at"] = 2
    before, selection = snapshot(session), list(session.selection)
    point = hover(app)
    assert len(app.viewport.placement_previews()) == 3
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=point)
    assert app.last_error and "constructor" in app.last_error
    assert before == snapshot(session) and session.selection == selection and session.history.can_redo
    assert app._batch_test_calls["factory"] == app._batch_test_calls["constructor"] == 2


def test_preview_disables_batch_controls_and_rejects_allocation(desktop):
    app, session = desktop, desktop.session
    configure(app)
    point = hover(app)
    app.call(session.play)
    before = snapshot(session)
    assert not app.context_tools.count.isEnabled()
    assert not app.context_tools.spacing_x.isEnabled() and not app.context_tools.spacing_y.isEnabled()
    assert app.viewport.placement_previews() == ()
    app.call(app.viewport.place_at, point.x(), point.y())
    assert app.last_error and before == snapshot(session)
    assert app._batch_test_calls["factory"] == app._batch_test_calls["constructor"] == 0


def test_maximum_count_can_preview_overlapping_instances_without_allocating(desktop):
    app, session = desktop, desktop.session
    configure(app, count=100, spacing=(0, 0))
    before = snapshot(session)
    hover(app)
    previews = app.viewport.placement_previews()
    assert len(previews) == 100 and len({preview.position for preview in previews}) == 1
    assert before == snapshot(session)
    assert app._batch_test_calls["factory"] == app._batch_test_calls["constructor"] == 0
