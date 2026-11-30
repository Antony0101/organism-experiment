"""V1 world dictionaries preserve metadata, ids, order and resumable state."""
from copy import deepcopy
import json

import numpy as np
import pytest
from simworld import BUILTIN_MODULES, Brain, Energy, Position, World
from simworld.errors import SerializationError

KEYS = ['format', 'version', 'settings', 'time', 'tick', 'dt', 'rng_state',
        'modules', 'disabled_systems', 'terrains', 'layers', 'prefabs', 'entities',
        'components', 'resources']


def dictionary_world():
    world = World(4, 3, seed=17, modules=BUILTIN_MODULES, extra={'label': 'résumé'})
    world.define_terrain('rock', 2, passable=False, char='#')
    world.define_terrain('land', 0, fertility=1.25)
    world.fill_terrain('land')
    world.define_field('food', initial=1, max=3, regrow=0.01, regrow_by='fertility',
                       decay=0.02, diffusion=0.03, color=(1, 2, 3), tooltip='food')
    vector = world.define_layer('velocity', dtype='>f4', default=(0.0, -0.0), shape=(2,), unit='m/s')
    vector.data[:] = np.arange(24).reshape(3, 4, 2)
    world.define_prefab('walker', {'Position': {}, 'Energy': {'value': 4}})
    a = world.spawn(Position(0.5, 0.5), Energy(10), Brain.of('seek_field', field='food'), name='a')
    b = world.spawn(Position(1.5, 0.5), Energy(12), name='b')
    world.get(a, Brain).get_policy()
    world.remove(a, Position)
    world.add(a, Position(0.5, 0.5))
    world.spawn(name='')
    dead = [world.spawn() for _ in range(3)]
    for entity in (dead[1], dead[0], dead[2]):
        world.despawn(entity)
    world.disable_module('ageing')
    world.disable_system('spatial_sync_late')
    world.resources.update(time=3.5, tick=7, dt=0.5, answer=np.int64(42),
                           matrix=np.array([[1, 2]]), unsupported=object(), reproduction_pending=0)
    world.rng.uniform(size=5)
    return world, a, b


def test_world_dictionary_has_exact_v1_keys_and_json_compatible_state():
    from simworld.serialization import world_to_dict
    world, a, b = dictionary_world()
    data = world_to_dict(world)
    assert list(data) == KEYS
    assert list(data['settings']) == ['width', 'height', 'seed', 'dt', 'cell_size',
                                      'energy_component', 'default_speed', 'shuffle_actions', 'extra']
    assert list(data['modules'][0]) == ['name', 'options', 'enabled']
    assert list(data['terrains'][0]) == ['name', 'id', 'move_cost', 'passable', 'color', 'props']
    assert list(data['layers'][0]) == ['name', 'dtype', 'default', 'shape', 'min', 'max',
                                     'decay', 'diffusion', 'color', 'tooltip', 'kind', 'props', 'array']
    assert list(data['layers'][0]['array']) == ['dtype', 'shape', 'data']
    assert list(data['entities']) == ['allocator', 'names']
    assert list(data['entities']['allocator']) == ['generations', 'alive', 'free']
    assert list(data['components']) == list(world._stores)
    assert data['format'] == 'simworld' and data['version'] == 1
    assert json.loads(json.dumps(data)) == data
    assert data['settings']['dt'] == 1 and data['dt'] == 0.5
    assert [entry['id'] for entry in data['terrains']] == [0, 2]
    assert data['entities']['allocator'] == world._alloc.to_dict()
    assert data['entities']['names'] == world._names
    assert [row[0] for row in data['components']['Position']] == [b, a]
    assert data['components']['Brain'][0][1] == {'kind': 'seek_field', 'params': {'field': 'food'}}
    assert data['prefabs']['walker']['Position'] == {}
    assert data['resources'] == {'answer': 42, 'matrix': [[1, 2]], 'reproduction_pending': 0}
    assert 'core' not in [entry['name'] for entry in data['modules']]
    assert next(entry for entry in data['modules'] if entry['name'] == 'ageing')['enabled'] is False
    assert data['disabled_systems'] == ['spatial_sync_late']
    assert isinstance(data['rng_state']['state']['state'], int)
    assert data['rng_state']['state']['state'] > 2**64
    assert data['rng_state'] == world.rng.bit_generator.state
    food = next(layer for layer in data['layers'] if layer['name'] == 'food')
    assert food['props']['regrow_by'] == 'fertility'
    assert (food['decay'], food['diffusion'], food['color']) == (0.02, 0.03, [1, 2, 3])
    velocity = next(layer for layer in data['layers'] if layer['name'] == 'velocity')
    assert velocity['shape'] == [2] and velocity['array']['shape'] == [3, 4, 2]
    assert velocity['dtype'] == '>f4' and velocity['props'] == {'unit': 'm/s'}


