import pytest
from simworld import World
from simworld.editor import EditorSession, SceneError
from simworld.editor import scenes


def test_save_outcome_sequence_and_failure_preserves_document(tmp_path, monkeypatch):
    s = EditorSession(World())
    s.create_entity()
    seen = []
    s.subscribe(lambda topic: seen.append(s.save_outcome['state']) if topic == 'save' else None)
    path = s.save_scene(tmp_path / 'one.scene.json')
    assert seen == ['saving', 'saved'] and 'Clean' in s.save_feedback
    s.create_entity()
    token, world = s.history.token, s.world
    def fail(*args, **kw):
        raise SceneError('disk full')
    monkeypatch.setattr(scenes, 'save_scene', fail)
    with pytest.raises(SceneError):
        s.save_scene(tmp_path / 'other.scene.json')
    assert seen[-2:] == ['saving', 'failed']
    assert s.scene_path == path and s.world is world and s.history.token == token
    assert s.dirty and 'disk full' in s.save_feedback
    s.report_save('canceled', 'Save canceled.')
    assert s.dirty and s.scene_path == path
