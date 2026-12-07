"""EV2-096: older supported inputs and recovery cannot retarget live drafts."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import json

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings

from simworld import Position, World
from simworld.editor import ComponentSchema, EditorSession, FieldSchema, SceneError, store_order, world_fingerprint
from simworld.editor.errors import ValidationError
from simworld.editor.gui_qt import DesktopApp, ROLES
from simworld.editor.project import ProjectManager
from simworld.editor.recovery import RecoveryStore, capture_recovery
from simworld.editor.scenes import scene_to_dict
from simworld.editor.schema_migration import plan_schema_migration
from simworld.editor.source_activation import prepare_plugin_activation
from tests.test_document_preparation import document_state, assert_document_unchanged

SOURCE = "from simworld import system\n@system\ndef release_audit(world):\n    pass\n"


@pytest.fixture
def desktop(tmp_path, clean_components):
    project = ProjectManager.create(tmp_path / 'current')
    project.new_plugin_file('release_audit', SOURCE)
    session = EditorSession(World(8, 6, seed=96), project=project)
    project.load_plugins(session.world)
    session.define_schema(ComponentSchema('ReleaseAuditData', [FieldSchema('value', 'int', 1)]))
    entity = session.create_entity({'ReleaseAuditData': {'value': 7}}, position=(1, 2))
    session.select(entity)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.main.show()
    for role in ROLES[1:]:
        app.open_window(role)
    app._audit_entity = entity
    yield app
    app.shutdown()


@pytest.mark.parametrize('kind', ['plain_world', 'legacy_order_scene', 'project_v1', 'recovery'])
def test_replacement_across_five_windows_rejects_instance_type_activation_and_file_drafts(
        desktop, tmp_path, kind):
    app, session = desktop, desktop.session
    row = app.windows['Entities'].form.rows[f'entity.{app._audit_entity}.Position.x']
    row.input.setText('5.75')
    migration = plan_schema_migration(session, ComponentSchema('ReleaseAuditData', [FieldSchema('value', 'float', 2.)]))
    activation = prepare_plugin_activation(session, 'release_audit')
    editor = app.open_source_draft('release_audit')
    editor.editor.setPlainText(SOURCE + '# pending original document text\n')
    original_source = editor.draft.path.read_bytes()
    windows = dict(app.windows)
    listeners = tuple(map(tuple, (session._listeners, app.controller._listeners)))

    target = EditorSession(World(7, 5, seed=9601))
    first = target.create_entity(position=(3, 4))
    target.create_entity(position=(2, 1))
    target.world.rng.random(13)
    if kind == 'legacy_order_scene':
        target.world._systems['spatial_sync'].order = -90
    expected = world_fingerprint(target.world), store_order(target.world), deepcopy(target.world.rng.bit_generator.state)
    if kind == 'recovery':
        store = RecoveryStore(tmp_path / 'recovery')
        store.write(capture_recovery(target))
        app.controller.perform(session.restore_recovery, store, target.document_id)
    else:
        data = target.world.to_dict() if kind == 'plain_world' else scene_to_dict(target.world)
        if kind == 'legacy_order_scene':
            data['editor'].pop('system_schedule')
            assert data['editor']['system_order'] == {'spatial_sync': -90}
        if kind == 'project_v1':
            project = ProjectManager.create(tmp_path / 'replacement')
            path = project.scene_path('old')
            path.write_text(json.dumps(data))
            project.meta['main_scene'] = 'scenes/old.scene.json'
            project.save_meta()
            app.controller.perform(session.open_project, project.root)
        else:
            path = tmp_path / 'old.json'
            path.write_text(json.dumps(data))
            app.controller.perform(session.open_scene, path)
    app.qt.processEvents()
    assert (world_fingerprint(session.world), store_order(session.world), session.world.rng.bit_generator.state) == expected
    assert session.world.get(first, Position).x == 3
    assert app.windows == windows and all(w.desktop.session is session and w.isVisible() for w in windows.values())
    assert tuple(map(tuple, (session._listeners, app.controller._listeners))) == listeners
    assert row.pending and row.stale and row.input.text() == '5.75'
    before = document_state(session)
    row.commit(force=True)
    assert app.last_error
    with pytest.raises(ValidationError, match='replaced document'):
        migration.validate_current(session)
    with pytest.raises(ValidationError):
        activation.validate_current(session)
    # Session activation reports a diagnostic and returns None, matching the
    # existing reload API; the detached review validator raises directly.
    assert activation.activate(session) is None
    assert 'document changed' in session.log.entries()[-1].message.lower()
    with pytest.raises(ValidationError, match='earlier document'):
        editor.draft.save(session)
    editor.refresh_state()
    assert editor.editor.isReadOnly() and editor.draft.pending
    assert editor.draft.path.read_bytes() == original_source
    assert_document_unchanged(session, before)


@pytest.mark.parametrize('version', [0, 999])
def test_unsupported_scene_versions_preserve_all_open_views_and_pending_text(desktop, tmp_path, version):
    app, session = desktop, desktop.session
    row = app.windows['Entities'].form.rows[f'entity.{app._audit_entity}.Position.x']
    row.input.setText('6.25')
    data = scene_to_dict(World(2, 2))
    data['scene_version'] = version
    path = tmp_path / 'unsupported.scene.json'
    path.write_text(json.dumps(data))
    before = document_state(session)
    with pytest.raises(SceneError, match='migration|newer'):
        app.controller.perform(session.open_scene, path)
    assert_document_unchanged(session, before)
    assert row.pending and not row.stale and row.input.text() == '6.25'
    assert all(window.isVisible() and window.desktop.session is session for window in app.windows.values())
