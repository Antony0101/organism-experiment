"""Typed Brain forms configure real behavior through the ordinary edit command."""

from copy import deepcopy
from math import hypot

import pytest

from simworld import Brain, Energy, Move, Mover, Position, World
from simworld.actions import Consume
from simworld.brains import BRAIN_FUNCTIONS, brain_function
from simworld.editor.commands import SetFields
from simworld.editor.policy_schemas import policy_schema, validate_policy_params
from simworld.editor.session import EditorSession
from tests.editor_helpers import state


def _configure(session, entity, kind, params):
    prepared = validate_policy_params(session.world, kind, params)
    session.execute(SetFields(entity, Brain, {"kind": kind, "params": prepared}))
    return session.world.get(entity, Brain)


def test_random_walk_zero_and_automatic_forms_change_real_step_length_without_edit_rng():
    world = World(10, 10, seed=10, dt=.25, default_speed=3)
    entity = world.spawn(Position(3, 4), Mover(speed=8), Brain.of("random_walk", step=1))
    session = EditorSession(world)
    brain = world.get(entity, Brain)
    old = brain.get_policy()
    rng = deepcopy(world.rng.bit_generator.state)
    _configure(session, entity, "random_walk", {"step": 0})
    assert brain.policy is None and world.rng.bit_generator.state == rng
    zero = brain.get_policy()
    assert zero is not old and zero.step == 0
    move = zero.decide(world, entity)
    assert isinstance(move, Move) and move.dx == 0 and move.dy == 0
    _configure(session, entity, "random_walk", {})
    automatic = brain.get_policy()
    assert brain.params == {"step": None} and automatic.step is None
    move = automatic.decide(world, entity)
    assert hypot(move.dx, move.dy) == pytest.approx(8 * world.dt)
    world.remove(entity, Mover)
    move = automatic.decide(world, entity)
    assert hypot(move.dx, move.dy) == pytest.approx(world.settings.default_speed * world.dt)
    assert world.get(entity, Position) == Position(3, 4)


def test_seek_field_choices_configure_actual_scalar_consumption():
    world = World(8, 8, seed=11)
    world.define_field("food", initial=3, max=10)
    world.define_layer("vector", shape=(2,), default=0.)
    world.define_layer("complex", dtype=complex, default=0j)
    entity = world.spawn(Position(2, 2), Energy(1, 10), Brain.of("random_walk", step=0))
    session = EditorSession(world)
    choices = policy_schema("seek_field", world).params[0].choices
    assert "food" in choices and "vector" not in choices and "complex" not in choices
    rng = deepcopy(world.rng.bit_generator.state)
    brain = _configure(session, entity, "seek_field", {"field": "food", "bite": 2.})
    assert brain.policy is None and world.rng.bit_generator.state == rng
    decision = brain.get_policy().decide(world, entity)
    assert isinstance(decision, Consume) and decision.field == "food" and decision.amount == 2
    world.actions.submit(entity, decision)
    world.actions.process()
    assert world.layers["food"].get(2, 2) == 1
    assert world.get(entity, Position) == Position(2, 2)


def test_go_to_form_history_restores_warmed_retry_state_and_real_waiting_behavior():
    world = World(8, 8, seed=12)
    old_params = validate_policy_params(world, "go_to", {"x": 99, "y": 99, "retry": 7})
    entity = world.spawn(Position(2, 2), Brain("go_to", old_params))
    session = EditorSession(world)
    brain = world.get(entity, Brain)
    old = brain.get_policy()
    assert old.decide(world, entity) is None and old.state == "no_path" and old._retry_at == 7
    before = state(world)
    _configure(session, entity, "go_to", {"x": 98, "y": 98, "retry": 2})
    assert brain.policy is None
    changed = brain.get_policy()
    assert changed.decide(world, entity) is None and changed.state == "no_path" and changed._retry_at == 2
    after = state(world)
    session.undo()
    restored = brain.get_policy()
    assert state(world) == before and restored.state == "no_path" and restored._retry_at == 7
    assert restored.decide(world, entity) is None and restored._retry_at == 7
    session.redo()
    restored = brain.get_policy()
    assert state(world) == after and restored.state == "no_path" and restored._retry_at == 2
    assert restored.decide(world, entity) is None and restored._retry_at == 2


