"""Local field decisions with hand-checked targets and RNG budgets."""

from copy import deepcopy

import numpy as np
import pytest

from simworld import Consume, Move, MoveTo, Position, World, component, make_policy
from simworld.errors import UnknownLayerError


@pytest.mark.parametrize('energy,expected', [(None, Consume('food', 0.5)), (2, Consume('food', 0.5)), (10, MoveTo(3.5, 1.5))])
def test_seek_eats_if_hungry_or_without_energy_and_full_entities_seek(energy, expected, clean_components):
    @component(name='SeekEnergy')
    class Energy:
        value: float = 2
        max: float = 10

    world = World(5, 3, seed=2, energy_component='SeekEnergy')
    layer = world.define_field('food')
    layer.set(2, 1, 0.5)
    layer.set(3, 1, 4)
    entity = world.spawn(Position(2.5, 1.5), *([] if energy is None else [Energy(energy)]))
    before = deepcopy(layer.data)
    state = deepcopy(world.rng.bit_generator.state)
    decision = make_policy('seek_field', field='food', radius=1, bite=1).decide(world, entity)
    assert decision == expected
    np.testing.assert_array_equal(layer.data, before)
    if isinstance(expected, Consume):
        assert world.rng.bit_generator.state == state


def test_seek_masks_impassable_cells_and_uses_one_window_noise_draw():
    world = World(4, 3, seed=6)
    world.define_terrain('ground', 0)
    world.define_terrain('rock', 1, passable=False)
    world.fill_terrain('ground')
    world.set_terrain(2, 1, 'rock')
    layer = world.define_field('food')
    layer.set(2, 1, 100)
    layer.set(0, 1, 5)
    entity = world.spawn(Position(1.5, 1.5))
    expected = np.random.default_rng(6)
    expected.random((3, 3))
    decision = make_policy('seek_field', field='food', radius=1, eat=False).decide(world, entity)
    assert decision == MoveTo(0.5, 1.5)
    assert world.rng.bit_generator.state == expected.bit_generator.state
    decision = make_policy('seek_field', field='food', radius=1, eat=False, avoid_impassable=False).decide(world, entity)
    assert decision == MoveTo(2.5, 1.5)


def test_ties_are_seeded_and_local_maximum_falls_back_after_noise():
    world = World(3, 3, seed=11)
    layer = world.define_field('food', initial=2)
    layer.set(1, 1, 0)
    entity = world.spawn(Position(1.5, 1.5))
    expected = np.random.default_rng(11)
    noise = expected.random((3, 3))
    scores = np.full((3, 3), 2.0) + noise * 1e-6
    scores[1, 1] = noise[1, 1] * 1e-6
    y, x = np.unravel_index(scores.argmax(), scores.shape)
    policy = make_policy('seek_field', field='food', radius=1, eat=False)
    assert policy.decide(world, entity) == MoveTo(x + 0.5, y + 0.5)
    layer.fill(0)
    expected.random((3, 3))
    expected.uniform(0, 2 * np.pi)
    assert isinstance(policy.decide(world, entity), Move)
    assert world.rng.bit_generator.state == expected.bit_generator.state


def test_missing_layer_raises_and_missing_position_is_inactive():
    world = World()
    policy = make_policy('seek_field', field='missing')
    assert policy.decide(world, world.spawn()) is None
    with pytest.raises(UnknownLayerError):
        policy.decide(world, world.spawn(Position()))
