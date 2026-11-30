"""Read-only, cycle-safe hierarchy models ordered by entity slot."""

import pytest

from simworld import World
from simworld.components import Parent
from tests.editor_helpers import state


def tree_world():
    w = World()
    root = w.spawn(name="Root")
    alpha = w.spawn(Parent(root), name="Alpha")
    beta = w.spawn(Parent(root), name="Beta")
    leaf = w.spawn(Parent(alpha), name="Needle")
    return w, root, alpha, beta, leaf


def test_parent_maps_traversal_and_tree_are_read_only():
    from simworld.editor.hierarchy import (
        ancestors, build_tree, children_map, children_of, descendants, flatten_tree,
        parent_map, parent_of, roots, would_cycle,
    )

    w, root, alpha, beta, leaf = tree_world()
    before = state(w)
    assert parent_of(w, root) is None and parent_of(w, leaf) == alpha
    assert parent_map(w) == {root: None, alpha: root, beta: root, leaf: alpha}
    assert children_map(w) == {None: [root], root: [alpha, beta], alpha: [leaf], beta: [], leaf: []}
    assert children_of(w, root) == [alpha, beta] and roots(w) == [root]
    assert ancestors(w, leaf) == [alpha, root]
    assert descendants(w, root) == [alpha, leaf, beta]
    assert would_cycle(w, root, leaf) and would_cycle(w, alpha, alpha)
    assert not would_cycle(w, leaf, beta) and not would_cycle(w, leaf, None)
    nodes = flatten_tree(build_tree(w))
    assert [(n.entity, n.label, n.depth) for n in nodes] == [
        (root, "Root", 0), (alpha, "Alpha", 1), (leaf, "Needle", 2), (beta, "Beta", 1),
    ]
    assert state(w) == before


def test_dead_self_zero_and_absent_parents_are_roots_and_empty_names_survive():
    from simworld.editor.hierarchy import display_name, parent_of, roots

    w = World()
    dead = w.spawn()
    w.despawn(dead)
    orphan = w.spawn(Parent(dead))
    self_parent = w.spawn(name="")
    w.add(self_parent, Parent(self_parent))
    zero = w.spawn(Parent(0))
    absent = w.spawn()
    for entity in (orphan, self_parent, zero, absent):
        assert parent_of(w, entity) is None
    assert roots(w) == [orphan, self_parent, zero, absent]
    assert display_name(w, self_parent) == ""
    assert display_name(w, absent) == "Entity #3"
    assert parent_of(w, dead) is None


def test_children_sort_by_slot_index_instead_of_recycled_encoded_id():
    from simworld.editor.hierarchy import build_tree, children_of, flatten_tree

    w = World()
    root = w.spawn()
    stale = w.spawn(Parent(root))
    later_slot = w.spawn(Parent(root))
    w.despawn(stale)
    recycled = w.spawn(Parent(root))
    assert recycled > later_slot
    assert children_of(w, root) == [recycled, later_slot]
    assert [n.entity for n in flatten_tree(build_tree(w))] == [root, recycled, later_slot]


def test_malformed_cycles_terminate_and_tree_promotes_unvisited_entities_once():
    from simworld.editor.hierarchy import ancestors, build_tree, descendants, flatten_tree, roots, would_cycle

    w = World()
    a, b, c = [w.spawn() for _ in range(3)]
    w.add(a, Parent(b))
    w.add(b, Parent(a))
    w.add(c, Parent(b))
    assert roots(w) == []
    assert ancestors(w, a) == [b] and ancestors(w, c) == [b, a]
    assert descendants(w, a) == [b, c]
    assert would_cycle(w, c, a)  # proposed parent chain is already cyclic
    nodes = flatten_tree(build_tree(w))
    assert [n.entity for n in nodes] == [a, b, c]
    nodes[-1].children.append(nodes[0])  # even a malformed view model must terminate
    assert len(flatten_tree([nodes[0]])) == 3


def test_deep_chain_uses_iterative_traversals():
    from simworld.editor.hierarchy import ancestors, build_tree, descendants, flatten_tree

    w = World()
    entities = [w.spawn()]
    for _ in range(1100):
        entities.append(w.spawn(Parent(entities[-1])))
    nodes = flatten_tree(build_tree(w))
    assert [node.entity for node in nodes] == entities
    assert nodes[-1].depth == 1100
    assert ancestors(w, entities[-1]) == list(reversed(entities[:-1]))
    assert descendants(w, entities[0]) == entities[1:]


def test_cycle_promotion_preserves_attached_descendants_with_lower_slot_indices():
    from simworld.editor.hierarchy import build_tree, flatten_tree

    w = World()
    leaf, a, b = [w.spawn() for _ in range(3)]
    w.add(leaf, Parent(a))
    w.add(a, Parent(b))
    w.add(b, Parent(a))
    nodes = flatten_tree(build_tree(w))
    assert [(n.entity, n.depth) for n in nodes] == [(a, 0), (leaf, 1), (b, 1)]


@pytest.mark.parametrize("text,expected", [
    ("nEeDle", ["Root", "Alpha", "Needle"]), ("Beta", ["Root", "Beta"]),
    ("Root", ["Root"]), ("missing", []), ("", ["Root", "Alpha", "Needle", "Beta"]),
])
def test_filter_keeps_matches_and_their_ancestor_context(text, expected):
    from simworld.editor.hierarchy import build_tree, flatten_tree

    w, *_ = tree_world()
    assert [n.label for n in flatten_tree(build_tree(w, filter=text))] == expected


def test_exact_id_filter_unique_names_and_node_lists_are_independent():
    from simworld.editor.hierarchy import TreeNode, build_tree, flatten_tree, unique_name

    w, root, alpha, beta, leaf = tree_world()
    assert [n.entity for n in flatten_tree(build_tree(w, filter=str(leaf)))] == [root, alpha, leaf]
    w.spawn(name="Root (2)")
    w.spawn(name="Root (4)")
    assert unique_name(w, "Root") == "Root (3)" and unique_name(w, "free") == "free"
    w.spawn(name="")
    assert unique_name(w, "") == " (2)"
    a, b = TreeNode(root, "a"), TreeNode(beta, "b")
    a.children.append(TreeNode(alpha, "child"))
    assert b.children == []
    with pytest.raises(TypeError):
        build_tree(w, filter=123)
