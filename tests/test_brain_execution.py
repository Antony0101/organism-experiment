"""Decision requests stay separate from scheduled world mutation."""

from copy import deepcopy
from math import cos, sin, tau

import numpy as np
import pytest

from simworld import Brain, Move, Mover, Position, World, make_policy


def test_random_walk_uses_one_world_rng_angle_and_does_not_move_directly():
    world = World(10, 10, seed=7, dt=0.5, default_speed=2)
    entity = world.spawn(Position(3, 4))
    expected = np.random.default_rng(7)
    angle = expected.uniform(0, tau)
    policy = make_policy('random_walk')
    request = policy.decide(world, entity)
    assert isinstance(request, Move)
    assert (request.dx, request.dy) == pytest.approx((cos(angle), sin(angle)))
    assert world.get(entity, Position) == Position(3, 4)
    assert not world.actions.queue
    assert world.rng.bit_generator.state == expected.bit_generator.state


def test_explicit_walk_step_and_mover_speed():
    world = World(dt=0.5)
    entity = world.spawn(Position(), Mover(speed=4))
    for policy, length in [(make_policy('random_walk'), 2), (make_policy('random_walk', step=0.25), 0.25)]:
        request = policy.decide(world, entity)
        assert np.hypot(request.dx, request.dy) == pytest.approx(length)


def test_brain_stage_queues_requests_and_act_moves_with_reproducible_bounds():
    from simworld.brains import brain_system
    first = World(4, 3, seed=13)
    entity = first.spawn(Position(2, 1), Brain())
    brain_system(first)
    assert first.get(entity, Position) == Position(2, 1)
    assert len(first.actions.queue) == 1
    first.actions.process()
    assert first.get(entity, Position) != Position(2, 1)

    def simulate():
        world = World(4, 3, seed=19)
        world.spawn(Position(2, 1), Brain())
        world.run(100)
        position = next(world.query(Position))[1]
        assert 0 <= position.x < 4 and 0 <= position.y < 3
        return deepcopy(position), deepcopy(world.rng.bit_generator.state)

    assert simulate() == simulate()


def test_random_walk_without_position_returns_none_without_a_random_draw():
    world = World()
    entity = world.spawn(Brain())
    state = deepcopy(world.rng.bit_generator.state)
    world.step()
    assert not world.actions.queue and not world.actions.applied
    assert world.rng.bit_generator.state == state
