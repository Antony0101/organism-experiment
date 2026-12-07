"""Detached Python buffers with explicit project ownership and content identities.

Opening or inspecting a buffer reads a file; it never imports, compiles, executes
or registers its contents. A buffer keeps its opening document and canonical
path, so replacing a scene cannot turn an old draft into a different file edit.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import stat
import os
import tempfile

from .errors import ValidationError

__all__ = ['SourceDraft', 'SourceDraftStatus', 'SourceDraftStore', 'owned_plugin_path']


def _digest(payload: bytes) -> str:
    return sha256(payload).hexdigest()


def _normal_text(text: str) -> str:
    return text.replace('\r\n', '\n').replace('\r', '\n')


def _checked_source(text: str, path: Path) -> bytes:
    """Compile only, retaining no code object and executing no user source."""
    try:
        payload = text.encode('utf-8')
    except UnicodeError as exc:
        raise ValidationError(f'Source cannot be encoded as UTF-8: {exc}') from exc
    try:
        compile(text, str(path), 'exec', dont_inherit=True)
    except SyntaxError as exc:
        raise ValidationError(f'{path}:{exc.lineno or 1}:{exc.offset or 1}: SyntaxError: {exc.msg}') from exc
    except (ValueError, UnicodeError) as exc:
        raise ValidationError(f'Cannot compile source {path}: {exc}') from exc
    return payload


def _plugin_name(plugin) -> str:
    if not isinstance(plugin, str) or not plugin:
        raise ValidationError('Select a loaded project plugin to edit its source.')
    return plugin if plugin.startswith('plugin:') else 'plugin:' + plugin


def _project_path(root: Path, candidate: Path) -> Path:
    """Validate lexical and resolved ownership without following source symlinks."""
    try:
        if root.is_symlink() or root.resolve() != root or not root.is_dir():
            raise ValidationError('The original project directory is missing or its ownership changed.')
        folder = root / 'plugins'
        if folder.is_symlink() or folder.resolve() != folder or not folder.is_dir():
            raise ValidationError('The project plugins directory is missing or is a symbolic link.')
        if not candidate.is_absolute() or candidate.parent != folder or candidate.suffix != '.py':
            raise ValidationError('Editable source must be a direct .py file in the current project plugins directory.')
        if candidate.is_symlink():
            raise ValidationError('Symbolic-link plugin source is read-only; select an owned regular file.')
        if candidate.resolve() != candidate or not candidate.resolve().is_relative_to(root):
            raise ValidationError('Plugin source escapes the original project directory.')
        if not stat.S_ISREG(candidate.stat().st_mode):
            raise ValidationError('Plugin source is not an existing regular file.')
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValidationError(f'Plugin source is missing or unavailable: {candidate}: {exc}') from exc
    return candidate


def owned_plugin_path(session, plugin) -> Path:
    """Return an existing loaded project plugin's writable authority boundary.

    This check has no draft-store side effects. Package source, external files,
    nested files and symbolic links remain inspectable through source views.
    File editing also requires Edit mode, which ``SourceDraft.status`` reports.
    """
    name = _plugin_name(plugin)
    if session.project is None:
        raise ValidationError('Open a project before editing Python source; package and external source is read-only.')
    state = session.world.modules.get(name)
    if state is None or state.builtin or not name.startswith('plugin:'):
        raise ValidationError('Select a loaded project plugin; built-in and package source is read-only.')
    value = state.options.get('file') if isinstance(state.options, Mapping) else None
    if not isinstance(value, (str, Path)) or not str(value):
        raise ValidationError('The loaded plugin has no authoritative source file.')
    try:
        root, candidate = Path(session.project.root), Path(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError('The loaded plugin source path is invalid.') from exc
    return _project_path(root, candidate)


@dataclass(frozen=True)
class _DiskVersion:
    payload: bytes | None
    digest: str | None
    text: str | None
    error: str


def _read_disk(root: Path, path: Path) -> _DiskVersion:
    try:
        _project_path(root, path)
        payload = path.read_bytes()
    except (OSError, ValidationError) as exc:
        return _DiskVersion(None, None, None, str(exc))
    try:
        text = _normal_text(payload.decode('utf-8'))
    except UnicodeError as exc:
        return _DiskVersion(payload, _digest(payload), None, f'Source is not valid UTF-8: {exc}')
    return _DiskVersion(payload, _digest(payload), text, '')


@dataclass(frozen=True)
class SourceDraftStatus:
    """One consistent disk read compared with the detached and applied versions."""

    editable: bool
    reason: str
    disk_digest: str | None
    applied_digest: str | None
    base_digest: str
    draft_digest: str | None
    disk_changed: bool
    saved_differs_from_applied: bool
    disk_text: str | None
    disk_error: str
    pending: bool


class SourceDraft:
    """A retained text buffer; changing ``text`` changes no scene or file."""

    def __init__(self, session, plugin, path: Path, disk: _DiskVersion, *, _created_plan=None):
        self._document_id = session.document_id
        self._project_root = Path(session.project.root)
        self._plugin = _plugin_name(plugin)
        self._path = path
        self._base_bytes = disk.payload
        self._base_text = disk.text
        self._base_digest = disk.digest
        self._text = disk.text
        self._created_plan = _created_plan
        loaded = session.world.modules.get(self.plugin)
        self._applied_digest = loaded.applied_source_digest if loaded is not None else None

    @property
    def document_id(self) -> str:
        return self._document_id

    @property
    def project_root(self) -> Path:
        return self._project_root

    @property
    def plugin(self) -> str:
        return self._plugin

    @property
    def path(self) -> Path:
        return self._path

    @property
    def key(self):
        return (self.document_id, str(self.project_root), self.path)

    @property
    def text(self) -> str:
        return self._text

    @text.setter
    def text(self, value: str):
        if not isinstance(value, str):
            raise TypeError('A source draft must contain text.')
        self._text = _normal_text(value)

    @property
    def base_bytes(self) -> bytes:
        return self._base_bytes

    @property
    def base_text(self) -> str:
        return self._base_text

    @property
    def base_digest(self) -> str:
        return self._base_digest

    @property
    def pending(self) -> bool:
        return self.text != self.base_text

    def _binding_reason(self, session) -> str:
        if session.document_id != self.document_id:
            return 'This buffer belongs to an earlier document. Its text is retained read-only for copying or discard.'
        if session.project is None or Path(session.project.root) != self.project_root:
            return 'This buffer belongs to a different project. Its original file cannot be retargeted.'
        try:
            if self._created_plan is not None and self.plugin not in session.world.modules:
                current = self._created_plan.published_path(session)
            else:
                current = owned_plugin_path(session, self.plugin)
        except ValidationError as exc:
            return str(exc)
        if current != self.path:
            return 'The loaded plugin source path changed. This buffer keeps its original file and text.'
        loaded = session.world.modules.get(self.plugin)
        self._applied_digest = loaded.applied_source_digest if loaded is not None else None
        if session.mode != 'edit':
            return 'Stop / Restore to Edit before changing or saving Python source.'
        return ''

    def status(self, session) -> SourceDraftStatus:
        """Inspect current content without replacing either text or its baseline."""
        reason = self._binding_reason(session)
        disk = _read_disk(self.project_root, self.path)
        if not reason and disk.payload is None:
            reason = disk.error or 'The original source file is unavailable.'
        try:
            # QPlainTextEdit normalizes CRLF. An untouched buffer still represents
            # the original bytes, which an unchanged Save must preserve exactly.
            draft_digest = self.base_digest if not self.pending else _digest(self.text.encode('utf-8'))
        except UnicodeError:
            draft_digest = None
        return SourceDraftStatus(
            editable=not bool(reason), reason=reason,
            disk_digest=disk.digest, applied_digest=self._applied_digest,
            base_digest=self.base_digest, draft_digest=draft_digest,
            disk_changed=disk.digest != self.base_digest,
            saved_differs_from_applied=(self._applied_digest is not None and disk.digest != self._applied_digest),
            disk_text=disk.text, disk_error=disk.error, pending=self.pending,
        )

    def owned_path(self, session) -> Path:
        """Resolve this exact live or newly created buffer's current authority."""
        reason = self._binding_reason(session)
        if reason:
            raise ValidationError(reason)
        return _project_path(self.project_root, self.path)

    def check_syntax(self) -> bool:
        """Check this text's Python syntax without executing or saving anything."""
        _checked_source(self.text, self.path)
        return True

    def reload_disk(self, expected_review_digest=None) -> str:
        """Explicitly replace this buffer with the exact disk version reviewed.

        The caller confirms discarding text and supplies the digest displayed in
        that review. This operation reads only the original owned file; it never
        reloads Python into the world, writes a file or retargets the buffer.
        """
        disk = _read_disk(self.project_root, self.path)
        if disk.payload is None or disk.text is None:
            raise ValidationError(disk.error or 'Cannot read the original source file.')
        if expected_review_digest is None or expected_review_digest != disk.digest:
            raise ValidationError('The disk source changed or was not reviewed. Review its current contents before discarding the buffer.')
        self._base_bytes = disk.payload
        self._base_text = disk.text
        self._base_digest = disk.digest
        self._text = disk.text
        return self.text

    def save(self, session, overwrite_expected_digest=None) -> Path:
        """Compile and atomically save this file; leave applied code and scene alone.

        An external edit requires its exact reviewed content digest. Ownership
        and content are checked again immediately before replacement. This is a
        bounded conflict check, not a cross-process compare-and-swap guarantee;
        another writer can still race the final check and ``os.replace``.
        """
        reason = self._binding_reason(session)
        if reason:
            raise ValidationError(reason)
        text = self.text
        encoded = _checked_source(text, self.path)
        payload = self.base_bytes if text == self.base_text else encoded
        disk = _read_disk(self.project_root, self.path)
        if disk.payload is None:
            raise ValidationError(disk.error or 'The original source file is unavailable; it will not be recreated.')
        if overwrite_expected_digest is not None:
            if overwrite_expected_digest != disk.digest:
                raise ValidationError('The reviewed disk source changed. Review its current contents before overwriting it.')
        elif disk.digest != self.base_digest:
            raise ValidationError('Source changed on disk. Review that version before replacing it or discarding this buffer.')
        if payload == disk.payload:
            # In particular, do not normalize line endings or replace the inode
            # when an untouched buffer represents the original file bytes.
            self._base_bytes = payload
            self._base_text = text
            self._base_digest = _digest(payload)
            return self.path
        temporary = None
        parent_descriptor = None
        try:
            # Keep cleanup attached to the original directory if it is renamed
            # while I/O runs. Platforms without unlink(dir_fd=...) use the path
            # fallback; final ownership checks still reject directory changes.
            if os.unlink in os.supports_dir_fd:
                parent_descriptor = os.open(self.path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
            mode = stat.S_IMODE(self.path.stat().st_mode)
            with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix='.simworld-write-source-',
                                             suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.chmod(temporary, mode)
                os.fsync(stream.fileno())
            reason = self._binding_reason(session)
            if reason:
                raise ValidationError(reason)
            current = _read_disk(self.project_root, self.path)
            if current.payload is None:
                raise ValidationError(current.error or 'The original source disappeared; it will not be recreated.')
            if current.digest != disk.digest:
                raise ValidationError('The disk source changed while preparing the save. Review its current contents before overwriting it.')
            os.replace(temporary, self.path)
            temporary = None
        except ValidationError:
            raise
        except OSError as exc:
            raise ValidationError(f'Cannot save source {self.path}: {exc}') from exc
        finally:
            if temporary is not None:
                try:
                    if parent_descriptor is not None:
                        os.unlink(temporary.name, dir_fd=parent_descriptor)
                    else:
                        temporary.unlink(missing_ok=True)
                except OSError:
                    pass
            if parent_descriptor is not None:
                try:
                    os.close(parent_descriptor)
                except OSError:
                    pass
        # A callback may have changed the editable text while I/O was in progress.
        # Only the snapshot written above becomes the baseline; newer text stays
        # pending and must not be marked saved by this operation.
        self._base_bytes = payload
        self._base_text = text
        self._base_digest = _digest(payload)
        return self.path


class SourceDraftStore:
    """Desktop-owned buffers that survive selection and document replacement."""

    def __init__(self):
        self._drafts = {}

    def open(self, session, plugin) -> SourceDraft:
        path = owned_plugin_path(session, plugin)
        key = (session.document_id, str(session.project.root), path)
        if key in self._drafts:
            return self._drafts[key]
        if session.mode != 'edit':
            raise ValidationError('Stop / Restore to Edit before opening an editable Python source buffer.')
        disk = _read_disk(Path(session.project.root), path)
        if disk.payload is None or disk.text is None:
            raise ValidationError(disk.error or 'Cannot read the plugin source file.')
        draft = SourceDraft(session, plugin, path, disk)
        self._drafts[draft.key] = draft
        return draft

    def values(self) -> tuple[SourceDraft, ...]:
        return tuple(self._drafts.values())

    def open_created(self, session, prepared_plan) -> SourceDraft:
        """Open a file actually published by this document's template workflow.

        This narrow grant permits editing before the first explicit activation;
        it does not authorize arbitrary unloaded project files or execute code.
        """
        from .system_templates import PreparedSystemTemplate
        if not isinstance(prepared_plan, PreparedSystemTemplate):
            raise ValidationError('Select a published custom system template from this document.')
        path = prepared_plan.published_path(session)
        key = (session.document_id, str(session.project.root), path)
        if key in self._drafts:
            return self._drafts[key]
        if prepared_plan.plugin in session.world.modules:
            return self.open(session, prepared_plan.plugin)
        prepared_plan.published_path(session, require_initial_version=True)
        disk = _read_disk(Path(session.project.root), path)
        if disk.payload is None or disk.text is None:
            raise ValidationError(disk.error or 'Cannot read the created plugin source file.')
        draft = SourceDraft(session, prepared_plan.plugin, path, disk, _created_plan=prepared_plan)
        self._drafts[draft.key] = draft
        return draft

    def get(self, key, default=None):
        return self._drafts.get(key, default)

    def discard(self, key):
        """Forget one explicitly selected buffer; leave its file untouched."""
        return self._drafts.pop(key, None)
