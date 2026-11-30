"""All built-ins, scheduled automatic births and the shared blueprint world."""

from simworld import Energy, Position, Reproduce, Reproduction, World


def test_automatic_births_respect_cooldown_cap_and_module_disable():
    world = World(5, 5, modules=(('reproduction', {'max_population': 3}),), shuffle_actions=False)
    state = Reproduction(threshold=1, cooldown=2, offspring_energy=1, cost=0, spawn_radius=0)
    entity = world.spawn(Position(2, 2), Energy(100), state)
    world.step()
    assert world.count(Reproduction) == 1 and state.timer == 1
    world.step()
    assert world.count(Reproduction) == 2 and state.timer == 0
    world.run(8)
    assert world.count(Reproduction) == 3
    world.disable_module('reproduction')
    before = state.timer
    world.act(entity, Reproduce())
    world.step()
    assert state.timer == before and world.count(Reproduction) == 3
    assert world.actions.rejected[('reproduce', "module 'reproduction' disabled")] == 1


def test_builtin_order_and_persisted_system_names_stages():
    from simworld import BUILTIN_MODULES
    assert BUILTIN_MODULES == ('terrain', 'resources', 'movement', 'metabolism', 'reproduction', 'ageing')
    world = World(modules=BUILTIN_MODULES)
    assert list(world.modules) == ['core', *BUILTIN_MODULES]
    assert [(s.name, s.stage, s.order) for s in world.scheduler.ordered()] == [
        ('spatial_sync', 'sense', -100), ('reproduction_timers', 'sense', 0),
        ('brain_system', 'decide', 0), ('auto_reproduce', 'decide', 50),
        ('action_system', 'act', 0), ('update_fields', 'update', -10),
        ('basal_burn', 'update', 0), ('ageing', 'update', 10),
        ('spatial_sync_late', 'late', 100),
    ]


def test_complete_world_fixture_matches_blueprint(world):
    from simworld import BUILTIN_MODULES
    assert (world.width, world.height, world.settings.seed) == (20, 20, 1)
    assert list(world.modules) == ['core', *BUILTIN_MODULES]
    assert [(t.name, t.id, t.move_cost, t.passable, t.color) for t in world.terrains.by_id.values()] == [
        ('land', 0, 1, True, (90, 140, 70)), ('mud', 1, 2, True, (120, 90, 55)),
        ('water', 2, 4, True, (40, 90, 200)), ('rock', 3, 1, False, (100, 100, 100)),
    ]
    assert [world.terrains.get(name).props.get('fertility') for name in ('land', 'mud', 'water')] == [1, 1.5, 0]
