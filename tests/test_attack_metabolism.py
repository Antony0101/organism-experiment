"""Metabolism connects attack facts to energy, theft and death."""

from simworld import Attack, Energy, Metabolism, Position, World


def pair():
    world = World(8, 8, modules=('metabolism',), shuffle_actions=False)
    attacker = world.spawn(Position(), Energy(3, 5), Metabolism(basal=0))
    target = world.spawn(Position(1, 0), Energy(8), Metabolism(basal=0))
    return world, attacker, target


def test_attack_damages_target_and_steals_fraction_of_actual_damage_with_max_cap():
    world, attacker, target = pair()
    world.act(attacker, Attack(target, damage=4, steal=0.75))
    world.step()
    assert world.get_energy(target) == 4
    assert world.get_energy(attacker) == 5


def test_range_failure_or_disabled_metabolism_applies_no_damage():
    world, attacker, target = pair()
    world.act(attacker, Attack(target, damage=4, range=0.5, steal=1))
    world.step()
    assert (world.get_energy(attacker), world.get_energy(target)) == (3, 8)
    assert world.actions.rejected[('attack', 'target out of range')] == 1
    world.disable_module('metabolism')
    world.act(attacker, Attack(target, damage=4, steal=1))
    world.step()
    assert (world.get_energy(attacker), world.get_energy(target)) == (3, 8)


def test_overkill_steals_only_remaining_energy_and_duplicate_events_kill_once():
    world, attacker, target = pair()
    world.get(target, Energy).value = 2
    seen = []
    world.on('died')(lambda w, event: seen.append(event))
    world.act(attacker, [Attack(target, damage=20, steal=0.5)] * 2)
    world.step()
    assert world.get_energy(attacker) == 4  # Actual damage available for theft was 2.
    assert not world.is_alive(target)
    assert len(seen) == 1 and seen[0].cause == 'killed'
    assert seen[0].killer == attacker


def test_attacks_against_entities_without_energy_still_emit_without_metabolic_effects():
    world, attacker, _ = pair()
    target = world.spawn(Position(1, 0))
    world.act(attacker, Attack(target, damage=4, steal=1))
    world.step()
    assert world.is_alive(target) and world.get_energy(attacker) == 3
