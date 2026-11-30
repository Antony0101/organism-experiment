"""Exact continuation, generation-safe ids and serializable brain boundaries."""

import numpy as np
import pytest

import simworld as sw
from simworld import Brain, Move, Mover, Position, World, brain_function
from simworld import worldgen
from simworld.brains import BRAIN_FUNCTIONS
from simworld.errors import SerializationError, StaleEntityError
from simworld.serialization import world_to_dict


def build(seed=3):
    """The shared 30x30 determinism world from BLUEPRINT.md §9.3."""
    w = World(30, 30, seed=seed, modules=sw.BUILTIN_MODULES)
    w.define_terrain("land", 0, 1.0, True, (90, 140, 70), fertility=1.0)
    w.define_terrain("mud", 1, 2.0, True, (120, 90, 55), fertility=1.5, note="slow")
    worldgen.terrain_from_noise(w, [("mud", 0.4), ("land", 1.0)], scale=10)
    w.define_field("food", initial=0.5, max=3.0, regrow=0.02, regrow_by="fertility",
                   diffusion=0.05, color=(0, 255, 0))
    w.define_layer("heat", np.float32, 1.5)
    w.define_prefab("critter", {
        "Position": {}, "Energy": {"value": 30, "max": 80},
        "Metabolism": {"basal": 0.3, "diet": {"food": 4.0}}, "Mover": {"speed": 1.0},
        "Brain": {"kind": "seek_field", "params": {"field": "food"}},
        "Reproduction": {"threshold": 40, "offspring_energy": 20},
        "Genome": {"genes": {"Mover.speed": 1.0}}, "Age": {"lifespan": 80}})
    for x, y in worldgen.random_positions(w, 40):
        w.spawn_prefab("critter", **{"Position.x": x, "Position.y": y})
    w.spawn(Position(1, 1), name="landmark")
    return w


def snapshot(w):
    """The inexpensive fingerprint shared with later determinism tests."""
    return (w.tick, w.count("Position"),
            sorted((tuple(round(v, 9) for v in (p.x, p.y))) for _, p in w.query("Position")),
            round(float(w.layers["food"].total()), 6))


def _assert_exact_state(original, loaded):
    """Also catch differences hidden by rounding or dictionary key equality."""
    assert world_to_dict(loaded) == world_to_dict(original)
    assert loaded.entities() == original.entities()
    assert loaded._alloc.to_dict() == original._alloc.to_dict()
    assert [(name, list(store)) for name, store in loaded._stores.items()] == [
        (name, list(store)) for name, store in original._stores.items()
    ]
    assert loaded.rng.bit_generator.state == original.rng.bit_generator.state
    assert list(loaded.layers) == list(original.layers)
    for name, layer in original.layers.items():
        restored = loaded.layers[name].data
        assert restored.dtype == layer.data.dtype and restored.shape == layer.data.shape
        assert restored.tobytes() == layer.data.tobytes()
        assert not np.shares_memory(restored, layer.data)


@pytest.fixture
def clean_brain_functions():
    before = dict(BRAIN_FUNCTIONS.items())
    try:
        yield
    finally:
        for name in BRAIN_FUNCTIONS.names():
            BRAIN_FUNCTIONS.unregister(name)
        for name, function in before.items():
            BRAIN_FUNCTIONS.register(name, function)


@pytest.mark.parametrize("suffix", [".json", ".json.gz"])
def test_loaded_world_continues_identically(tmp_path, suffix):
    original = build(11)
    initial_critters = {entity for entity, _ in original.query("Age")}
    assert (original.width, original.height, original.count(), original.count("Brain")) == (30, 30, 41, 40)
    landmark = original.entity("landmark")
    original.run(25)
    assert original.tick == 25
    # A nontrivial insertion order must survive independently of slot order.
    entity = next(iter(original.query("Position")))[0]
    position = original.get(entity, Position)
    original.remove(entity, Position)
    original.add(entity, position)
    assert list(original._stores["Position"])[-1] == entity
    assert [row[0] for row in original.query(Position)] != original.entities()
    original.save(tmp_path / ("at_tick_25" + suffix))
    loaded = World.load(tmp_path / ("at_tick_25" + suffix))
    assert snapshot(loaded) == snapshot(original)
    _assert_exact_state(original, loaded)
    assert all(brain.policy is None for _, brain in loaded.query(Brain))
    assert any(brain.policy is not None for _, brain in original.query(Brain))

    for checkpoint in (26, 40, 60, 80, 100):
        steps = checkpoint - original.tick
        original.run(steps)
        loaded.run(steps)
        assert snapshot(loaded) == snapshot(original)
        _assert_exact_state(original, loaded)
        assert loaded.entity("landmark") == original.entity("landmark") == landmark
    # The comparison crosses reproduction and age-based mortality, not just motion.
    assert initial_critters.isdisjoint(original.entities())
    assert original.count("Age") > 0


