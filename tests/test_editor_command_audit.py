"""Every concrete command rejects invalid work without changing world/history."""
import pytest

import simworld.editor as ed
from simworld import Position, SimWorldError
from tests.editor_helpers import build_demo, state


CASES = [
    ("CreateEntity", lambda w, e: ed.CreateEntity(name="landmark")),
    ("DeleteEntity", lambda w, e: ed.DeleteEntity(0)),
    ("DuplicateEntity", lambda w, e: ed.DuplicateEntity(0)),
    ("RenameEntity", lambda w, e: ed.RenameEntity(e, "landmark")),
    ("ReparentEntity", lambda w, e: ed.ReparentEntity(e, e)),
    ("AddComponent", lambda w, e: ed.AddComponent(e, Position())),
    ("RemoveComponent", lambda w, e: ed.RemoveComponent(e, "Parent")),
    ("SetFields", lambda w, e: ed.SetFields(e, Position, {"x": float("nan")})),
    ("SetField", lambda w, e: ed.SetField(e, Position, "missing", 1)),
    ("MultiSetFields", lambda w, e: ed.MultiSetFields(w, [e, 0], Position, {"x": 1})),
    ("TranslateEntities", lambda w, e: ed.TranslateEntities([e, 0], (1, 1))),
    ("SpawnPrefabBatch", lambda w, e: ed.SpawnPrefabBatch("missing", [(0, 0)])),
    ("ApplyGeneratedTerrain", lambda w, e: ed.ApplyGeneratedTerrain(None)),
    ("PaintLayer", lambda w, e: ed.PaintLayer("missing", 0, 0, ed.Brush())),
    ("PaintCells", lambda w, e: ed.PaintCells("food", [(0, 0), (w.width, 0)], ed.Brush())),
    ("FillLayerRegion", lambda w, e: ed.FillLayerRegion("missing", 0, 0, 1, 1)),
    ("DefineLayer", lambda w, e: ed.DefineLayer("food")),
    ("SetLayerProperty", lambda w, e: ed.SetLayerProperty("food", "min", 4)),
    ("DefineTerrain", lambda w, e: ed.DefineTerrain("other", 0)),
    ("EditTerrain", lambda w, e: ed.EditTerrain("land", move_cost=0)),
    ("SetWorldSetting", lambda w, e: ed.SetWorldSetting("width", 1)),
    ("SetResourceValue", lambda w, e: ed.SetResourceValue("rng", 1)),
    ("SetModuleEnabled", lambda w, e: ed.SetModuleEnabled("missing", False)),
    ("SetSystemEnabled", lambda w, e: ed.SetSystemEnabled("missing", False)),
    ("SetSystemOrder", lambda w, e: ed.SetSystemOrder("missing", 1)),
    ("SetSystemStage", lambda w, e: ed.SetSystemStage("spatial_sync", "missing")),
    ("SetSystemEvery", lambda w, e: ed.SetSystemEvery("spatial_sync", 0)),
    ("DefinePrefab", lambda w, e: ed.DefinePrefab("bad", {"Position": {"missing": 1}})),
    ("DefinePrefabFromEntity", lambda w, e: ed.DefinePrefabFromEntity(w, 0, "bad")),
    ("DeletePrefab", lambda w, e: ed.DeletePrefab("missing")),
    ("SpawnPrefab", lambda w, e: ed.SpawnPrefab("missing")),
    ("DefineComponentSchema", lambda w, e: ed.DefineComponentSchema(ed.SchemaStore(), ed.ComponentSchema("Position"))),
    ("RemoveComponentSchema", lambda w, e: ed.RemoveComponentSchema(ed.SchemaStore(), "Missing")),
    ("Composite", lambda w, e: ed.Composite([ed.RenameEntity(e, "rolled-back"), ed.RemoveComponent(e, "Parent")])),
]


@pytest.mark.parametrize("name,factory", CASES, ids=[name for name, _ in CASES])
def test_every_command_failure_preserves_full_state_and_existing_redo(name, factory, clean_components):
    from simworld.registry import COMPONENTS
    world, stack = build_demo(), ed.CommandStack()
    e = world.entities()[0]
    stack.execute(world, ed.RenameEntity(e, "temporary"))
    stack.undo(world)
    before, token, registry = state(world), stack.token, dict(COMPONENTS.items())
    spatial = dict(world.spatial._where)
    with pytest.raises((SimWorldError, ValueError, TypeError)):
        stack.execute(world, factory(world, e))
    assert state(world) == before and stack.token == token and stack.can_redo
    assert world.spatial._where == spatial and dict(COMPONENTS.items()) == registry


def test_audit_accounts_for_every_exported_concrete_command():
    public = {name for name in ed.__all__ if isinstance(getattr(ed, name), type)
              and issubclass(getattr(ed, name), ed.Command) and name != "Command"}
    assert public == {name for name, _ in CASES}


@pytest.mark.parametrize("factory", [
    lambda w, e: ed.SetFields(e, Position, {}),
    lambda w, e: ed.SetField(e, Position, "x", w.get(e, Position).x),
    lambda w, e: ed.SetLayerProperty("food", "max", 3),
    lambda w, e: ed.SetWorldSetting("dt", 1),
    lambda w, e: ed.SetResourceValue("custom", None),
    lambda w, e: ed.SetModuleEnabled("core", True),
    lambda w, e: ed.SetSystemEnabled("spatial_sync", True),
    lambda w, e: ed.SetSystemOrder("spatial_sync", -100),
    lambda w, e: ed.SetSystemStage("spatial_sync", "sense"),
    lambda w, e: ed.SetSystemEvery("spatial_sync", 1),
])
def test_noops_preserve_world_history_and_redo(factory):
    world, stack = build_demo(), ed.CommandStack()
    world.resources["custom"] = None
    e = world.entities()[0]
    stack.execute(world, ed.RenameEntity(e, "temporary"))
    stack.undo(world)
    before, token = state(world), stack.token
    stack.execute(world, factory(world, e))
    assert state(world) == before and stack.token == token and stack.can_redo
