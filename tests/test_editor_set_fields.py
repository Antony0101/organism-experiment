from copy import deepcopy

import pytest

from simworld import Appearance, Brain, Position
from simworld.editor.commands import CommandStack
from simworld.editor.errors import ValidationError
from tests.editor_helpers import build_demo, roundtrip, state


def test_set_fields_roundtrip_and_immediate_spatial_membership():
    from simworld.editor.commands import SetFields
    w = build_demo()
    e = w.entities()[2]
    roundtrip(w, SetFields(e, Position, {"x": 15, "y": 12}))
    stack = CommandStack()
    original = w.get(e, Position)
    stack.execute(w, SetFields(e, "Position", {"x": 15, "y": 12}))
    assert w.get(e, Position) is original and w.nearby((15, 12), 0) == [e]
    stack.undo(w)
    assert w.nearby((6, 3), 0) == [e] and not w.nearby((15, 12), 0)


def test_set_fields_merge_keeps_oldest_old_and_latest_new():
    from simworld.editor.commands import SetField
    w, stack = build_demo(), CommandStack()
    e, before = w.entities()[0], state(w)
    stack.execute(w, SetField(e, Position, "x", 5))
    stack.execute(w, SetField(e, Position, "x", 9))
    assert len(stack) == 1 and w.get(e, Position).x == 9
    after = state(w)
    stack.undo(w)
    assert state(w) == before
    stack.redo(w)
    assert state(w) == after


@pytest.mark.parametrize("values", [{"x": 8, "y": float("nan")}, {"typo": 1}])
def test_set_fields_invalid_multi_field_change_is_atomic(values):
    from simworld.editor.commands import SetFields
    w, stack = build_demo(), CommandStack()
    before, token = state(w), stack.token
    with pytest.raises(ValidationError):
        stack.execute(w, SetFields(w.entities()[0], Position, values))
    assert state(w) == before and stack.token == token


def test_set_fields_copies_mutable_data_noop_clamping_and_invalidates_brain_cache():
    from simworld.editor.commands import SetField
    w, stack = build_demo(), CommandStack()
    e = w.entities()[0]
    brain = w.get(e, Brain)
    cache = brain.policy = object()
    values = {"notes": [1]}
    cmd = SetField(e, Brain, "params", values)
    values["notes"].append(2)
    stack.execute(w, cmd)
    assert brain.params == {"notes": [1]} and brain.policy is None
    brain.params["notes"].append(3)
    stack.undo(w)
    stack.redo(w)
    assert brain.params == {"notes": [1]} and brain.policy is None
    stack.seal()
    token = stack.token
    stack.execute(w, SetField(e, Brain, "params", deepcopy(brain.params)))
    assert stack.token == token
    w.get(e, Appearance).size = 3
    roundtrip(w, SetField(e, Appearance, "size", 0, clamp=True))
    with pytest.raises(ValidationError):
        SetField(e, Appearance, "size", 0)


def test_custom_setters_are_rejected_before_they_can_mutate_other_fields(clean_components):
    from simworld import World, component, prop
    from simworld.editor.commands import SetField

    @component
    class CheckedValue:
        value: int = 0
        notes: list = prop(default_factory=list)

        def __setattr__(self, key, value):
            if key == "value" and hasattr(self, "notes"):
                self.notes.append(value)
                if value == 2:
                    raise ValueError("rejected")
            object.__setattr__(self, key, value)

    w, stack = World(), CommandStack()
    e = w.spawn(CheckedValue())
    before = state(w)
    with pytest.raises(ValidationError):
        stack.execute(w, SetField(e, CheckedValue, "value", 2))
    assert state(w) == before and not stack.can_undo
