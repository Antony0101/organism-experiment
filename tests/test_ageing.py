"""Age-based mortality runs after metabolism and can be paused independently."""

from simworld import World


def test_immortal_age_advances_by_dt():
    from simworld import Age
    world = World(dt=0.5, modules=('ageing',))
    entity = world.spawn(Age())
    world.run(3)
    assert world.is_alive(entity) and world.get(entity, Age).value == 1.5


def test_age_at_lifespan_queues_one_old_age_death():
    from simworld import Age
    world = World(dt=0.5, modules=('ageing',))
    age = Age(value=0.5, lifespan=1)
    entity = world.spawn(age)
    seen = []
    world.on('died')(lambda w, event: seen.append(event))
    world.step()
    assert age.value == 1 and not world.is_alive(entity)
    assert len(seen) == 1 and seen[0].cause == 'old_age'
    assert (world.scheduler.get('ageing').stage, world.scheduler.get('ageing').order) == ('update', 10)


def test_disabled_ageing_freezes_age_without_removing_component():
    from simworld import Age
    world = World(dt=2, modules=('ageing',))
    entity = world.spawn(Age(lifespan=3))
    world.disable_module('ageing')
    world.step()
    assert world.get(entity, Age).value == 0
    world.enable_module('ageing')
    world.step()
    assert world.get(entity, Age).value == 2


def test_starvation_precedes_ageing_and_does_not_duplicate_death():
    from simworld import Age, Energy, Metabolism
    world = World(modules=('metabolism', 'ageing'))
    entity = world.spawn(Age(lifespan=1), Energy(1), Metabolism(basal=1))
    seen = []
    world.on('died')(lambda w, event: seen.append(event.cause))
    world.step()
    assert not world.is_alive(entity) and seen == ['starvation']
