import numpy as np
import pytest

from simworld import World, Position
from simworld.editor import EditorSession, Brush, ValidationError, EditorModeError
from simworld.editor.scenes import RecentFiles
from simworld.errors import UnknownTerrainError
from tests.editor_helpers import state


@pytest.fixture
def session(tmp_path):
    world = World(30, 12)
    world.define_layer("heat", default=0)
    world.define_terrain("land", 0)
    world.define_terrain("mud", 1)
    world.fill_terrain("land")
    session = EditorSession(world, recent=RecentFiles(tmp_path / "recent.json"), viewport_size=(300, 120))
    session.viewport.camera.cx, session.viewport.camera.cy, session.viewport.camera.zoom = 15, 6, 10
    return session


def test_continuous_stroke_interpolates_merges_and_keeps_next_stroke_separate(session):
    s = session
    s.set_active_layer("heat", value=2)
    s.brush.radius = 0
    before = state(s.world)
    s.begin_stroke()
    s.paint_at(.5, 2.5)
    s.paint_at(25.5, 2.5)
    s.end_stroke()
    assert (s.world.layers["heat"].data[2, :26] == 2).all()
    assert len(s.history) == 1
    after = state(s.world)
    s.undo()
    assert state(s.world) == before
    s.redo()
    assert state(s.world) == after
    s.begin_stroke()
    s.paint_at(3.5, 5.5)
    s.end_stroke()
    assert len(s.history) == 2
    s.undo()
    assert state(s.world) == after


def test_paint_dab_cap_fill_terrain_and_validation(session, monkeypatch):
    s = session
    s.set_active_terrain("mud")
    assert s.active_layer == "terrain" and s.brush.value == 1 and s.tool == "paint"
    assert s.brush.mode == "set"
    s.brush.radius = 0
    s.begin_stroke()
    s.paint_at(.5, .5)
    calls = []
    execute = s.execute
    def record(cmd):
        calls.append(cmd)
        return execute(cmd)
    monkeypatch.setattr(s, "execute", record)
    s.paint_at(1e308, .5)
    assert len(calls) == 400
    s.end_stroke()
    before = state(s.world)
    s.fill_region(3, 3, 6, 5)
    after = state(s.world)
    assert after != before
    s.undo()
    assert state(s.world) == before
    s.redo()
    assert state(s.world) == after
    for action in (lambda: s.set_active_layer("missing"), lambda: s.set_tool("bad")):
        with pytest.raises(ValidationError):
            action()


def test_pointer_selection_shift_empty_drag_offsets_and_history_boundaries(session):
    s = session
    a, b = s.world.spawn(Position(3, 4)), s.world.spawn(Position(8, 4))
    before = state(s.world)
    assert s.pointer_down(33, 42) == a
    s.pointer_move(53, 62)
    s.pointer_up()
    assert s.world.get(a, Position) == Position(5, 6)
    assert s.selection == [a]
    s.pointer_down(50, 60)
    s.pointer_move(60, 70)
    s.pointer_up()
    assert len(s.history) == 2
    s.undo(); s.undo()
    assert state(s.world) == before
    s.pointer_down(80, 40, shift=True); s.pointer_up()
    assert s.selection == [a, b]
    s.pointer_down(30, 40, shift=True); s.pointer_up()
    assert s.selection == [b]
    s.pointer_down(250, 100, shift=True); s.pointer_up()
    assert s.selection == [b]
    s.pointer_down(250, 100); s.pointer_up()
    assert s.selection == []


def test_pointer_paint_spawn_bounds_warnings_and_play_guards(session):
    s = session
    s.set_active_layer("heat", 3)
    s.brush.radius = 0
    s.pointer_down(5, 15)
    s.pointer_move(205, 15)
    s.pointer_up()
    assert (s.world.layers["heat"].data[1, :21] == 3).all() and len(s.history) == 1
    s.set_tool("spawn")
    assert s.pointer_down(10, 10) is None
    assert s.log.entries()[-1].level == "warning"
    s.world.define_prefab("agent", {"Position": {}})
    s.active_prefab = "agent"
    assert s.pointer_down(-10, 10) is None
    entity = s.pointer_down(70, 50)
    s.pointer_up()
    assert s.world.get(entity, Position) == Position(7, 5)
    assert s.primary == entity
    for tool in ("paint", "spawn"):
        s.set_tool(tool)
        before = state(s.world)
        s.mode = "paused"
        with pytest.raises(EditorModeError):
            s.pointer_down(10, 10)
        assert state(s.world) == before
        s.mode = "edit"
    with pytest.raises(UnknownTerrainError):
        s.set_active_terrain("missing")
    s.mode = "play"
    for action in (s.begin_stroke, lambda: s.paint_at(2, 2), lambda: s.fill_region(0, 0, 1, 1)):
        with pytest.raises(EditorModeError):
            action()
