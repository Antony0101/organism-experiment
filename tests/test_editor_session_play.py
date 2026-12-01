from copy import deepcopy

import pytest

from simworld import Position
from simworld.editor import EditorSession, EditorModeError, ValidationError, EditorError
from simworld.editor.scenes import RecentFiles
from tests.editor_helpers import build_demo, state


@pytest.fixture
def session(tmp_path):
    return EditorSession(build_demo(), recent=RecentFiles(tmp_path / "recent.json"))


def test_play_pause_stop_restores_exact_data_rng_references_and_history(session):
    s = session
    entity = s.create_entity(position=(4, 5))
    before = state(s.world)
    layer, array, rng = s.world.layers["food"], s.world.layers["food"].data, s.world.rng
    rng_state = deepcopy(rng.bit_generator.state)
    token = s.history.token
    topics = []
    s.subscribe(topics.append)
    s.play()
    assert s.mode == "play" and s._snapshot is not None
    for _ in range(3):
        s.world.step()
    simulated = s.world.spawn(Position(10, 10))
    s.select(simulated)
    s.pause()
    assert s.mode == "paused"
    with pytest.raises(EditorModeError):
        s.set_field(entity, Position, "x", 0)
    s.play()
    s.world.step()
    s.stop()
    assert s.mode == "edit" and s._snapshot is None and s.selection == []
    assert state(s.world) == before and s.history.token == token and s.dirty
    assert s.world.layers["food"] is layer and layer.data is array
    assert s.world.rng is rng and rng.bit_generator.state == rng_state
    assert "mode" in topics and topics[-1] == "world"
    assert "discarded 4" in s.log.entries()[-1].message
    s.undo()
    assert not s.world.is_alive(entity) and not s.dirty


def test_step_once_enters_paused_play_and_capture_ends_gestures(session):
    s = session
    s.set_active_layer("food", .7)
    s.begin_stroke()
    s.paint_at(1, 1)
    before = state(s.world)
    s.step_once()
    assert s.mode == "paused" and s.world.tick == 1
    assert s._stroke is None and s.viewport._drag is None
    s.step_once()
    assert s.world.tick == 2
    s.stop()
    assert state(s.world) == before
    s.undo()
    assert not s.dirty
    s.stop()  # idempotent when already editing


def test_advance_caps_drops_excess_preserves_fraction_and_respects_speed(session):
    s = session
    assert s.advance(1) == 0
    before = state(s.world)
    s.play()
    assert s.advance(1) == 20 and s.world.tick == 20
    assert s.advance(0) == 0  # dropped catchup does not run later
    s.pause()
    assert s.advance(1) == 0
    s.play()
    s.set_speed(2)
    assert s.advance(.025) == 1
    assert s.advance(.025) == 2
    s.stop()
    assert state(s.world) == before
    s.set_speed(1)
    s.play()
    assert sum(s.advance(.01) for _ in range(10)) == 3
    assert s.advance(1e308) == 20
    s.stop()
    assert state(s.world) == before
    for speed in (0, 3, True, float("nan")):
        with pytest.raises(ValidationError):
            s.set_speed(speed)


def test_step_errors_pause_log_trace_and_stop_restores_partial_mutation(session):
    s = session
    def explode(world):
        world.resources["partial"] = True
        raise RuntimeError("broken system")
    s.world.add_system(explode)
    before = state(s.world)
    s.play()
    assert s.advance(1) == 0 and s.mode == "paused"
    errors = s.log.entries(min_level="error")
    assert "Simulation error at tick 0: RuntimeError: broken system" in errors[-1].message
    assert "Traceback" in s.log.entries()[2].message
    s.stop()
    assert state(s.world) == before
    s.step_once()
    assert s.mode == "paused" and s.world.tick == 0
    s.stop()
    assert state(s.world) == before


@pytest.mark.parametrize("operation", ["play", "step_once"])
def test_play_cannot_capture_uncommitted_transaction_state(session, operation):
    s = session
    before, token = state(s.world), s.history.token
    with pytest.raises(EditorError):
        with s.transaction("aborted"):
            s.create_entity()
            getattr(s, operation)()
    assert s.mode == "edit" and s._snapshot is None
    s.stop()
    assert state(s.world) == before and s.history.token == token and not s.dirty
