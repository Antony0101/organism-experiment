"""Phase 3 integration: seeded contention through decisions, actions and events."""

from copy import deepcopy

import numpy as np

from simworld import Brain, Position, World, entity_index


def contention(seed=3):
    world = World(3, 1, seed=seed)
    food = world.define_field('food', initial=1)
    decisions = {'rules': [{'do': {'action': 'consume', 'field': 'food', 'amount': 1}}]}
    entities = [world.spawn(Position(1.5, 0.5), Brain('rule', deepcopy(decisions))) for _ in range(2)]
    consumed, rejected = [], []
    world.on('consumed')(lambda w, event: consumed.append((entity_index(event.entity), event.amount)))
    world.on('action_rejected')(lambda w, event: rejected.append((entity_index(event.entity), event.reason)))
    world.step()
    return world, {'consumed': consumed, 'rejected': rejected, 'cell': food.get(1, 0),
                   'alive': [world.is_alive(entity) for entity in entities], 'tick': world.tick}


def test_two_brains_contend_for_one_cell_with_an_exact_seeded_outcome():
    world, result = contention()
    assert result == {'consumed': [(1, 1.0)], 'rejected': [(0, 'field empty here')],
                      'cell': 0.0, 'alive': [True, True], 'tick': 1}
    assert world.actions.applied['consume'] == 1
    assert world.actions.rejected[('consume', 'field empty here')] == 1
    # Rule evaluation above consumes no random values. Exactly one queue permutation occurs.
    expected = np.random.default_rng(3)
    assert expected.permutation(2).tolist() == [1, 0]
    assert world.rng.bit_generator.state == expected.bit_generator.state
    other, repeated = contention()
    assert result == repeated and world.rng.bit_generator.state == other.rng.bit_generator.state
