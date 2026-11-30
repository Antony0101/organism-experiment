"""Optional metabolic effects use actual resource amounts and deferred death."""

from simworld import Consume, Position, World


def test_energy_and_metabolism_defaults_are_independent():
    from simworld import Energy, Metabolism
    assert (Energy().value, Energy().max, Metabolism().basal) == (50, 100, 0.1)
    first, second = Metabolism(), Metabolism()
    first.diet['food'] = 3
    assert second.diet == {}


def test_consumption_uses_actual_take_and_clamps_energy_before_basal_burn():
    from simworld import Energy, Metabolism
    world = World(3, 2, dt=0.5, modules=('metabolism',))
    world.define_field('food', initial=2)
    entity = world.spawn(Position(), Energy(8, 10), Metabolism(basal=2, diet={'food': 3}))
    world.act(entity, Consume('food', 99))
    world.step()
    assert world.layers['food'].get(0, 0) == 0
    assert world.get_energy(entity) == 9  # Actual gain 2*3, capped at 10, then burn 1.
    assert world.events.handlers['consumed'][0].name == 'eat_consumed'
    assert world.scheduler.get('basal_burn').module == 'metabolism'


def test_starvation_queues_one_death_and_despawns_after_system():
    from simworld import Energy, Metabolism
    world = World(modules=('metabolism',))
    entity = world.spawn(Position(2, 3), Energy(1), Metabolism(basal=1))
    seen = []
    world.on('died')(lambda w, event: seen.append((event.entity, event.cause, event.position, w.is_alive(event.entity))))
    world.step()
    assert seen == [(entity, 'starvation', (2, 3), False)]
    assert not world.is_alive(entity)


def test_module_free_or_disabled_metabolism_has_no_effect_and_unknown_diet_gives_no_gain():
    from simworld import Energy, Metabolism
    world = World()
    entity = world.spawn(Position(), Energy(5), Metabolism(basal=2))
    world.define_field('other', initial=1)
    world.act(entity, Consume('other'))
    world.step()
    assert world.get_energy(entity) == 5
    world.use('metabolism')
    world.disable_module('metabolism')
    world.step()
    assert world.get_energy(entity) == 5
    world.enable_module('metabolism')
    world.layers['other'].fill(1)
    world.act(entity, Consume('other'))
    world.step()
    assert world.get_energy(entity) == 3


def test_custom_energy_name_optional_max_and_missing_energy_are_supported(clean_components):
    from simworld import Metabolism, component

    @component(name='Fuel')
    class Fuel:
        value: float = 3
        max: float | None = None

    world = World(3, 2, modules=('metabolism',), energy_component='Fuel')
    entity = world.spawn(Position(), Fuel(), Metabolism(basal=1, diet={'food': 2}))
    world.spawn(Metabolism())
    world.define_field('food', initial=2)
    world.act(entity, Consume('food', 99))
    world.step()
    assert world.get_energy(entity) == 6
