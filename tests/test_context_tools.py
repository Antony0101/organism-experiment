"""Contextual viewport controls preserve world state and gesture boundaries."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import numpy as np
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton

from simworld import Position, World
from simworld.editor import EditorSession, ValidationError, world_fingerprint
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


@pytest.mark.parametrize("invalid_value", ["{invalid JSON", "[1, 2]", '"not a numeric value"', '{"bad": true}', 'NaN', '1e100'])
def test_invalid_brush_preferences_are_atomic_and_valid_preferences_are_scene_neutral(desktop, invalid_value):
    app, session = desktop, desktop.session
    choose_tool(app, 'paint')
    tools = app.context_tools
    before = world_fingerprint(session.world), session.history.token, deepcopy(session.brush), session.tool
    tools.value.setText(invalid_value)
    tools.radius.setValue(2.5)
    tools.shape.setCurrentText("square")
    tools.mode.setCurrentText("add")
    assert tools.brush_editor.error and tools.message.text()
    assert tools.value.property('invalidBrush')
    assert before == (world_fingerprint(session.world), session.history.token, session.brush, session.tool)
    tools.value.setText("4.5")
    assert not tools.brush_editor.error
    assert not tools.value.property('invalidBrush')
    assert session.tool == before[3] and session.brush == Brush("square", 2.5, "add", 4.5)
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
    assert not app.last_error and session.brush.value == [2, 3]
    assert before == (world_fingerprint(session.world), session.history.token)
    session.paint_at(3.5, 4.5)
    session.pointer_up()
    assert np.array_equal(session.world.layers["flow"].data[4, 3], [2, 3])
    app.call(session.undo)
    assert before == (world_fingerprint(session.world), session.history.token)


def test_live_brush_preferences_and_layer_selection_survive_refresh(desktop):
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
    assert not app.context_tools.value.isEnabled()
    assert not app.invoke_action("tool.spawn")
    assert not app.invoke_action("tool.paint")
    assert app.invoke_action("tool.select")
    app.call(session.stop)
    choose_tool(app, "spawn")
    app.call(session.play)
    assert not app.context_tools.prefab_controls.isEnabled()
    app.call(session.stop)
    assert app.context_tools.prefab_controls.isEnabled()


@pytest.mark.parametrize('tool', ['paint', 'rectangle', 'line', 'region'])
def test_brush_changes_apply_immediately_without_changing_tool_or_scene(desktop, tool):
    app, session = desktop, desktop.session
    choose_tool(app, tool)
    before = world_fingerprint(session.world), session.history.token, session.dirty
    rng = deepcopy(session.world.rng.bit_generator.state)
    tools = app.context_tools
    tools.value.setText('6')
    assert session.brush.value == 6
    tools.radius.setValue(2.25)
    assert session.brush.radius == 2.25
    tools.shape.setCurrentText('square')
    assert session.brush.shape == 'square'
    tools.mode.setCurrentText('add')
    assert session.brush.mode == 'add'
    assert app.current_tool == tool
    assert before == (world_fingerprint(session.world), session.history.token, session.dirty)
    assert rng == session.world.rng.bit_generator.state
    assert not any(button.text() == 'Apply brush' for button in tools.findChildren(QPushButton))


@pytest.mark.parametrize('tool', ['paint', 'rectangle', 'line', 'region'])
def test_invalid_live_brush_blocks_viewport_gestures_and_region_fill(desktop, tool):
    app, session = desktop, desktop.session
    choose_tool(app, tool)
    tools = app.context_tools
    tools.value.setText('7')
    before = world_fingerprint(session.world), session.history.token, session.dirty
    tools.value.setFocus()
    tools.value.selectAll()
    QTest.keyClicks(tools.value, '[1,')
    app.refresh()
    assert tools.value.text() == '[1,' and tools.value.property('invalidBrush')
    assert tools.brush_editor.error and session.brush.value == 7
    session.viewport.camera.fit(12, 10)
    point = session.viewport.camera.world_to_screen(3.5, 4.5)
    position = QPoint(round(point[0]), round(point[1]))
    QTest.mouseMove(app.viewport, position)
    assert app.viewport.preview_cells() == ()
    assert 'Brush not ready' in tools.message.text()
    QTest.mouseClick(app.viewport, Qt.MouseButton.LeftButton, pos=position)
    assert app.last_error and app.viewport._gesture is None
    app.viewport.region_bounds = (2, 2, 4, 4)
    app.viewport._region_layer = session.active_layer
    assert not app.invoke_action('fill_region')
    assert before == (world_fingerprint(session.world), session.history.token, session.dirty)
    tools.value.setText('3')
    assert not tools.brush_editor.error and not tools.value.property('invalidBrush')
    assert app.current_tool == tool and session.brush.value == 3
    assert app.invoke_action('fill_region')
    assert np.all(session.world.layers[session.active_layer].data[2:4, 2:4] == 3)
    app.call(session.undo)
    assert before == (world_fingerprint(session.world), session.history.token, session.dirty)


@pytest.mark.parametrize('invalid_radius', ['-1', '513', '', 'nan'])
def test_world_brush_changes_sync_both_ways_and_invalid_radius_blocks_paint(desktop, invalid_radius):
    app, session = desktop, desktop.session
    choose_tool(app, 'line')
    world = app.open_window('World')
    before = world_fingerprint(session.world), session.history.token, session.dirty
    world.brush_value.setText('4.25')
    world.brush_radius.setText('2.5')
    assert session.brush.value == 4.25 and session.brush.radius == 2.5
    assert app.context_tools.value.text() == '4.25' and app.context_tools.radius.value() == 2.5
    assert app.current_tool == 'line'
    app.context_tools.mode.setCurrentText('add')
    assert world.brush_mode.currentText() == 'add'
    world.brush_radius.setText(invalid_radius)
    app.refresh()
    assert world.brush_radius.text() == invalid_radius and world.brush_radius.property('invalidBrush')
    with pytest.raises(ValidationError, match='Brush not ready'):
        app.require_valid_brush()
    assert session.brush.radius == 2.5
    world.brush_radius.setText('0')
    assert app.require_valid_brush() and session.brush.radius == 0
    assert not world.brush_radius.property('invalidBrush')
    assert before == (world_fingerprint(session.world), session.history.token, session.dirty)
    assert world.apply_brush.text() == 'Paint in Simulation'
    world.set_brush()
    assert app.current_tool == 'paint'


def test_live_brush_typing_retains_text_and_caret(desktop):
    tools = desktop.context_tools
    tools.value.setFocus()
    tools.value.selectAll()
    QTest.keyClicks(tools.value, '1.25')
    assert tools.value.text() == '1.25' and desktop.session.brush.value == 1.25
    tools.value.setCursorPosition(2)
    QTest.keyClicks(tools.value, '0')
    assert tools.value.text() == '1.025' and tools.value.cursorPosition() == 3
    assert desktop.session.brush.value == 1.025


def test_live_brush_change_finishes_existing_stroke_before_next_stroke(desktop):
    app, session = desktop, desktop.session
    choose_tool(app, 'paint')
    tools = app.context_tools
    tools.value.setText('3')
    tools.radius.setValue(0)
    original = session.world.layers['heat'].data.copy()
    session.paint_at(2.5, 2.5)
    assert session._stroke is not None and len(session.history) == 1
    tools.value.setText('5')
    assert session._stroke is None and len(session.history) == 1
    session.paint_at(5.5, 2.5)
    session.pointer_up()
    assert len(session.history) == 2
    app.call(session.undo)
    assert session.world.layers['heat'].data[2, 2] == 3
    assert session.world.layers['heat'].data[2, 5] == 0
    app.call(session.undo)
    assert np.array_equal(session.world.layers['heat'].data, original)
