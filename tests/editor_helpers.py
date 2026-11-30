"""Shared exact-state oracles for every editor command and session test."""

import simworld as sw
from simworld.editor.state import store_order, world_fingerprint


def state(world):
    return world_fingerprint(world), store_order(world)


def roundtrip(world, cmd, *, check_redo=True):
    # Lazy import lets the state/helper milestone precede the command stack.
    from simworld.editor.commands import CommandStack

    before = state(world)
    stack = CommandStack()
    stack.execute(world, cmd)
    after = state(world)
    assert after != before, "do must change fingerprint or store order"
    stack.undo(world)
    assert state(world) == before, "undo must restore exact state and order"
    if check_redo:
        stack.redo(world)
        assert state(world) == after, "redo must reproduce the first do exactly"
        stack.undo(world)
        assert state(world) == before, "second undo must restore exact state and order"


def build_demo(seed=1):
    """Six independent prefab critters and a named landmark on a small world."""
    world = sw.World(20, 20, seed=seed, modules=sw.BUILTIN_MODULES)
    world.define_terrain("land", 0, color=(90, 140, 70), fertility=1.0)
    world.fill_terrain("land")
    world.define_field("food", initial=0.5, max=3, regrow=0.02, regrow_by="fertility")
    world.define_prefab("critter", {
        "Position": {}, "Appearance": {"color": [220, 180, 70]},
        "Energy": {"value": 30, "max": 80}, "Metabolism": {"basal": 0.3, "diet": {"food": 4}},
        "Mover": {"speed": 1}, "Brain": {"kind": "seek_field", "params": {"field": "food"}},
        "Reproduction": {"threshold": 40, "offspring_energy": 20},
    })
    for i in range(6):
        world.spawn_prefab("critter", Position={"x": 2 + i * 2, "y": 3})
    world.spawn(sw.Position(10, 10), sw.Appearance((180, 180, 220), 2), name="landmark")
    return world
