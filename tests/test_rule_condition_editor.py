"""Structured condition edits preserve the original rule data and engine grammar."""

from copy import deepcopy

import pytest

from simworld import Brain, Energy, Move, Position, World
from simworld.brains import DEFAULT_ALIASES, RuleBrain, _compile_when
from simworld.editor.commands import CommandStack, SetFields
from simworld.editor.errors import ValidationError
from simworld.editor.rule_conditions import (ConditionClause, condition_rows, condition_summary,
                                             replace_rule_conditions, rule_data, validate_condition_rows)
from tests.editor_helpers import state


@pytest.mark.parametrize("when", [
    None, [], " energy < 10 and terrain == 'rock and sand' ",
    {"lhs": "Energy.value", "op": ">=", "rhs": 2},
    ["x >= 1", {"lhs": "Energy.value", "op": "!=", "rhs": 2.0}],
])
def test_unchanged_rows_preserve_exact_raw_condition_shape_and_are_history_noops(when):
    params = {"rules": [{"when": when, "do": {"action": "move", "dx": 1, "dy": 0}, "note": "retained"}],
              "aliases": None}
    before = deepcopy(params)
    rows = condition_rows(when)
    replaced = replace_rule_conditions(params, 0, rows)
    assert replaced == params == before and replaced is not params
    assert type(replaced["rules"][0]["when"]) is type(when)
    if when is not None:
        assert replaced["rules"][0]["when"] is not when or isinstance(when, str)
    world = World()
    entity = world.spawn(Brain("rule", params))
    brain = world.get(entity, Brain)
    cache = brain.get_policy()
    before, stack = state(world), CommandStack()
    command = SetFields(entity, Brain, {"kind": "rule", "params": replaced})
    stack.execute(world, command)
    assert command.noop and len(stack) == 0 and brain.get_policy() is cache and state(world) == before


def test_and_quoted_literals_and_dictionary_operand_types_roundtrip_through_engine():
    rows = condition_rows("terrain == 'rock and sand' and random < 0.25")
    assert rows == (ConditionClause("terrain", "==", "'rock and sand'"), ConditionClause("random", "<", "0.25"))
    numbers = condition_rows({"lhs": 1, "op": "<", "rhs": 2.0})
    assert type(numbers[0].lhs) is int and type(numbers[0].rhs) is float
    canonical = validate_condition_rows(numbers)
    assert canonical == [{"lhs": 1, "op": "<", "rhs": 2.0}]
    assert all(condition(None, None) for condition in _compile_when(canonical, DEFAULT_ALIASES))
    assert "terrain equals 'rock and sand'" in condition_summary(rows)
    assert "random is less than 0.25" in condition_summary(rows)
    assert condition_summary([]) == "Always"


def test_reading_validation_summary_and_replacement_never_evaluate_random_or_mutate_world():
    world = World(8, 8, seed=71)
    world.define_field("food", initial=1)
    entity = world.spawn(Position(2, 2), Energy(4, 10))
    params = {"rules": [{"when": "random < .5 and field:food >= 1", "do": {"brain": "random_walk"}}]}
    original, before = deepcopy(params), state(world)
    rules, aliases = rule_data(params)
    rows = condition_rows(rules[0]["when"], aliases)
    canonical = validate_condition_rows(rows, aliases, world)
    assert condition_summary(rows)
    assert replace_rule_conditions(params, 0, rows) == params
    assert params == original and state(world) == before
    assert len(_compile_when(canonical, aliases)) == 2
    assert world.get(entity, Energy).value == 4


@pytest.mark.parametrize("outer", [None, {}, {"fuel": "Energy.max"}])
def test_rule_envelope_alias_precedence_and_unrelated_data_are_preserved(outer):
    params = {"rules": {"rules": [
        {"when": "energy < 4", "do": [{"brain": "go_to", "x": 7, "y": 6}], "label": "first"},
        {"do": {"action": "move", "dx": 0, "dy": 0}, "label": "fallback"},
    ], "aliases": {"fuel": "Energy.value"}}, "aliases": outer, "author_note": {"items": [1]}}
    original = deepcopy(params)
    rules, aliases = rule_data(params)
    expected = {"fuel": "Energy.value"} if outer is None else outer
    assert aliases == {**DEFAULT_ALIASES, **expected}
    changed = replace_rule_conditions(params, 0, [ConditionClause("energy", ">=", 5)])
    assert changed["rules"]["rules"][0]["when"] == [{"lhs": "energy", "op": ">=", "rhs": 5}]
    expected_params = deepcopy(original)
    expected_params["rules"]["rules"][0]["when"] = changed["rules"]["rules"][0]["when"]
    assert changed == expected_params and params == original
    changed["author_note"]["items"].append(2)
    changed["rules"]["rules"][0]["do"][0]["x"] = 1
    assert params == original


