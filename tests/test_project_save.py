"""Project publication, data updates, copies and failed-write boundaries."""
from copy import deepcopy
import json
import shutil
import subprocess
import sys

import pytest

from simworld import Position, World
from simworld.editor import EditorSession, ComponentSchema, FieldSchema, ProjectError, SceneError
from simworld.editor import save_transaction as tx
from simworld.editor.project import ProjectManager
from simworld.editor.scenes import RecentFiles, save_scene
from simworld.editor.state import store_order
from tests.test_document_preparation import document_state, assert_document_unchanged


def session_at(tmp_path):
    return EditorSession(World(7, 5, seed=23), recent=RecentFiles(tmp_path / 'recent.json'))


def project_files(project):
    return {path.relative_to(project.root).as_posix(): path.read_bytes()
            for path in project.root.rglob('*') if path.is_file() and path.name != tx.LOCK}


def test_create_project_saves_fresh_world_and_reopens_its_startup_scene(tmp_path):
    s = session_at(tmp_path)
    old = s.world
    s.create_entity(name='Old world')
    p = s.create_project(tmp_path / 'habitat', 'Habitat', width=9, height=6, seed=18, example=True)
    assert s.world is not old and old.entity('Old world')
    assert s.project is p and p.name == 'Habitat' and s.scene_path == p.scene_path('main')
    assert s.world.width == 9 and s.world.height == 6 and s.world.count('Brain') == 12
    assert not s.dirty and not s.history.can_undo
    assert s.save_outcome['state'] == 'saved'
    s.open_project(p.root)
    assert s.world.count('Brain') == 12 and s.world.settings.seed == 18


@pytest.mark.parametrize('layers', ['embedded', 'sidecar'])
def test_standalone_save_as_project_keeps_live_history_rng_instances_and_view(tmp_path, clean_components, layers):
    s = session_at(tmp_path)
    s.define_schema(ComponentSchema('ProjectScore', [FieldSchema('score', 'int', 4)]))
    entity = s.create_entity({'ProjectScore': {'score': 9}}, name='Agent', position=(2, 3))
    s.world.define_layer('heat', default=3)
    s.world.define_prefab('agent', {'Position': {'x': 1}})
    s.world.resources['opaque'] = object()
    s.layers_mode = layers
    s.viewport.camera.zoom = 19
    world, component = s.world, s.world.get(entity, Position)
    token, order, rng = s.history.token, store_order(s.world), deepcopy(s.world.rng.bit_generator.state)
    p = s.save_project_as(tmp_path / 'project', 'Saved project')
    assert s.world is world and s.world.get(entity, Position) is component
    assert s.history.token == token and s.history.can_undo and not s.dirty
    assert store_order(s.world) == order and s.world.rng.bit_generator.state == rng
    assert s.world.resources['opaque'] is world.resources['opaque']
    assert json.loads((p.schemas_dir / 'ProjectScore.json').read_text())['name'] == 'ProjectScore'
    assert p.read_prefab('agent')['Position']['x'] == 1
    s.undo()
    assert s.dirty
    s.open_project(p.root)
    assert s.world.get(entity, 'ProjectScore').score == 9
    assert s.world.layers['heat'].get(0, 0) == 3 and s.viewport.camera.zoom == 19


def test_project_updates_prefabs_schemas_scene_and_preserves_other_scenes(tmp_path, clean_components):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'project')
    other = save_scene(World(2, 2), p.scene_path('other'), layers='sidecar')
    other_bytes = other.read_bytes()
    s.world.define_prefab('retired', {'Position': {}})
    s.world.define_prefab('kept', {'Position': {'x': 1}})
    s.save_project()
    del s.world._prefabs['retired']
    s.world._prefabs['kept']['Position']['x'] = 4
    s.define_schema(ComponentSchema('UpdateScore', [FieldSchema('value', 'int', 7)]))
    entity = s.create_entity({'UpdateScore': {}}, position=(1, 2))
    s.save_project()
    assert not (p.prefabs_dir / 'retired.json').exists()
    assert p.read_prefab('kept')['Position']['x'] == 4
    assert other.read_bytes() == other_bytes
    s.open_project(p.root)
    assert 'retired' not in s.world.prefabs
    assert s.world.get(entity, 'UpdateScore').value == 7


