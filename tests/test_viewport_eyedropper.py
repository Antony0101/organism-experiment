"""Native eyedropper samples detached preferences without editing the world."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import json
import numpy as np
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest

from simworld import World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.commands_world import Brush
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    world.define_layer("heat", dtype="float32", default=0).data[4, 3] = 7.25
    world.define_layer("flow", dtype="float32", default=(0, 0), shape=(2,)).data[4, 3] = [2, 3]
    world.define_layer("words", dtype="U8", default="unused")
    world.define_terrain("ground", 0)
    world.define_terrain("water", 2)
    world.set_terrain(3, 4, "water")
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app.main.show()
    app.qt.processEvents()
    app.session.viewport.camera.fit(12, 10)
    yield app
    app.shutdown()


def snapshot(session):
    return world_fingerprint(session.world), deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token


def select_eyedropper(app, layer):
    app.call(app.session.set_active_layer, layer)
    assert app.invoke_action("tool.eyedropper")
    assert app.current_tool == "eyedropper" and app.session.tool == "paint"
    assert app.context_tools.tool.currentData() == "eyedropper"


@pytest.mark.parametrize("layer,expected", [("heat", 7.25), ("flow", [2.0, 3.0]), ("terrain", 2)])
def test_sampling_scalar_vector_and_terrain_updates_only_detached_brush(desktop, layer, expected):
    app, session = desktop, desktop.session
    session.brush = Brush("square", 1.25, "add", 99)
    select_eyedropper(app, layer)
    before = snapshot(session)
    point = session.viewport.camera.world_to_screen(3.5, 4.5)
    assert app.viewport.sample_at(*point)
    assert session.brush.value == expected and session.brush.mode == "set"
    assert session.brush.shape == "square" and session.brush.radius == 1.25
    assert app.current_tool == "paint" and session.tool == "paint"
    assert app.context_tools.tool.currentData() == "paint"
    assert json.loads(app.context_tools.value.text()) == expected
    assert layer in app.context_tools.message.text()
    if layer == "terrain":
        assert "water" in app.context_tools.message.text()
    assert before == snapshot(session)
    if isinstance(expected, list):
        session.brush.value[0] = 999
        assert np.array_equal(session.world.layers[layer].data[4, 3], [2, 3])


@pytest.mark.parametrize("failure", ["outside", "missing", "unsupported"])
def test_rejected_sample_explains_failure_and_preserves_preferences(desktop, failure):
    app, session = desktop, desktop.session
    select_eyedropper(app, "words" if failure == "unsupported" else "heat")
    session.brush = Brush("circle", 2, "add", [8, 9])
    point = session.viewport.camera.world_to_screen(-1, 4) if failure == "outside" else session.viewport.camera.world_to_screen(3.5, 4.5)
    if failure == "missing":
        session.active_layer = "missing layer"
    before, brush = snapshot(session), deepcopy(session.brush)
    assert not app.viewport.sample_at(*point)
    assert app.context_tools.message.text().strip()
    assert session.brush == brush and app.current_tool == "eyedropper"
    assert before == snapshot(session)


@pytest.mark.parametrize("layer,expected,feedback", [("heat", 7.25, "7.25"), ("terrain", 2, "water")])
def test_shortcut_and_viewport_click_sample_once_without_creating_history(desktop, layer, expected, feedback):
    app, session = desktop, desktop.session
    app.call(session.set_active_layer, layer)
    app.main.activateWindow()
    app.viewport.setFocus()
    app.qt.processEvents()
    before = snapshot(session)
    QTest.keyClick(app.viewport, Qt.Key.Key_I)
    assert app.current_tool == "eyedropper"
    point = session.viewport.camera.world_to_screen(3.5, 4.5)
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=QPoint(round(point[0]), round(point[1])))
    assert app.current_tool == "paint" and session.brush.value == expected
    assert layer in app.context_tools.message.text() and feedback in app.context_tools.message.text()
    assert before == snapshot(session)
    assert not session._pointer_active and app.viewport._gesture is None


def test_preview_blocks_sampling_and_new_document_clears_native_tool(desktop, tmp_path):
    app, session = desktop, desktop.session
    select_eyedropper(app, "heat")
    app.call(session.play)
    assert not app.invoke_action("tool.eyedropper")
    before, brush = snapshot(session), deepcopy(session.brush)
    point = session.viewport.camera.world_to_screen(3.5, 4.5)
    assert not app.viewport.sample_at(*point)
    assert before == snapshot(session) and session.brush == brush
    app.call(session.stop)
    assert app.invoke_action("tool.eyedropper")
    destination = tmp_path / "replacement.scene.json"
    EditorSession(World(4, 4)).save_scene(destination)
    assert app.document_action("open", destination)
    assert app.current_tool == app.session.tool == "select"
    assert app.context_tools.tool.currentData() == "select"
