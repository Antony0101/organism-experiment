"""Complete hierarchy presentation preserves full IDs and simulation state."""

from copy import deepcopy
from dataclasses import FrozenInstanceError
import subprocess
import sys

import pytest

from simworld import Appearance, Position, World
from simworld.components import Parent
from simworld.ecs import EntityAllocator
from simworld.editor import EditorSession
from simworld.editor.hierarchy import build_tree, flatten_tree
from simworld.editor.hierarchy_model import build_hierarchy_model
from tests.editor_helpers import state


def forest():
    world = World(seed=89)
    root = world.spawn(name="Root")
    alpha = world.spawn(Parent(root), Position(), name="Alpha")
    beta = world.spawn(Parent(root), Appearance(), name="Beta")
    leaf = world.spawn(Parent(alpha), Position(), Appearance(), name="Needle")
    other = world.spawn(Position(), Appearance(), name="Other")
    blank = world.spawn(name="")
    unnamed = world.spawn()
    return world, dict(root=root, alpha=alpha, beta=beta, leaf=leaf, other=other,
                       blank=blank, unnamed=unnamed)


def ids(model):
    return [row.entity for row in model.rows]


def snapshot(world):
    return (state(world), deepcopy(world.rng.bit_generator.state),
            tuple((name, id(store), tuple(store)) for name, store in world._stores.items()),
            deepcopy((world.spatial._cells, world.spatial._where)))


def test_empty_and_complete_models_are_immutable_and_uncapped():
    empty = build_hierarchy_model(World())
    assert empty.rows == ()
    assert (empty.total_entities, empty.matching_entities, empty.context_rows,
            empty.filtered_rows, empty.visible_rows, empty.collapsed_rows) == (0, 0, 0, 0, 0, 0)
    assert empty.unknown_components == () and not empty.filter_active
    with pytest.raises(FrozenInstanceError):
        empty.total_entities = 1

    world = World()
    entities = [world.spawn(name=f"Entity {number}") for number in range(1001)]
    model = build_hierarchy_model(world)
    assert ids(model) == entities and model.visible_rows == model.total_entities == 1001
    assert model.matching_entities == model.filtered_rows == 1001
    assert model.context_rows == model.collapsed_rows == 0
    assert isinstance(model.rows, tuple)
    with pytest.raises(FrozenInstanceError):
        model.rows[0].entity = entities[-1]


def test_full_preorder_parents_and_leaf_expansion_match_the_effective_forest():
    world, e = forest()
    before = snapshot(world)
    model = build_hierarchy_model(world)
    assert ids(model) == [e[key] for key in ("root", "alpha", "leaf", "beta", "other", "blank", "unnamed")]
    assert [(row.parent, row.depth, row.has_children, row.expanded) for row in model.rows] == [
        (None, 0, True, True), (e["root"], 1, True, True),
        (e["alpha"], 2, False, False), (e["root"], 1, False, False),
        (None, 0, False, False), (None, 0, False, False), (None, 0, False, False),
    ]
    assert all(row.matched and not row.context_only for row in model.rows)
    assert model.rows[-2].label == "" and model.rows[-1].label == "Entity #6"
    assert snapshot(world) == before


@pytest.mark.parametrize("collapsed,expected,hidden", [
    (("root",), ("root", "other", "blank", "unnamed"), 3),
    (("alpha",), ("root", "alpha", "beta", "other", "blank", "unnamed"), 1),
    (("leaf",), ("root", "alpha", "leaf", "beta", "other", "blank", "unnamed"), 0),
    (("root", "alpha"), ("root", "other", "blank", "unnamed"), 3),
])
def test_collapse_counts_hidden_rows_without_changing_match_counts(collapsed, expected, hidden):
    world, e = forest()
    stored = {e[name] for name in collapsed}
    original = stored.copy()
    model = build_hierarchy_model(world, collapsed=stored)
    assert ids(model) == [e[name] for name in expected]
    assert model.matching_entities == model.filtered_rows == model.total_entities == 7
    assert model.visible_rows == 7 - hidden and model.collapsed_rows == hidden
    assert not model.filter_active and model.context_rows == 0
    assert stored == original
    for row in model.rows:
        if row.has_children:
            assert row.expanded == (row.entity not in stored)


