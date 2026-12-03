"""Prefab hover ghosts use detached metadata and share placement coordinates."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import numpy as np
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtTest import QTest

from simworld import Position, World
from simworld.errors import SimWorldError
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    calls = {"factory": 0, "constructor": 0}

    def factory():
        calls["factory"] += 1
        world.resources["rng"].random()
        return [1, 2]

    @component(name="PrefabPreviewCounter", category="tests")
    class PrefabPreviewCounter:
        values: list = prop(default_factory=factory)

        def __post_init__(self):
            calls["constructor"] += 1

    world.define_prefab("coral marker", {"Position": {}, "Appearance": {"color": (180, 90, 50), "size": 2},
                                          "PrefabPreviewCounter": {}})
    calls["factory"] = calls["constructor"] = 0
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app._preview_test_calls = calls
    app.main.show()
    app.call(app.session.set_active_prefab, "coral marker")
    app.main.activateWindow()
    app.viewport.setFocus()
    QTest.qWait(30)
    app.qt.processEvents()
    app.qt.processEvents()
    app.session.viewport.camera.fit(12, 10)
    yield app
    app.shutdown()
    COMPONENTS._items.pop("PrefabPreviewCounter", None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token,
            deepcopy(session.world._alloc.to_dict()), session.dirty)


def hover(app, x=5.2, y=4.3):
    sx, sy = app.session.viewport.camera.world_to_screen(x, y)
    point = QPoint(round(sx), round(sy))
    QTest.mouseMove(app.viewport, QPoint(1, 1))
    QTest.mouseMove(app.viewport, point)
    QTest.qWait(20)
    app.qt.processEvents()
    return point


def pixels(image):
    image = image.convertToFormat(QImage.Format.Format_RGBA8888)
    return np.frombuffer(image.constBits(), dtype=np.uint8).copy()


def test_detached_ghost_changes_widget_pixels_but_preserves_base_image_and_all_state(desktop):
    app, session = desktop, desktop.session
    app.viewport._hover = None
    app.viewport.update()
    app.qt.processEvents()
    plain = pixels(app.viewport.grab().toImage())
    base = pixels(app.viewport.image)
    before = snapshot(session)
    hover(app)
    ghost = app.viewport.placement_preview()
    assert ghost.prefab == "coral marker"
    assert ghost.color == (180, 90, 50) and ghost.size == 2
    assert set(ghost.components) == {"Position", "Appearance", "PrefabPreviewCounter"}
    assert "coral marker" in app.context_tools.message.text()
    rendered = pixels(app.viewport.grab().toImage())
    assert plain.shape == rendered.shape and not np.array_equal(plain, rendered)
    assert np.array_equal(base, pixels(app.viewport.image))
    assert before == snapshot(session) and app._preview_test_calls == {"factory": 0, "constructor": 0}
    for _ in range(5):
        app.refresh()
        app.viewport.grab()
        assert app.viewport.placement_preview().prefab == "coral marker"
    assert before == snapshot(session) and app._preview_test_calls == {"factory": 0, "constructor": 0}


@pytest.mark.parametrize("snapped", [False, True])
@pytest.mark.parametrize("factor", [.7, 1.7])
def test_pan_zoom_and_snap_preview_matches_actual_click_position_and_one_undo(desktop, snapped, factor):
    app, session = desktop, desktop.session
    app.context_tools.snap.setChecked(snapped)
    camera = session.viewport.camera
    camera.zoom_at(app.viewport.width() / 2, app.viewport.height() / 2, factor)
    camera.pan(23, -15)
    before = snapshot(session)
    point = hover(app, 4.7, 3.2)
    preview = app.viewport.placement_preview()
    raw = camera.screen_to_world(point.x(), point.y())
    assert preview.position == pytest.approx((4.5, 3.5) if snapped else raw)
    assert before == snapshot(session) and app._preview_test_calls == {"factory": 0, "constructor": 0}
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=point)
    assert len(session.world.entities()) == 1 and len(session.history) == 1
    position = session.world.get(session.primary, Position)
    assert (position.x, position.y) == pytest.approx(preview.position)
    assert app._preview_test_calls == {"factory": 1, "constructor": 1}
    app.call(session.undo)
    assert not session.world.entities() and not session.history.can_undo and session.history.can_redo
    # Native placement uses the RNG-preserving batch command, including count 1.
    # Undo restores its complete allocator, component order and world state.
    assert before == snapshot(session)


@pytest.mark.parametrize("failure", ["outside", "missing", "no_active"])
def test_rejected_ghost_reports_reason_and_click_allocates_nothing(desktop, failure):
    app, session = desktop, desktop.session
    hover(app)
    assert app.viewport.placement_preview() is not None
    if failure == "missing":
        session.active_prefab = "unknown prefab"
    elif failure == "no_active":
        session.active_prefab = None
    point = hover(app, -2, 4) if failure == "outside" else hover(app)
    before = snapshot(session)
    with pytest.raises(SimWorldError):
        app.viewport.placement_preview()
    app.viewport.update_preview()
    assert app.context_tools.message.text().strip()
    app.viewport.grab()  # Paint catches the rejected preview without a Qt traceback.
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=point)
    assert before == snapshot(session) and app._preview_test_calls == {"factory": 0, "constructor": 0}


@pytest.mark.parametrize("invalidate", ["leave", "focus", "hide", "resize"])
def test_hover_invalidates_on_native_viewport_lifecycle_changes(desktop, invalidate):
    app, session = desktop, desktop.session
    before = snapshot(session)
    hover(app)
    assert app.viewport.placement_preview() is not None
    if invalidate == "leave":
        app.qt.sendEvent(app.viewport, QEvent(QEvent.Type.Leave))
    elif invalidate == "focus":
        app.open_window("Entities")
    elif invalidate == "hide":
        app.viewport.hide()
    else:
        app.main.resize(app.main.width() + 50, app.main.height() + 50)
    app.qt.processEvents()
    assert app.viewport._hover is None and app.viewport.placement_preview() is None
    assert before == snapshot(session) and app._preview_test_calls == {"factory": 0, "constructor": 0}


def test_preview_and_other_tools_have_no_placement_ghost(desktop):
    app, session = desktop, desktop.session
    hover(app)
    app.call(session.play)
    assert app.viewport.placement_preview() is None
    app.call(session.pause)
    assert app.viewport.placement_preview() is None
    app.call(session.stop)
    assert app.invoke_action("tool.select")
    hover(app)
    assert app.viewport.placement_preview() is None
    assert app._preview_test_calls == {"factory": 0, "constructor": 0}


def test_open_document_discards_previous_prefab_hover(desktop, tmp_path):
    app = desktop
    hover(app)
    destination = tmp_path / "replacement.scene.json"
    EditorSession(World(4, 4)).save_scene(destination)
    assert app.document_action("open", destination)
    assert app.viewport._hover is None and app.viewport.placement_preview() is None
    assert app.current_tool == "select" and not app.session.world.entities()


def test_wheel_recomputes_ghost_at_same_anchored_world_point(desktop):
    app, session = desktop, desktop.session
    point = hover(app)
    first = app.viewport.placement_preview()
    before = snapshot(session)
    wheel = QWheelEvent(QPointF(point), QPointF(app.viewport.mapToGlobal(point)), QPoint(), QPoint(0, 120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    app.qt.sendEvent(app.viewport, wheel)
    second = app.viewport.placement_preview()
    assert second.position == pytest.approx(first.position)
    assert before == snapshot(session) and app._preview_test_calls == {"factory": 0, "constructor": 0}
