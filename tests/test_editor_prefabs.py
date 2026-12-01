import pytest

from simworld import Position, SimWorldError, World
from simworld.components import Parent
from simworld.editor.commands import CommandStack
from tests.editor_helpers import roundtrip, state


def test_prefab_define_capture_delete_and_redefine_roundtrip():
    from simworld.editor.commands_world import DefinePrefab, DefinePrefabFromEntity, DeletePrefab
    w = World()
    e = w.spawn(Position(2, 3), Parent(0))
    roundtrip(w, DefinePrefab("marker", {"Position": {"x": 1}}))
    roundtrip(w, DefinePrefabFromEntity(w, e, "captured"))
    w.define_prefab("marker", {"Position": {"x": 4}})
    roundtrip(w, DefinePrefab("marker", {"Position": {"x": 1}}))
    roundtrip(w, DeletePrefab("marker"))
    stack = CommandStack()
    stack.execute(w, DefinePrefabFromEntity(w, e, "captured"))
    assert w.prefabs["captured"] == {"Position": {"x": 2, "y": 3}}
    before = state(w)
    with pytest.raises(SimWorldError):
        stack.execute(w, DefinePrefab("bad", {"Position": {"unknown": 1}}))
    assert state(w) == before


def test_positioned_prefab_spawn_overrides_exact_allocator_and_redo():
    from simworld.editor.commands_world import SpawnPrefab
    w = World()
    w.define_prefab("marker", {"Position": {"x": 1}, "Appearance": {}})
    roundtrip(w, SpawnPrefab("marker", position=(4, 5), overrides={"Appearance.size": 3}, name="created"))
    before = state(w)
    with pytest.raises((SimWorldError, ValueError)):
        CommandStack().execute(w, SpawnPrefab("marker", position=(float("nan"), 2)))
    assert state(w) == before
