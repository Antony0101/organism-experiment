"""Versioned edit-recovery descriptions; no GUI or plugin execution on capture."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4
import re
import os
import shutil
from zipfile import BadZipFile
import zlib
from time import monotonic
from copy import deepcopy

import numpy as np

from ..registry import COMPONENTS
from ..serialization import _RESERVED
from .errors import SceneError
from .scenes import _scene_payload, SCENE_FORMAT, SCENE_VERSION
from .save_transaction import locked, _write, _replace, _fsync_dir

FORMAT = 'simworld-edit-recovery'
VERSION = 1


def _json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2) + '\n').encode('utf-8')


def _plain_json(value, active=None):
    if value is None or type(value) in (str, bool, int, float):
        return True
    active = set() if active is None else active
    if id(value) in active:
        return False
    active.add(id(value))
    try:
        if type(value) is list:
            return all(_plain_json(v, active) for v in value)
        if type(value) is dict:
            return all(type(k) is str and _plain_json(v, active) for k, v in value.items())
        return False
    finally:
        active.remove(id(value))


@dataclass(frozen=True)
class RecoveryCapture:
    """Detached data-only bundle, ready for durable storage without a world."""
    manifest: dict
    members: dict[str, bytes]


@dataclass(frozen=True)
class RecoveryEntry:
    document_id: str
    bundle_id: str = ''
    scene_name: str = '(incomplete recovery)'
    captured_at: str = ''
    source_path: str | None = None
    project_root: str | None = None
    status: str = 'invalid'
    diagnostics: tuple[str, ...] = ()


def validate_capture(capture):
    """Validate the version and complete member hashes without loading any code."""
    m = capture.manifest
    try:
        if m['format'] != FORMAT or type(m['version']) is not int or m['version'] != VERSION:
            raise ValueError('unsupported recovery version')
        if any(not isinstance(m[key], str) or not re.fullmatch('[0-9a-f]{32}', m[key])
               for key in ('document_id', 'bundle_id')):
            raise ValueError('invalid recovery identity')
        datetime.fromisoformat(m['captured_at'])
        if (not isinstance(m['scene_name'], str) or not isinstance(m['coverage'], dict)
                or any(m[key] is not None and not isinstance(m[key], str) for key in ('source_path', 'project_root'))):
            raise ValueError('invalid recovery display metadata')
        if set(capture.members) != {'scene.scene.json', 'layers.npz'} or set(m['members']) != set(capture.members):
            raise ValueError('unexpected recovery members')
        for name, payload in capture.members.items():
            spec = m['members'][name]
            if (type(payload) is not bytes or type(spec['bytes']) is not int or spec['bytes'] != len(payload)
                    or spec['sha256'] != sha256(payload).hexdigest()):
                raise ValueError('recovery member checksum mismatch')
        scene = json.loads(capture.members['scene.scene.json'])
        if scene['format'] != SCENE_FORMAT or scene['scene_version'] != SCENE_VERSION:
            raise ValueError('unsupported recovered scene')
        with np.load(BytesIO(capture.members['layers.npz']), allow_pickle=False) as archive:
            specs = m['arrays']
            if len({item['key'] for item in specs}) != len(specs) or set(archive.files) != {item['key'] for item in specs}:
                raise ValueError('recovery archive member mismatch')
            for item in specs:
                array = archive[item['key']]
                if list(array.shape) != item['shape'] or array.dtype.str != item['dtype']:
                    raise ValueError('recovery array shape/dtype mismatch')
            references = [layer['array'] for layer in scene['world']['layers']]
            if any(ref.get('sidecar') != 'layers.npz' or ref.get('key') not in archive.files for ref in references):
                raise ValueError('recovery scene/sidecar mismatch')
        _json_bytes(m)
    except (KeyError, TypeError, ValueError, OSError, EOFError, AttributeError, BadZipFile, zlib.error) as exc:
        raise SceneError(f'Invalid recovery bundle: {exc}') from exc
    return capture


def capture_recovery(session):
    """Describe authored Edit data and limitations without changing save/history.

    Runtime policy state, executable Python and unsupported resources are not
    promised recoverable. Current plugin disk hashes do not certify loaded code.
    """
    session._require_edit('capture edit recovery')
    session.history._outside_transaction()
    if session._pointer_active or session._stroke is not None or session.viewport._drag is not None:
        raise SceneError('Finish the active authoring gesture before recovery capture.')
    metadata = session.editor_meta()
    metadata['plugin_dirs'] = [str(Path(p).resolve()) for p in session.world.plugin_dirs]
    data, arrays = _scene_payload(session.world, Path('scene.scene.json'), session.schemas,
                                  session.scene_name, metadata, 'sidecar', sidecar=Path('layers.npz'))
    stream = BytesIO()
    np.savez_compressed(stream, **arrays)
    members = {'scene.scene.json': _json_bytes(data), 'layers.npz': stream.getvalue()}
    omitted, normalized = [], []
    for name, value in session.world.resources.items():
        if name in _RESERVED:
            continue
        if name not in data['world']['resources']:
            omitted.append(name)
        elif not _plain_json(value):
            normalized.append(name)
    excluded = sorted({f'{name}.{field.name}' for name, store in session.world._stores.items() if store
                       for field in COMPONENTS.get(name).fields if not field.serialize})
    prerequisites = []
    for name in session.world.plugin_names():
        path = Path(session.world.modules[name].options['file']).resolve()
        try:
            digest, status = sha256(path.read_bytes()).hexdigest(), 'available'
        except OSError:
            digest, status = None, 'missing_or_unreadable'
        prerequisites.append({'module': name, 'path': str(path), 'sha256': digest,
                              'status': status, 'hash_basis': 'current_disk_not_loaded_code'})
    manifest = {
        'format': FORMAT, 'version': VERSION, 'document_id': session.document_id,
        'bundle_id': uuid4().hex, 'captured_at': datetime.now(timezone.utc).isoformat(),
        'scene_name': session.scene_name,
        'source_path': str(session.scene_path) if session.scene_path else None,
        'project_root': str(session.project.root) if session.project else None,
        'manual_layers_mode': session.layers_mode,
        'scene_format': SCENE_FORMAT, 'scene_version': SCENE_VERSION,
        'world_format': data['world']['format'], 'world_version': data['world']['version'],
        'members': {name: {'bytes': len(payload), 'sha256': sha256(payload).hexdigest()}
                    for name, payload in members.items()},
        'arrays': [{'key': key, 'shape': list(array.shape), 'dtype': array.dtype.str}
                   for key, array in arrays.items()],
        'schemas': [{'name': schema['name'], 'version': schema['format_version'],
                     'sha256': sha256(_json_bytes(schema)).hexdigest()} for schema in data['schemas']],
        'plugin_prerequisites': prerequisites, 'plugin_dirs': metadata['plugin_dirs'],
        'coverage': {
            'omitted_resources': sorted(omitted), 'json_normalized_resources': sorted(normalized),
            'nonserialized_fields': excluded,
            'limits': ['Runtime policy state is not persisted.',
                       'Python definitions and external plugin files are prerequisites, not bundled code.',
                       'Undo history, drafts, runtime queues and external side effects are not persisted.',
                       'Custom systems registered only in memory need their defining code registered again.']},
    }
    return validate_capture(RecoveryCapture(manifest, members))


def recovery_checkpoint(event, path):
    """Fault-injection boundary for recovery bundle publication."""


def _identity(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{32}', value):
        raise SceneError('Invalid recovery identity.')
    return value


class RecoveryStore:
    """Immutable generations with one atomic, hash-checked current pointer.

    This is storage, not startup discovery or user-approved document restoration.
    Incomplete/orphan generations are ignored, retained for later retention work.
    """
    def __init__(self, root):
        self.root = Path(root).resolve()

    def _document(self, identity):
        folder = self.root / _identity(identity)
        if folder.is_symlink() or (folder / 'bundles').is_symlink():
            raise SceneError('Recovery directories cannot be symbolic links.')
        return folder

    def discover(self):
        """List valid and incomplete owned documents without executing plugins."""
        if not self.root.exists():
            return []
        entries = []
        for path in sorted(self.root.iterdir()):
            if not re.fullmatch('[0-9a-f]{32}', path.name):
                continue
            try:
                capture = self.current(path.name)
                if capture is None:
                    entries.append(RecoveryEntry(path.name, status='incomplete',
                                                  diagnostics=('No complete current recovery generation.',)))
                    continue
                m, coverage = capture.manifest, capture.manifest['coverage']
                marker = path / 'dismissed.json'
                if marker.is_file() and not marker.is_symlink():
                    try:
                        if json.loads(marker.read_bytes()).get('bundle_id') == m['bundle_id']:
                            continue
                    except (OSError, ValueError, AttributeError):
                        pass
                diagnostics = list(coverage.get('limits', []))
                for key in ('omitted_resources', 'json_normalized_resources', 'nonserialized_fields'):
                    if coverage.get(key):
                        diagnostics.append(key.replace('_', ' ') + ': ' + ', '.join(coverage[key]))
                for prerequisite in m.get('plugin_prerequisites', []):
                    diagnostics.append('Code prerequisite (' + prerequisite.get('status', '?') + '): ' +
                                       prerequisite.get('path', '?'))
                entries.append(RecoveryEntry(path.name, m['bundle_id'], m['scene_name'], m['captured_at'],
                                             m['source_path'], m['project_root'], 'valid', tuple(diagnostics)))
            except (SceneError, OSError, ValueError, TypeError) as error:
                entries.append(RecoveryEntry(path.name, diagnostics=(str(error),)))
        return sorted(entries, key=lambda entry: (entry.captured_at, entry.document_id), reverse=True)

    def dismiss(self, document_id, bundle_id):
        folder = self._document(document_id)
        with locked(folder):
            current = self.current(document_id)
            if current is None or current.manifest['bundle_id'] != bundle_id:
                raise SceneError('Recovery changed; refresh before dismissing it.')
            marker = folder / 'dismissed.json'
            if marker.is_symlink():
                raise SceneError('Dismiss marker cannot be a symbolic link.')
            _replace(marker, _json_bytes({'format': FORMAT, 'version': VERSION, 'bundle_id': bundle_id}))

    def prune(self, **options):
        from .recovery_retention import prune_store
        return prune_store(self, **options)

    def manual_save_completed(self, document_id):
        from .recovery_retention import cleanup_saved
        return cleanup_saved(self, document_id)

    def write(self, capture):
        validate_capture(capture)
        identity = capture.manifest['document_id']
        folder = self._document(identity)
        generation = _identity(capture.manifest['bundle_id'])
        staging = folder / 'bundles' / ('.' + generation + '.tmp')
        destination = folder / 'bundles' / generation
        try:
            folder.mkdir(parents=True, exist_ok=True)
            _fsync_dir(self.root)
            with locked(folder):
                (folder / 'bundles').mkdir(exist_ok=True)
                _fsync_dir(folder)
                if destination.exists() or staging.exists():
                    raise SceneError('Recovery generation already exists; capture a new generation.')
                staging.mkdir()
                _fsync_dir(staging.parent)
                for name, payload in capture.members.items():
                    _write(staging / name, payload)
                    recovery_checkpoint('member.' + name, staging)
                manifest = _json_bytes(capture.manifest)
                _write(staging / 'manifest.json', manifest)
                recovery_checkpoint('manifest', staging)
                os.replace(staging, destination)
                _fsync_dir(destination.parent)
                recovery_checkpoint('bundle', destination)
                pointer = {'format': FORMAT, 'version': VERSION, 'document_id': identity,
                           'bundle_id': generation, 'manifest_sha256': sha256(manifest).hexdigest()}
                head = folder / 'current.json'
                if head.is_symlink():
                    raise SceneError('Recovery pointer cannot be a symbolic link.')
                _replace(head, _json_bytes(pointer))
                recovery_checkpoint('head', destination)
            return destination
        except (OSError, ValueError) as exc:
            raise SceneError(f'Cannot write edit recovery: {exc}') from exc
        finally:
            if staging.exists() and not staging.is_symlink():
                try:
                    shutil.rmtree(staging)
                except OSError:
                    pass

    def current(self, document_id):
        """Read one complete current generation without importing scene code."""
        folder = self._document(document_id)
        if not folder.exists():
            return None
        try:
            with locked(folder):
                head = folder / 'current.json'
                if not head.exists():
                    return None
                if head.is_symlink():
                    raise SceneError('Recovery pointer cannot be a symbolic link.')
                pointer = json.loads(head.read_bytes())
                if (pointer['format'] != FORMAT or type(pointer['version']) is not int
                        or pointer['version'] != VERSION or pointer['document_id'] != document_id):
                    raise SceneError('Unsupported recovery pointer.')
                bundle = folder / 'bundles' / _identity(pointer['bundle_id'])
                if bundle.is_symlink():
                    raise SceneError('Recovery bundle cannot be a symbolic link.')
                manifest_path = bundle / 'manifest.json'
                if manifest_path.is_symlink():
                    raise SceneError('Recovery manifest cannot be a symbolic link.')
                payload = manifest_path.read_bytes()
                if sha256(payload).hexdigest() != pointer['manifest_sha256']:
                    raise SceneError('Recovery manifest checksum mismatch.')
                manifest = json.loads(payload)
                if manifest['document_id'] != document_id or manifest['bundle_id'] != pointer['bundle_id']:
                    raise SceneError('Recovery pointer identity mismatch.')
                members = {}
                for name in ('scene.scene.json', 'layers.npz'):
                    path = bundle / name
                    if path.is_symlink():
                        raise SceneError('Recovery member cannot be a symbolic link.')
                    members[name] = path.read_bytes()
                return validate_capture(RecoveryCapture(manifest, members))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise SceneError(f'Cannot read edit recovery: {exc}') from exc


class AutosaveScheduler:
    """Debounce completed authoring changes, driven by the existing UI timer.

    History tokens and explicit successful code reloads identify authored changes;
    simulation publications/Stop are deliberately not treated as new edits.
    """
    def __init__(self, controller, store, *, clock=monotonic, debounce=2.0,
                 retry_delay=15.0, blocked=lambda: False):
        if debounce < 0 or retry_delay <= 0:
            raise ValueError('Autosave debounce must be nonnegative and retry delay positive.')
        self.controller, self.session, self.store = controller, controller.session, store
        self.clock, self.debounce, self.retry_delay, self.blocked = clock, debounce, retry_delay, blocked
        self._seen = self._signature()
        self.deadline = self.clock() + debounce if self.session.dirty else None
        self.last_bundle = None
        self.last_error = ''
        self._retry_after = 0
        self._writing = False
        self._cleaned_save_outcome = None
        self._unsubscribe = controller.subscribe(self.notice)

    def _signature(self):
        return self.session.document_id, self.session.history.token, self.session._reload_serial

    @property
    def feedback(self):
        if self.last_error:
            return 'Recovery failed: ' + self.last_error
        if self.deadline is not None:
            return 'Recovery pending (Edit only)'
        return 'Recovery capture available' if self.last_bundle is not None else 'No recovery capture yet'

    def notice(self, topics=()):
        current = self._signature()
        if current[0] != self._seen[0]:
            self._seen = current
            self.deadline, self.last_bundle, self.last_error = None, None, ''
            self._retry_after = 0
            if self.session.dirty:
                self.deadline = self.clock() + self.debounce
        if not self.session.dirty:
            self._seen, self.deadline = current, None
            self.last_error = ''
        elif self.session.mode == 'edit' and current != self._seen:
            self._seen = current
            self.deadline = max(self.clock() + self.debounce, self._retry_after)
        outcome = self.session.save_outcome
        if 'save' in topics and outcome['state'] == 'recovered' and self.session.dirty:
            self.deadline = self.clock() + self.debounce
        if ('save' in topics and outcome['state'] == 'saved' and not self.session.dirty
                and outcome is not self._cleaned_save_outcome):
            self._cleaned_save_outcome = outcome
            try:
                report = self.store.manual_save_completed(self.session.document_id)
                for error in report['errors']:
                    self.session.log.warning('Recovery cleanup: ' + error)
                origin = self.session.recovery_origin
                if origin:
                    capture = self.store.current(origin[0])
                    if capture and capture.manifest['bundle_id'] == origin[1]:
                        self.store.dismiss(*origin)
            except Exception as error:
                self.session.log.warning(f'Manual save committed; recovery cleanup deferred: {error}')

    def poll(self):
        self.notice()
        s, c = self.session, self.controller
        if (self._writing or self.deadline is None or self.clock() < self.deadline
                or s.mode != 'edit' or s.history._group is not None
                or s._pointer_active or s._stroke is not None or s.viewport._drag is not None
                or c._busy or c._publishing or self.blocked()):
            return False
        self._writing = True
        try:
            capture = capture_recovery(s)
            self.last_bundle = self.store.write(capture)
            self.last_error, self.deadline = '', None
            self._retry_after = 0
            try:
                report = self.store.prune()
                for error in report['errors']:
                    s.log.warning('Recovery retention: ' + error)
            except Exception as error:
                s.log.warning(f'Recovery captured; retention deferred: {error}')
        except Exception as error:
            self.last_error = str(error)
            self._retry_after = self.clock() + self.retry_delay
            self.deadline = self._retry_after
            s.log.warning(f'Edit recovery failed; retry scheduled: {error}')
        finally:
            self._writing = False
        s._emit('recovery')
        return not bool(self.last_error)

    def close(self):
        self._unsubscribe()


def prepare_recovery(capture, session, *, allow_plugins=False):
    """Build a candidate from captured bytes; never replace a live world here."""
    if capture is None:
        raise SceneError('No complete recovery capture is available.')
    validate_capture(capture)
    from ..serialization import _encode_array
    from .schema import SchemaStore
    from .scenes import scene_from_dict
    from .project import ProjectManager, is_project
    from .documents import PreparedDocument, isolated_registrations, registration_state
    m = capture.manifest
    data = json.loads(capture.members['scene.scene.json'])
    data['editor']['plugin_dirs'] = []
    prerequisites = m.get('plugin_prerequisites', [])
    if prerequisites and not allow_plugins:
        raise SceneError('Restore requires explicit permission to run the listed Python plugin files.')
    directories, allowed = [], set()
    for spec in prerequisites:
        path = Path(spec['path']).resolve()
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != spec['sha256']:
            raise SceneError(f'Plugin prerequisite missing or changed: {path}')
        allowed.add(path)
        if path.parent not in directories:
            directories.append(path.parent)
    found = {path.resolve() for folder in directories for path in folder.glob('*.py')
             if not path.name.startswith('_')}
    if found != allowed:
        raise SceneError('Plugin directory contents changed; restore will not execute unlisted files.')
    with np.load(BytesIO(capture.members['layers.npz']), allow_pickle=False) as archive:
        for layer in data['world']['layers']:
            layer['array'] = _encode_array(archive[layer['array']['key']])
    with isolated_registrations():
        schemas = SchemaStore()
        world, meta = scene_from_dict(data, schemas, plugins=directories)
        if set(world.plugin_names()) != {spec['module'] for spec in prerequisites}:
            raise SceneError('Restored plugin definitions do not match the recovery prerequisites.')
        project = ProjectManager.open(m['project_root']) if m['project_root'] and is_project(m['project_root']) else None
        path = Path(m['source_path']) if m['source_path'] else None
        return PreparedDocument(world, schemas, meta, path, m['scene_name'], project,
                                registration_state(), (m['document_id'], m['bundle_id'])).validate(session)
