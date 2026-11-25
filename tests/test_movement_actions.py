"""Hand-calculated movement plans and success-only distance charges."""

from math import hypot

import pytest

from simworld import Position, World
from simworld import actions


@pytest.mark.parametrize("cost,expected", [(1, (2.7, 3.1, 2)), (2, (2.1, 2.3, 1))])
def test_plan_limits_displacement_by_speed_dt_and_current_cell_cost(cost, expected):
    world = World(8, 6, default_speed=2)
    world.define_terrain("ground", 1, move_cost=cost)
    world.fill_terrain("ground")
    entity = world.spawn(Position(1.5, 1.5))
    assert actions.plan_move(world, entity, 3, 4) == pytest.approx(expected)
    assert world.get(entity, Position) == Position(1.5, 1.5)


@pytest.mark.parametrize("delta,blocked,expected", [
    ((2, 1), (3, 2), (3.5, 1.5, 2)),
    ((1, 2), (2, 3), (1.5, 3.5, 2)),
])
def test_blocked_full_step_slides_along_the_dominant_axis(delta, blocked, expected):
    world = World(5, 5, default_speed=5)
    world.define_terrain("ground", 1)
    world.define_terrain("wall", 2, passable=False)
    world.fill_terrain("ground")
    world.set_terrain(*blocked, "wall")
    entity = world.spawn(Position(1.5, 1.5))
    assert actions.plan_move(world, entity, *delta) == pytest.approx(expected)


def test_clamping_near_target_zero_and_missing_position():
    world = World(5, 5, default_speed=2)
    entity = world.spawn(Position(4.5, 2))
    assert actions.plan_move(world, entity, 100, 0) == pytest.approx((5 - 1e-6, 2, 0.5 - 1e-6))
    assert actions.plan_move(world, entity, -0.2, 0) == pytest.approx((4.3, 2, 0.2))
    assert actions.plan_move(world, entity, 0, 0) is None
    assert actions.plan_move(world, world.spawn(), 1, 0) is None


def test_fully_blocked_candidates_reject_and_zero_cost_blocked_start_can_escape():
    world = World(5, 5, default_speed=2)
    world.define_terrain("ground", 1)
    world.define_terrain("wall", 2, passable=False, move_cost=0)
    world.fill_terrain("wall")
    entity = world.spawn(Position(1.5, 1.5))
    assert actions.plan_move(world, entity, 1, 1) is None
    world.set_terrain(2, 1, "ground")
    assert actions.plan_move(world, entity, 1, 0) == pytest.approx((2.5, 1.5, 1))


def test_mover_speed_overrides_default_and_dt_is_respected(clean_components):
    from simworld import component

    @component(name="Mover")
    class Mover:
        speed: float = 3

    world = World(10, 10, default_speed=99, dt=0.5)
    entity = world.spawn(Position(1, 1), Mover())
    assert actions.plan_move(world, entity, 10, 0) == pytest.approx((2.5, 1, 1.5))


@pytest.fixture
def motion_world(clean_components):
    from simworld import component

    @component(name="Mover")
    class Mover:
        speed: float = 2
        energy_per_unit: float = 3

    @component(name="MotionEnergy")
    class Energy:
        value: float = 6
        max: float = 20

    world = World(8, 6, energy_component="MotionEnergy")
    return world, Mover, Energy


@pytest.mark.parametrize("funds,expected_x,expected_energy", [(6, 3, 0), (5, 1, 5)])
def test_move_costs_actual_distance_and_never_moves_when_unaffordable(motion_world, funds, expected_x, expected_energy):
    from simworld import Move
    world, Mover, Energy = motion_world
    entity = world.spawn(Position(1, 1), Mover(), Energy(funds))
    world.act(entity, Move(10, 0))
    world.step()
    assert world.get(entity, Position).x == expected_x
    assert world.get(entity, Energy).value == expected_energy
    assert world.nearby((expected_x, 1), 0) == [entity]


def test_move_to_stops_at_target_and_blocked_steps_pay_nothing(motion_world):
    from simworld import MoveTo
    world, Mover, Energy = motion_world
    entity = world.spawn(Position(1, 1), Mover(), Energy())
    world.act(entity, MoveTo(2, 1))
    world.step()
    assert world.get(entity, Position) == Position(2, 1)
    assert world.get(entity, Energy).value == 3
    world.act(entity, MoveTo(2, 1))
    world.step()
    assert world.get(entity, Energy).value == 3
    assert world.actions.rejected[("move_to", "blocked")] == 1


def test_no_mover_uses_default_speed_with_zero_energy_cost():
    from simworld import Move
    world = World(5, 5, default_speed=1)
    entity = world.spawn(Position())
    world.act(entity, Move(4, 0))
    world.step()
    assert world.get(entity, Position) == Position(1, 0)
