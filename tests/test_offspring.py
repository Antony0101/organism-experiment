"""Deferred offspring, inherited state, deterministic mutation and population caps."""

from copy import deepcopy

import numpy as np
import pytest

from simworld import Age, Brain, Energy, Genome, Mover, Policy, Position, Reproduce, Reproduction, World
from simworld.errors import ConfigError


def parent(world, **changes):
    settings = dict(threshold=10, cost=10, offspring_energy=30, cooldown=0,
                    mutation_rate=0, spawn_radius=0, auto=False)
    settings.update(changes)
    return world.spawn(Position(2, 2), Energy(100, 100), Reproduction(**settings))


def test_child_is_deferred_and_resets_state_while_parent_pays_total_cost():
    world = World(5, 5, modules=('reproduction',))
    entity = parent(world)
    world.add(entity, Age(12, 50))
    world.act(entity, Reproduce())
    world.actions.process()
    assert world.count(Reproduction) == 1 and world.resources['reproduction_pending'] == 1
    assert world.get_energy(entity) == 60
    child = world.events.queue[0].child
    assert world.is_alive(child) and world.components_of(child) == {}
    seen = []
    world.on('born')(lambda w, event: seen.append((event.child, event.parent)))
    world.commands.apply()
    world.events.dispatch()
    assert seen == [(child, entity)]
    assert world.get(child, Age).value == 0 and world.get(child, Age).lifespan == 50
    assert world.get_energy(child) == 30 and world.get(child, Reproduction).timer == 0
    assert world.get(child, Position) is not world.get(entity, Position)


def test_offspring_energy_raises_inherited_max_and_insufficient_funds_create_nothing():
    world = World(5, 5, modules=('reproduction',))
    entity = parent(world, threshold=1)
    world.get(entity, Energy).max = 10
    world.get(entity, Energy).value = 40
    world.act(entity, Reproduce())
    world.actions.process()
    world.commands.apply()
    child = next(e for e, _ in world.query(Reproduction) if e != entity)
    assert world.get(child, Energy).max == 30 and world.get_energy(entity) == 0
    world.get(entity, Energy).value = 39
    world.act(entity, Reproduce())
    world.actions.process()
    assert world.count(Reproduction) == 2
    assert world.actions.rejected[('reproduce', 'insufficient energy')] == 1


def test_pending_offspring_prevent_two_parents_from_overshooting_cap():
    world = World(5, 5, modules=(('reproduction', {'max_population': 3}),), shuffle_actions=False)
    parents = [parent(world) for _ in range(2)]
    for entity in parents:
        world.act(entity, Reproduce())
    world.actions.process()
    assert world.resources['reproduction_pending'] == 1
    assert [world.get_energy(entity) for entity in parents] == [60, 100]
    world.commands.apply()
    assert world.count(Reproduction) == 3


@pytest.mark.parametrize('gene,expected_speed', [(100, 20), (-100, 0)])
def test_mutation_uses_gene_values_clamps_metadata_and_preserves_parent(gene, expected_speed):
    world = World(5, 5, seed=2, modules=('reproduction',))
    entity = parent(world, mutation_rate=0.1)
    world.add(entity, Mover(speed=1), Genome({'Mover.speed': gene}))
    expected = np.random.default_rng(2)
    proposed = gene * (1 + expected.normal(0, 0.1))
    assert proposed > 20 if gene > 0 else proposed < 0
    expected.uniform(0, 0, 2)
    world.act(entity, Reproduce())
    world.actions.process()
    world.commands.apply()
    child = next(e for e, _ in world.query(Reproduction) if e != entity)
    assert world.get(child, Mover).speed == world.get(child, Genome).genes['Mover.speed'] == expected_speed
    assert world.get(entity, Mover).speed == 1 and world.get(entity, Genome).genes['Mover.speed'] == gene
    assert world.rng.bit_generator.state == expected.bit_generator.state


def test_inherited_policy_state_is_copied_and_jitter_only_keeps_passable_positions():
    class Stateful(Policy):
        name = 'offspring_state'

        def __init__(self):
            super().__init__()
            self.visited = [1]

    world = World(5, 5, seed=8, modules=('reproduction',))
    world.define_terrain('wall', 0, passable=False)
    entity = parent(world, spawn_radius=1)
    brain = Brain.of(Stateful())
    world.add(entity, brain)
    world.act(entity, Reproduce())
    world.actions.process()
    world.commands.apply()
    child = next(e for e, _ in world.query(Reproduction) if e != entity)
    assert world.get(child, Position) == Position(2, 2)  # Proposed jitter is blocked.
    world.get(child, Brain).policy.visited.append(2)
    assert brain.policy.visited == [1]


def test_passable_offspring_jitter_clamps_at_world_bounds_with_one_vector_draw():
    world = World(5, 5, seed=3, modules=('reproduction',))
    entity = parent(world, spawn_radius=10)
    expected = np.random.default_rng(3)
    assert np.all(expected.uniform(-10, 10, 2) < -2)
    world.act(entity, Reproduce())
    world.actions.process()
    world.commands.apply()
    child = next(e for e, _ in world.query(Reproduction) if e != entity)
    assert world.get(child, Position) == Position(0, 0)
    assert world.get(entity, Position) == Position(2, 2)
    assert world.rng.bit_generator.state == expected.bit_generator.state


@pytest.mark.parametrize('gene', ['Missing.value', 'Mover.missing', 'bad_key'])
def test_invalid_gene_targets_raise_without_payment_or_spawning(gene):
    world = World(5, 5, modules=('reproduction',))
    entity = parent(world)
    world.add(entity, Mover(), Genome({gene: 1}))
    before = deepcopy(world.rng.bit_generator.state)
    world.act(entity, Reproduce())
    with pytest.raises(ConfigError):
        world.actions.process()
    assert world.get_energy(entity) == 100 and world.count(Reproduction) == 1
    assert world.rng.bit_generator.state == before
