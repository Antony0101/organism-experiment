"""Detached source buffers retain ownership and distinguish disk from live code."""
from copy import deepcopy
from contextlib import contextmanager
from dataclasses import FrozenInstanceError
from hashlib import sha256
import os
from pathlib import Path
import sys
import stat

import pytest

from simworld import PluginError, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.documents import prepare_new_world
from simworld.editor.errors import ValidationError
from simworld.editor.project import ProjectManager
from simworld.editor.source_drafts import SourceDraftStore, owned_plugin_path
from simworld.editor import source_drafts as source_module
from simworld.modules.base import ModuleState
from simworld.registry import COMPONENTS


SOURCE = '''from simworld import system
from simworld.plugin import current_world
current_world().resources['source_loads'] = current_world().resources.get('source_loads', 0) + 1

@system(name='source_probe')
def source_probe(world):
    world.resources['source_runs'] = world.resources.get('source_runs', 0) + 1
'''


def digest(payload):
    return sha256(payload).hexdigest()


@pytest.fixture
def source_session(tmp_path):
    session = EditorSession(World(seed=37))
    session.project = ProjectManager.create(tmp_path / 'project')
    path = session.project.plugins_dir / 'actual_filename.py'
    path.write_text(SOURCE, encoding='utf-8')
    session.world._exec_plugin_file(path, name='plugin:source_alias')
    session.project.note_plugins_loaded(session.world)
    return session, path


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), session.history.token,
            session.dirty, session._reload_serial,
            [(name, id(state), deepcopy(state.options), state.applied_source_digest)
             for name, state in session.world.modules.items()],
            list(COMPONENTS.items()), tuple(sys.modules))


def test_loaded_digest_is_exact_bytes_and_not_serialized_options(tmp_path):
    path = tmp_path / 'line_endings.py'
    payload = SOURCE.replace('\n', '\r\n').encode('utf-8')
    path.write_bytes(payload)
    world = World()
    world.load_plugins(tmp_path)
    state = world.modules['plugin:line_endings']
    assert state.applied_source_digest == digest(payload)
    assert state.options == {'file': str(path)}
    assert world.to_dict()['modules'] == [{'name': state.name, 'options': state.options, 'enabled': True}]
    assert world.describe_data()['modules'][-1]['applied_source_digest'] == digest(payload)
    assert ModuleState('builtin', {}).applied_source_digest is None
    world.step()
    assert world.resources['source_loads'] == world.resources['source_runs'] == 1


def test_applied_digest_is_read_version_even_when_setup_rewrites_its_own_file(tmp_path):
    path = tmp_path / 'self_edit.py'
    payload = ("from pathlib import Path\n"
               "def setup(world):\n"
               "    Path(__file__).write_bytes(b'# changed during setup\\n')\n").encode('utf-8')
    path.write_bytes(payload)
    world = World()
    world.load_plugins(tmp_path)
    assert path.read_bytes() != payload
    assert world.modules['plugin:self_edit'].applied_source_digest == digest(payload)


@pytest.mark.parametrize('source', ['not valid Python !', 'def setup(world):\n    raise ValueError("stop")\n'])
def test_failed_reload_restores_old_applied_identity_and_successful_reload_updates_it(source_session, source):
    session, path = source_session
    old = session.world.modules['plugin:source_alias']
    original = old.applied_source_digest
    path.write_text(source, encoding='utf-8')
    with pytest.raises(PluginError):
        session.world.reload_plugin('source_alias')
    assert session.world.modules['plugin:source_alias'] is old and old.applied_source_digest == original
    replacement = SOURCE.replace("get('source_runs', 0) + 1", "get('source_runs', 0) + 7")
    path.write_text(replacement, encoding='utf-8')
    session.world.reload_plugin('source_alias')
    assert session.world.modules['plugin:source_alias'].applied_source_digest == digest(path.read_bytes()) != original
    session.world.step()
    assert session.world.resources['source_runs'] == 7