def test_absent_condition_stays_absent_until_a_real_edit_and_empty_rows_mean_always():
    params = {"rules": [{"do": {"action": "move", "dx": 0, "dy": 0}}]}
    assert replace_rule_conditions(params, 0, []) == params
    assert "when" not in replace_rule_conditions(params, 0, [])["rules"][0]
    changed = replace_rule_conditions(params, 0, [ConditionClause("energy", "<", 3)])
    cleared = replace_rule_conditions(changed, 0, [])
    assert cleared["rules"][0]["when"] == [] and params["rules"][0].keys() == {"do"}


@pytest.mark.parametrize("when", [
    "energy < 10 or x > 1", "energy + 1 < 4", "not energy", {"lhs": "energy", "op": "in", "rhs": 3},
    {"lhs": "energy", "op": "<", "rhs": 3, "extra": 1}, [["energy < 3"]],
    {"lhs": True, "op": "==", "rhs": 1}, {"lhs": "random", "op": "<", "rhs": float("nan")},
    "random < 1e999",
])
def test_unsupported_conditions_require_advanced_view_without_discarding_data(when):
    with pytest.raises(ValidationError):
        condition_rows(when)
    params = {"rules": [{"when": when, "do": {"action": "move", "dx": 0, "dy": 0}}]}
    with pytest.raises(ValidationError):
        replace_rule_conditions(params, 0, [])
    assert params["rules"][0]["when"] is when


def test_unknown_envelope_alias_cycles_and_invalid_indices_fail_without_partial_rewrite():
    params = {"rules": {"rules": [], "extra": {"preserve": True}}}
    original = deepcopy(params)
    with pytest.raises(ValidationError, match="Advanced"):
        rule_data(params)
    assert params == original
    with pytest.raises(ValidationError, match="alias"):
        condition_rows("fuel < 3", {"fuel": "other", "other": "fuel"})
    valid = {"rules": [{"do": {"action": "move", "dx": 0, "dy": 0}}]}
    for index in (-1, True, 1, 0.0):
        with pytest.raises(ValidationError, match="rule index"):
            replace_rule_conditions(valid, index, [])


def test_world_validation_checks_layer_and_registered_field_without_requiring_entity_component():
    world = World(8, 8)
    world.define_field("food", initial=2)
    world.define_layer("vector", shape=(2,))
    entity = world.spawn(Position(2, 2))
    before = state(world)
    rows = [ConditionClause("Energy.value", "<", 5), ConditionClause("field:food", ">=", 1)]
    canonical = validate_condition_rows(rows, world=world)
    assert not _compile_when(canonical, DEFAULT_ALIASES)[0](world, entity)
    assert "Energy" not in world._stores and state(world) == before
    for operand in ("field:missing", "field:vector", "Missing.value", "Energy.missing"):
        with pytest.raises(ValidationError):
            validate_condition_rows([ConditionClause(operand, "<", 3)], world=world)
    assert state(world) == before


def test_condition_edit_changes_real_decision_and_undo_restores_rule_delegate_cache():
    world = World(8, 8)
    params = {"rules": [
        {"when": "energy < 10", "do": {"brain": "go_to", "x": 99, "y": 99, "retry": 6}},
        {"do": {"action": "move", "dx": .5, "dy": 0}},
    ]}
    entity = world.spawn(Position(2, 2), Energy(4, 10), Brain("rule", params))
    brain = world.get(entity, Brain)
    assert brain.get_policy().decide(world, entity) == []
    assert brain.policy._delegates["0.0"]._retry_at == 6
    before, stack = state(world), CommandStack()
    replacement = replace_rule_conditions(params, 0, [ConditionClause("energy", ">=", 10)])
    stack.execute(world, SetFields(entity, Brain, {"kind": "rule", "params": replacement}))
    assert brain.policy is None and brain.get_policy().decide(world, entity) == [Move(.5, 0)]
    after = state(world)
    stack.undo(world)
    assert state(world) == before and brain.get_policy()._delegates["0.0"]._retry_at == 6
    assert brain.get_policy().decide(world, entity) == []
    stack.redo(world)
    assert state(world) == after and brain.get_policy().decide(world, entity) == [Move(.5, 0)]
