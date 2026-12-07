"""Complete, immutable entity hierarchy descriptions without GUI dependencies.

Filtering keeps ancestor context from the same cycle-safe forest used by the
editor's hierarchy helpers. Collapse state is presentation input: this module
never changes it, selection, component stores or simulation state.
"""

from __future__ import annotations

from dataclasses import dataclass

from ..registry import COMPONENTS
from .hierarchy import build_tree, flatten_tree

__all__ = ["HierarchyModelRow", "HierarchyModel", "build_hierarchy_model"]


@dataclass(frozen=True)
class HierarchyModelRow:
    """One visible full-ID row, with its effective parent in the displayed forest.

    Malformed Parent cycles are cut by ``build_tree``; ``parent`` describes that
    effective forest rather than repeating a cyclic component relationship.
    ``has_children`` indicates retained children after filtering, and ``expanded``
    is false for leaves. Ancestors kept only to reveal a match are context rows.
    """

    entity: int
    label: str
    depth: int
    parent: int | None
    has_children: bool
    expanded: bool
    matched: bool
    context_only: bool


@dataclass(frozen=True)
class HierarchyModel:
    """All visible rows and counts before any GUI row-window limit.

    ``matching_entities`` includes matches hidden by a collapsed branch.
    ``context_rows`` counts retained unmatched ancestors, ``filtered_rows`` is
    matches plus context before collapse, and ``collapsed_rows`` is the number
    of those rows hidden by collapse. Active filters temporarily expand their
    retained paths, so their ``collapsed_rows`` is zero. Unknown requested
    component names produce no matches and are reported without creating stores.
    """

    rows: tuple[HierarchyModelRow, ...]
    total_entities: int
    matching_entities: int
    context_rows: int
    filtered_rows: int
    visible_rows: int
    collapsed_rows: int
    unknown_components: tuple[str, ...]
    filter_active: bool


def build_hierarchy_model(world, *, text_filter="", components=(), collapsed=()) -> HierarchyModel:
    """Describe the complete live forest in stable entity-slot preorder.

    Text matches case-insensitive display names or an exact full entity ID.
    Every requested component name must be present on a matching entity (AND).
    Matching a parent does not automatically match its descendants. Unmatched
    ancestors remain as context; active text/component filters reveal these
    paths even if their full IDs occur in the caller's saved ``collapsed`` set.

    ``components`` accepts an iterable of registered names, or one name. Repeated
    names are ignored. Stale collapse IDs are ignored, never pruned or converted
    to slot indices. Neither this function nor its result imposes a row cap.
    """
    if not isinstance(text_filter, str):
        raise TypeError("Hierarchy filter must be text.")
    names = (components,) if isinstance(components, str) else tuple(components)
    if any(not isinstance(name, str) for name in names):
        raise TypeError("Hierarchy component filters must be component names.")
    names = tuple(dict.fromkeys(names))
    query = text_filter.strip().casefold()
    filter_active = bool(query or names)
    collapsed_ids = frozenset(collapsed)
    unknown = tuple(name for name in names if name not in COMPONENTS)

    nodes = flatten_tree(build_tree(world))
    # Derive parents from the already cycle-cut forest, not raw Parent values.
    # Each stack entry is appended and removed once, even for a very deep chain.
    parents, stack = {}, []
    for node in nodes:
        del stack[node.depth:]
        parents[node.entity] = stack[-1] if stack else None
        stack.append(node.entity)

    stores = tuple(world._stores.get(name, {}) for name in names if name not in unknown)
    matches = set()
    if not unknown:
        for node in nodes:
            if (not query or query in node.label.casefold() or query == str(node.entity)) and all(
                node.entity in store for store in stores
            ):
                matches.add(node.entity)

    # A reverse preorder pass propagates each retained path once. Walking every
    # match's ancestors separately would become quadratic on a deep hierarchy.
    retained = set(matches)
    for node in reversed(nodes):
        if node.entity in retained:
            parent = parents[node.entity]
            if parent is not None:
                retained.add(parent)
    retained_parents = {parents[entity] for entity in retained if parents[entity] is not None}

    rows, expanded_ids = [], set()
    for node in nodes:
        entity = node.entity
        if entity not in retained:
            continue
        parent = parents[entity]
        if parent is not None and parent not in expanded_ids:
            continue
        has_children = entity in retained_parents
        expanded = has_children and (filter_active or entity not in collapsed_ids)
        matched = entity in matches
        rows.append(HierarchyModelRow(
            entity, node.label, node.depth, parent, has_children, expanded,
            matched, not matched,
        ))
        if expanded:
            expanded_ids.add(entity)

    return HierarchyModel(
        rows=tuple(rows), total_entities=len(nodes), matching_entities=len(matches),
        context_rows=len(retained) - len(matches), filtered_rows=len(retained),
        visible_rows=len(rows), collapsed_rows=len(retained) - len(rows),
        unknown_components=unknown, filter_active=filter_active,
    )