def test_reload_digest_is_not_published_during_component_migration_and_failed_migration_restores_old_state(tmp_path, clean_components):
    path = tmp_path / 'migration_digest.py'
    initial = 'from simworld import component\n@component\nclass MigrationDigest:\n    value: int = 1\n'
    path.write_text(initial)
    world = World()
    world.load_plugins(tmp_path)
    old_state = world.modules['plugin:migration_digest']
    old_digest = old_state.applied_source_digest
    old_cls = COMPONENTS.get('MigrationDigest').cls
    entity = world.spawn(old_cls(7))
    old_instance = world.get(entity, 'MigrationDigest')
    replacement = '''from simworld import component
from simworld.plugin import current_world
owner = current_world()
@component
class MigrationDigest:
    value: int = 1
    extra: int = 9
    def __post_init__(self):
        digest = owner.modules['plugin:migration_digest'].applied_source_digest
        owner.resources.setdefault('migration_digest_observations', []).append(digest)
        if owner.resources.get('reject_migration'):
            raise ValueError('migration deliberately rejected')
'''
    path.write_text(replacement)
    world.resources['reject_migration'] = True
    with pytest.raises(PluginError, match='migration deliberately rejected'):
        world.reload_plugin('migration_digest')
    assert world.resources['migration_digest_observations'] == [None]
    assert world.modules['plugin:migration_digest'] is old_state and old_state.applied_source_digest == old_digest
    assert COMPONENTS.get('MigrationDigest').cls is old_cls and world.get(entity, 'MigrationDigest') is old_instance
    world.resources['reject_migration'] = False
    world.reload_plugin('migration_digest')
    assert world.resources['migration_digest_observations'] == [None, None]
    assert world.modules['plugin:migration_digest'].applied_source_digest == digest(replacement.encode()) != old_digest
    assert world.get(entity, 'MigrationDigest').value == 7 and world.get(entity, 'MigrationDigest').extra == 9


def test_open_and_typing_are_detached_without_compiling_executing_or_changing_dirty_history(source_session):
    session, path = source_session
    session.create_entity()
    session.undo()
    before, payload = snapshot(session), path.read_bytes()
    store = SourceDraftStore()
    assert owned_plugin_path(session, 'source_alias') == path and store.values() == ()
    draft = store.open(session, 'source_alias')
    draft.text = 'not valid Python !\nraise AssertionError("must not execute")\n'
    status = draft.status(session)
    assert status.editable and status.pending and draft.pending
    assert status.disk_digest == status.base_digest == status.applied_digest == digest(payload)
    assert status.draft_digest == digest(draft.text.encode('utf-8'))
    assert not status.disk_changed and not status.saved_differs_from_applied
    assert path.read_bytes() == payload and snapshot(session) == before
    assert session.history.can_redo and session.world.resources['source_loads'] == 1
    assert 'source_runs' not in session.world.resources


def test_store_reuses_buffers_for_selection_switching_and_discards_only_named_buffer(source_session):
    session, first = source_session
    second = session.project.plugins_dir / 'second.py'
    second.write_text('# second file\n')
    session.world._exec_plugin_file(second)
    store = SourceDraftStore()
    draft = store.open(session, 'source_alias')
    draft.text += '# retained\n'
    another = store.open(session, 'plugin:second')
    assert store.open(session, 'plugin:source_alias') is draft and draft.pending
    assert store.values() == (draft, another) and store.get(draft.key) is draft
    assert store.get(('missing',), 'fallback') == 'fallback'
    assert store.discard(another.key) is another and store.discard(another.key) is None
    assert store.values() == (draft,) and second.read_text() == '# second file\n'
    assert first.read_text() == SOURCE


def test_crlf_buffer_normalization_keeps_exact_clean_digest_and_baseline(source_session):
    session, path = source_session
    payload = SOURCE.replace('\n', '\r\n').encode('utf-8')
    path.write_bytes(payload)
    session.world.reload_plugin('source_alias')
    draft = SourceDraftStore().open(session, 'source_alias')
    assert draft.text == SOURCE and draft.base_text == SOURCE and draft.base_bytes == payload
    draft.text = SOURCE
    status = draft.status(session)
    assert not draft.pending and status.draft_digest == status.base_digest == status.disk_digest == status.applied_digest
    assert status.draft_digest == digest(payload) != digest(SOURCE.encode('utf-8'))
    assert not status.saved_differs_from_applied and path.read_bytes() == payload


