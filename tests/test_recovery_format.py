from copy import deepcopy
from dataclasses import dataclass
import json

import numpy as np
import pytest

from simworld import World, Brain
from simworld.editor import EditorSession, SceneError
from simworld.editor.recovery import capture_recovery, validate_capture, RecoveryCapture
from simworld.editor.state import world_fingerprint, store_order


def test_document_identity_distinguishes_untitled_and_survives_save_as(tmp_path):
    a, b = EditorSession(World(2, 2)), EditorSession(World(2, 2))
    original = a.document_id
    assert a.document_id != b.document_id
    a.save_scene(tmp_path / 'a.scene.json')
    a.save_scene(tmp_path / 'b.scene.json')
    assert a.document_id == original
    a.new_scene(2, 2)
    assert a.document_id != original
    original = a.document_id
    a.open_scene(tmp_path / 'a.scene.json')
    assert a.document_id != original


def test_capture_reports_omissions_and_normalization_without_mutating_session():
    @dataclass
    class Resource:
        count: int = 2
    w = World(2, 2)
    w.define_layer('heat', default=3)
    w.resources.update(opaque=object(), pair=(1, 2), array=np.array([1], dtype='int16'),
                       dataclass=Resource(), plain={'a': [1, 2]})
    e = w.spawn(Brain.of('random_walk'))
    w.get(e, Brain).get_policy()
    s = EditorSession(w)
    before = (world_fingerprint(w), store_order(w), s.history.token, s.dirty, s.scene_path)
    capture = capture_recovery(s)
    m = capture.manifest
    assert m['coverage']['omitted_resources'] == ['opaque']
    assert m['coverage']['json_normalized_resources'] == ['array', 'dataclass', 'pair']
    assert 'Brain.policy' in m['coverage']['nonserialized_fields']
    assert m['arrays'][0]['shape'] == [2, 2]
    assert json.loads(capture.members['scene.scene.json'])['world']['layers'][0]['array']['sidecar'] == 'layers.npz'
    assert before == (world_fingerprint(w), store_order(w), s.history.token, s.dirty, s.scene_path)
    bad = deepcopy(m)
    bad['version'] = 999
    with pytest.raises(SceneError, match='version'):
        validate_capture(RecoveryCapture(bad, capture.members))


def test_capture_plugin_prerequisites_without_executing_code(tmp_path):
    plugin = tmp_path / 'prerequisite.py'
    plugin.write_text('from simworld import system\n@system\ndef prerequisite(world): pass\n')
    w = World(2, 2)
    w.load_plugins(tmp_path)
    plugin.write_text("raise RuntimeError('capture must not import changed code')\n")
    m = capture_recovery(EditorSession(w)).manifest
    assert m['plugin_prerequisites'][0]['status'] == 'available'
    assert m['plugin_prerequisites'][0]['hash_basis'] == 'current_disk_not_loaded_code'
    plugin.unlink()
    assert capture_recovery(EditorSession(w)).manifest['plugin_prerequisites'][0]['status'] == 'missing_or_unreadable'


def test_capture_rejects_preview_and_active_gestures():
    s = EditorSession(World(2, 2))
    s.play()
    with pytest.raises(Exception, match='Stop'):
        capture_recovery(s)
    s.stop()
    s._pointer_active = True
    with pytest.raises(SceneError, match='gesture'):
        capture_recovery(s)
