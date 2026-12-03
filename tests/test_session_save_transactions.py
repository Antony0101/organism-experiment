from copy import deepcopy
import pytest

from simworld import World
from simworld.editor import EditorSession, SceneError
from simworld.editor.project import ProjectManager
from simworld.editor.schema import ComponentSchema, SchemaStore
from simworld.editor import save_transaction as tx


def test_project_failure_keeps_schema_meta_scene_and_session_identity(tmp_path, monkeypatch, clean_components):
    project = ProjectManager.create(tmp_path / 'project')
    s = EditorSession(World(2, 2), project=project)
    s.define_schema(ComponentSchema('TrustBefore'))
    s.create_entity({'TrustBefore': {}})
    token, world, meta = s.history.token, s.world, deepcopy(project.meta)
    path = project.scene_path('main')
    before = (project.root / 'project.json').read_bytes()
    def fail(event, root, target=None):
        if event == 'apply.1':
            raise OSError('injected member failure')
    monkeypatch.setattr(tx, 'checkpoint', fail)
    with pytest.raises(SceneError, match='injected member failure'):
        s.save_scene(path, layers='sidecar')
    assert s.world is world and s.history.token == token and s.dirty
    assert s.scene_path is None and project.meta == meta
    assert not path.exists() and not (project.schemas_dir / 'TrustBefore.json').exists()
    assert (project.root / 'project.json').read_bytes() == before
    monkeypatch.setattr(tx, 'checkpoint', lambda *args: None)
    s.save_scene(path, layers='sidecar')
    assert not s.dirty and ProjectManager.open(project.root).main_scene_path() == path


def test_manager_first_save_failure_does_not_publish_main_scene(tmp_path, monkeypatch):
    project = ProjectManager.create(tmp_path / 'project')
    original = deepcopy(project.meta)
    def fail(event, root, target=None):
        if event.startswith('apply.'):
            raise OSError('failed before commit')
    monkeypatch.setattr(tx, 'checkpoint', fail)
    with pytest.raises(SceneError):
        project.save_scene(World(2, 2), 'first', SchemaStore())
    assert project.meta == original
    assert ProjectManager.open(project.root).meta == original
    assert not project.scene_path('first').exists()