def test_external_same_size_same_mtime_change_is_detected_without_overwriting_or_rebasing(source_session):
    session, path = source_session
    store = SourceDraftStore()
    draft = store.open(session, 'source_alias')
    draft.text += '# keep my text\n'
    before = snapshot(session)
    stamp = path.stat()
    changed = SOURCE.replace("get('source_runs', 0) + 1", "get('source_runs', 0) + 9")
    assert len(changed) == len(SOURCE)
    path.write_text(changed)
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert session.project.changed_plugins(session.world) == []
    status = draft.status(session)
    assert status.disk_changed and status.saved_differs_from_applied
    assert status.disk_text == changed and status.disk_digest == digest(changed.encode())
    assert status.base_digest == status.applied_digest == digest(SOURCE.encode())
    assert draft.text == SOURCE + '# keep my text\n' and draft.base_text == SOURCE
    assert store.open(session, 'source_alias') is draft and snapshot(session) == before


def test_applied_and_disk_difference_is_detected_even_when_buffer_opens_after_external_edit(source_session):
    session, path = source_session
    replacement = SOURCE + '# saved externally, not reloaded\n'
    path.write_text(replacement)
    draft = SourceDraftStore().open(session, 'source_alias')
    status = draft.status(session)
    assert not draft.pending and not status.disk_changed and status.saved_differs_from_applied
    assert status.draft_digest == status.base_digest == status.disk_digest == digest(replacement.encode())
    assert status.applied_digest == digest(SOURCE.encode())


