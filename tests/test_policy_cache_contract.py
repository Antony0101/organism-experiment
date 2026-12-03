from copy import deepcopy
from math import hypot

from simworld import Brain, Position, World
from simworld.editor.commands import CommandStack, SetField
from simworld.brains import Policy, brain
from simworld.editor.session import EditorSession
from simworld.editor.state import world_fingerprint, store_order
import pytest


def test_changed_configuration_changes_actual_decision_without_rng_draws():
    w = World(10, 10, seed=7)
    e = w.spawn(Position(1, 1), Brain.of('random_walk', step=0))
    b = w.get(e, Brain)
    old = b.get_policy()
    rng = deepcopy(w.rng.bit_generator.state)
    stack = CommandStack()
    stack.execute(w, SetField(e, Brain, 'params', {'step': 2}))
    assert b.policy is None
    assert b.get_policy() is not old
    assert w.rng.bit_generator.state == rng
    move = b.get_policy().decide(w, e)
    assert abs(hypot(move.dx, move.dy) - 2) < 1e-12


def test_direct_nested_edits_and_unrelated_edits():
    w = World()
    e = w.spawn(Position(), Brain.of('random_walk', step=1))
    b = w.get(e, Brain)
    original = b.get_policy()
    CommandStack().execute(w, SetField(e, Position, 'x', 2))
    assert b.get_policy() is original
    b.params['step'] = 3
    assert b.get_policy().step == 3
    current = b.get_policy()
    CommandStack().execute(w, SetField(e, Brain, 'params', {'step': 3}))
    assert b.get_policy() is current


@brain('trust_counter')
class Counter(Policy):
    def __init__(self, increment=1):
        super().__init__(increment=increment)
        self.count = 0
        self.increment = increment

    def decide(self, world, entity):
        self.count += self.increment
        return self.count


def test_history_restores_detached_runtime_and_merged_configuration():
    w = World()
    e = w.spawn(Brain.of('trust_counter'))
    b, stack = w.get(e, Brain), CommandStack()
    assert b.get_policy().decide(w, e) == 1
    before, order = world_fingerprint(w), store_order(w)
    stack.execute(w, SetField(e, Brain, 'params', {'increment': 2}))
    stack.execute(w, SetField(e, Brain, 'params', {'increment': 3}))
    assert len(stack) == 1
    assert b.get_policy().decide(w, e) == 3
    stack.undo(w)
    assert world_fingerprint(w) == before and store_order(w) == order
    assert b.get_policy().decide(w, e) == 2
    stack.redo(w)
    assert b.get_policy().decide(w, e) == 6
    stack.undo(w)
    assert b.get_policy().decide(w, e) == 2  # oldest captured state, detached


def test_repeated_play_stop_restores_custom_policy_rng_and_order():
    w = World()
    e = w.spawn(Brain.of('trust_counter'))
    s = EditorSession(w)
    w.get(e, Brain).get_policy().count = 7
    before, order = world_fingerprint(w), store_order(w)
    for _ in range(3):
        s.play()
        assert w.get(e, Brain).get_policy().decide(w, e) == 8
        w.rng.random()
        s.stop()
        assert w.get(e, Brain).get_policy().count == 7
        assert world_fingerprint(w) == before and store_order(w) == order


def test_uncopyable_policy_rejects_preview_before_mode_change():
    class Uncopyable(Counter):
        def __deepcopy__(self, memo):
            raise TypeError('socket cannot rewind')
    w = World()
    e = w.spawn(Brain())
    w.get(e, Brain).policy = Uncopyable()
    s = EditorSession(w)
    with pytest.raises(TypeError, match='cannot rewind'):
        s.play()
    assert s.mode == 'edit' and s._snapshot is None


def test_builtin_navigation_state_and_kind_history():
    from simworld.editor.commands import SetFields
    w = World()
    e = w.spawn(Position(), Brain.of('go_to', x=5, y=6))
    b = w.get(e, Brain)
    b.get_policy().state = 'blocked'
    b.policy._retry_at = 99
    session = EditorSession(w)
    session.play()
    w.get(e, Brain).get_policy()._retry_at = 1000
    session.stop()
    b = w.get(e, Brain)
    assert b.get_policy()._retry_at == 99
    session.execute(SetFields(e, Brain, {'kind': 'random_walk', 'params': {'step': 0}}))
    assert b.get_policy().decide(w, e).dx == 0
    session.undo()
    assert b.get_policy().state == 'blocked' and b.policy._retry_at == 99
    assert b.get_policy().decide(w, e) is None  # retry has not elapsed


def test_frozen_custom_policies_are_not_modified_by_cache_tracking():
    from dataclasses import dataclass
    @brain('trust_frozen')
    @dataclass(frozen=True)
    class Frozen(Policy):
        step: int = 1

        @property
        def params(self):
            return {'step': self.step}

        def decide(self, world, entity):
            return self.step
    b = Brain.of(Frozen(2))
    assert b.get_policy().decide(None, 0) == 2
    b.params['step'] = 4
    assert b.get_policy().decide(None, 0) == 4


def test_runtime_callable_with_lock_does_not_require_copying_for_decisions():
    from threading import Lock
    class Callable:
        def __init__(self):
            self.lock = Lock()
        def __call__(self, world, entity):
            return None
    b = Brain.of(Callable())
    policy = b.get_policy()
    assert b.get_policy() is policy
    assert policy.decide(None, 0) is None


def test_explicit_cache_replacement_accepts_new_policy_with_its_state():
    b = Brain.of('trust_counter', increment=1)
    b.get_policy()
    b.params = {'increment': 2}
    installed = Counter(2)
    installed.count = 17
    b.policy = installed
    assert b.get_policy() is installed
    assert b.get_policy().decide(None, 0) == 19


def test_json_scalar_type_changes_are_real_configuration_edits():
    @brain('trust_typed')
    class Typed(Policy):
        def __init__(self, value):
            super().__init__(value=value)
            self.value = value
        def decide(self, world, entity):
            return type(self.value).__name__
    w = World()
    e = w.spawn(Brain.of('trust_typed', value=True))
    b = w.get(e, Brain)
    assert b.get_policy().decide(w, e) == 'bool'
    stack = CommandStack()
    stack.execute(w, SetField(e, Brain, 'params', {'value': 1}))
    assert len(stack) == 1 and b.get_policy().decide(w, e) == 'int'
    b.params['value'] = True
    assert b.get_policy().decide(w, e) == 'bool'
