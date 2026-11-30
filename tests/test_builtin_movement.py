"""Terrain and movement are opt-in modules around the core action services."""

import dataclasses as dc

from simworld import Move, Position, World
from simworld.registry import COMPONENTS


def test_terrain_module_defines_options_and_repeated_use_preserves_layer():
    world = World(5, 3, modules=(('terrain', {'terrains': [
        {'name': 'mud', 'id': 0, 'move_cost': 2, 'fertility': 1.5},
        {'name': 'wall', 'id': 1, 'passable': False},
    ]}),))
    layer = world.layers['terrain']
    world.set_terrain(2, 1, 'wall')
    world.use('terrain', terrains=[])
    assert world.layers['terrain'] is layer and layer.get(2, 1) == 1
    assert world.terrains.get('mud').props['fertility'] == 1.5
    assert world.modules['terrain'].builtin


def test_movement_module_loads_terrain_and_mover_metadata_integrates_with_costs(clean_components):
    from simworld import Mover, component

    @component(name='ModuleStamina')
    class Stamina:
        value: float = 10

    world = World(8, 4, modules=('movement',), dt=0.5, energy_component='ModuleStamina')
    assert list(world.modules) == ['core', 'terrain', 'movement']
    entity = world.spawn(Position(1, 1), Mover(speed=4, energy_per_unit=3), Stamina())
    world.act(entity, Move(9, 0))
    world.step()
    assert world.get(entity, Position).x == 3 and world.get_energy(entity) == 4
    world.use('movement')
    assert world.modules['movement'].builtin
    fields = {field.name: field for field in COMPONENTS.get('Mover').fields}
    assert fields['speed'].min == 0 and fields['speed'].max == 20
    assert dc.asdict(Mover()) == {'speed': 1.0, 'energy_per_unit': 0.0}


def test_module_free_world_still_moves_with_default_speed():
    world = World(5, 3)
    assert list(world.modules) == ['core']
    entity = world.spawn(Position())
    world.act(entity, Move(4, 0))
    world.step()
    assert world.get(entity, Position).x == 1
