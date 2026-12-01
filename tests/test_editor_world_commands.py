from copy import deepcopy

import pytest

from simworld import Position, SimWorldError, World
from simworld.editor.commands import CommandStack
from simworld.editor.errors import ValidationError
from tests.editor_helpers import roundtrip, state


def test_define_terrain_creation_redefinition_and_layer_cleanup_roundtrip():
    from simworld.editor.commands_world import DefineTerrain
    w = World(7, 3)
    roundtrip(w, DefineTerrain("land", 0, fertility=2))
    assert "terrain" not in w.layers and not w.terrains.by_name
    original = w.define_terrain("land", 0, fertility=1)
    w.fill_terrain("land")
    layer = w.layers["terrain"]
    roundtrip(w, DefineTerrain("land", 0, move_cost=3, fertility=2))
    assert w.terrains.get("land") is original and w.layers["terrain"] is layer
    before = state(w)
    with pytest.raises(SimWorldError):
        CommandStack().execute(w, DefineTerrain("other", 0))
    assert state(w) == before


def test_edit_terrain_merge_restores_luts_props_and_invalidates_existing_routes():
    from simworld.editor.commands_world import EditTerrain
    w, stack = World(7, 3), CommandStack()
    w.define_terrain("land", 0, fertility=1)
    w.fill_terrain("land")
    assert w.find_path((0, 1), (6, 1))
    roundtrip(w, EditTerrain("land", color=(1, 2, 3), props={"fertility": 2}))
    before = state(w)
    stack.execute(w, EditTerrain("land", passable=False))
    assert not w.find_path((0, 1), (6, 1))
    stack.execute(w, EditTerrain("land", passable=True))
    assert len(stack) == 1 and w.find_path((0, 1), (6, 1))
    stack.undo(w)
    assert state(w) == before and w.terrains.prop_grid("fertility")[0, 0] == 1


@pytest.mark.parametrize("name,value", [("seed", 22), ("dt", .25), ("cell_size", 1.5), ("energy_component", "Custom"), ("default_speed", 3), ("shuffle_actions", False), ("extra.note", {"items": [1]})])
def test_world_setting_roundtrips_rng_dt_spatial_and_extra(name, value):
    from simworld.editor.commands_world import SetWorldSetting
    w = World(7, 3)
    e = w.spawn(Position(6, 2))
    w.rng.random(5)
    before = state(w)
    roundtrip(w, SetWorldSetting(name, value))
    assert state(w) == before and w.nearby((6, 2), 0) == [e]
    assert w.resources["settings"] is w.settings and w.dt == w.settings.dt


def test_resources_copy_json_and_restore_absent_versus_none():
    from simworld.editor.commands_world import SetResourceValue
    w = World()
    roundtrip(w, SetResourceValue("custom", {"list": [1]}))
    w.resources["custom"] = None
    roundtrip(w, SetResourceValue("custom", {"list": [2]}))
    before = state(w)
    for key in ("rng", "settings", "time", "tick", "dt"):
        with pytest.raises(ValidationError):
            SetResourceValue(key, 2)
    with pytest.raises(ValidationError):
        SetResourceValue("bad", float("nan"))
    assert state(w) == before


@pytest.mark.parametrize("name,value", [("width", 2), ("height", 2), ("unknown", 1), ("dt", 0), ("cell_size", -1), ("seed", -1)])
def test_invalid_world_settings_reject_before_mutation(name, value):
    from simworld.editor.commands_world import SetWorldSetting
    w = World()
    before = state(w)
    with pytest.raises(ValidationError):
        CommandStack().execute(w, SetWorldSetting(name, value))
    assert state(w) == before


def test_module_and_system_toggles_roundtrip_and_noops():
    from simworld.editor.commands_world import SetModuleEnabled, SetSystemEnabled
    w, stack = World(modules=("movement",)), CommandStack()
    roundtrip(w, SetModuleEnabled("movement", False))
    roundtrip(w, SetSystemEnabled("spatial_sync", False))
    token = stack.token
    stack.execute(w, SetModuleEnabled("movement", True))
    stack.execute(w, SetSystemEnabled("spatial_sync", True))
    assert stack.token == token
    before = state(w)
    with pytest.raises(SimWorldError):
        stack.execute(w, SetModuleEnabled("unknown", False))
    assert state(w) == before


def test_system_order_changes_actual_execution_and_merges_with_exact_undo():
    from simworld.editor.commands_world import SetSystemOrder
    w, stack, trace = World(), CommandStack(), []
    @w.system(name="first", order=1)
    def first(world):
        trace.append("first")
    @w.system(name="second", order=2)
    def second(world):
        trace.append("second")
    roundtrip(w, SetSystemOrder("first", 3))
    w.step()
    assert trace == ["first", "second"]
    trace.clear()
    stack.execute(w, SetSystemOrder("first", 3))
    stack.execute(w, SetSystemOrder("first", 4))
    assert len(stack) == 1
    w.step()
    assert trace == ["second", "first"]
    stack.undo(w)
    trace.clear()
    w.step()
    assert trace == ["first", "second"]
