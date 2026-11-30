"""Cached navigation shares movement validation, distance costs and exact goals."""
from math import hypot

import pytest
from simworld import Energy, GoTo, Mover, Position, World, get_pathfinder


def test_navigation_walks_around_a_wall_and_reaches_the_exact_goal():
    world = World(5, 5, default_speed=0.6)
    world.define_terrain('land', 0)
    world.define_terrain('rock', 1, passable=False)
    for y in range(4):
        world.set_terrain(2, y, 'rock')
    entity = world.spawn(Position(0.5, 0.5))
    goal = (4.2, 0.3)
    visited = []
    for _ in range(60):
        world.act(entity, GoTo(*goal))
        world.step()
        position = world.get(entity, Position)
        visited.append((position.x, position.y))
        assert world.terrains.passable_at(position.x, position.y)
        if hypot(position.x-goal[0], position.y-goal[1]) < 1e-9:
            break
    assert (position.x, position.y) == pytest.approx(goal)
    assert any(y >= 4 for _, y in visited)
    assert get_pathfinder(world).stats.cache_hits > 0


def test_next_target_centers_intermediate_cells_and_preserves_exact_goal():
    from simworld.pathfinding import next_target
    assert next_target([(0, 0), (1, 0), (2, 0)], (2.2, 0.1)) == (1.5, 0.5)
    assert next_target([(2, 0)], (2.2, 0.1)) == (2.2, 0.1)
    assert next_target(None, (2.2, 0.1)) is None


def test_world_and_public_find_path_use_the_shared_cache_and_budget_is_separate():
    from simworld.pathfinding import find_path
    world = World(5, 1)
    original = world.find_path((0, 0), (4, 0))
    assert find_path(world, (1, 0), (4, 0)) == original[1:]
    assert get_pathfinder(world).stats.searches == 1
    assert find_path(world, (0, 0), (4, 0), max_nodes=0) is None
    assert world.find_path((0, 0), (4, 0)) == original


def test_navigation_pays_actual_movement_distance_and_rejects_insufficient_energy():
    world = World(3, 1)
    entity = world.spawn(Position(0.5, 0.5), Mover(0.25, 2), Energy(1, 10))
    world.act(entity, GoTo(2.5, 0.5))
    world.step()
    assert world.get(entity, Position).x == 0.75
    assert world.get_energy(entity) == 0.5
    world.get(entity, Energy).value = 0.49
    world.act(entity, GoTo(2.5, 0.5))
    world.step()
    assert world.get(entity, Position).x == 0.75
    assert world.get_energy(entity) == 0.49
    assert world.actions.rejected['go_to', 'insufficient energy'] == 1


@pytest.mark.parametrize('goal,reason', [((0.5, 0.5), 'arrived'), ((3, 0), 'no path')])
def test_navigation_rejections_do_not_pay(goal, reason):
    world = World(3, 1)
    entity = world.spawn(Position(0.5, 0.5), Energy(10), Mover(1, 2))
    world.act(entity, GoTo(*goal))
    world.step()
    assert world.actions.rejected['go_to', reason] == 1
    assert world.get_energy(entity) == 10