def test_callable_choices_do_not_execute_functions_until_the_actual_decision():
    calls = []

    @brain_function("brain_form_callable_probe")
    def decision(world, entity):
        calls.append(entity)
        return Move(.25, 0)

    try:
        world = World(8, 8, seed=13)
        entity = world.spawn(Position(2, 2), Brain.of("random_walk", step=0))
        session = EditorSession(world)
        before = state(world)
        schema = policy_schema("callable", world)
        assert "brain_form_callable_probe" in schema.params[0].choices
        prepared = validate_policy_params(world, "callable", {"fn": "brain_form_callable_probe"})
        assert calls == [] and state(world) == before
        brain = _configure(session, entity, "callable", prepared)
        policy = brain.get_policy()
        assert calls == [] and policy.fn is decision
        action = policy.decide(world, entity)
        assert calls == [entity]
        world.actions.submit(entity, action)
        world.actions.process()
        assert world.get(entity, Position) == Position(2.25, 2)
    finally:
        BRAIN_FUNCTIONS.unregister("brain_form_callable_probe")


def test_rule_forms_preserve_real_conditions_and_delegate_cache_across_history():
    world = World(8, 8, seed=14)
    old_rules = [{"when": "energy < 10", "do": {"brain": "go_to", "x": 99, "y": 99, "retry": 5}}]
    params = validate_policy_params(world, "rule", {"rules": old_rules})
    entity = world.spawn(Position(2, 2), Energy(4, 10), Brain("rule", params))
    session = EditorSession(world)
    brain = world.get(entity, Brain)
    old = brain.get_policy()
    assert old.decide(world, entity) == []
    assert old._delegates["0.0"].state == "no_path" and old._delegates["0.0"]._retry_at == 5
    before = state(world)
    rules = [
        {"when": "energy < 10", "do": {"action": "move", "dx": .5, "dy": 0}},
        {"do": {"action": "move", "dx": -.25, "dy": 0}},
    ]
    _configure(session, entity, "rule", {"rules": rules})
    changed = brain.get_policy()
    assert changed.decide(world, entity) == [Move(.5, 0)]
    world.get(entity, Energy).value = 12
    assert changed.decide(world, entity) == [Move(-.25, 0)]
    world.get(entity, Energy).value = 4
    after = state(world)
    session.undo()
    restored = brain.get_policy()
    assert state(world) == before and restored._delegates["0.0"]._retry_at == 5
    assert restored.decide(world, entity) == []
    session.redo()
    assert state(world) == after and brain.get_policy().decide(world, entity) == [Move(.5, 0)]


def test_repeated_step_stop_restores_form_configuration_runtime_rng_and_exact_world():
    world = World(10, 10, seed=15)
    entity = world.spawn(Position(4, 4), Brain.of("random_walk", step=0))
    session = EditorSession(world)
    _configure(session, entity, "random_walk", {"step": .5})
    world.get(entity, Brain).get_policy()
    before, token = state(world), session.history.token
    selection = set(session.selection)
    played = []
    for _ in range(3):
        assert session.step_once() == 1
        assert session.step_once() == 1
        assert session.mode == "paused" and world.tick == 2
        assert world.get(entity, Position) != Position(4, 4)
        played.append(state(world))
        session.stop()
        assert session.mode == "edit" and state(world) == before
        brain = world.get(entity, Brain)
        assert brain.params == {"step": .5} and brain.get_policy().step == .5
        assert brain._policy_configuration[0] is brain.policy
        assert session.history.token == token and set(session.selection) == selection
    assert played[0] == played[1] == played[2]
