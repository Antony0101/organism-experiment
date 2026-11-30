"""State transitions, retry timing and reproducible automatic navigation."""
from copy import deepcopy
import pytest
from simworld import Brain, GoTo, Position, World, get_pathfinder, make_policy


def test_policy_states_and_decisions_do_not_move_the_entity():
    policy = make_policy('go_to', x=3.2, y=0.4, arrive=0.1)
    world = World(5, 1)
    entity = world.spawn(Position(0.5, 0.5))
    assert policy.state == 'idle'
    assert policy.decide(world, entity) == GoTo(3.2, 0.4)
    assert policy.state == 'moving'
    assert world.get(entity, Position) == Position(0.5, 0.5)
    world.get(entity, Position).x = 3.15
    world.get(entity, Position).y = 0.4
    assert policy.decide(world, entity) is None
    assert policy.state == 'arrived'
    assert policy.decide(world, world.spawn()) is None


def test_no_path_waits_until_retry_tick_even_after_the_wall_is_removed():
    world = World(3, 1)
    world.define_terrain('land', 0)
    world.define_terrain('wall', 1, passable=False)
    world.set_terrain(1, 0, 'wall')
    entity = world.spawn(Position(0.5, 0.5))
    policy = make_policy('go_to', x=2.5, y=0.5, retry=3)
    assert policy.decide(world, entity) is None and policy.state == 'no_path'
    assert policy._retry_at == 3
    world.set_terrain(1, 0, 'land')
    for _ in range(2):
        world.step()
        assert policy.decide(world, entity) is None
        assert get_pathfinder(world).stats.searches == 1
    world.step()
    assert policy.decide(world, entity) == GoTo(2.5, 0.5)
    assert policy.state == 'moving'
    assert get_pathfinder(world).stats.searches == 2


def test_arrival_is_checked_before_a_pending_retry():
    world = World(3, 1)
    entity = world.spawn(Position())
    policy = make_policy('go_to', x=4, y=0)
    assert policy.decide(world, entity) is None
    world.get(entity, Position).x = 4
    assert policy.decide(world, entity) is None
    assert policy.state == 'arrived'


def test_seeded_navigation_worlds_match_and_navigation_consumes_no_rng():
    from simworld import GoToBrain
    worlds = [World(8, 5, seed=7) for _ in range(2)]
    for world in worlds:
        initial_rng = deepcopy(world.rng.bit_generator.state)
        entity = world.spawn(Position(0.5, 0.5), Brain.of(GoToBrain(6.5, 3.5)))
        world.run(15)
        assert world.get(entity, Position) == Position(6.5, 3.5)
        assert world.get(entity, Brain).get_policy().state == 'arrived'
        assert world.rng.bit_generator.state == initial_rng
    assert list(worlds[0].query(Position)) == list(worlds[1].query(Position))
