"""Command history behavior and exact do/undo/redo invariants."""

import pytest

from simworld.editor.commands import Command, CommandStack
from tests.editor_helpers import build_demo, roundtrip, state


class SetCounter(Command):
    """Small atomic test edit; concrete editor edits arrive after the stack."""
    def __init__(self, value, label="Counter", *, fail=False):
        self.value, self.label, self.fail = value, label, fail
        self.captured = False
    def do(self, world):
        if self.fail:
            raise ValueError("counter rejected")
        old = world.resources.get("counter", 0)
        if self.value == old:
            self.noop = True
            return
        if not self.captured:
            self.old, self.existed = old, "counter" in world.resources
            self.captured = True
        world.resources["counter"] = self.value
    def undo(self, world):
        if self.existed:
            world.resources["counter"] = self.old
        else:
            world.resources.pop("counter", None)


def test_real_stack_command_roundtrips_exact_state():
    roundtrip(build_demo(), SetCounter(3))


def test_history_lifo_labels_repeatable_redo_and_clear():
    w, stack = build_demo(), CommandStack()
    before = state(w)
    assert len(stack) == 0 and not stack.can_undo and not stack.can_redo
    assert stack.undo_label == stack.redo_label == ""
    assert stack.undo(w) is None and stack.redo(w) is None
    stack.execute(w, SetCounter(1, "One"))
    stack.execute(w, SetCounter(2, "Two"))
    assert stack.labels() == ["One", "Two"]
    assert stack.undo_label == "Two" and len(stack) == 2
    after = state(w)
    stack.undo(w)
    assert w.resources["counter"] == 1 and stack.redo_label == "Two"
    stack.undo(w)
    assert state(w) == before
    for _ in range(2):
        stack.redo(w)
        stack.redo(w)
        assert state(w) == after
        stack.undo(w)
        stack.undo(w)
        assert state(w) == before
    stack.clear()
    assert not stack.can_redo and not stack.can_undo and stack.labels() == []


def test_noops_failures_redo_invalidation_and_limit():
    w, stack = build_demo(), CommandStack(limit=2)
    stack.execute(w, SetCounter(1))
    stack.execute(w, SetCounter(2))
    stack.undo(w)
    before, labels = state(w), stack.labels()
    stack.execute(w, SetCounter(1))  # no-op preserves the existing redo branch
    with pytest.raises(ValueError, match="rejected"):
        stack.execute(w, SetCounter(5, fail=True))
    assert state(w) == before and stack.labels() == labels and stack.can_redo
    stack.execute(w, SetCounter(3))
    assert not stack.can_redo
    stack.execute(w, SetCounter(4))
    assert len(stack) == 2
    stack.undo(w)
    stack.undo(w)
    assert w.resources["counter"] == 1  # oldest entry was dropped


@pytest.mark.parametrize("limit", [0, -1, True, 2.5])
def test_invalid_history_limits_reject(limit):
    with pytest.raises(ValueError):
        CommandStack(limit=limit)


def test_failed_undo_and_redo_leave_history_intact():
    class Fragile(SetCounter):
        broken_undo = False
        def undo(self, world):
            if self.broken_undo:
                raise ValueError("undo rejected")
            super().undo(world)
    w, stack, cmd = build_demo(), CommandStack(), Fragile(1)
    stack.execute(w, cmd)
    cmd.broken_undo = True
    with pytest.raises(ValueError):
        stack.undo(w)
    assert len(stack) == 1 and not stack.can_redo
    cmd.broken_undo = False
    stack.undo(w)
    cmd.fail = True
    with pytest.raises(ValueError):
        stack.redo(w)
    assert len(stack) == 0 and stack.can_redo


class Slider(SetCounter):
    merge_key = ("counter",)
    def merge(self, newer):
        self.value = newer.value
        return True


def test_merge_changes_token_but_preserves_oldest_undo_and_latest_redo():
    w, stack = build_demo(), CommandStack()
    before = state(w)
    stack.execute(w, Slider(1))
    saved, revision = stack.token, stack.revision
    stack.execute(w, Slider(2))
    assert len(stack) == 1 and stack.token != saved
    assert stack.revision == revision + 1
    after = state(w)
    stack.undo(w)
    assert state(w) == before
    stack.redo(w)
    assert state(w) == after
    stack.undo(w)
    assert state(w) == before