def test_stale_ids_stay_stale_after_load_and_slots_reuse_in_saved_order(tmp_path):
    original = World(5, 5, seed=4)
    first = original.spawn(Position(0.5, 0.5), name="first")
    survivor = original.spawn(Position(1.5, 1.5), name="survivor")
    last = original.spawn(Position(2.5, 2.5), name="last")
    original.despawn(first)
    original.despawn(last)
    assert original._alloc.free == [sw.entity_index(first), sw.entity_index(last)]
    original.save(tmp_path / "stale.json")
    loaded = World.load(tmp_path / "stale.json")
    _assert_exact_state(original, loaded)
    assert loaded.entity("survivor") == survivor

    def check_stale(world, entity):
        assert not world.is_alive(entity)
        assert world.try_get(entity, Position) is None and not world.has(entity, Position)
        with pytest.raises(StaleEntityError):
            world.get(entity, Position)
        with pytest.raises(StaleEntityError):
            world.add(entity, Position())
        with pytest.raises(StaleEntityError):
            world.despawn(entity)

    for stale in (first, last):
        check_stale(loaded, stale)
    for stale in (last, first):
        replacement = loaded.spawn(Position(3.5, 3.5))
        assert replacement == original.spawn(Position(3.5, 3.5))
        assert sw.entity_index(replacement) == sw.entity_index(stale)
        assert sw.entity_generation(replacement) == sw.entity_generation(stale) + 1
        check_stale(loaded, stale)
        assert loaded.is_alive(replacement)
    _assert_exact_state(original, loaded)
    # A second roundtrip retains staleness even when every released slot is live again.
    loaded.save(tmp_path / "reused.json.gz")
    reloaded = World.load(tmp_path / "reused.json.gz")
    for stale in (first, last):
        check_stale(reloaded, stale)
    _assert_exact_state(original, reloaded)


def test_registered_callable_roundtrip_rebuilds_cache_and_preserves_behavior(tmp_path, clean_brain_functions):
    @brain_function("serialization_drift_east")
    def drift_east(world, entity):
        return Move(0.25, float(world.rng.uniform(-0.1, 0.1)))

    original = World(40, 8, seed=19)
    entities = [
        original.spawn(Position(1.5, 3.5), Brain.of(drift_east), name="by_function"),
        original.spawn(Position(5.5, 3.5), Brain.of("callable", fn="serialization_drift_east"), name="by_name"),
    ]
    original.run(25)
    saved = world_to_dict(original)
    assert [fields for _, fields in saved["components"]["Brain"]] == [
        {"kind": "callable", "params": {"fn": "serialization_drift_east"}},
        {"kind": "callable", "params": {"fn": "serialization_drift_east"}},
    ]
    assert all(original.get(entity, Brain).policy is not None for entity in entities)
    original.save(tmp_path / "callables.json.gz")
    loaded = World.load(tmp_path / "callables.json.gz")
    assert all(loaded.get(entity, Brain).policy is None for entity in entities)
    _assert_exact_state(original, loaded)
    for _ in range(15):
        original.step()
        loaded.step()
        _assert_exact_state(original, loaded)
    assert loaded.get(entities[0], Position).x == 11.5
    assert loaded.get(entities[1], Position).x == 15.5
    assert all(loaded.get(entity, Brain).policy.fn is drift_east for entity in entities)
    assert loaded.entity("by_function") == entities[0] and loaded.entity("by_name") == entities[1]


@pytest.mark.parametrize("suffix", [".json", ".json.gz"])
def test_anonymous_callable_cannot_save_or_overwrite_output(tmp_path, suffix):
    world = World(5, 5)
    entity = world.spawn(Position(0.5, 0.5), Brain.of(lambda w, e: Move(0.25, 0)))
    world.step()
    assert world.get(entity, Position).x == 0.75
    assert world.get(entity, Brain).policy is not None
    output = tmp_path / "missing" / ("anonymous" + suffix)
    with pytest.raises(SerializationError, match="@brain_function"):
        world.save(output)
    assert not output.exists() and not output.parent.exists()
    existing = tmp_path / ("previous" + suffix)
    existing.write_bytes(b"previous save")
    with pytest.raises(SerializationError, match="@brain_function"):
        world.save(existing)
    assert existing.read_bytes() == b"previous save"


def test_goto_moving_and_arrived_policies_continue_from_saved_configuration(tmp_path):
    world = World(60, 3, seed=7, modules=("movement",))
    world.define_terrain("land", 0)
    moving = world.spawn(Position(0.5, 1.5), Mover(speed=0.5), Brain.of("go_to", x=40.5, y=1.5))
    arrived = world.spawn(Position(4.5, 0.5), Brain.of("go_to", x=4.5, y=0.5))
    world.run(25)
    assert world.get(moving, Brain).policy.state == "moving"
    assert world.get(arrived, Brain).policy.state == "arrived"
    world.save(tmp_path / "navigation.json")
    loaded = World.load(tmp_path / "navigation.json")
    _assert_exact_state(world, loaded)
    assert loaded.get(moving, Brain).policy is None and loaded.get(arrived, Brain).policy is None
    # Runtime policy state is intentionally omitted. Both reachable routes can
    # derive the next decision solely from configuration and the saved position.
    for _ in range(60):
        world.step()
        loaded.step()
        _assert_exact_state(world, loaded)
        for entity in (moving, arrived):
            assert loaded.get(entity, Brain).policy.state == world.get(entity, Brain).policy.state
    assert loaded.get(moving, Position) == Position(40.5, 1.5)
    assert loaded.get(arrived, Position) == Position(4.5, 0.5)
    assert loaded.get(moving, Brain).policy.state == "arrived"
