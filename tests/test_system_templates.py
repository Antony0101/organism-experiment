"""Custom system creation publishes reviewed files without activating code."""
import ast
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256
import os
from pathlib import Path
import sys

import pytest

from simworld import World
from simworld.editor import EditorSession, world_fingerprint, store_order
from simworld.editor.documents import prepare_new_world
from simworld.editor.errors import ValidationError
from simworld.editor.project import ProjectManager
from simworld.editor.source_drafts import SourceDraftStore
from simworld.editor.system_templates import prepare_system_template, suggest_system_name
from simworld.editor import system_templates as templates
from simworld.registry import COMPONENTS


@pytest.fixture
def session(tmp_path):
    session = EditorSession(World(seed=84))
    session.project = ProjectManager.create(tmp_path / 'project')
    return session


def snapshot(session):
    world = session.world
    return (world_fingerprint(world), store_order(world), deepcopy(world.rng.bit_generator.state),
            list(COMPONENTS.items()), session.history.token, session.history._sealed,
            session.dirty, session._reload_serial, tuple(sys.modules),
            [(name, id(item), item.applied_source_digest) for name, item in world.modules.items()],
            [(name, id(item), item.seq, id(item.fn)) for name, item in world._systems.items()])


def files(session):
    return sorted(path.relative_to(session.project.root).as_posix()
                  for path in session.project.root.rglob('*') if path.is_file())


def test_prepare_and_cancel_have_no_file_registration_execution_or_history_effects(session):
    session.create_entity()
    session.undo()
    before, existing = snapshot(session), files(session)
    plan = prepare_system_template(session, 'weather', stage='sense', order=7, every=3)
    assert plan.name == 'weather' and plan.plugin == 'plugin:weather'
    assert plan.path == session.project.plugins_dir / 'weather.py'
    assert plan.document_id == session.document_id and plan.project_root == session.project.root
    assert plan.stage == 'sense' and plan.order == 7 and plan.every == 3
    assert plan.publication is None and plan.validate_current(session) is plan
    tree = ast.parse(plan.source)
    imports = [node for node in tree.body if isinstance(node, ast.ImportFrom)]
    assert len(imports) == 1 and imports[0].module == 'simworld'
    assert [alias.name for alias in imports[0].names] == ['system']
    assert compile(plan.source, str(plan.path), 'exec', dont_inherit=True)
    assert files(session) == existing and snapshot(session) == before
    assert session.history.can_redo and not plan.path.exists()
    with pytest.raises(ValidationError, match='Create this reviewed'):
        SourceDraftStore().open_created(session, plan)
    assert files(session) == existing and snapshot(session) == before


def test_publish_is_complete_exclusive_file_only_with_frozen_receipt(session, monkeypatch):
    plan = prepare_system_template(session, 'weather')
    before = snapshot(session)
    original = templates.os.link
    observed = []

    def link(source, target, **kwargs):
        temporary = Path(source)
        if not temporary.is_absolute():
            temporary = plan.path.parent / temporary
        observed.append(temporary.read_bytes())
        return original(source, target, **kwargs)

    monkeypatch.setattr(templates.os, 'link', link)
    assert plan.publish(session) == plan.path
    assert observed == [plan.source.encode('utf-8')]
    assert plan.path.read_text() == plan.source and snapshot(session) == before
    assert plan.name not in session.world._systems and plan.plugin not in session.world.modules
    assert not list(plan.path.parent.glob('.simworld-write-template-*.tmp'))
    receipt = plan.publication
    assert receipt.path == plan.path and receipt.plugin == plan.plugin
    assert receipt.digest == sha256(plan.path.read_bytes()).hexdigest()
    assert receipt.file_identity == (plan.path.stat().st_dev, plan.path.stat().st_ino)
    assert plan.published_path(session, require_initial_version=True) == plan.path
    with pytest.raises(FrozenInstanceError):
        plan.name = 'another'
    with pytest.raises(FrozenInstanceError):
        receipt.digest = 'another'
    with pytest.raises(ValidationError, match='already exists'):
        plan.publish(session)
    assert plan.path.read_text() == plan.source and snapshot(session) == before