def test_current_buffer_follows_new_applied_digest_only_after_successful_reload(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    changed = SOURCE + '# changed\n'
    path.write_text(changed)
    session.world.reload_plugin('source_alias')
    status = draft.status(session)
    assert status.applied_digest == status.disk_digest == digest(changed.encode())
    assert status.disk_changed and not status.saved_differs_from_applied
    assert draft.base_text == draft.text == SOURCE and not draft.pending
    path.write_text('invalid !')
    with pytest.raises(PluginError):
        session.world.reload_plugin('source_alias')
    assert draft.status(session).applied_digest == digest(changed.encode())


def test_document_replacement_retains_old_readonly_buffer_without_retargeting_same_project_file(source_session):
    session, path = source_session
    store = SourceDraftStore()
    draft = store.open(session, 'source_alias')
    original_key = draft.key
    draft.text += '# earlier document\n'
    prepare_new_world(session, project=session.project).adopt(session)
    old_status = draft.status(session)
    assert not old_status.editable and 'earlier document' in old_status.reason
    assert draft.pending and draft.key == original_key and draft.path == path
    # The project loader discovers the actual filename in the replacement world;
    # the old alias remains part of the old buffer's immutable ownership.
    current = store.open(session, 'actual_filename')
    assert current is not draft and current.key != draft.key
    assert current.text == SOURCE and store.values() == (draft, current)
    assert store.discard(draft.key) is draft and store.values() == (current,)


def test_preview_makes_retained_buffer_readonly_and_blocks_new_editable_open(source_session):
    session, path = source_session
    store = SourceDraftStore()
    draft = store.open(session, 'source_alias')
    draft.text += '# retained in preview\n'
    session.step_once()
    status = draft.status(session)
    assert not status.editable and 'Stop / Restore' in status.reason and draft.pending
    assert store.open(session, 'source_alias') is draft
    with pytest.raises(ValidationError, match='Stop / Restore'):
        SourceDraftStore().open(session, 'source_alias')
    session.stop()
    assert draft.status(session).editable and draft.pending and path.read_text() == SOURCE


@pytest.mark.parametrize('kind', ['no_project', 'builtin', 'unknown', 'missing_metadata', 'outside', 'project_root', 'nested', 'not_python'])
def test_edit_authority_rejects_package_external_and_non_direct_plugin_paths(source_session, tmp_path, kind):
    session, path = source_session
    name = 'source_alias'
    if kind == 'no_project':
        session.project = None
    elif kind == 'builtin':
        name = 'core'
    elif kind == 'unknown':
        name = 'unknown'
    elif kind == 'missing_metadata':
        session.world.modules['plugin:source_alias'].options.clear()
    else:
        target = {'outside': tmp_path / 'outside.py',
                  'project_root': session.project.root / 'source.py',
                  'nested': session.project.plugins_dir / 'nested' / 'source.py',
                  'not_python': session.project.plugins_dir / 'source.txt'}[kind]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(SOURCE)
        session.world.modules['plugin:source_alias'].options['file'] = str(target)
    before = snapshot(session)
    store = SourceDraftStore()
    with pytest.raises(ValidationError):
        owned_plugin_path(session, name)
    with pytest.raises(ValidationError):
        store.open(session, name)
    assert store.values() == () and snapshot(session) == before and path.read_text() == SOURCE


@pytest.mark.parametrize('kind', ['file_inside', 'file_outside', 'plugins_inside', 'plugins_outside', 'project'])
def test_symlink_file_or_directory_replacement_cannot_create_write_authority(source_session, tmp_path, kind):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# preserved\n'
    if kind.startswith('file'):
        target = (session.project.plugins_dir / 'real.py' if kind == 'file_inside' else tmp_path / 'outside.py')
        path.rename(target)
        path.symlink_to(target)
    elif kind.startswith('plugins'):
        folder = session.project.plugins_dir
        target = session.project.root / 'real_plugins' if kind == 'plugins_inside' else tmp_path / 'outside_plugins'
        folder.rename(target)
        folder.symlink_to(target, target_is_directory=True)
    else:
        folder = session.project.root
        target = tmp_path / 'moved_project'
        folder.rename(target)
        folder.symlink_to(target, target_is_directory=True)
    with pytest.raises(ValidationError):
        owned_plugin_path(session, 'source_alias')
    status = draft.status(session)
    assert not status.editable and status.disk_error and status.disk_digest is None
    assert draft.text == SOURCE + '# preserved\n' and draft.pending


def test_metadata_retarget_retains_original_path_and_buffer_readonly(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    second = session.project.plugins_dir / 'new_authority.py'
    second.write_text('# new authority\n')
    session.world.modules['plugin:source_alias'].options['file'] = str(second)
    status = draft.status(session)
    assert not status.editable and 'source path changed' in status.reason
    assert draft.path == path and draft.text == SOURCE and status.disk_text == SOURCE


def test_missing_source_keeps_buffer_and_reports_content_and_authority_failure(source_session):
    session, path = source_session
    store = SourceDraftStore()
    draft = store.open(session, 'source_alias')
    draft.text += '# keep this\n'
    path.unlink()
    status = draft.status(session)
    assert not status.editable and status.disk_changed and status.disk_digest is None and status.disk_error
    assert draft.pending and store.get(draft.key) is draft and draft.text.endswith('# keep this\n')
    assert not path.exists()


def test_invalid_utf8_external_change_is_reported_without_replacing_existing_buffer(source_session):
    session, path = source_session
    store = SourceDraftStore()
    draft = store.open(session, 'source_alias')
    path.write_bytes(b'\xff\xfeinvalid source')
    status = draft.status(session)
    assert status.editable and status.disk_changed and status.disk_digest == digest(path.read_bytes())
    assert status.disk_text is None and 'UTF-8' in status.disk_error
    assert draft.text == SOURCE and not draft.pending
    with pytest.raises(ValidationError, match='UTF-8'):
        SourceDraftStore().open(session, 'source_alias')


def test_status_is_immutable_and_inspection_keeps_baselines_and_world_unchanged(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    before = snapshot(session)
    status = draft.status(session)
    with pytest.raises(FrozenInstanceError):
        status.editable = False
    with pytest.raises(TypeError, match='text'):
        draft.text = {'not': 'source'}
    for attribute, value in [('document_id', 'another'), ('project_root', path.parent),
                             ('plugin', 'plugin:another'), ('path', path.with_name('another.py')),
                             ('key', ('another',))]:
        with pytest.raises(AttributeError):
            setattr(draft, attribute, value)
    assert draft.text == SOURCE and path.read_text() == SOURCE and snapshot(session) == before


def test_syntax_check_and_save_do_not_execute_imports_or_activate_saved_python(source_session):
    session, path = source_session
    session.create_entity()
    draft = SourceDraftStore().open(session, 'source_alias')
    old_function = session.world._systems['source_probe'].fn
    draft.text = 'import module_that_does_not_exist_for_source_probe\nraise AssertionError("must never execute")\n'
    before = snapshot(session)
    assert draft.check_syntax() is True
    assert draft.save(session) == path
    assert path.read_text() == draft.text and not draft.pending
    assert snapshot(session) == before and session.dirty
    assert session.world._systems['source_probe'].fn is old_function
    status = draft.status(session)
    assert status.saved_differs_from_applied and not status.disk_changed
    assert status.disk_digest == status.draft_digest == status.base_digest != status.applied_digest
    session.world.step()
    assert session.world.resources['source_runs'] == 1


@pytest.mark.parametrize('source', ['def invalid(:\n', '# heading\nvalue =\n', 'value = "\x00"\n'])
def test_syntax_failure_reports_source_location_and_keeps_file_buffer_history_and_base(source_session, source):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    baseline = draft.base_bytes
    draft.text = source
    before = snapshot(session)
    for operation in (draft.check_syntax, lambda: draft.save(session)):
        with pytest.raises(ValidationError, match='SyntaxError:') as error:
            operation()
        assert str(path) + ':' in str(error.value)
        assert isinstance(error.value.__cause__, SyntaxError)
        assert draft.text == source and draft.pending and draft.base_bytes == baseline
        assert path.read_bytes() == baseline and snapshot(session) == before


def test_invalid_unicode_draft_is_retained_and_cannot_be_saved(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# invalid surrogate \ud800\n'
    assert draft.status(session).draft_digest is None
    for operation in (draft.check_syntax, lambda: draft.save(session)):
        with pytest.raises(ValidationError, match='UTF-8'):
            operation()
    assert draft.pending and '\ud800' in draft.text and path.read_text() == SOURCE


def test_valid_unicode_source_is_saved_as_utf8_without_running_its_code(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text = '# café 日本語 🐢\nresult = "こんにちは"\nraise RuntimeError("not activated")\n'
    before = snapshot(session)
    draft.save(session)
    assert path.read_bytes() == draft.text.encode('utf-8') and not draft.pending
    assert draft.status(session).saved_differs_from_applied and snapshot(session) == before


def test_save_is_one_atomic_same_directory_replacement_with_existing_file_mode(source_session, monkeypatch):
    session, path = source_session
    path.chmod(0o640)
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# changed source\n'
    real_replace = source_module.os.replace
    replacements = []

    def replace(source, target):
        source = Path(source)
        replacements.append((source.parent, Path(target), source.read_bytes(), stat.S_IMODE(source.stat().st_mode)))
        return real_replace(source, target)

    monkeypatch.setattr(source_module.os, 'replace', replace)
    before = snapshot(session)
    draft.save(session)
    assert replacements == [(path.parent, path, draft.text.encode(), 0o640)]
    assert stat.S_IMODE(path.stat().st_mode) == 0o640 and path.read_text() == draft.text
    assert not list(path.parent.glob('.simworld-write-source-*.tmp'))
    assert not draft.pending and snapshot(session) == before


def test_unchanged_crlf_save_does_not_create_temp_or_replace_original_bytes(source_session, monkeypatch):
    session, path = source_session
    payload = SOURCE.replace('\n', '\r\n').encode()
    path.write_bytes(payload)
    session.world.reload_plugin('source_alias')
    draft = SourceDraftStore().open(session, 'source_alias')
    before_stat = path.stat()

    def unexpected(*args, **kwargs):
        raise AssertionError('An unchanged save must perform no replacement or temporary-file write.')

    monkeypatch.setattr(source_module.tempfile, 'NamedTemporaryFile', unexpected)
    monkeypatch.setattr(source_module.os, 'replace', unexpected)
    assert draft.save(session) == path
    after_stat = path.stat()
    assert path.read_bytes() == payload and after_stat.st_ino == before_stat.st_ino
    assert after_stat.st_mtime_ns == before_stat.st_mtime_ns and not draft.pending
    assert draft.status(session).draft_digest == digest(payload)


@pytest.mark.parametrize('stage', ['create', 'write', 'flush', 'chmod', 'fsync', 'replace'])
def test_precommit_file_failures_preserve_previous_file_and_editable_buffer_and_cleanup(source_session, monkeypatch, stage):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# must remain editable\n'
    text, baseline, before = draft.text, draft.base_bytes, snapshot(session)

    def fail(*args, **kwargs):
        raise OSError(f'{stage} deliberately failed')

    if stage == 'create':
        monkeypatch.setattr(source_module.tempfile, 'NamedTemporaryFile', fail)
    elif stage in ('write', 'flush'):
        original = source_module.tempfile.NamedTemporaryFile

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

        monkeypatch.setattr(source_module.tempfile, 'NamedTemporaryFile', temporary)
    else:
        monkeypatch.setattr(source_module.os, stage, fail)
    with pytest.raises(ValidationError, match=f'{stage} deliberately failed'):
        draft.save(session)
    assert path.read_bytes() == baseline and draft.base_bytes == baseline
    assert draft.text == text and draft.pending and draft.status(session).editable
    assert snapshot(session) == before and not list(path.parent.glob('.simworld-write-source-*.tmp'))


def test_external_file_overwrite_requires_exact_reviewed_content_and_does_not_reload(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# my changes\n'
    external = SOURCE + '# external changes\n'
    path.write_text(external)
    before = snapshot(session)
    reviewed = draft.status(session)
    for token in (None, draft.base_digest, 'not the reviewed content'):
        with pytest.raises(ValidationError, match='Review|review'):
            draft.save(session, overwrite_expected_digest=token)
        assert path.read_text() == external and draft.pending and draft.base_text == SOURCE
    draft.save(session, overwrite_expected_digest=reviewed.disk_digest)
    assert path.read_text() == SOURCE + '# my changes\n' and not draft.pending
    assert draft.status(session).saved_differs_from_applied and snapshot(session) == before


def test_external_review_token_is_rejected_if_file_changes_before_save(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# mine\n'
    path.write_text(SOURCE + '# first external\n')
    reviewed = draft.status(session)
    newer = SOURCE + '# newer external\n'
    path.write_text(newer)
    with pytest.raises(ValidationError, match='reviewed disk source changed'):
        draft.save(session, overwrite_expected_digest=reviewed.disk_digest)
    assert path.read_text() == newer and draft.pending and draft.base_text == SOURCE


def test_disk_change_while_temp_is_prepared_rejects_commit_and_cleans_temp(source_session, monkeypatch):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# mine\n'
    external = SOURCE + '# appeared during write\n'
    original = source_module.os.fsync

    def fsync(descriptor):
        original(descriptor)
        path.write_text(external)

    monkeypatch.setattr(source_module.os, 'fsync', fsync)
    with pytest.raises(ValidationError, match='changed while preparing'):
        draft.save(session)
    assert path.read_text() == external and draft.pending and draft.base_text == SOURCE
    assert not list(path.parent.glob('.simworld-write-source-*.tmp'))


def test_same_bytes_already_on_disk_save_marks_only_matching_buffer_snapshot_clean(source_session, monkeypatch):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# same result from external writer\n'
    path.write_text(draft.text)
    reviewed = draft.status(session)

    def unexpected(*args, **kwargs):
        raise AssertionError('Matching disk bytes do not need replacement.')

    monkeypatch.setattr(source_module.os, 'replace', unexpected)
    draft.save(session, overwrite_expected_digest=reviewed.disk_digest)
    assert not draft.pending and draft.base_digest == reviewed.disk_digest
    assert draft.base_bytes == path.read_bytes()


def test_reentrant_buffer_edit_during_replace_stays_pending_above_written_snapshot(source_session, monkeypatch):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# snapshot being saved\n'
    saved = draft.text
    original = source_module.os.replace

    def replace(source, target):
        draft.text += '# newer edit\n'
        return original(source, target)

    monkeypatch.setattr(source_module.os, 'replace', replace)
    draft.save(session)
    assert path.read_text() == saved and draft.base_text == saved
    assert draft.text == saved + '# newer edit\n' and draft.pending
    assert draft.status(session).base_digest == digest(saved.encode())


@pytest.mark.parametrize('kind', ['preview', 'old_document', 'missing', 'symlink', 'retarget'])
def test_save_revalidates_original_bound_authority_without_writing_a_different_file(source_session, tmp_path, kind):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# cannot save now\n'
    outside = tmp_path / 'unrelated.py'
    outside.write_text('# unrelated\n')
    if kind == 'preview':
        session.step_once()
    elif kind == 'old_document':
        prepare_new_world(session, project=session.project).adopt(session)
    elif kind == 'missing':
        path.unlink()
    elif kind == 'symlink':
        path.unlink()
        path.symlink_to(outside)
    else:
        session.world.modules['plugin:source_alias'].options['file'] = str(outside)
    before = snapshot(session)
    with pytest.raises(ValidationError):
        draft.save(session, overwrite_expected_digest=digest(outside.read_bytes()))
    assert draft.pending and draft.base_text == SOURCE and outside.read_text() == '# unrelated\n'
    assert snapshot(session) == before
    if kind == 'missing':
        assert not path.exists()
    elif kind != 'symlink':
        assert path.read_text() == SOURCE


@pytest.mark.parametrize('kind', ['symlink', 'retarget', 'missing'])
def test_ownership_change_during_temp_write_rejects_commit_and_retains_buffer(source_session, tmp_path, monkeypatch, kind):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# never committed\n'
    outside = tmp_path / 'outside.py'
    outside.write_text('# untouched outside\n')
    original = source_module.os.fsync

    def fsync(descriptor):
        original(descriptor)
        if kind == 'retarget':
            session.world.modules['plugin:source_alias'].options['file'] = str(outside)
        else:
            path.unlink()
            if kind == 'symlink':
                path.symlink_to(outside)

    monkeypatch.setattr(source_module.os, 'fsync', fsync)
    with pytest.raises(ValidationError):
        draft.save(session)
    assert draft.pending and draft.base_text == SOURCE and outside.read_text() == '# untouched outside\n'
    assert not list(path.parent.glob('.simworld-write-source-*.tmp'))
    if kind == 'retarget':
        assert path.read_text() == SOURCE
    elif kind == 'symlink':
        assert path.is_symlink()
    else:
        assert not path.exists()


def test_plugins_directory_symlink_race_is_rejected_and_original_temp_is_cleaned(source_session, tmp_path, monkeypatch):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# never written outside project\n'
    folder = path.parent
    moved = session.project.root / 'moved_plugins'
    outside = tmp_path / 'outside_plugins'
    outside.mkdir()
    unrelated = outside / path.name
    unrelated.write_text('# outside remains unchanged\n')
    original = source_module.os.fsync

    def fsync(descriptor):
        original(descriptor)
        folder.rename(moved)
        folder.symlink_to(outside, target_is_directory=True)

    monkeypatch.setattr(source_module.os, 'fsync', fsync)
    with pytest.raises(ValidationError):
        draft.save(session)
    assert unrelated.read_text() == '# outside remains unchanged\n'
    assert (moved / path.name).read_text() == SOURCE
    assert draft.pending and draft.base_text == SOURCE
    if source_module.os.unlink in source_module.os.supports_dir_fd:
        assert not list(moved.glob('.simworld-write-source-*.tmp'))
    assert not list(outside.glob('.simworld-write-source-*.tmp'))


def test_explicit_reload_disk_requires_review_and_discards_only_that_buffer_without_execution(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# local unsaved\n'
    external = 'raise AssertionError("disk reload is not Python reload")\n'
    path.write_text(external)
    reviewed = draft.status(session)
    before = snapshot(session)
    for token in (None, draft.base_digest):
        with pytest.raises(ValidationError, match='review'):
            draft.reload_disk(expected_review_digest=token)
        assert draft.pending and draft.base_text == SOURCE
    assert draft.reload_disk(expected_review_digest=reviewed.disk_digest) == external
    assert draft.text == draft.base_text == external and not draft.pending
    assert draft.status(session).saved_differs_from_applied and snapshot(session) == before
    assert path.read_text() == external


def test_reload_disk_rejects_stale_review_and_invalid_or_missing_file_without_discarding_text(source_session):
    session, path = source_session
    draft = SourceDraftStore().open(session, 'source_alias')
    draft.text += '# precious draft\n'
    text, base = draft.text, draft.base_bytes
    reviewed = draft.status(session)
    path.write_text(SOURCE + '# newer\n')
    with pytest.raises(ValidationError, match='changed'):
        draft.reload_disk(expected_review_digest=reviewed.disk_digest)
    path.write_bytes(b'\xff')
    reviewed = draft.status(session)
    with pytest.raises(ValidationError, match='UTF-8'):
        draft.reload_disk(expected_review_digest=reviewed.disk_digest)
    path.unlink()
    with pytest.raises(ValidationError):
        draft.reload_disk(expected_review_digest=digest(b'\xff'))
    assert draft.text == text and draft.base_bytes == base and draft.pending and not path.exists()
