"""Repeatability is promised within the recorded Python/NumPy environment."""
import numpy as np
import pytest

from simworld import Consume, Position, World
from tests.test_serialization import build, snapshot


@pytest.mark.parametrize("seed", [3, 11])
def test_same_seed_worlds_match_after_sixty_steps_including_full_state_and_order(seed):
    first, second = build(seed), build(seed)
    first.run(60)
    second.run(60)
    assert snapshot(first) == snapshot(second)
    assert first.to_dict() == second.to_dict()
    assert [(name, list(store)) for name, store in first._stores.items()] == [
        (name, list(store)) for name, store in second._stores.items()
    ]
    assert first.rng.bit_generator.state == second.rng.bit_generator.state


def test_different_seeds_produce_different_simulations_after_sixty_steps():
    first, second = build(3), build(4)
    first.run(60)
    second.run(60)
    assert snapshot(first) != snapshot(second)
    assert first.layers["terrain"].data.tobytes() != second.layers["terrain"].data.tobytes()


def test_same_seed_keeps_entity_ids_and_allocator_reuse_after_forty_steps():
    first, second = build(3), build(3)
    first.run(40)
    second.run(40)
    assert first.entities() == second.entities()
    assert first._alloc.to_dict() == second._alloc.to_dict()
    assert first.entity("landmark") == second.entity("landmark")
    for world in (first, second):
        world.despawn(world.entities()[0])
    assert first.spawn(Position()) == second.spawn(Position())


@pytest.mark.parametrize("seed", [0, 3, 19])
def test_action_contention_matches_the_seeded_permutation_and_exact_rng_budget(seed):
    def contend():
        world = World(2, 2, seed=seed)
        field = world.define_field("food", initial=1, max=1)
        entities = [world.spawn(Position(.5, .5)) for _ in range(5)]
        winners = []
        world.on("consumed")(lambda w, event: winners.append(event.entity))
        for entity in entities:
            world.act(entity, Consume("food", 1))
        world.step()
        assert field.get(0, 0) == 0
        return world, entities, winners

    first, entities, winners = contend()
    second, other_entities, other_winners = contend()
    oracle = np.random.default_rng(seed)
    permutation = oracle.permutation(len(entities))
    assert winners == other_winners == [entities[int(permutation[0])]]
    assert other_entities == entities and first.to_dict() == second.to_dict()
    assert first.rng.bit_generator.state == second.rng.bit_generator.state == oracle.bit_generator.state


def test_spatial_ties_sort_by_id_while_unshuffled_actions_follow_store_order():
    def run():
        world = World(2, 2, seed=5, shuffle_actions=False)
        entities = [world.spawn(Position(.5, .5)) for _ in range(3)]
        # Reinsert a component: store traversal now intentionally differs from id order.
        position = world.get(entities[0], Position)
        world.remove(entities[0], Position)
        world.add(entities[0], position)
        query_order = [entity for entity, _ in world.query(Position)]
        assert query_order == [entities[1], entities[2], entities[0]]
        assert world.nearby((.5, .5), 0, distances=True) == [(0.0, entity) for entity in sorted(entities)]
        world.define_field("food", initial=1, max=1)
        winners = []
        world.on("consumed")(lambda w, event: winners.append(event.entity))
        for entity in query_order:
            world.act(entity, Consume("food", 1))
        world.step()
        assert winners == [entities[1]]
        assert world.rng.bit_generator.state == np.random.default_rng(5).bit_generator.state
        return world

    first, second = run(), run()
    assert first.to_dict() == second.to_dict()
    assert list(first._stores["Position"]) == list(second._stores["Position"])