@pytest.mark.parametrize('name', [None, '', ' bad', '../bad', 'thing.py', 'class', 'setup', '_private',
                                'CON', 'nul', 'AUX', 'COM1', 'LPT9', 'Kelvin', 'bad-name', 'x' * 253])
def test_invalid_or_ambiguous_identifiers_never_create_files(session, name):
    before, existing = snapshot(session), files(session)
    with pytest.raises(ValidationError):
        prepare_system_template(session, name)
    assert files(session) == existing and snapshot(session) == before


def test_normalized_unicode_identifier_has_valid_public_imports_and_registers_only_when_explicitly_loaded(session):
    plan = prepare_system_template(session, 'φυτά', stage='late', every=2)
    plan.publish(session)
    assert plan.name not in session.world._systems
    assert session.world.load_plugins(session.project.plugins_dir) == [plan.plugin]
    definition = session.world._systems[plan.name]
    assert definition.stage == 'late' and definition.every == 2 and definition.module == plan.plugin
    assert definition.fn.__name__ == plan.name


@pytest.mark.parametrize('kind', ['file', 'directory', 'broken_symlink', 'casefold', 'system', 'plugin'])
def test_existing_names_paths_and_links_are_not_overwritten(session, tmp_path, kind):
    target = session.project.plugins_dir / 'weather.py'
    if kind == 'file':
        target.write_text('# preserve\n')
    elif kind == 'directory':
        target.mkdir()
    elif kind == 'broken_symlink':
        target.symlink_to(tmp_path / 'missing.py')
    elif kind == 'casefold':
        target.with_name('WEATHER.PY').write_text('# preserve\n')
    elif kind == 'system':
        session.world.add_system(lambda world: None, name='Weather')
    else:
        other = tmp_path / 'outside.py'
        other.write_text('# loaded alias\n')
        session.world._exec_plugin_file(other, name='plugin:weather')
    before, existing = snapshot(session), files(session)
    with pytest.raises(ValidationError, match='already'):
        prepare_system_template(session, 'weather')
    assert files(session) == existing and snapshot(session) == before
    if kind == 'file':
        assert target.read_text() == '# preserve\n'
    if kind == 'broken_symlink':
        assert target.is_symlink() and not target.exists()


def test_suggested_name_checks_file_plugin_and_system_spaces_without_reserving(session):
    (session.project.plugins_dir / 'custom_system.py').write_text('# existing\n')
    session.world.add_system(lambda world: None, name='custom_system_2')
    (session.project.plugins_dir / 'CUSTOM_SYSTEM_3.PY').mkdir()
    before, existing = snapshot(session), files(session)
    assert suggest_system_name(session) == 'custom_system_4'
    assert suggest_system_name(session) == 'custom_system_4'
    assert files(session) == existing and snapshot(session) == before


@pytest.mark.parametrize('settings', [{'stage': 'missing'}, {'every': 0}, {'every': True}, {'every': 1.5},
                                     {'order': True}, {'order': float('nan')}, {'order': float('inf')},
                                     {'order': 10 ** 1000}])
def test_invalid_schedule_has_no_partial_publication(session, settings):
    before, existing = snapshot(session), files(session)
    with pytest.raises(ValidationError):
        prepare_system_template(session, 'weather', **settings)
    assert files(session) == existing and snapshot(session) == before


@pytest.mark.parametrize('kind', ['preview', 'document', 'project', 'directory', 'stage', 'system'])
def test_reviewed_plan_rejects_changed_authority_or_configuration_before_publish(session, tmp_path, kind):
    if kind == 'stage':
        session.world.scheduler.add_stage('authoring')
    plan = prepare_system_template(session, 'weather', stage='authoring' if kind == 'stage' else 'update')
    if kind == 'preview':
        session.step_once()
    elif kind == 'document':
        prepare_new_world(session, project=session.project).adopt(session)
    elif kind == 'project':
        session.project = ProjectManager.create(tmp_path / 'another_project')
    elif kind == 'directory':
        folder = session.project.plugins_dir
        folder.rename(session.project.root / 'original_plugins')
        folder.mkdir()
    elif kind == 'stage':
        session.world.scheduler.stages.remove('authoring')
    else:
        session.world.add_system(lambda world: None, name='weather')
    before = snapshot(session)
    with pytest.raises(ValidationError):
        plan.publish(session)
    assert not plan.path.exists() and plan.publication is None and snapshot(session) == before


