"""Hierarchy edits restore raw Parent values, identities and store order."""

import pytest

from simworld import Position, StaleEntityError, World
from simworld.components import Parent
from simworld.editor.commands import CommandStack
from simworld.editor.errors import EditorError
from tests.editor_helpers import roundtrip, state


@pytest.mark.parametrize("old,remove", [
    ("absent", False), ("zero", False), ("other", False), ("dead", False),
    ("self", False), ("zero", True), ("other", True), ("dead", True), ("self", True),
])
def test_reparent_exact_roundtrip_for_raw_parent_states(old, remove):
    from simworld.editor.commands import ReparentEntity

    w = World()
    first, entity, target, last = [w.spawn() for _ in range(4)]
    dead = w.spawn()
    w.despawn(dead)
    w.add(first, Parent(target))
    values = {"zero": 0, "other": last, "dead": dead, "self": entity}
    if old != "absent":
        w.add(entity, Parent(values[old]))
    w.add(last, Parent(target))
    roundtrip(w, ReparentEntity(entity, None if remove else target))
    instance = w.try_get(entity, Parent)
    store = w._stores["Parent"]
    before, stack = state(w), CommandStack()
    stack.execute(w, ReparentEntity(entity, 0 if remove else target))
    assert w.try_get(entity, Parent) is None if remove else w.get(entity, Parent).entity == target
    stack.undo(w)
    assert state(w) == before and w._stores["Parent"] is store
    assert w.try_get(entity, Parent) is instance


def test_reparent_noops_and_invalid_targets_are_atomic():
    from simworld.editor.commands import ReparentEntity

    w = World()
    root = w.spawn()
    child = w.spawn(Parent(root))
    leaf = w.spawn(Parent(child))
    dead = w.spawn()
    w.despawn(dead)
    before, stack = state(w), CommandStack()
    stack.execute(w, ReparentEntity(root, None))
    stack.execute(w, ReparentEntity(child, root))
    assert len(stack) == 0 and state(w) == before
    for entity, parent, error in [
        (root, root, EditorError), (root, leaf, EditorError), (child, dead, StaleEntityError),
        (dead, root, StaleEntityError), (root, True, StaleEntityError),
        (root, False, StaleEntityError), (root, 0.0, StaleEntityError),
    ]:
        with pytest.raises(error):
            stack.execute(w, ReparentEntity(entity, parent))
        assert state(w) == before and len(stack) == 0


def test_reparent_into_a_world_without_a_parent_store_roundtrips():
    from simworld.editor.commands import ReparentEntity

    w = World()
    entity, target = w.spawn(), w.spawn()
    assert "Parent" not in w._stores
    roundtrip(w, ReparentEntity(entity, target))


@pytest.mark.parametrize("recursive", [False, True])
def test_leaf_delete_factory_is_one_exact_command(recursive):
    from simworld.editor.commands import delete_entity_command

    w = World()
    entity = w.spawn(name="leaf")
    roundtrip(w, delete_entity_command(w, entity, recursive=recursive))


def branch_world(*, root=False):
    w = World(20, 20, cell_size=1)
    grand = w.spawn(Position(1, 1), name="grand")
    branch = w.spawn(Position(2, 2), name="branch")
    left = w.spawn(Position(3, 3), name="left")
    leaf = w.spawn(Position(4, 4), name="leaf")
    right = w.spawn(Position(5, 5), name="right")
    other = w.spawn(Position(6, 6), name="other")
    # Parent ordinals deliberately interleave direct children and grandchildren.
    for entity, parent in [(leaf, left), (right, branch), (other, grand), (left, branch)]:
        w.add(entity, Parent(parent))
    if not root:
        w.add(branch, Parent(grand))
    return w, grand, branch, left, leaf, right, other


@pytest.mark.parametrize("recursive,root", [(False, False), (False, True), (True, False), (True, True)])
def test_branch_delete_modes_roundtrip_as_one_entry_with_exact_instances(recursive, root):
    from simworld.editor.commands import delete_entity_command

    w, grand, branch, left, leaf, right, other = branch_world(root=root)
    roundtrip(w, delete_entity_command(w, branch, recursive=recursive))
    before, nearby = state(w), w.nearby((4, 4), 20, distances=True)
    refs = {name: (store, dict(store)) for name, store in w._stores.items()}
    stack, cmd = CommandStack(), delete_entity_command(w, branch, recursive=recursive)
    stack.execute(w, cmd)
    after = state(w)
    assert len(stack) == 1 and not w.is_alive(branch) and w.is_alive(other)
    if recursive:
        assert all(not w.is_alive(e) for e in (left, leaf, right))
    else:
        assert w.is_alive(left) and w.is_alive(leaf) and w.is_alive(right)
        assert w.get(leaf, Parent).entity == left
        for child in (left, right):
            assert w.try_get(child, Parent) is None if root else w.get(child, Parent).entity == grand
    for _ in range(2):
        stack.undo(w)
        assert state(w) == before and w.nearby((4, 4), 20, distances=True) == nearby
        for name, (store, entries) in refs.items():
            assert w._stores[name] is store
            assert all(w.get(e, name) is comp for e, comp in entries.items())
        stack.redo(w)
        assert state(w) == after
    stack.undo(w)
    assert state(w) == before


def test_recursive_delete_deduplicates_malformed_cycles_and_undo_is_exact():
    from simworld.editor.commands import delete_entity_command

    w = World()
    a, b, leaf = [w.spawn() for _ in range(3)]
    w.add(a, Parent(b))
    w.add(b, Parent(a))
    w.add(leaf, Parent(b))
    roundtrip(w, delete_entity_command(w, a, recursive=True))


def test_failed_branch_group_rolls_back_prior_reparents_and_keeps_history():
    from simworld.editor.commands import RenameEntity, delete_entity_command

    w, grand, branch, left, leaf, right, other = branch_world()
    stack = CommandStack()
    stack.execute(w, RenameEntity(other, "renamed"))
    cmd = delete_entity_command(w, branch)
    w.despawn(branch)  # invalidates the factory's final DeleteEntity after child edits
    before, token = state(w), stack.token
    with pytest.raises(StaleEntityError):
        stack.execute(w, cmd)
    assert state(w) == before and stack.token == token and len(stack) == 1
    with pytest.raises(StaleEntityError):
        delete_entity_command(w, branch)
