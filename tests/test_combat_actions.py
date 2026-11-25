"""Core attacks emit facts; energy helpers and death stay explicitly configurable."""

import pytest

from simworld import Attack, Position, World, component


def test_configurable_energy_with_optional_max_and_no_component(clean_components):
    @component(name="Stamina")
    class Stamina:
        value: float = 4
        max: float | None = 5

    world = World(energy_component="Stamina")
    capped = world.spawn(Stamina())
    uncapped = world.spawn(Stamina(max=None))
    empty = world.spawn()
    assert world.get_energy(empty) is None and world.get_energy(0) is None
    world.add_energy(capped, 10)
    world.add_energy(uncapped, 10)
    assert world.get_energy(capped) == 5 and world.get_energy(uncapped) == 14
    world.add_energy(capped, -8)
    assert world.get_energy(capped) == -3  # No unrequested lower clamp.
    world.add_energy(empty, 2)


@pytest.mark.parametrize("target_position,range_,reason", [(Position(3, 4), 5, None),
                                                          (Position(3, 4), 4.9, "target out of range"),
                                                          (None, 5, "attacker or target has no Position")])
def test_attack_range_validation_and_event_only_effect(target_position, range_, reason):
    world = World(8, 8)
    attacker = world.spawn(Position())
    target = world.spawn(*([target_position] if target_position is not None else []))
    seen = []
    world.on("attacked")(lambda w, event: seen.append(event))
    world.act(attacker, Attack(target, damage=7, range=range_, steal=0.5))
    world.step()
    if reason is None:
        assert len(seen) == 1
        assert (seen[0].attacker, seen[0].target, seen[0].damage, seen[0].steal) == (attacker, target, 7, 0.5)
        assert world.is_alive(target) and world.get(target, Position) == target_position
    else:
        assert seen == [] and world.actions.rejected[("attack", reason)] == 1


def test_attack_rejects_a_dead_target_before_position_validation():
    world = World()
    attacker = world.spawn()
    world.act(attacker, Attack(0))
    world.step()
    assert world.actions.rejected[("attack", "target not alive")] == 1


def test_kill_is_deferred_snapshots_position_and_emits_once_then_clears_guard():
    world = World()
    entity = world.spawn(Position(2, 3))
    seen = []
    world.on("died")(lambda w, event: seen.append(event))
    assert world.kill(entity, cause="test", detail=7)
    assert not world.kill(entity, cause="again") and not world.kill(0)
    assert world.is_alive(entity) and world._dying == {entity}
    world.get(entity, Position).x = 9
    world.step()
    assert not world.is_alive(entity) and world._dying == set()
    assert len(seen) == 1 and seen[0].position == (2, 3)
    assert seen[0].cause == "test" and seen[0].detail == 7


def test_kill_without_position_has_none_location_and_failure_does_not_reset_guard():
    world = World()
    entity = world.spawn()
    assert world.kill(entity)
    assert world.events.queue[0].position is None

    @world.on("died")
    def fail(w, event):
        raise ValueError("failed death handler")

    with pytest.raises(ValueError):
        world.step()
    assert entity in world._dying and world.is_alive(entity)