def test_preparation_and_publication_reject_preview_missing_project_and_scene_transaction(session):
    plan = prepare_system_template(session, 'weather')
    with session.transaction('Scene work in progress'):
        for operation in (lambda: prepare_system_template(session, 'other'), lambda: plan.publish(session)):
            with pytest.raises(ValidationError, match='transaction'):
                operation()
    session.step_once()
    with pytest.raises(ValidationError, match='Stop / Restore'):
        prepare_system_template(session, 'weather')
    session.stop()
    session.project = None
    with pytest.raises(ValidationError, match='Open a project'):
        prepare_system_template(session, 'weather')
    assert not plan.path.exists()


@pytest.mark.parametrize('stage', ['create', 'write', 'flush', 'fsync', 'link'])
def test_publication_failure_creates_no_target_or_receipt_and_cleans_temp(session, monkeypatch, stage):
    plan = prepare_system_template(session, 'weather')
    before = snapshot(session)

    def fail(*args, **kwargs):
        raise OSError(f'{stage} deliberately failed')

    if stage == 'create':
        monkeypatch.setattr(templates.tempfile, 'NamedTemporaryFile', fail)
    elif stage in ('write', 'flush'):
        original = templates.tempfile.NamedTemporaryFile

        @contextmanager
        def temporary(**kwargs):
            with original(**kwargs) as stream:
                class Proxy:
                    name = stream.name

                    def write(self, payload):
                        return fail() if stage == 'write' else stream.write(payload)

                    def flush(self):
                        return fail() if stage == 'flush' else stream.flush()

                    def fileno(self):
                        return stream.fileno()
                yield Proxy()

        monkeypatch.setattr(templates.tempfile, 'NamedTemporaryFile', temporary)
    else:
        monkeypatch.setattr(templates.os, stage, fail)
    with pytest.raises(ValidationError, match=f'{stage} deliberately failed'):
        plan.publish(session)
    assert not plan.path.exists() and plan.publication is None and snapshot(session) == before
    assert not list(plan.path.parent.glob('.simworld-write-template-*.tmp'))


def test_exclusive_publication_never_overwrites_file_that_appears_after_last_review(session, monkeypatch):
    plan = prepare_system_template(session, 'weather')
    original = templates.os.link

    def link(source, target, **kwargs):
        plan.path.write_text('# another writer won\n')
        return original(source, target, **kwargs)

    monkeypatch.setattr(templates.os, 'link', link)
    before = snapshot(session)
    with pytest.raises(ValidationError, match='Cannot create'):
        plan.publish(session)
    assert plan.path.read_text() == '# another writer won\n' and plan.publication is None
    assert snapshot(session) == before and not list(plan.path.parent.glob('.simworld-write-template-*.tmp'))


def test_late_plugins_directory_symlink_is_rejected_and_original_temp_is_cleaned(session, tmp_path, monkeypatch):
    plan = prepare_system_template(session, 'weather')
    folder = plan.path.parent
    moved = session.project.root / 'moved_plugins'
    outside = tmp_path / 'outside_plugins'
    outside.mkdir()
    original = templates.os.fsync

    def fsync(descriptor):
        original(descriptor)
        folder.rename(moved)
        folder.symlink_to(outside, target_is_directory=True)

    monkeypatch.setattr(templates.os, 'fsync', fsync)
    before = snapshot(session)
    with pytest.raises(ValidationError, match='symbolic links'):
        plan.publish(session)
    assert not (outside / plan.path.name).exists() and not (moved / plan.path.name).exists()
    assert plan.publication is None and snapshot(session) == before
    if templates.os.unlink in templates.os.supports_dir_fd:
        assert not list(moved.glob('.simworld-write-template-*.tmp'))