def test_saved_token_returns_after_undo_and_redo_and_noops_only_change_revision():
    w, stack = build_demo(), CommandStack()
    empty = stack.token
    stack.execute(w, Slider(1))
    saved = stack.token
    stack.seal()
    stack.execute(w, Slider(2))
    assert len(stack) == 2 and stack.token != saved
    stack.undo(w)
    assert stack.token == saved
    stack.undo(w)
    assert stack.token == empty
    stack.redo(w)
    assert stack.token == saved
    revision = stack.revision
    stack.execute(w, Slider(1))
    assert stack.token == saved and stack.revision == revision + 1 and stack.can_redo
    with pytest.raises(ValueError):
        stack.execute(w, Slider(3, fail=True))
    assert stack.revision == revision + 1 and stack.token == saved


def test_merging_requires_same_type_key_and_consent_and_undo_redo_seal():
    class Different(Slider):
        pass
    class Declines(Slider):
        def merge(self, newer):
            return False
    w, stack = build_demo(), CommandStack()
    for cmd in [Slider(1), Different(2), Declines(3), Declines(4)]:
        stack.execute(w, cmd)
    assert len(stack) == 4
    cmd = Slider(5)
    cmd.merge_key = ("other",)
    stack.execute(w, cmd)
    assert len(stack) == 5
    stack.undo(w)
    stack.redo(w)
    next_cmd = Slider(6)
    next_cmd.merge_key = ("other",)
    stack.execute(w, next_cmd)
    assert len(stack) == 6  # redo sealed the preceding interaction


def test_history_truncation_does_not_falsely_return_to_initial_clean_token():
    w, stack = build_demo(), CommandStack(limit=1)
    initial = stack.token
    stack.execute(w, SetCounter(1))
    stack.execute(w, SetCounter(2))
    stack.undo(w)
    assert w.resources["counter"] == 1 and stack.token != initial
    revision = stack.revision
    stack.clear()
    assert stack.revision == revision + 1


def test_literal_length_token_can_be_dirty_after_truncating_older_saved_history():
    # The blueprint token includes len(undo); preserve/document its bounded-history
    # false-dirty behavior rather than claiming it is a full state fingerprint.
    w, stack = build_demo(), CommandStack(limit=2)
    stack.execute(w, SetCounter(1))
    stack.execute(w, SetCounter(2))
    saved, saved_state = stack.token, state(w)
    stack.execute(w, SetCounter(3))  # drops oldest entry
    stack.undo(w)
    assert state(w) == saved_state and stack.token != saved


class ReversePositions(Command):
    def do(self, world):
        self.old = list(world._stores["Position"].items())
        store = world._stores["Position"]
        store.clear()
        store.update(reversed(self.old))
    def undo(self, world):
        store = world._stores["Position"]
        store.clear()
        store.update(self.old)


def test_composite_roundtrip_and_partial_failure_restore_state_and_order():
    from simworld.editor.commands import Composite

    roundtrip(build_demo(), Composite([SetCounter(1), ReversePositions()], "Both"))
    w, stack = build_demo(), CommandStack()
    stack.execute(w, SetCounter(1))
    stack.execute(w, SetCounter(2))
    stack.undo(w)
    before, token, labels = state(w), stack.token, stack.labels()
    cmd = Composite([SetCounter(3), ReversePositions(), SetCounter(4, fail=True)], "Fail")
    with pytest.raises(ValueError, match="rejected"):
        stack.execute(w, cmd)
    assert state(w) == before and stack.token == token and stack.labels() == labels
    assert stack.can_redo
    cmd.commands[-1].fail = False
    stack.execute(w, cmd)  # failed composite remains usable
    stack.undo(w)
    assert state(w) == before


def test_nested_transactions_join_one_exact_undo_entry():
    w, stack = build_demo(), CommandStack()
    before = state(w)
    with stack.transaction(w, "Group"):
        stack.execute(w, SetCounter(1))
        with stack.transaction(w, "Inner"):
            stack.execute(w, SetCounter(2))
            stack.execute(w, ReversePositions())
        stack.execute(w, SetCounter(3))
    after = state(w)
    assert len(stack) == 1 and stack.labels() == ["Group"]
    stack.undo(w)
    assert state(w) == before
    stack.redo(w)
    assert state(w) == after
    stack.undo(w)
    assert state(w) == before


