from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

import pytest

from simworld import World
from simworld.editor import EditorSession, SceneError
from simworld.editor.recovery import RecoveryStore, RecoveryCapture, capture_recovery, validate_capture
from simworld.editor import recovery


def captured(value, identity=None):
    w = World(3, 2)
    w.define_layer('heat', default=value)
    w.resources['version'] = value
    s = EditorSession(w)
    if identity:
        s.document_id = identity
    return capture_recovery(s)


@pytest.mark.parametrize('boundary', ['member.scene.scene.json', 'member.layers.npz', 'manifest', 'bundle', 'head'])
def test_fault_at_each_bundle_boundary_keeps_complete_old_or_new(tmp_path, monkeypatch, boundary):
    store = RecoveryStore(tmp_path)
    old = captured(1)
    store.write(old)
    new = captured(9, old.manifest['document_id'])
    def fail(event, path):
        if event == boundary:
            raise OSError('injected ' + boundary)
    monkeypatch.setattr(recovery, 'recovery_checkpoint', fail)
    with pytest.raises(SceneError, match='injected'):
        store.write(new)
    result = store.current(old.manifest['document_id'])
    expected = new if boundary == 'head' else old
    assert result.manifest == expected.manifest and result.members == expected.members


@pytest.mark.parametrize('boundary', ['member.scene.scene.json', 'member.layers.npz', 'manifest', 'bundle', 'head'])
def test_process_exit_between_writes_keeps_valid_pointer(tmp_path, boundary):
    store = RecoveryStore(tmp_path)
    old = captured(1)
    store.write(old)
    identity = old.manifest['document_id']
    code = '''
import os,sys
from simworld.editor import recovery
from tests.test_recovery_store import captured
def crash(event,path):
    if event==sys.argv[3]: os._exit(73)
recovery.recovery_checkpoint=crash
recovery.RecoveryStore(sys.argv[1]).write(captured(9,sys.argv[2]))
'''
    result = subprocess.run([sys.executable, '-c', code, str(tmp_path), identity, boundary], timeout=20)
    assert result.returncode == 73
    current = RecoveryStore(tmp_path).current(identity)
    assert current is not None
    scene = json.loads(current.members['scene.scene.json'])
    assert scene['world']['resources']['version'] == (9 if boundary == 'head' else 1)
    validate_capture(current)  # Matching archive shapes/dtypes/hashes too.


def test_corruption_and_archive_shape_mismatch_are_refused(tmp_path):
    store = RecoveryStore(tmp_path)
    capture = captured(3)
    bad = deepcopy(capture.manifest)
    bad['arrays'][0]['shape'] = [20, 20]
    with pytest.raises(SceneError, match='shape'):
        validate_capture(RecoveryCapture(bad, capture.members))
    path = store.write(capture)
    (path / 'layers.npz').write_bytes(b'bad archive')
    with pytest.raises(SceneError, match='checksum'):
        store.current(capture.manifest['document_id'])


def test_unsupported_head_and_symlink_members_are_refused(tmp_path):
    store = RecoveryStore(tmp_path)
    capture = captured(2)
    path = store.write(capture)
    member = path / 'scene.scene.json'
    other = tmp_path / 'unrelated.json'
    other.write_bytes(member.read_bytes())
    member.unlink()
    member.symlink_to(other)
    with pytest.raises(SceneError, match='symbolic'):
        store.current(capture.manifest['document_id'])