def test_filter_temporarily_reveals_collapsed_matching_paths_and_restores_saved_state():
    world, e = forest()
    stored = {e["root"], e["alpha"]}
    before = snapshot(world)
    filtered = build_hierarchy_model(world, text_filter="  nEeDle  ", collapsed=stored)
    assert ids(filtered) == [e["root"], e["alpha"], e["leaf"]]
    assert [(row.matched, row.context_only) for row in filtered.rows] == [(False, True), (False, True), (True, False)]
    assert all(row.expanded for row in filtered.rows[:-1])
    assert (filtered.matching_entities, filtered.context_rows, filtered.filtered_rows,
            filtered.visible_rows, filtered.collapsed_rows) == (1, 2, 3, 3, 0)
    assert filtered.filter_active and stored == {e["root"], e["alpha"]}
    plain = build_hierarchy_model(world, text_filter="  ", collapsed=stored)
    assert ids(plain) == [e["root"], e["other"], e["blank"], e["unnamed"]]
    assert not plain.rows[0].expanded and not plain.filter_active
    assert snapshot(world) == before


@pytest.mark.parametrize("text,expected", [
    ("ROOT", ("root",)), ("Beta", ("root", "beta")),
    ("missing", ()), ("Other", ("other",)),
])
def test_text_filter_keeps_only_matches_and_context_not_all_matching_parent_descendants(text, expected):
    world, e = forest()
    model = build_hierarchy_model(world, text_filter=text)
    assert ids(model) == [e[name] for name in expected]
    if text == "ROOT":
        assert model.matching_entities == 1 and model.context_rows == 0
        assert not model.rows[0].has_children and not model.rows[0].expanded


def test_exact_full_id_and_unicode_casefold_filters_keep_context():
    world, e = forest()
    assert ids(build_hierarchy_model(world, text_filter=str(e["leaf"]))) == [e["root"], e["alpha"], e["leaf"]]
    assert build_hierarchy_model(world, text_filter=str(e["leaf"])[:-1]).rows == ()
    unicode_entity = world.spawn(Parent(e["root"]), name="Straße")
    assert ids(build_hierarchy_model(world, text_filter="STRASSE")) == [e["root"], unicode_entity]


def test_component_filters_are_and_combined_with_text_and_force_context_paths_open():
    world, e = forest()
    before = snapshot(world)
    model = build_hierarchy_model(world, components=("Position", "Appearance", "Position"),
                                  collapsed={e["root"], e["alpha"]})
    assert ids(model) == [e["root"], e["alpha"], e["leaf"], e["other"]]
    assert (model.matching_entities, model.context_rows, model.filtered_rows, model.collapsed_rows) == (2, 2, 4, 0)
    assert model.filter_active and not model.unknown_components
    assert ids(build_hierarchy_model(world, text_filter="Needle", components=("Position", "Appearance"))) == [e["root"], e["alpha"], e["leaf"]]
    assert build_hierarchy_model(world, text_filter="Alpha", components=("Position", "Appearance")).rows == ()
    one = build_hierarchy_model(world, components="Appearance")
    assert one.matching_entities == 3
    assert ids(one) == [e["root"], e["alpha"], e["leaf"], e["beta"], e["other"]]
    assert snapshot(world) == before


def test_unknown_and_registered_but_absent_components_produce_no_matches_or_new_stores(clean_components):
    from simworld.registry import component

    @component(name="Hierarchy absent")
    class Absent:
        value: int = 2

    world, _ = forest()
    before = snapshot(world)
    unknown = build_hierarchy_model(world, components=("Unknown A", "Position", "Unknown A", "Unknown B"))
    assert unknown.rows == () and unknown.unknown_components == ("Unknown A", "Unknown B")
    assert unknown.total_entities == 7 and unknown.filter_active
    assert (unknown.matching_entities, unknown.context_rows, unknown.filtered_rows,
            unknown.visible_rows, unknown.collapsed_rows) == (0, 0, 0, 0, 0)
    absent = build_hierarchy_model(world, components=("Hierarchy absent",))
    assert absent.rows == () and not absent.unknown_components and absent.filter_active
    assert "Hierarchy absent" not in world._stores
    assert snapshot(world) == before


def test_component_inspection_never_constructs_values_or_queries_and_preserves_session(clean_components, monkeypatch):
    from simworld import component, prop

    constructed = []

    @component(name="Hierarchy.factory")
    class FactoryData:
        values: list = prop(default_factory=lambda: constructed.append("factory") or [])

    world, e = forest()
    world.add(e["leaf"], FactoryData())
    session = EditorSession(world)
    session.select([e["other"], e["leaf"]])
    constructed.clear()
    before = snapshot(world), session.history.token, tuple(session.selection), session.dirty

    def forbidden_query(*args, **kwargs):
        raise AssertionError("Presentation must not run a world query.")

    monkeypatch.setattr(world, "query", forbidden_query)
    model = build_hierarchy_model(world, components=("Hierarchy.factory",), collapsed={e["root"]})
    assert ids(model) == [e["root"], e["alpha"], e["leaf"]]
    assert constructed == []
    assert (snapshot(world), session.history.token, tuple(session.selection), session.dirty) == before


