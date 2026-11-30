"""Private restoration primitives retain component identities and iteration order."""

import pytest

from simworld import Appearance, MissingComponentError, NotAComponentError, Position, StaleEntityError, World
from tests.editor_helpers import state


def test_middle_store_entry_roundtrip_retains_dict_order_and_same_instance():
    from simworld.editor.commands import _insert_at, _pop_with_index

    objects = [object(), object(), object()]
    store = dict(zip((10, 20, 30), objects))
    original_store = store
    comp, index = _pop_with_index(store, 20)
    assert comp is objects[1] and index == 1 and list(store) == [10, 30]
    _insert_at(store, 20, comp, index)
    assert store is original_store and list(store) == [10, 20, 30]
    assert store[20] is objects[1]
    with pytest.raises(KeyError):
        _pop_with_index(store, 99)
    assert list(store) == [10, 20, 30]


@pytest.mark.parametrize("index", [-1, 4, True, 1.5])
def test_bad_insert_indices_reject_without_mutating_store(index):
    from simworld.editor.commands import _insert_at

    store = {1: object(), 2: object(), 3: object()}
    before = list(store.items())
    with pytest.raises((IndexError, TypeError)):
        _insert_at(store, 4, object(), index)
    assert list(store.items()) == before


def test_take_and_put_position_restore_exact_state_identity_and_nearby_results():
    from simworld.editor.commands import _put_component, _take_component

    w = World(20, 10, cell_size=1)
    entities = [w.spawn(Position(x, 1), Appearance()) for x in (1, 2, 3)]
    entity = entities[1]
    before, nearby = state(w), w.nearby((2, 1), 2, distances=True)
    store, comp = w._stores["Position"], w.get(entity, Position)
    removed, index = _take_component(w, entity, Position)
    assert removed is comp and index == 1 and w.is_alive(entity)
    assert entity not in w.spatial._where and entity not in w.nearby((2, 1), 2)
    assert w.has(entity, Appearance)
    _put_component(w, entity, "Position", removed, index)
    assert w._stores["Position"] is store and w.get(entity, Position) is comp
    assert state(w) == before and w.nearby((2, 1), 2, distances=True) == nearby
    _put_component(w, entity, Position, Position(15, 1))
    assert entity not in w.nearby((2, 1), 2) and entity in w.nearby((15, 1), 0)
    assert list(store) == entities
    _put_component(w, entity, Position, comp, index)
    assert state(w) == before and w.nearby((2, 1), 2, distances=True) == nearby


def test_take_and_put_nonspatial_component_restore_middle_instance():
    from simworld.editor.commands import _put_component, _take_component

    w = World()
    entities = [w.spawn(Appearance(size=i + 1)) for i in range(3)]
    before, store = state(w), w._stores["Appearance"]
    comp, index = _take_component(w, entities[1], "Appearance")
    _put_component(w, entities[1], "Appearance", comp, index)
    assert state(w) == before and w._stores["Appearance"] is store
    assert w.get(entities[1], Appearance) is comp


def test_helper_validation_is_atomic_for_stale_missing_mismatched_and_invalid_positions():
    from simworld.editor.commands import _alive, _put_component, _take_component

    w = World()
    e = w.spawn(Position(1, 1))
    dead = w.spawn()
    w.despawn(dead)
    before = state(w)
    for operation, error in [
        (lambda: _alive(w, dead), StaleEntityError),
        (lambda: _take_component(w, dead, "Position"), StaleEntityError),
        (lambda: _take_component(w, e, "Appearance"), MissingComponentError),
        (lambda: _put_component(w, dead, "Position", Position()), StaleEntityError),
        (lambda: _put_component(w, e, "Position", Appearance()), NotAComponentError),
        (lambda: _put_component(w, e, "Position", Position, 0), NotAComponentError),
        (lambda: _put_component(w, e, "Position", Position(2, 2), 99), IndexError),
        (lambda: _put_component(w, e, "Position", Position(float("nan"), 2)), ValueError),
    ]:
        with pytest.raises(error):
            operation()
        assert state(w) == before
        assert w.nearby((1, 1), 0) == [e]