def test_resource_conversion_keeps_large_integers_and_skips_whole_unsupported_entries():
    from dataclasses import dataclass

    @dataclass
    class ResourceRecord:
        count: int
        labels: tuple

    world = World()
    cyclic = []
    cyclic.append(cyclic)
    world.resources.update(
        record=ResourceRecord(np.int64(2**60 + 3), ('a', 'b')),
        nested={'array': np.array([[1, 2]]), 'big': 2**100 + 7},
        key_collision={7: 'integer key', '7': 'string key'},
        unsupported_nested={'value': object()}, cyclic=cyclic,
    )
    data = json.loads(json.dumps(world.to_dict()))
    assert data['resources'] == {
        'record': {'count': 2**60 + 3, 'labels': ['a', 'b']},
        'nested': {'array': [[1, 2]], 'big': 2**100 + 7},
        'key_collision': {'7': 'string key'},
    }
    restored = World.from_dict(data)
    assert restored.resources['record'] == data['resources']['record']
    assert isinstance(restored.resources['record'], dict)
    assert restored.resources['nested']['big'] == 2**100 + 7


def test_dictionary_is_detached_and_serialization_does_not_consume_rng():
    from simworld.serialization import world_to_dict
    world, _, _ = dictionary_world()
    rng = deepcopy(world.rng.bit_generator.state)
    data = world_to_dict(world)
    data['prefabs']['walker']['Energy']['value'] = 99
    data['entities']['allocator']['free'].clear()
    data['settings']['extra']['label'] = 'changed'
    assert world.prefabs['walker']['Energy']['value'] == 4
    assert world._alloc.free
    assert world.settings.extra['label'] == 'résumé'
    assert world.rng.bit_generator.state == rng


def test_restoration_preserves_full_state_query_order_spatial_index_and_future_ids():
    from simworld.serialization import world_from_dict, world_to_dict
    world, a, b = dictionary_world()
    data = json.loads(json.dumps(world_to_dict(world)))
    loaded = world_from_dict(data)
    assert world_to_dict(loaded) == data
    assert [row[0] for row in loaded.query(Position, Energy)] == [b, a]
    assert loaded.entity('a') == a and loaded.name_of(a) == 'a'
    assert loaded.name_of(loaded.entity('')) == ''
    assert loaded.nearby((0.5, 0.5), 2) == world.nearby((0.5, 0.5), 2)
    assert loaded.get(a, Brain).policy is None
    assert loaded.module_enabled('ageing') is False
    assert loaded.scheduler.get('spatial_sync_late').enabled is False
    for name, layer in loaded.layers.items():
        assert layer.data.tobytes() == world.layers[name].data.tobytes()
        assert layer.data.dtype == world.layers[name].data.dtype
        assert layer.data.flags.writeable
        assert not np.shares_memory(layer.data, world.layers[name].data)
    assert [loaded.spawn() for _ in range(4)] == [world.spawn() for _ in range(4)]
    assert loaded.rng.uniform(size=5).tolist() == world.rng.uniform(size=5).tolist()


@pytest.mark.parametrize('change', ['live_free', 'duplicate_free', 'missing_free', 'negative_free',
                                   'outside_free', 'bool_free', 'lengths', 'generation', 'alive'])
def test_invalid_allocator_data_is_rejected_before_restoring_stores(change):
    from simworld.serialization import world_from_dict, world_to_dict
    data = world_to_dict(dictionary_world()[0])
    alloc = data['entities']['allocator']
    if change == 'live_free': alloc['free'].append(0)
    elif change == 'duplicate_free': alloc['free'].append(alloc['free'][0])
    elif change == 'missing_free': alloc['free'].pop()
    elif change == 'negative_free': alloc['free'][0] = -1
    elif change == 'outside_free': alloc['free'][0] = len(alloc['alive'])
    elif change == 'bool_free': alloc['free'][0] = True
    elif change == 'lengths': alloc['alive'].pop()
    elif change == 'generation': alloc['generations'][0] = 0
    else: alloc['alive'][0] = 1
    with pytest.raises(SerializationError, match='allocator'):
        world_from_dict(data)