def test_failed_nested_group_rolls_back_only_its_scope_when_caught():
    w, stack = build_demo(), CommandStack()
    with stack.transaction(w, "Outer"):
        stack.execute(w, SetCounter(1))
        outer_state = state(w)
        with pytest.raises(ValueError):
            with stack.transaction(w, "Inner"):
                stack.execute(w, SetCounter(2))
                stack.execute(w, ReversePositions())
                stack.execute(w, SetCounter(3, fail=True))
        assert state(w) == outer_state
        stack.execute(w, SetCounter(4))
    assert len(stack) == 1 and w.resources["counter"] == 4
    stack.undo(w)
    assert "counter" not in w.resources


def test_failed_group_keeps_prior_history_redo_and_token_and_empty_groups_drop():
    w, stack = build_demo(), CommandStack()
    stack.execute(w, SetCounter(1))
    stack.execute(w, SetCounter(2))
    stack.undo(w)
    before, token = state(w), stack.token
    with pytest.raises(RuntimeError, match="abort"):
        with stack.transaction(w, "Fail"):
            stack.execute(w, SetCounter(3))
            with stack.transaction(w, "Inner"):
                stack.execute(w, ReversePositions())
            raise RuntimeError("abort")
    assert state(w) == before and stack.token == token and stack.can_redo
    with stack.transaction(w, "Empty"):
        stack.execute(w, SetCounter(1))
    assert stack.token == token and stack.can_redo


def test_transactions_reject_history_operations_and_different_worlds():
    from simworld.editor.errors import EditorError

    w, other, stack = build_demo(), build_demo(), CommandStack()
    with stack.transaction(w, "Group"):
        for operation in (lambda: stack.undo(w), lambda: stack.redo(w), stack.clear,
                          lambda: stack.execute(other, SetCounter(1))):
            with pytest.raises(EditorError):
                operation()
        with pytest.raises(EditorError):
            with stack.transaction(other, "Wrong"):
                pass
        stack.execute(w, SetCounter(1))
    stack.undo(w)
    assert "counter" not in w.resources


def test_composite_merges_children_only_when_all_consent_without_partial_changes():
    from simworld.editor.commands import Composite

    class Sometimes(Slider):
        def merge(self, newer):
            if newer.value == 99:
                return False
            return super().merge(newer)
    w, stack = build_demo(), CommandStack()
    before = state(w)
    first = Composite([Slider(1), Sometimes(2)], "First")
    stack.execute(w, first)
    stack.execute(w, Composite([Slider(3), Sometimes(4)], "Second"))
    assert len(stack) == 1
    merged = state(w)
    stack.execute(w, Composite([Slider(5), Sometimes(99)], "Declined"))
    assert len(stack) == 2 and first.commands[0].value == 3
    stack.undo(w)
    assert state(w) == merged
    stack.undo(w)
    assert state(w) == before
    stack.redo(w)
    assert state(w) == merged


def test_composite_all_noops_do_not_enter_history():
    from simworld.editor.commands import Composite

    w, stack = build_demo(), CommandStack()
    stack.execute(w, Composite([SetCounter(0)], "No change"))
    assert len(stack) == 0


def test_composite_merge_cannot_lose_undo_for_previously_noop_child():
    from simworld.editor.commands import Composite

    class KeySlider(Slider):
        def __init__(self, key, value):
            super().__init__(value)
            self.key, self.merge_key = key, ("resource", key)
        def do(self, world):
            old = world.resources.get(self.key, 0)
            if self.value == old:
                self.noop = True
                return
            if not self.captured:
                self.old, self.existed = old, self.key in world.resources
                self.captured = True
            world.resources[self.key] = self.value
        def undo(self, world):
            if self.existed:
                world.resources[self.key] = self.old
            else:
                world.resources.pop(self.key, None)

    w, stack = build_demo(), CommandStack()
    before = state(w)
    stack.execute(w, Composite([KeySlider("x", 0), KeySlider("y", 1)]))
    stack.execute(w, Composite([KeySlider("x", 2), KeySlider("y", 3)]))
    after = state(w)
    while stack.can_undo:
        stack.undo(w)
    assert state(w) == before
    while stack.can_redo:
        stack.redo(w)
    assert state(w) == after