def test_project_copy_preserves_other_members_and_rebases_plugins_without_execution(tmp_path):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'original')
    marker = tmp_path / 'imports.txt'
    plugin = p.plugins_dir / 'copy_probe.py'
    plugin.write_text(f"from pathlib import Path\nfrom simworld import system\n"
                      f"with Path({str(marker)!r}).open('a') as f: f.write('x')\n"
                      "@system\ndef copy_probe(world):\n    world.resources['probe'] = 8\n")
    s.world.load_plugins(p.plugins_dir)
    s.save_project()
    other = save_scene(World(2, 2), p.scene_path('other'), layers='sidecar')
    (p.plugins_dir / 'helper.txt').write_text('keep helper data')
    baseline = project_files(p)
    live, token = s.world, s.history.token
    p2 = s.save_project_as(tmp_path / 'copy', 'Copy')
    assert marker.read_text() == 'x' and s.world is live and s.history.token == token
    assert project_files(p) == baseline
    assert p2.scene_path('other').read_bytes() == other.read_bytes()
    assert (p2.plugins_dir / 'helper.txt').read_text() == 'keep helper data'
    assert s.world.modules['plugin:copy_probe'].options['file'] == str(p2.plugins_dir / plugin.name)
    assert s.world.plugin_dirs == [str(p2.plugins_dir)]
    moved = tmp_path / 'moved'
    shutil.move(p2.root, moved)
    shutil.rmtree(p.root)
    s.open_project(moved)
    s.world.step()
    assert s.world.resources['probe'] == 8 and marker.read_text() == 'xx'


def test_external_plugin_folder_is_copied_with_helpers(tmp_path):
    external = tmp_path / 'external'
    external.mkdir()
    (external / 'owned_copy.py').write_text('def setup(world):\n    world.resources["copied"] = True\n')
    (external / 'notes.txt').write_text('source notes')
    s = session_at(tmp_path)
    s.world.load_plugins(external)
    p = s.save_project_as(tmp_path / 'project')
    shutil.rmtree(external)
    s.open_project(p.root)
    assert s.world.resources['copied']
    assert (p.plugins_dir / 'notes.txt').read_text() == 'source notes'


def test_failed_export_leaves_no_partial_project_or_changed_live_document(tmp_path, monkeypatch):
    s = session_at(tmp_path)
    s.create_entity()
    expected = document_state(s)
    def fail(event, *args):
        if event == 'apply.0':
            raise OSError('injected project publication failure')
    monkeypatch.setattr(tx, 'checkpoint', fail)
    with pytest.raises(SceneError, match='injected'):
        s.save_project_as(tmp_path / 'project')
    assert_document_unchanged(s, expected)
    assert not (tmp_path / 'project').exists()
    assert not list(tmp_path.glob('.*.simworld-project-*'))
    assert s.save_outcome['state'] == 'failed'


@pytest.mark.parametrize('boundary', ['prepared', 'apply.0', 'apply.1', 'apply.2', 'committed'])
def test_project_transaction_rolls_back_all_data_or_reports_committed_success(tmp_path, monkeypatch, boundary):
    s = session_at(tmp_path)
    s.world.define_prefab('marker', {'Position': {'x': 1}})
    p = s.save_project_as(tmp_path / 'project')
    baseline = project_files(p)
    s.world._prefabs['marker']['Position']['x'] = 6
    s.world.define_prefab('new_marker', {'Position': {}})
    s.create_entity(position=(3, 2))
    token, old_meta = s.history.token, deepcopy(p.meta)
    def fail(event, *args):
        if event == boundary:
            raise OSError('injected project update failure')
    monkeypatch.setattr(tx, 'checkpoint', fail)
    if boundary == 'committed':
        s.save_project()
        assert not s.dirty and p.read_prefab('marker')['Position']['x'] == 6
    else:
        with pytest.raises(SceneError, match='injected'):
            s.save_project()
        assert project_files(p) == baseline and p.meta == old_meta and s.dirty
    assert s.history.token == token