def test_created_unloaded_buffer_is_editable_but_no_general_unloaded_file_grant_exists(session):
    plan = prepare_system_template(session, 'weather')
    plan.publish(session)
    store = SourceDraftStore()
    before = snapshot(session)
    draft = store.open_created(session, plan)
    assert draft.owned_path(session) == plan.path and draft.status(session).editable
    assert draft.status(session).applied_digest is None and not draft.pending
    draft.text += '# editable before first activation\n'
    assert draft.pending and plan.path.read_text() == plan.source
    draft.save(session)
    assert not draft.pending and draft.status(session).applied_digest is None
    assert store.open_created(session, plan) is draft and snapshot(session) == before
    assert plan.plugin not in session.world.modules and plan.name not in session.world._systems
    with pytest.raises(ValidationError, match='loaded project plugin'):
        store.open(session, plan.plugin)
    forged = replace(plan)
    assert forged.publication is None
    with pytest.raises(ValidationError, match='Create this reviewed'):
        SourceDraftStore().open_created(session, forged)
    with pytest.raises(ValidationError, match='published custom system'):
        store.open_created(session, plan.path)


@pytest.mark.parametrize('kind', ['contents', 'inode'])
def test_first_created_buffer_rejects_changed_publication_proof(session, kind):
    plan = prepare_system_template(session, 'weather')
    plan.publish(session)
    if kind == 'contents':
        plan.path.write_text('# externally replaced contents\n')
    else:
        another = plan.path.with_suffix('.replacement')
        another.write_text(plan.source)
        os.replace(another, plan.path)
    store = SourceDraftStore()
    with pytest.raises(ValidationError, match='changed before its first buffer'):
        store.open_created(session, plan)
    assert store.values() == () and plan.plugin not in session.world.modules


def test_created_buffer_transitions_to_same_path_live_ownership_after_explicit_activation(session):
    plan = prepare_system_template(session, 'weather', stage='late', every=2)
    plan.publish(session)
    store = SourceDraftStore()
    draft = store.open_created(session, plan)
    draft.text = draft.text.replace('    pass', "    world.resources['weather_runs'] = world.resources.get('weather_runs', 0) + 1")
    draft.save(session)
    assert plan.name not in session.world._systems and draft.status(session).applied_digest is None
    session.world.load_plugins(session.project.plugins_dir)
    assert draft.owned_path(session) == plan.path
    status = draft.status(session)
    assert status.editable and status.applied_digest == sha256(plan.path.read_bytes()).hexdigest()
    assert not status.saved_differs_from_applied and store.open(session, plan.plugin) is draft
    session.world.step()
    session.world.step()
    assert session.world.resources['weather_runs'] == 1
    session.world.step()
    assert session.world.resources['weather_runs'] == 2


def test_created_buffer_rejects_different_loaded_path_and_retains_original_identity(session, tmp_path):
    plan = prepare_system_template(session, 'weather')
    plan.publish(session)
    store = SourceDraftStore()
    draft = store.open_created(session, plan)
    draft.text += '# retained original\n'
    other = tmp_path / 'outside.py'
    other.write_text('# different plugin owner\n')
    session.world._exec_plugin_file(other, name=plan.plugin)
    status = draft.status(session)
    assert not status.editable and draft.path == plan.path and draft.pending
    for operation in (lambda: draft.owned_path(session), lambda: store.open_created(session, plan), lambda: draft.save(session)):
        with pytest.raises(ValidationError):
            operation()
    assert other.read_text() == '# different plugin owner\n' and plan.path.read_text() == plan.source


def test_created_buffer_wrong_document_and_missing_file_remain_readonly_without_retargeting(session):
    plan = prepare_system_template(session, 'weather')
    plan.publish(session)
    store = SourceDraftStore()
    draft = store.open_created(session, plan)
    draft.text += '# preserve\n'
    session.document_id = 'replacement-document'
    assert not draft.status(session).editable and 'earlier document' in draft.status(session).reason
    with pytest.raises(ValidationError, match='earlier document'):
        draft.owned_path(session)
    assert draft.pending and draft.path == plan.path
    session.document_id = plan.document_id
    plan.path.unlink()
    with pytest.raises(ValidationError):
        draft.owned_path(session)
    with pytest.raises(ValidationError):
        draft.save(session)
    assert not plan.path.exists() and draft.pending
