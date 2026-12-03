"""Multi-file save faults and actual writer-process interruption."""
from pathlib import Path
import os
import subprocess
import sys
import json

import pytest

from simworld import World
from simworld.editor import SceneError
from simworld.editor.project import ProjectManager
from simworld.editor.schema import SchemaStore, ComponentSchema
from simworld.editor.scenes import save_scene, load_scene
from simworld.editor import save_transaction as tx


def baseline(root):
    p = ProjectManager.create(root)
    schemas = SchemaStore()
    schemas.define(ComponentSchema('TrustOld'))
    p.save_schemas(schemas)
    w = World(3, 2, seed=1)
    w.define_layer('heat', default=2)
    save_scene(w, p.scene_path('main'), schemas, layers='sidecar')
    return p


def update(p):
    schemas = SchemaStore()
    schemas.define(ComponentSchema('TrustNew'))
    w = World(3, 2, seed=2)
    w.define_layer('heat', default=9)
    w.resources['version'] = 'new'
    p.save_scene(w, 'main', schemas, layers='sidecar')


def assert_complete(root, new):
    p = ProjectManager.open(root)
    schemas = SchemaStore()
    world, _ = p.load_scene('main', schemas)
    assert world.layers['heat'].get(0, 0) == (9 if new else 2)
    assert set(schemas.schemas) == ({'TrustNew'} if new else {'TrustOld'})
    assert bool(p.meta['main_scene']) is new
    assert world.resources.get('version') == ('new' if new else None)
    assert not (root / tx.JOURNAL).exists()


def test_exception_at_every_checkpoint_is_complete(tmp_path, monkeypatch, clean_components):
    events = []
    p = baseline(tmp_path / 'probe')
    monkeypatch.setattr(tx, 'checkpoint', lambda event, *args: events.append(event))
    update(p)
    assert 'prepared' in events and 'committed' in events and len(events) >= 14
    for index, boundary in enumerate(events):
        monkeypatch.setattr(tx, 'checkpoint', lambda *args: None)
        p = baseline(tmp_path / str(index))
        fired = False
        def fail(event, *args):
            nonlocal fired
            if not fired and event == boundary:
                fired = True
                raise OSError('injected ' + boundary)
        monkeypatch.setattr(tx, 'checkpoint', fail)
        if boundary in ('committed', 'cleanup'):
            update(p)
        else:
            with pytest.raises(SceneError, match='injected'):
                update(p)
        assert fired
        monkeypatch.setattr(tx, 'checkpoint', lambda *args: None)
        assert_complete(p.root, boundary in ('committed', 'cleanup'))


@pytest.mark.parametrize('boundary', ['payload.before.0', 'payload.after.1', 'prepared',
                                      'apply.0', 'apply.1', 'apply.2', 'apply.3', 'apply.4',
                                      'committed', 'cleanup'])
def test_killed_writer_recovers_on_fresh_open(tmp_path, boundary, clean_components):
    p = baseline(tmp_path / 'project')
    code = '''
import os,sys
from pathlib import Path
from simworld.editor import save_transaction as tx
from simworld.editor.project import ProjectManager
from tests.test_save_transactions import update
def crash(event,*args):
    if event==sys.argv[2]: os._exit(71)
tx.checkpoint=crash
update(ProjectManager.open(Path(sys.argv[1])))
'''
    result = subprocess.run([sys.executable, '-c', code, str(p.root), boundary], timeout=20)
    assert result.returncode == 71
    assert_complete(p.root, boundary in ('committed', 'cleanup'))


def test_recovery_is_repeatable_and_corruption_blocks_loading(tmp_path, monkeypatch, clean_components):
    p = baseline(tmp_path / 'project')
    real_cleanup = tx._cleanup
    monkeypatch.setattr(tx, '_cleanup', lambda root: (_ for _ in ()).throw(OSError('cleanup')))
    update(p)  # committed save remains successful
    manifest = p.root / tx.JOURNAL / 'manifest.json'
    data = json.loads(manifest.read_text())
    assert data['state'] == 'committed'
    member = p.root / tx.JOURNAL / data['entries'][0]['after']['file']
    member.write_bytes(b'corrupt')
    with pytest.raises(SceneError, match='corrupt'):
        ProjectManager.open(p.root)
    assert manifest.exists()
    monkeypatch.setattr(tx, '_cleanup', real_cleanup)


def test_gzip_and_plain_scenes_do_not_alias_sidecars(tmp_path):
    a, b = tmp_path / 'main.scene.json', tmp_path / 'main.scene.json.gz'
    w = World(2, 2)
    w.define_layer('heat', default=1)
    save_scene(w, a, layers='sidecar')
    w.layers['heat'].fill(8)
    save_scene(w, b, layers='sidecar')
    assert load_scene(a)[0].layers['heat'].get(0, 0) == 1
    assert load_scene(b)[0].layers['heat'].get(0, 0) == 8
    save_scene(w, b, layers='embedded')
    assert load_scene(a)[0].layers['heat'].get(0, 0) == 1


def test_reader_cannot_recover_an_active_writer(tmp_path):
    p = ProjectManager.create(tmp_path / 'project')
    code = '''
import sys
from simworld.editor.save_transaction import locked
with locked(sys.argv[1]):
    print('LOCKED',flush=True)
    sys.stdin.readline()
'''
    child = subprocess.Popen([sys.executable, '-c', code, str(p.root)], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, text=True)
    try:
        assert child.stdout.readline().strip() == 'LOCKED'
        with pytest.raises(SceneError, match='busy'):
            ProjectManager.open(p.root)
    finally:
        child.communicate('\n', timeout=10)
    assert child.returncode == 0
    assert ProjectManager.open(p.root).name == p.name


def test_interrupted_rollback_keeps_immutable_images(tmp_path, clean_components):
    p = baseline(tmp_path / 'project')
    code = '''
import os,sys
from simworld.editor import save_transaction as tx
from simworld.editor.project import ProjectManager
from tests.test_save_transactions import update
def fault(event,*args):
    if event=='apply.3': raise OSError('begin rollback')
    if event=='recover.before.0': os._exit(72)
tx.checkpoint=fault
update(ProjectManager.open(sys.argv[1]))
'''
    result = subprocess.run([sys.executable, '-c', code, str(p.root)], timeout=20)
    assert result.returncode == 72
    assert_complete(p.root, False)