def test_project_settings_persist_without_touching_active_world_or_scene(tmp_path):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'project')
    save_scene(World(3, 2), p.scene_path('alternate'))
    old_path, baseline = s.scene_path, document_state(s)
    s.update_project_settings(name='Renamed', main_scene='scenes/alternate.scene.json')
    assert s.world is baseline['world'] and s.history.token == baseline['history'] and s.scene_path == old_path
    assert not s.dirty and s.project.name == 'Renamed'
    s.open_project(p.root)
    assert s.world.width == 3 and s.scene_path == p.scene_path('alternate')


@pytest.mark.parametrize('main', ['../escape.scene.json', 'scenes/missing.scene.json', 'scenes/../outside'])
def test_project_settings_reject_invalid_startup_paths_without_partial_writes(tmp_path, main):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'project')
    before = project_files(p)
    with pytest.raises(ProjectError):
        s.update_project_settings(name='Changed', main_scene=main)
    assert project_files(p) == before and s.project.name == 'project'


def test_external_project_metadata_changes_are_not_overwritten(tmp_path):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'project')
    other = ProjectManager.open(p.root)
    other.update_settings(name='Other editor', main_scene=other.meta['main_scene'])
    before = project_files(p)
    s.create_entity()
    with pytest.raises(ProjectError, match='changed on disk'):
        s.save_project()
    assert project_files(p) == before and s.dirty


def test_scene_save_remains_independent_and_does_not_export_prefab_files(tmp_path):
    s = session_at(tmp_path)
    s.world.define_prefab('marker', {'Position': {}})
    path = s.save_scene(tmp_path / 'standalone.scene.json')
    assert s.project is None and not (tmp_path / 'project.json').exists()
    assert json.loads(path.read_text())['world']['prefabs']['marker']
    p = s.save_project_as(tmp_path / 'project')
    s.world.define_prefab('scene_only', {'Position': {}})
    s.save_scene()
    assert not (p.prefabs_dir / 'scene_only.json').exists()
    s.save_project()
    assert (p.prefabs_dir / 'scene_only.json').exists()


def test_copy_rejects_existing_nested_and_symlink_destinations(tmp_path):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'project')
    existing = tmp_path / 'existing'
    existing.mkdir()
    (existing / 'important.txt').write_text('keep')
    link = tmp_path / 'link'
    link.symlink_to(existing, target_is_directory=True)
    for destination in (existing, link, p.root / 'nested'):
        before = document_state(s)
        with pytest.raises(ProjectError):
            s.save_project_as(destination)
        assert_document_unchanged(s, before)
    assert (existing / 'important.txt').read_text() == 'keep'


def test_copy_rejects_plugin_links_and_collisions_before_publication(tmp_path):
    a, b = tmp_path / 'a', tmp_path / 'b'
    a.mkdir()
    b.mkdir()
    (a / 'same.txt').write_text('one')
    (b / 'same.txt').write_text('two')
    s = session_at(tmp_path)
    s.world.plugin_dirs = [str(a), str(b)]
    with pytest.raises(ProjectError, match='collide'):
        s.save_project_as(tmp_path / 'copy')
    assert not (tmp_path / 'copy').exists()
    s.world.plugin_dirs = [str(a)]
    (a / 'link.txt').symlink_to(b / 'same.txt')
    with pytest.raises(ProjectError, match='symbolic links'):
        s.save_project_as(tmp_path / 'copy')
    assert not (tmp_path / 'copy').exists()


