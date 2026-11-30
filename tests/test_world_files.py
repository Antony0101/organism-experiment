"""UTF-8 JSON/gzip persistence and clear errors through World delegation."""
import gzip
import json

import pytest
from simworld import Position, World
from simworld.errors import SerializationError
from simworld.serialization import world_to_dict
from tests.test_world_serialization import dictionary_world


@pytest.mark.parametrize('suffix', ['.json', '.json.gz'])
def test_file_roundtrip_creates_parents_and_preserves_unicode_and_state(tmp_path, suffix):
    from simworld.serialization import load_world, save_world
    world, a, _ = dictionary_world()
    path = tmp_path/'nested'/'résumé'/('world'+suffix)
    assert save_world(world, path) == path
    raw = gzip.decompress(path.read_bytes()) if suffix.endswith('.gz') else path.read_bytes()
    text = raw.decode('utf-8')
    assert 'résumé' in text and '\n' not in text
    assert json.loads(text) == world_to_dict(world)
    restored = load_world(path)
    assert world_to_dict(restored) == world_to_dict(world)
    assert restored.entity('a') == a


def test_world_delegates_dictionary_and_file_operations(tmp_path):
    world = World(3, 2)
    entity = world.spawn(Position(0.5, 0.5), name='landmark')
    restored = World.from_dict(world.to_dict())
    assert restored.entity('landmark') == entity
    path = world.save(tmp_path/'world.json.gz')
    loaded = World.load(path)
    assert loaded.to_dict() == world.to_dict()


@pytest.mark.parametrize('field,value', [('format', 'other'), ('version', 2), ('version', True), ('version', 1.0)])
def test_wrong_marker_or_version_is_rejected(field, value):
    from simworld.serialization import world_from_dict
    data = world_to_dict(World())
    data[field] = value
    with pytest.raises(SerializationError, match=field):
        world_from_dict(data)


@pytest.mark.parametrize('name,raw', [('bad.json', b'{'), ('bad.json', b'\xff'),
                                     ('bad.gz', b'not gzip'), ('truncated.gz', gzip.compress(b'{}')[:-4])])
def test_malformed_files_have_contextual_serialization_errors(tmp_path, name, raw):
    from simworld.serialization import load_world
    path = tmp_path/name
    path.write_bytes(raw)
    with pytest.raises(SerializationError, match=name):
        load_world(path)


def test_missing_file_has_contextual_error(tmp_path):
    from simworld.serialization import load_world
    path = tmp_path/'missing.json'
    with pytest.raises(SerializationError, match='missing.json'):
        load_world(path)


def test_failed_encoding_does_not_overwrite_an_existing_save(tmp_path):
    from simworld.serialization import save_world
    world = World(extra={'unsupported': object()})
    path = tmp_path/'existing.json'
    path.write_bytes(b'previous save')
    with pytest.raises(SerializationError):
        save_world(world, path)
    assert path.read_bytes() == b'previous save'


@pytest.mark.parametrize('suffix', ['.json', '.json.gz'])
def test_invalid_unicode_cannot_truncate_an_existing_save(tmp_path, suffix):
    from simworld.serialization import save_world
    path = tmp_path/('existing'+suffix)
    path.write_bytes(b'previous save')
    world = World(extra={'invalid_unicode': '\ud800'})
    with pytest.raises(SerializationError, match='save world'):
        save_world(world, path)
    assert path.read_bytes() == b'previous save'