@pytest.mark.parametrize('change', ['stale', 'unknown', 'float', 'duplicate'])
def test_invalid_component_row_ids_cannot_expose_ghost_components(change):
    from simworld.serialization import world_from_dict, world_to_dict
    data = world_to_dict(dictionary_world()[0])
    rows = data['components']['Position']
    if change == 'stale': rows[0][0] += 1 << 32
    elif change == 'unknown': rows[0][0] = (1 << 32) | 99
    elif change == 'float': rows[0][0] = float(rows[0][0])
    else: rows.append(deepcopy(rows[0]))
    with pytest.raises(SerializationError, match='component|entity'):
        world_from_dict(data)


@pytest.mark.parametrize('change', ['stale', 'alias', 'float'])
def test_invalid_entity_names_are_rejected(change):
    from simworld.serialization import world_from_dict, world_to_dict
    data = world_to_dict(dictionary_world()[0])
    names = data['entities']['names']
    if change == 'stale': names['a'] += 1 << 32
    elif change == 'alias': names['duplicate'] = names['a']
    else: names['a'] = float(names['a'])
    with pytest.raises(SerializationError, match='name|entity'):
        world_from_dict(data)


@pytest.mark.parametrize('change', ['shape', 'dtype'])
def test_layer_metadata_must_match_independently_decoded_arrays(change):
    from simworld.serialization import _encode_array, world_from_dict, world_to_dict
    data = world_to_dict(dictionary_world()[0])
    layer = next(layer for layer in data['layers'] if layer['name'] == 'food')
    if change == 'shape': layer['array'] = _encode_array(np.zeros((4, 3)))
    else: layer['dtype'] = '<i8'
    with pytest.raises(SerializationError, match='shape|dtype'):
        world_from_dict(data)


def test_unknown_component_has_explicit_plugin_guidance():
    from simworld import UnknownComponentError
    from simworld.serialization import world_from_dict, world_to_dict
    data = world_to_dict(dictionary_world()[0])
    data['components']['MissingPluginComponent'] = []
    with pytest.raises(UnknownComponentError, match=r'plugins=\[directory\]'):
        world_from_dict(data)


def test_saved_plugin_paths_are_data_and_unknown_disabled_systems_are_ignored(tmp_path):
    from simworld.serialization import world_from_dict, world_to_dict
    data = world_to_dict(dictionary_world()[0])
    marker = tmp_path/'executed'
    source = tmp_path/'untrusted.py'
    source.write_text(f'from pathlib import Path\nPath({str(marker)!r}).touch()\n')
    data['modules'].append({'name': 'plugin:untrusted', 'options': {'file': str(source)}, 'enabled': False})
    data['disabled_systems'].append('system_from_missing_code')
    loaded = world_from_dict(data)
    assert not marker.exists()
    assert 'plugin:untrusted' not in loaded.modules


def test_extra_resources_cannot_override_reserved_runtime_state():
    from simworld.serialization import world_from_dict, world_to_dict
    data = world_to_dict(dictionary_world()[0])
    data['resources']['rng'] = 'wrong'
    with pytest.raises(SerializationError, match='reserved'):
        world_from_dict(data)


def test_saved_absence_overrides_module_setup_layer_and_terrain_defaults():
    from simworld.serialization import world_from_dict, world_to_dict
    world = World(3, 2, modules=(('terrain', {'terrains': [{'name': 'land', 'id': 0}]}),))
    world.terrains.undefine('land')
    del world.layers['terrain']
    data = world_to_dict(world)
    assert world_to_dict(world_from_dict(data)) == data


@pytest.mark.parametrize('field,value', [('layers', {}), ('modules', {}), ('components', []),
                                        ('resources', []), ('prefabs', [])])
def test_malformed_top_level_collections_are_rejected(field, value):
    from simworld.serialization import world_from_dict, world_to_dict
    data = world_to_dict(World())
    data[field] = value
    with pytest.raises(SerializationError, match=field):
        world_from_dict(data)


def test_component_rows_must_be_lists_of_entity_and_field_dictionaries():
    from simworld.serialization import world_from_dict, world_to_dict
    data = world_to_dict(World())
    data['components']['Position'] = {}
    with pytest.raises(SerializationError, match='component'):
        world_from_dict(data)


def test_saved_enabled_system_overrides_a_disabled_module_setup_default():
    from simworld import module
    from simworld.modules.base import MODULES
    from simworld.serialization import world_from_dict, world_to_dict
    @module('restore_disabled_default')
    def setup(world):
        world.add_system(lambda w: None, name='default_off', enabled=False)
    try:
        world = World(modules=('restore_disabled_default',))
        world.enable_system('default_off')
        restored = world_from_dict(world_to_dict(world))
        assert restored.scheduler.get('default_off').enabled
    finally:
        MODULES.unregister('restore_disabled_default')