@pytest.mark.parametrize('boundary', ['apply.1', 'committed'])
def test_killed_project_writer_recovers_prefabs_and_scene_together(tmp_path, boundary):
    s = session_at(tmp_path)
    s.world.define_prefab('marker', {'Position': {'x': 1}})
    p = s.save_project_as(tmp_path / 'project')
    code = '''
import os, sys
from simworld.editor import EditorSession, save_transaction as tx
from simworld.editor.scenes import RecentFiles
s = EditorSession(recent=RecentFiles(sys.argv[1] + '/recent-test.json'))
s.open_project(sys.argv[1])
s.world._prefabs['marker']['Position']['x'] = 5
s.create_entity(name='Updated')
def crash(event, *args):
    if event == sys.argv[2]: os._exit(73)
tx.checkpoint = crash
s.save_project()
'''
    result = subprocess.run([sys.executable, '-c', code, str(p.root), boundary], timeout=20)
    assert result.returncode == 73
    s.open_project(p.root)
    committed = boundary == 'committed'
    assert p.read_prefab('marker')['Position']['x'] == (5 if committed else 1)
    assert s.world.count('Position') == (1 if committed else 0)
    assert not (p.root / tx.JOURNAL).exists()


def test_project_copy_does_not_overwrite_another_untitled_scene(tmp_path):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'project')
    other = save_scene(World(3, 2), p.scene_path('untitled'))
    source = save_scene(World(4, 3), p.root / 'plain.json')
    other_bytes = other.read_bytes()
    s.open_scene(source)
    copied = s.save_project_as(tmp_path / 'copy')
    assert s.scene_path == copied.scene_path('untitled-2')
    assert copied.scene_path('untitled').read_bytes() == other_bytes


def test_project_save_does_not_replace_unrelated_prefab_json(tmp_path):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'project')
    destination = p.prefabs_dir / 'marker.json'
    destination.write_text('{"unrelated": true}')
    s.world.define_prefab('marker', {'Position': {}})
    with pytest.raises(SceneError, match='unrelated'):
        s.save_project()
    assert destination.read_text() == '{"unrelated": true}'


def test_copy_keeps_saved_but_unapplied_plugin_changes_detectable(tmp_path):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'original')
    source = p.plugins_dir / 'unapplied_copy.py'
    source.write_text('from simworld import system\n@system\ndef applied_copy(world):\n    world.resources["applied_copy"] = 1\n')
    s.world.load_plugins(p.plugins_dir)
    s.world.step()
    p.note_plugins_loaded(s.world)
    source.write_text('from simworld import system\n@system\ndef applied_copy(world):\n    world.resources["applied_copy"] = 2\n')
    copied = s.save_project_as(tmp_path / 'copy')
    assert s.world.resources['applied_copy'] == 1
    assert copied.changed_plugins(s.world) == ['plugin:unapplied_copy']
    s.open_project(copied.root)
    s.world.step()
    assert s.world.resources['applied_copy'] == 2


def test_copy_refuses_missing_loaded_source_instead_of_publishing_broken_project(tmp_path):
    s = session_at(tmp_path)
    p = s.save_project_as(tmp_path / 'original')
    source = p.plugins_dir / 'missing_copy.py'
    source.write_text('def setup(world):\n    world.resources["missing_copy"] = True\n')
    s.world.load_plugins(p.plugins_dir)
    source.unlink()
    before = document_state(s)
    with pytest.raises(ProjectError, match='source is missing'):
        s.save_project_as(tmp_path / 'copy')
    assert_document_unchanged(s, before)
    assert not (tmp_path / 'copy').exists()


def test_saving_project_templates_does_not_construct_components_or_run_factories(tmp_path, clean_components):
    from simworld import component, prop
    calls = []
    def factory():
        calls.append('factory')
        return {}
    @component
    class ProjectSaveFactory:
        values: dict = prop(default_factory=factory)
        def __post_init__(self):
            calls.append('constructor')
    s = session_at(tmp_path)
    s.world.define_prefab('factory', {'ProjectSaveFactory': {}})
    before = list(calls)
    s.save_project_as(tmp_path / 'project')
    s.save_project()
    assert calls == before
