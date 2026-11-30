"""Verify the exact-state test oracle before production commands exist."""

import sys
from types import ModuleType

import pytest


def test_store_order_distinguishes_equivalent_fingerprints():
    from simworld.editor.state import store_order, world_fingerprint
    from tests.editor_helpers import build_demo, state

    a, b = build_demo(), build_demo()
    before = store_order(a)
    store = b._stores["Position"]
    store.update({})
    items = list(reversed(list(store.items())))
    store.clear()
    store.update(items)
    assert world_fingerprint(a) == world_fingerprint(b)
    assert store_order(a) != store_order(b)
    assert state(a) != state(b)
    assert before == store_order(a)
    a._stores["unused"] = {}
    assert before == store_order(a)


def test_demo_contains_six_independent_critters_and_landmark():
    from tests.editor_helpers import build_demo, state

    a, b = build_demo(), build_demo()
    assert state(a) == state(b)
    assert a.count() == 7 and a.count("Brain") == 6
    assert a.name_of(a.entity("landmark")) == "landmark"
    critters = [e for e, _ in a.query("Brain")]
    a.get(critters[0], "Brain").params["test"] = 1
    assert "test" not in a.get(critters[1], "Brain").params


@pytest.fixture
def delegating_stack(monkeypatch):
    """Only a test double: production CommandStack belongs to Step 115."""
    events = []
    class Stack:
        def execute(self, world, cmd):
            self.cmd = cmd
            events.append("do")
            cmd.do(world)
        def undo(self, world):
            events.append("undo")
            self.cmd.undo(world)
        def redo(self, world):
            events.append("redo")
            self.cmd.do(world)
    module = ModuleType("simworld.editor.commands")
    module.CommandStack = Stack
    monkeypatch.setitem(sys.modules, module.__name__, module)
    return events


class Edit:
    def __init__(self, *, noop=False, broken_undo=False, broken_redo=False):
        self.noop, self.broken_undo, self.broken_redo = noop, broken_undo, broken_redo
        self.count = 0
    def do(self, w):
        self.count += 1
        if not self.noop:
            w.resources["edit"] = self.count if self.broken_redo else 1
    def undo(self, w):
        if not self.broken_undo:
            w.resources.pop("edit", None)


@pytest.mark.parametrize("redo,events", [
    (True, ["do", "undo", "redo", "undo"]), (False, ["do", "undo"]),
])
def test_roundtrip_orchestrates_all_exact_checks(delegating_stack, redo, events):
    from tests.editor_helpers import build_demo, roundtrip

    roundtrip(build_demo(), Edit(), check_redo=redo)
    assert delegating_stack == events


@pytest.mark.parametrize("kwargs", [{"noop": True}, {"broken_undo": True}, {"broken_redo": True}])
def test_roundtrip_rejects_broken_commands(delegating_stack, kwargs):
    from tests.editor_helpers import build_demo, roundtrip

    with pytest.raises(AssertionError):
        roundtrip(build_demo(), Edit(**kwargs))
