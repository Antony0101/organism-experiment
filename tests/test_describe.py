"""World introspection reports owned registrations without exposing mutable state."""
import json
from simworld import BUILTIN_MODULES, Brain, Position, World, module
from simworld.modules.base import MODULES


def test_describe_lists_everything_in_scheduler_order():
    world = World(7, 4, modules=BUILTIN_MODULES)
    world.define_terrain('land', 0)
    world.define_field('food', initial=1, max=3)
    world.define_prefab('walker', {'Position': {}, 'Brain': {}})
    world.spawn(Position(), Brain())
    world.add_system(lambda w: None, name='early', stage='sense', order=-200)
    world.disable_system('early')
    data = world.describe_data()
    assert set(data) == {'size', 'tick', 'time', 'entities', 'layers', 'terrains', 'components', 'systems', 'handlers', 'actions', 'modules', 'prefabs'}
    assert data['size'] == [7, 4] and data['entities'] == 1
    assert next(c for c in data['components'] if c['name'] == 'Position')['count'] == 1
    assert next(c for c in data['components'] if c['name'] == 'Position')['fields'][0]['name'] == 'x'
    assert data['systems'][0]['name'] == 'early' and data['systems'][0]['enabled'] is False
    assert next(s for s in data['systems'] if s['name'] == 'ageing')['module'] == 'ageing'
    text = world.describe()
    for name in ('7', '4', 'Position', 'food', 'land', 'walker', 'brain_system', 'consumed', 'go_to', 'metabolism'):
        assert name in text
    json.dumps(data)
    data['modules'][0]['options']['mutated'] = True
    assert 'mutated' not in world.modules['core'].options


def test_module_registration_ownership_and_flags_are_world_local():
    @module('describe_test')
    def setup(world):
        @world.system()
        def owned_system(w): pass
        @world.on('ping')
        def owned_handler(w, event): pass
        from simworld import action
        @action('owned_action')
        def owned_action(w, e, act): pass
    try:
        a, b = World(modules=('describe_test',)), World(modules=('describe_test',))
        a.disable_module('describe_test')
        a.disable_system('owned_system')
        for key, name in [('systems', 'owned_system'), ('handlers', 'owned_handler'), ('actions', 'owned_action')]:
            row = next(row for row in a.describe_data()[key] if row['name'] == name)
            assert row['module'] == 'describe_test'
        assert b.module_enabled('describe_test')
        assert b.scheduler.get('owned_system').enabled
    finally:
        MODULES.unregister('describe_test')


def test_replaced_action_handler_keeps_module_ownership_and_enablement():
    from simworld import Emit
    @module('replacement_owner')
    def setup(world):
        world.actions.set_handler('emit', lambda w, e, a: w.resources.update(called=True))
    try:
        world = World(modules=('replacement_owner',))
        row = next(row for row in world.describe_data()['actions'] if row['name'] == 'emit')
        assert row['module'] == 'replacement_owner'
        world.disable_module('replacement_owner')
        world.act(world.spawn(), Emit('unused'))
        world.step()
        assert 'called' not in world.resources
        assert world.actions.rejected['emit', "module 'replacement_owner' disabled"] == 1
    finally:
        MODULES.unregister('replacement_owner')