def test_slot_order_and_full_generation_collapse_ids_never_retarget_reused_slots():
    world = World()
    world._alloc = EntityAllocator.from_dict({"generations": [2**25 + 89], "alive": [False], "free": [0]})
    root = world.spawn(name="Root")
    stale = world.spawn(Parent(root), name="Old branch")
    later = world.spawn(Parent(root), name="Later slot")
    world.despawn(stale)
    reused = world.spawn(Parent(root), name="Reused branch")
    leaf = world.spawn(Parent(reused), name="Leaf")
    assert root > 2**53 and reused > later
    stored = {stale}
    model = build_hierarchy_model(world, collapsed=stored)
    assert ids(model) == [root, reused, leaf, later]
    assert model.rows[1].expanded and model.collapsed_rows == 0
    assert stored == {stale}
    assert ids(build_hierarchy_model(world, collapsed={reused})) == [root, reused, later]
    assert ids(build_hierarchy_model(world, text_filter=str(root))) == [root]
    assert ids(build_hierarchy_model(world, text_filter=str(leaf))) == [root, reused, leaf]


def test_malformed_cycles_use_effective_forest_parents_for_filtering_and_collapse():
    world = World()
    attached, first, second, orphan, self_parent = [world.spawn(name=str(i)) for i in range(5)]
    world.add(attached, Parent(first))
    world.add(first, Parent(second))
    world.add(second, Parent(first))
    world.add(orphan, Parent(123))
    world.add(self_parent, Parent(self_parent))
    before = snapshot(world)
    model = build_hierarchy_model(world)
    expected = flatten_tree(build_tree(world))
    assert ids(model) == [node.entity for node in expected]
    by_id = {row.entity: row for row in model.rows}
    assert by_id[first].parent is None
    assert by_id[second].parent == first and by_id[attached].parent == first
    assert by_id[orphan].parent is None and by_id[self_parent].parent is None
    filtered = build_hierarchy_model(world, text_filter=str(attached), collapsed={first})
    assert ids(filtered) == [first, attached]
    assert filtered.context_rows == 1 and filtered.rows[0].expanded
    assert ids(build_hierarchy_model(world, collapsed={first})) == [orphan, self_parent, first]
    assert snapshot(world) == before


def test_ten_thousand_deep_chain_retains_all_ancestors_without_recursion_or_cap():
    world = World()
    entities = [world.spawn(name="Root")]
    for number in range(9999):
        entities.append(world.spawn(Parent(entities[-1]), name=f"Node {number}"))
    filtered = build_hierarchy_model(world, text_filter=str(entities[-1]), collapsed={entities[0]})
    assert ids(filtered) == entities
    assert filtered.matching_entities == 1 and filtered.context_rows == 9999
    assert filtered.filtered_rows == filtered.visible_rows == filtered.total_entities == 10000
    assert filtered.collapsed_rows == 0 and filtered.rows[-1].depth == 9999
    assert filtered.rows[-1].parent == entities[-2]
    plain = build_hierarchy_model(world, collapsed={entities[0]})
    assert ids(plain) == entities[:1] and plain.collapsed_rows == 9999


@pytest.mark.parametrize("kwargs", [{"text_filter": None}, {"text_filter": 1},
                                  {"components": (Position,)}, {"components": ("Position", 1)}])
def test_invalid_filter_shapes_reject_without_changing_world(kwargs):
    world, _ = forest()
    before = snapshot(world)
    with pytest.raises(TypeError):
        build_hierarchy_model(world, **kwargs)
    assert snapshot(world) == before


def test_new_full_model_keeps_legacy_capped_adapter_and_headless_import_boundary():
    from simworld.editor.gui_model import HIERARCHY_LIMIT, hierarchy_rows

    world = World()
    entities = [world.spawn() for _ in range(405)]
    legacy_rows, omitted = hierarchy_rows(world)
    assert [row.entity for row in legacy_rows] == entities[:HIERARCHY_LIMIT] and omitted == 5
    assert ids(build_hierarchy_model(world)) == entities
    subprocess.run([sys.executable, "-c", "import sys; import simworld.editor.hierarchy_model; "
                    "assert not any(name.startswith(('PySide6','dearpygui','pygame')) for name in sys.modules)"], check=True)
