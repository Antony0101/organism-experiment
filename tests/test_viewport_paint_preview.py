"""Hovered brush rendering agrees with edits while remaining state-neutral."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import numpy as np
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QImage, QWheelEvent
from PySide6.QtTest import QTest

from simworld import World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.commands_world import Brush, PaintLayer
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    world.define_layer("heat", dtype="float32", default=0)
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app.main.show()
    app.session.set_tool("paint")
    app.main.activateWindow()
    app.viewport.setFocus()
    QTest.qWait(30)
    app.qt.processEvents()
    app.qt.processEvents()
    app.session.viewport.camera.fit(12, 10)
    yield app
    app.shutdown()


def snapshot(session):
    return world_fingerprint(session.world), deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token


def hover_world(app, x, y):
    sx, sy = app.session.viewport.camera.world_to_screen(x, y)
    point = QPoint(round(sx), round(sy))
    QTest.mouseMove(app.viewport, QPoint(1, 1))
    QTest.mouseMove(app.viewport, point)
    QTest.qWait(30)
    app.qt.processEvents()
    return point


@pytest.mark.parametrize("shape,radius", [("circle", 1.5), ("square", 1.25), ("circle", 0)])
@pytest.mark.parametrize("zoom,center", [(0.7, (0.15, 0.15)), (1.8, (6.4, 5.2))])
def test_hovered_footprint_matches_actual_paint_at_edges_and_zoom(desktop, shape, radius, zoom, center):
    app, session = desktop, desktop.session
    session.brush = Brush(shape, radius, "set", 4)
    session.viewport.camera.zoom_at(app.viewport.width() / 2, app.viewport.height() / 2, zoom)
    before = snapshot(session)
    point = hover_world(app, *center)
    cells = app.viewport.preview_cells()
    assert isinstance(cells, tuple) and cells and len(cells) == len(set(cells))
    assert all(0 <= x < session.world.width and 0 <= y < session.world.height for x, y in cells)
    assert before == snapshot(session)
    assert "heat" in app.context_tools.message.text() and "4" in app.context_tools.message.text()
    x, y = session.viewport.camera.screen_to_world(point.x(), point.y())
    original = session.world.layers["heat"].data.copy()
    session.execute(PaintLayer("heat", x, y, session.brush))
    changed = {(int(x), int(y)) for y, x in np.argwhere(session.world.layers["heat"].data != original)}
    assert changed == set(cells)
    app.call(session.undo)
    assert before == snapshot(session)


def pixels(viewport):
    image = viewport.grab().toImage().convertToFormat(QImage.Format.Format_RGBA8888)
    return np.frombuffer(image.constBits(), dtype=np.uint8).copy()


def test_ghost_changes_rendered_pixels_without_mutating_world_rng_or_history(desktop):
    app, session = desktop, desktop.session
    session.brush = Brush("square", 1.5, "set", 3)
    app.viewport._hover = None
    app.viewport.update()
    app.qt.processEvents()
    plain = pixels(app.viewport)
    before = snapshot(session)
    hover_world(app, 5.5, 4.5)
    assert app.viewport.preview_cells()
    painted_preview = pixels(app.viewport)
    assert plain.shape == painted_preview.shape
    assert not np.array_equal(plain, painted_preview)
    assert before == snapshot(session)
    app.qt.sendEvent(app.viewport, QEvent(QEvent.Type.Leave))
    assert not app.viewport.preview_cells()
    assert before == snapshot(session)


def test_no_ghost_without_hover_outside_world_or_during_preview(desktop):
    app, session = desktop, desktop.session
    app.viewport._hover = None
    assert not app.viewport.preview_cells()
    outside = session.viewport.camera.world_to_screen(-2, -2)
    app.viewport._hover = QPointF(*outside)
    assert not app.viewport.preview_cells()
    hover_world(app, 5.5, 4.5)
    assert app.viewport.preview_cells()
    app.call(session.play)
    assert not app.viewport.preview_cells()
    app.call(session.pause)
    assert not app.viewport.preview_cells()
    app.call(session.stop)
    hover_world(app, 5.5, 4.5)
    app.main.resize(1050, 850)
    app.qt.processEvents()
    assert not app.viewport.preview_cells()


def test_zoom_and_pan_recompute_the_footprint_without_authoring(desktop):
    app, session = desktop, desktop.session
    point = hover_world(app, 5.5, 4.5)
    cells = app.viewport.preview_cells()
    assert cells
    before = snapshot(session)
    wheel = QWheelEvent(QPointF(point), QPointF(app.viewport.mapToGlobal(point)), QPoint(), QPoint(0, 120),
                        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier,
                        Qt.ScrollPhase.NoScrollPhase, False)
    app.qt.sendEvent(app.viewport, wheel)
    assert app.viewport.preview_cells() == cells  # Zoom is anchored at the hovered point.
    QTest.mousePress(app.viewport, Qt.MouseButton.MiddleButton, pos=point)
    assert not app.viewport.preview_cells()
    end = point + QPoint(35, 20)
    QTest.mouseMove(app.viewport, end)
    assert not app.viewport.preview_cells()
    QTest.mouseRelease(app.viewport, Qt.MouseButton.MiddleButton, pos=end)
    app.qt.processEvents()
    assert app.viewport.preview_cells() == cells
    assert before == snapshot(session)
