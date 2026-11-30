"""Reproduction prerequisites, timers and deferred-population accounting."""

from simworld import Energy, Reproduce, World


def test_reproductive_defaults_and_genomes_are_independent():
    from simworld import Genome, Reproduction
    state = Reproduction()
    assert (state.threshold, state.cost, state.offspring_energy, state.cooldown,
            state.mutation_rate, state.spawn_radius, state.auto, state.timer) == (80, 10, 30, 10, 0.05, 1, True, 0)
    first, second = Genome(), Genome()
    first.genes['Mover.speed'] = 2
    assert second.genes == {}


def test_threshold_cooldown_and_affordability_are_distinct():
    from simworld import Reproduction
    from simworld.modules.reproduction import _can_reproduce, _reproduction_cost
    world = World(modules=('reproduction',))
    state = Reproduction(threshold=10, cooldown=2, timer=1, cost=10, offspring_energy=30)
    entity = world.spawn(Energy(35), state)
    assert not _can_reproduce(world, entity)
    state.timer = 2
    assert _can_reproduce(world, entity)  # Eligible, but cannot yet afford total cost 40.
    assert _reproduction_cost(world, entity, Reproduce()) == 40
    world.get(entity, Energy).value = 9
    assert not _can_reproduce(world, entity)
    assert not _can_reproduce(world, world.spawn(Reproduction()))


def test_pending_population_counts_against_cap_and_resets_with_timers():
    from simworld import Reproduction
    from simworld.modules.reproduction import _can_reproduce
    world = World(dt=0.5, modules=(('reproduction', {'max_population': 2}),))
    entity = world.spawn(Energy(100), Reproduction(cooldown=0, auto=False))
    assert _can_reproduce(world, entity)
    world.resources['reproduction_pending'] = 1
    assert not _can_reproduce(world, entity)
    world.step()
    assert world.resources['reproduction_pending'] == 0
    assert world.get(entity, Reproduction).timer == 0.5
    world.disable_module('reproduction')
    world.step()
    assert world.get(entity, Reproduction).timer == 0.5


def test_reproduction_definition_has_cost_validation_and_module_gate():
    from simworld import Reproduction
    world = World(modules=('reproduction',))
    entity = world.spawn(Energy(100), Reproduction(cooldown=0))
    definition = world.actions.get('reproduce')
    assert definition.module == 'reproduction' and definition.validate(world, entity, Reproduce()) is None
    world.disable_module('reproduction')
    assert world.actions._run_one(world, entity, Reproduce(), definition) == "module 'reproduction' disabled"
