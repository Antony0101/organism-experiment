"""Prepare and explicitly publish a project system without activating Python."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import keyword
from math import isfinite
import os
from pathlib import Path
import tempfile
import unicodedata
from weakref import WeakKeyDictionary

from .errors import ValidationError

__all__ = ['PreparedSystemTemplate', 'PublishedSystemTemplate',
           'prepare_system_template', 'suggest_system_name']


_PUBLICATIONS = WeakKeyDictionary()
_DEVICE_NAMES = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)),
                 *(f'LPT{i}' for i in range(1, 10))}


class _NameCollision(ValidationError):
    pass


def _identity(path):
    info = path.stat()
    return info.st_dev, info.st_ino


def _context(session):
    if session.mode != 'edit':
        raise ValidationError('Stop / Restore to Edit before creating or editing a custom system file.')
    if session.history._group is not None:
        raise ValidationError('Finish the scene transaction before creating a separate Python file.')
    if session.project is None:
        raise ValidationError('Open a project before creating a custom system plugin.')
    root, folder = Path(session.project.root), Path(session.project.plugins_dir)
    try:
        if root.is_symlink() or root.resolve() != root or not root.is_dir():
            raise ValidationError('The project directory is missing or its ownership changed.')
        if folder != root / 'plugins' or folder.is_symlink() or folder.resolve() != folder or not folder.is_dir():
            raise ValidationError('The project plugins directory must be an existing owned directory, without symbolic links.')
        return root, folder, (_identity(root), _identity(folder))
    except (OSError, RuntimeError, ValueError) as exc:
        raise ValidationError(f'Cannot inspect the project plugin directory: {exc}') from exc


def _valid_name(name):
    if (not isinstance(name, str) or not name.isidentifier() or keyword.iskeyword(name)
            or name.startswith('_') or name == 'setup'
            or unicodedata.normalize('NFKC', name) != name
            or name.upper() in _DEVICE_NAMES):
        raise ValidationError('Use a public Python identifier for the system name; keywords, setup, private and device names are reserved.')
    if len((name + '.py').encode('utf-8')) > 255:
        raise ValidationError('The custom system filename is too long.')
    return name


def _available(session, name, folder):
    plugin = 'plugin:' + name
    folded = name.casefold()
    if any(existing.casefold() == folded for existing in session.world._systems):
        raise _NameCollision(f'A system named {name!r} is already registered. Choose another name.')
    if any(existing.casefold() == plugin.casefold() for existing in session.world.modules):
        raise _NameCollision(f'A plugin named {plugin!r} is already loaded. Choose another name.')
    try:
        filename = (name + '.py').casefold()
        if any(path.name.casefold() == filename for path in folder.iterdir()):
            raise _NameCollision(f'The plugin file {folder / (name + ".py")} already exists. Choose another name.')
    except OSError as exc:
        raise ValidationError(f'Cannot check custom system filename availability: {exc}') from exc


def suggest_system_name(session, base='custom_system') -> str:
    """Find a free identifier without reserving a filename or changing a world."""
    _valid_name(base)
    _, folder, _ = _context(session)
    suffix = 1
    while True:
        candidate = base if suffix == 1 else f'{base}_{suffix}'
        _valid_name(candidate)
        try:
            _available(session, candidate, folder)
        except _NameCollision:
            suffix += 1
        else:
            return candidate


def _schedule(session, stage, order, every):
    if not isinstance(stage, str) or stage not in session.world.scheduler.stages:
        raise ValidationError(f'Choose an existing scheduler stage; {stage!r} is unavailable.')
    try:
        finite = isfinite(order)
    except (TypeError, ValueError, OverflowError):
        finite = False
    if isinstance(order, bool) or not isinstance(order, (int, float)) or not finite:
        raise ValidationError('System order must be a finite number.')
    if type(every) is not int or every < 1:
        raise ValidationError('System frequency must be a positive integer.')


def _source(name, stage, order, every):
    return f'''"""Custom project system. Save this file, then explicitly Reload to activate it."""
from simworld import system


@system(name={name!r}, stage={stage!r}, order={order!r}, every={every!r})
def {name}(world):
    """Update the world once per eligible tick."""
    # Add behavior here. Saving this file does not execute this function.
    pass
'''


@dataclass(frozen=True)
class PublishedSystemTemplate:
    """Receipt for one complete file publication; this is not a scene command."""

    document_id: str
    project_root: Path
    plugin: str
    name: str
    path: Path
    digest: str
    file_identity: tuple[int, int]
    directory_identity: tuple[tuple[int, int], tuple[int, int]]


@dataclass(frozen=True, eq=False)
class PreparedSystemTemplate:
    """An immutable, document-bound preview whose publication is explicit."""

    document_id: str
    project_root: Path
    plugin: str
    name: str
    path: Path
    source: str
    stage: str
    order: int | float
    every: int
    _world_identity: int
    _directory_identity: tuple[tuple[int, int], tuple[int, int]]

    @property
    def publication(self) -> PublishedSystemTemplate | None:
        return _PUBLICATIONS.get(self)

    def _validate_binding(self, session):
        root, folder, directories = _context(session)
        if session.document_id != self.document_id or id(session.world) != self._world_identity:
            raise ValidationError('This template preview belongs to an earlier document. Review a new template before creating a file.')
        if root != self.project_root or directories != self._directory_identity:
            raise ValidationError('The original project or plugins directory changed. Review a new template before creating a file.')
        _valid_name(self.name)
        if self.plugin != 'plugin:' + self.name or self.path != folder / (self.name + '.py'):
            raise ValidationError('The template filename or plugin identity is invalid.')
        return root, folder, directories

    def validate_current(self, session):
        """Recheck the exact reviewed proposal; never prepare a fresh replacement."""
        _, folder, _ = self._validate_binding(session)
        _schedule(session, self.stage, self.order, self.every)
        _available(session, self.name, folder)
        if self.source != _source(self.name, self.stage, self.order, self.every):
            raise ValidationError('The generated template changed; prepare and review a new template.')
        compile(self.source, str(self.path), 'exec', dont_inherit=True)
        return self

    def published_path(self, session, *, require_initial_version=False) -> Path:
        """Authorize only an actual publication, never an arbitrary prepared path."""
        _, _, directories = self._validate_binding(session)
        receipt = self.publication
        if receipt is None or receipt.directory_identity != directories:
            raise ValidationError('Create this reviewed template file before opening an editable source buffer.')
        from .source_drafts import _project_path
        path = _project_path(self.project_root, self.path)
        loaded = session.world.modules.get(self.plugin)
        if loaded is not None:
            from .source_drafts import owned_plugin_path
            if owned_plugin_path(session, self.plugin) != path:
                raise ValidationError('The created plugin name is now owned by a different source file.')
        if require_initial_version:
            try:
                if _identity(path) != receipt.file_identity or sha256(path.read_bytes()).hexdigest() != receipt.digest:
                    raise ValidationError('The created template file changed before its first buffer was opened. Review that file explicitly.')
            except OSError as exc:
                raise ValidationError(f'Cannot inspect the published template file: {exc}') from exc
        return path

    def publish(self, session) -> Path:
        """Publish a complete file exclusively, without loading or executing it.

        The final authority check and exclusive link are bounded checks, not a
        cross-process compare-and-swap transaction for the project directory.
        An existing file, directory or symlink is never overwritten.
        """
        self.validate_current(session)
        payload = self.source.encode('utf-8')
        temporary = None
        descriptor = None
        try:
            if os.unlink in os.supports_dir_fd:
                descriptor = os.open(self.path.parent, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
            with tempfile.NamedTemporaryFile(dir=self.path.parent, prefix='.simworld-write-template-',
                                             suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
                info = os.fstat(stream.fileno())
                file_identity = info.st_dev, info.st_ino
            self.validate_current(session)
            if descriptor is not None and os.link in os.supports_dir_fd:
                os.link(temporary.name, self.path.name, src_dir_fd=descriptor, dst_dir_fd=descriptor,
                        follow_symlinks=False)
            else:
                os.link(temporary, self.path, follow_symlinks=False)
            _PUBLICATIONS[self] = PublishedSystemTemplate(
                self.document_id, self.project_root, self.plugin, self.name, self.path,
                sha256(payload).hexdigest(), file_identity, self._directory_identity,
            )
        except OSError as exc:
            raise ValidationError(f'Cannot create custom system file {self.path}: {exc}') from exc
        finally:
            if temporary is not None:
                try:
                    if descriptor is not None:
                        os.unlink(temporary.name, dir_fd=descriptor)
                    else:
                        temporary.unlink(missing_ok=True)
                except OSError:
                    pass
            if descriptor is not None:
                try:
                    os.close(descriptor)
                except OSError:
                    pass
        return self.path


def prepare_system_template(session, name, *, stage='update', order=50, every=1) -> PreparedSystemTemplate:
    """Prepare a small public-API template; cancellation simply drops this value."""
    _valid_name(name)
    root, folder, directories = _context(session)
    _schedule(session, stage, order, every)
    _available(session, name, folder)
    path = folder / (name + '.py')
    source = _source(name, stage, order, every)
    compile(source, str(path), 'exec', dont_inherit=True)
    return PreparedSystemTemplate(session.document_id, root, 'plugin:' + name, name, path,
                                  source, stage, order, every, id(session.world), directories)
