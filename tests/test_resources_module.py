"""Scheduled field evolution checked against hand-calculated formulas."""

from copy import deepcopy
from math import log

import numpy as np
import pytest

from simworld import World
from simworld.errors import ConfigError


def test_decay_regrow_diffuse_order_matches_hand_calculated_values():
    world = World(3, 1, dt=2, modules=('resources',))
    world.define_terrain('fertile', 0, fertility=1)
    world.define_terrain('barren', 1, fertility=0)
    world.define_terrain('half', 2, fertility=0.5)
    world.layers['terrain'].data[:] = [[0, 1, 2]]
    food = world.define_field('food', max=4, decay=log(2), regrow=0.5,
                              regrow_by='fertility', diffusion=0.25)
    food.data[:] = [[4, 0, 0]]
    world.step()
    # Decay: [1,0,0]; regrow: [4,0,2]; two diffusion steps: [3,1.5,1.5], then below.
    np.testing.assert_allclose(food.data, [[2.625, 1.875, 1.5]])
    definition = world.scheduler.get('update_fields')
    assert (definition.stage, definition.order, definition.module) == ('update', -10, 'resources')
    assert list(world.modules) == ['core', 'terrain', 'resources']


def test_large_dt_diffusion_is_stable_masked_and_mass_conserving():
    world = World(5, 1, dt=20, modules=('resources',))
    world.define_terrain('ground', 0)
    world.define_terrain('barrier', 1, passable=False)
    world.set_terrain(2, 0, 'barrier')
    food = world.define_field('food', diffusion=0.9, diffuse_on=['ground'])
    food.set(0, 0, 4)
    state = deepcopy(world.rng.bit_generator.state)
    world.step()
    # Two connected cells exchange at 0.25 per substep; imbalance halves 72 times.
    np.testing.assert_allclose(food.data[0, :2], [2 + 2 * 0.5**72, 2 - 2 * 0.5**72])
    np.testing.assert_array_equal(food.data[0, 2:], 0)
    assert food.total() == pytest.approx(4) and np.all(food.data >= 0)
    assert world.rng.bit_generator.state == state


def test_regrowth_rate_and_final_values_clamp_and_nonfields_stay_unchanged():
    world = World(3, 1, dt=5, modules=('resources',))
    world.define_terrain('fast', 0, fertility=10)
    world.define_terrain('negative', 1, fertility=-1)
    world.set_terrain(1, 0, 'negative')
    food = world.define_field('food', initial=1, max=3, regrow=2, regrow_by='fertility')
    food.data[0, 2] = 99
    ordinary = world.define_layer('ordinary', float, 2, decay=1, diffusion=1)
    world.step()
    np.testing.assert_allclose(food.data, [[3, 1, 3]])
    np.testing.assert_array_equal(ordinary.data, 2)


def test_module_disable_stops_updates_and_repeated_use_does_not_duplicate_system():
    world = World(2, 1, modules=('resources',))
    food = world.define_field('food', initial=1, decay=log(2))
    world.use('resources')
    world.disable_module('resources')
    world.step()
    np.testing.assert_array_equal(food.data, 1)
    world.enable_module('resources')
    world.step()
    np.testing.assert_allclose(food.data, 0.5)


def test_regrowth_prerequisites_fail_clearly_after_metadata_changes():
    world = World(2, 1, modules=('resources',))
    with pytest.raises(ConfigError, match='max'):
        world.define_field('invalid', regrow=1)
    with pytest.raises(ConfigError, match='fertility'):
        world.define_field('invalid', max=3, regrow=1, regrow_by='fertility')
    food = world.define_field('food', max=3, regrow=1)
    food.max = None
    with pytest.raises(ConfigError, match='max'):
        world.step()


def test_terrain_regrowth_broadcasts_across_trailing_field_dimensions():
    world = World(2, 1, modules=('resources',))
    world.define_terrain('fertile', 0, fertility=1)
    world.define_terrain('barren', 1, fertility=0)
    world.set_terrain(1, 0, 'barren')
    field = world.define_layer('vector', float, shape=(2,), max=4, kind='field',
                               regrow=0.5, regrow_by='fertility')
    field.data[:] = [[[0, 2], [1, 3]]]
    world.step()
    np.testing.assert_allclose(field.data, [[[2, 3], [1, 3]]])
