"""Read-only Parent relationships and cycle-safe tree descriptions."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..ecs import entity_index

__all__ = ["TreeNode", "display_name", "parent_of", "parent_map", "children_map",
           "children_of", "ancestors", "descendants", "would_cycle", "roots",
           "build_tree", "flatten_tree", "unique_name"]


@dataclass
class TreeNode:
    """One displayed entity; children have independent lists."""

    entity: int
    label: str
    children: list[TreeNode] = field(default_factory=list)
    depth: int = 0


def display_name(world, entity):
    """Use an explicit name (even empty), otherwise Entity #<slot>."""
    name = world.name_of(entity)
    return f"Entity #{entity_index(entity)}" if name is None else name


def parent_of(world, entity):
    """Return a live, nonself parent or None; dead entities are also roots."""
    if not world.is_alive(entity):
        return None
    comp = world.try_get(entity, "Parent")
    parent = comp.entity if comp is not None else None
    return parent if world.is_alive(parent) and parent != entity else None


def parent_map(world):
    return {entity: parent_of(world, entity) for entity in world.entities()}


def children_map(world):
    """Include each live entity and None (natural roots); children use slot order."""
    parents = parent_map(world)
    result = {None: [], **{entity: [] for entity in parents}}
    for entity in sorted(parents, key=entity_index):
        result[parents[entity]].append(entity)
    return result


def children_of(world, entity):
    return children_map(world).get(entity, [])


def roots(world):
    """Return natural roots; closed cycles have no natural root."""
    return children_of(world, None)


def ancestors(world, entity):
    """Nearest parent first, stopping before a repeated entity."""
    if not world.is_alive(entity):
        return []
    result, seen = [], {entity}
    current = parent_of(world, entity)
    while current is not None and current not in seen:
        result.append(current)
        seen.add(current)
        current = parent_of(world, current)
    return result


def descendants(world, entity):
    """Pre-order descendants, excluding self and visiting cycle members once."""
    if not world.is_alive(entity):
        return []
    children = children_map(world)
    pending, seen, result = list(reversed(children[entity])), {entity}, []
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        result.append(current)
        pending.extend(reversed(children[current]))
    return result


def would_cycle(world, entity, parent):
    """Whether the proposed chain reaches self or an existing malformed cycle."""
    seen = {entity}
    while world.is_alive(parent):
        if parent in seen:
            return True
        seen.add(parent)
        parent = parent_of(world, parent)
    return False


def build_tree(world, *, filter=None):
    """Build a forest; promote unvisited cycle members in slot order.

    Text filtering matches case-insensitive labels or exact entity ids, retaining
    matches and their ancestor context while pruning other branches. Matching a
    parent does not automatically match all of its descendants.
    """
    if filter is not None and not isinstance(filter, str):
        raise TypeError("Hierarchy filter must be text or None.")
    children = children_map(world)
    parents = {child: parent for parent, entries in children.items() for child in entries}
    ordered = sorted((entity for entity in children if entity is not None), key=entity_index)
    forest, seen = [], set()
    for candidate in [*children[None], *ordered]:
        if candidate in seen:
            continue
        path, chain = [], set()
        root = candidate
        while root is not None and root not in seen and root not in chain:
            chain.add(root)
            path.append(root)
            root = parents[root]
        if root in chain:
            root = min(path[path.index(root):], key=entity_index)
        else:
            root = candidate
        pending = [(root, forest, 0)]
        while pending:
            entity, siblings, depth = pending.pop()
            if entity in seen:
                continue
            seen.add(entity)
            node = TreeNode(entity, display_name(world, entity), depth=depth)
            siblings.append(node)
            pending.extend((child, node.children, depth + 1) for child in reversed(children[entity]))
    query = "" if filter is None else filter.strip().casefold()
    if query:
        keep = set()
        for node in reversed(flatten_tree(forest)):
            node.children[:] = [child for child in node.children if child.entity in keep]
            if query in node.label.casefold() or query == str(node.entity) or node.children:
                keep.add(node.entity)
        forest = [node for node in forest if node.entity in keep]
    return forest


def flatten_tree(tree):
    """Flatten pre-order iteratively, also tolerating malformed view-model cycles."""
    pending, seen, result = list(reversed(tree)), set(), []
    while pending:
        node = pending.pop()
        if node.entity in seen:
            continue
        seen.add(node.entity)
        result.append(node)
        pending.extend(reversed(node.children))
    return result


def unique_name(world, base):
    """Choose the first free suffix without reserving or assigning a name."""
    if not isinstance(base, str):
        raise TypeError("Name base must be text.")
    candidate, suffix = base, 2
    while candidate in world._names:
        candidate = f"{base} ({suffix})"
        suffix += 1
    return candidate
