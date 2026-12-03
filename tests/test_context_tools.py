"""Contextual viewport controls preserve world state and gesture boundaries."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import numpy as np
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest

from simworld import Position, World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.commands_world import Brush
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    world.define_layer("heat", dtype="float32", default=0)
    world.define_layer("other", dtype="float32", default=0)
    world.define_prefab("marker", {"Position": {"x": 1, "y": 1}, "Appearance": {}})
    app = DesktopApp(EditorSession(world),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app.main.show()
    app.qt.processEvents()
    yield app
    app.shutdown()


def choose_tool(app, name):
    tools = app.context_tools
    tools.tool.setCurrentIndex(tools.tool.findData(name))
    tools.choose_tool()
    app.qt.processEvents()


@pytest.mark.parametrize("name", ["select", "paint", "spawn"])
def test_only_relevant_tool_options_are_visible(desktop, name):
    app = desktop
    before = world_fingerprint(app.session.world), app.session.history.token
    choose_tool(app, name)
    tools = app.context_tools
    assert app.session.tool == name and tools.tool.currentData() == name
    assert tools.paint_controls.isVisible() is (name == "paint")
    assert tools.prefab_controls.isVisible() is (name == "spawn")
    assert tools.selection_help.isVisible() is (name == "select")
    assert before == (world_fingerprint(app.session.world), app.session.history.token)


def test_tool_change_finishes_freehand_as_one_complete_undo(desktop):
    app, session = desktop, desktop.session
    choose_tool(app, "paint")
    session.brush = Brush("square", 0, "set", 3)
    original = session.world.layers["heat"].data.copy()
    session.begin_stroke()
    session.paint_at(2.5, 2.5)
    session.paint_at(5.5, 2.5)
    assert session._stroke is not None and len(session.history) == 1
    assert not np.array_equal(session.world.layers["heat"].data, original)
    choose_tool(app, "select")
    assert session._stroke is None and not session._pointer_active
    assert app.viewport._gesture is None and len(session.history) == 1
    app.call(session.undo)
    assert np.array_equal(session.world.layers["heat"].data, original)
    assert session.history.can_redo


@pytest.mark.parametrize("invalid_value", ["{invalid JSON", "[1, 2]", '"not a numeric value"', '{"bad": true}'])
def test_invalid_brush_preferences_are_atomic_and_valid_preferences_are_scene_neutral(desktop, invalid_value):
    app, session = desktop, desktop.session
    tools = app.context_tools
    before = world_fingerprint(session.world), session.history.token, deepcopy(session.brush), session.tool
    tools.value.setText(invalid_value)
    tools.radius.setValue(2.5)
    tools.shape.setCurrentText("square")
    tools.mode.setCurrentText("add")
    tools.apply_brush()
    assert app.last_error and tools.message.text()
    assert before == (world_fingerprint(session.world), session.history.token, session.brush, session.tool)
    tools.value.setText("4.5")
    tools.apply_brush()
    assert not app.last_error
    assert session.tool == "paint" and session.brush == Brush("square", 2.5, "add", 4.5)
    assert before[:2] == (world_fingerprint(session.world), session.history.token)


def test_vector_brush_uses_the_layer_shape_and_remains_undoable(desktop):
    app, session = desktop, desktop.session
    session.world.define_layer("flow", dtype="float32", shape=(2,), default=(0, 0))
    app.refresh()
    tools = app.context_tools
    tools.layers.setCurrentText("flow")
    tools.choose_layer()
    tools.value.setText("[2, 3]")
    tools.radius.setValue(0)
    before = world_fingerprint(session.world), session.history.token
    tools.apply_brush()
    assert not app.last_error and session.brush.value == [2, 3]
    assert before == (world_fingerprint(session.world), session.history.token)
    session.paint_at(3.5, 4.5)
    session.pointer_up()
    assert np.array_equal(session.world.layers["flow"].data[4, 3], [2, 3])
    app.call(session.undo)
    assert before == (world_fingerprint(session.world), session.history.token)


def test_refresh_keeps_pending_brush_preferences_and_layer_selection(desktop):
    app, session = desktop, desktop.session
    tools = app.context_tools
    choose_tool(app, "paint")
    tools.layers.setCurrentText("other")
    tools.choose_layer()
    assert session.active_layer == "other"
    tools.value.setText("8.75")
    tools.radius.setValue(4.25)
    tools.shape.setCurrentText("square")
    tools.mode.setCurrentText("add")
    brush_before = deepcopy(session.brush)
    before = world_fingerprint(session.world), session.history.token
    app.refresh()
    app.open_window("World")
    assert tools.value.text() == "8.75" and tools.radius.value() == 4.25
    assert tools.shape.currentText() == "square" and tools.mode.currentText() == "add"
    assert tools.layers.currentText() == "other" and session.brush == brush_before
    assert before == (world_fingerprint(session.world), session.history.token)


def test_prefab_choice_allocates_only_on_viewport_placement(desktop):
    app, session = desktop, desktop.session
    tools = app.context_tools
    before = world_fingerprint(session.world), session.history.token
    choose_tool(app, "spawn")
    tools.prefabs.setCurrentText("marker")
    tools.choose_prefab()
    assert session.active_prefab == "marker" and session.tool == "spawn"
    assert before == (world_fingerprint(session.world), session.history.token)
    app.qt.processEvents()
    session.viewport.camera.fit(12, 10)
    point = session.viewport.camera.world_to_screen(5, 6)
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=QPoint(round(point[0]), round(point[1])))
    assert len(session.world.entities()) == 1 and session.primary is not None
    position = session.world.get(session.primary, Position)
    assert position.x == pytest.approx(5, abs=0.03) and position.y == pytest.approx(6, abs=0.03)
    assert len(session.history) == 1
    app.call(session.undo)
    assert not session.world.entities()


def test_preview_disables_painting_and_placement_controls(desktop):
    app, session = desktop, desktop.session
    choose_tool(app, "paint")
    app.call(session.play)
    assert not app.context_tools.paint_controls.isEnabled()
    assert not app.context_tools.apply_button.isEnabled()
    assert not app.invoke_action("tool.spawn")
    assert not app.invoke_action("tool.paint")
    assert app.invoke_action("tool.select")
    app.call(session.stop)
    choose_tool(app, "spawn")
    app.call(session.play)
    assert not app.context_tools.prefab_controls.isEnabled()
    app.call(session.stop)
    assert app.context_tools.prefab_controls.isEnabled()
