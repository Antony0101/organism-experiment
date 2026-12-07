"""Reviewed, document-bound activation of one trusted Python plugin file."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import keyword
from pathlib import Path
import stat

from .errors import ValidationError

__all__ = ['PluginActivationPlan', 'prepare_plugin_activation']


def _plugin_name(plugin):
    if not isinstance(plugin, str) or not plugin:
        raise ValidationError('Select a plugin to activate.')
    return plugin if plugin.startswith('plugin:') else 'plugin:' + plugin


def _identity(path):
    try:
        info = path.stat()
        return info.st_dev, info.st_ino
    except OSError:
        return None


def _project_signature(session):
    project = session.project
    if project is None:
        return None
    root = Path(project.root)
    return id(project), root, _identity(root), _identity(project.plugins_dir)


def _require_edit(session):
    if session.mode != 'edit':
        raise ValidationError('Stop / Restore to Edit before activating Python source.')
    if session.history._group is not None:
        raise ValidationError('Finish the scene transaction before activating Python source.')


def _activation_path(session, plugin, selected_path=None):
    state = session.world.modules.get(plugin)
    if state is not None:
        if state.builtin or not plugin.startswith('plugin:'):
            raise ValidationError('Select a loaded plugin; built-in systems have no plugin file to reload.')
        raw = state.options.get('file')
        if not isinstance(raw, (str, Path)) or not str(raw):
            raise ValidationError('The loaded plugin has no authoritative source file.')
        candidate = Path(raw)
        # Project files retain the stricter editing authority boundary. Existing
        # external plugins remain explicitly reloadable without becoming editable.
        if session.project is not None and candidate.parent == session.project.plugins_dir:
            from .source_drafts import _project_path
            resolved = _project_path(Path(session.project.root), candidate)
        else:
            try:
                resolved = candidate.resolve(strict=True)
                if not stat.S_ISREG(resolved.stat().st_mode):
                    raise ValidationError('The loaded plugin source is not a regular file.')
            except (OSError, RuntimeError, ValueError) as exc:
                raise ValidationError(f'Cannot read the loaded plugin source: {candidate}: {exc}') from exc
        if selected_path is not None and Path(selected_path) != resolved:
            raise ValidationError('The selected plugin is owned by a different source file.')
        return resolved
    if session.project is None:
        raise ValidationError('Open a project before activating a new plugin file.')
    stem = plugin.removeprefix('plugin:')
    if not stem.isidentifier() or keyword.iskeyword(stem) or stem.startswith('_'):
        raise ValidationError('A new plugin needs a public Python filename stem.')
    candidate = session.project.plugins_dir / (stem + '.py') if selected_path is None else Path(selected_path)
    if candidate.stem != stem:
        raise ValidationError('A new plugin name must match its project filename stem.')
    from .source_drafts import _project_path
    return _project_path(Path(session.project.root), candidate)


def _registered_signature(session, plugin):
    world = session.world
    state = world.modules.get(plugin)
    definitions = tuple((name, id(value), id(value.fn), value.stage, value.order, value.every,
                         value.base_stage, value.base_order, value.base_every, value.enabled, value.seq)
                        for name, value in world._systems.items() if value.module == plugin)
    handlers = tuple((event, id(value), id(value.fn), value.order)
                     for event, values in world.events.handlers.items() for value in values
                     if value.module == plugin)
    actions = tuple((name, id(value), id(value.handler), id(value.validate), id(value.cls),
                     id(value.cost) if callable(value.cost) else value.cost)
                    for name, value in world.actions.defs.items() if value.module == plugin)
    from ..brains import BRAINS, BRAIN_FUNCTIONS
    from ..modules.base import MODULES
    from ..registry import COMPONENTS
    registries = tuple(tuple((name, id(value)) for name, value in registry.items())
                       for registry in (COMPONENTS, BRAINS, BRAIN_FUNCTIONS, MODULES))
    return (id(state) if state is not None else None,
            str(state.options.get('file')) if state is not None else None,
            state.enabled if state is not None else None,
            state.applied_source_digest if state is not None else None,
            definitions, handlers, actions, registries, tuple(world.scheduler.stages))


@dataclass(frozen=True, eq=False)
class PluginActivationPlan:
    """The exact saved bytes and live binding shown in an activation review."""

    document_id: str
    project_root: Path | None
    plugin: str
    path: Path
    disk_digest: str
    applied_digest: str | None
    disk_text: str
    is_loaded: bool
    _source_bytes: bytes
    _world_identity: int
    _project_identity: object
    _registered_identity: object

    def validate_binding(self, session):
        """Recheck reviewed ownership and registrations while allowing an explicit Save."""
        _require_edit(session)
        if session.document_id != self.document_id or id(session.world) != self._world_identity:
            raise ValidationError('The document changed after source review. Review the current plugin before activation.')
        if _project_signature(session) != self._project_identity:
            raise ValidationError('The project changed after source review. Review the current plugin before activation.')
        if _registered_signature(session, self.plugin) != self._registered_identity:
            raise ValidationError('The loaded plugin or its schedule changed after source review. Review it again before activation.')
        if _activation_path(session, self.plugin, self.path) != self.path:
            raise ValidationError('The plugin source path changed after review.')
        return self

    def validate_current(self, session):
        self.validate_binding(session)
        try:
            payload = self.path.read_bytes()
        except OSError as exc:
            raise ValidationError(f'Cannot read the reviewed plugin source: {exc}') from exc
        if payload != self._source_bytes or sha256(payload).hexdigest() != self.disk_digest:
            raise ValidationError('The saved source changed after review. Review the current disk version before activation.')
        return self

    def _validated_source(self, session) -> bytes:
        self.validate_current(session)
        return self._source_bytes

    def activate(self, session):
        """Explicitly execute the reviewed Python using the session's history rules."""
        return session.activate_plugin(self)


def prepare_plugin_activation(session, plugin, *, path=None) -> PluginActivationPlan:
    """Read one source for review; preparation never imports or executes it."""
    _require_edit(session)
    plugin = _plugin_name(plugin)
    resolved = _activation_path(session, plugin, path)
    try:
        payload = resolved.read_bytes()
        text = payload.decode('utf-8')
    except (OSError, UnicodeError) as exc:
        raise ValidationError(f'Cannot read the plugin source for review: {resolved}: {exc}') from exc
    state = session.world.modules.get(plugin)
    return PluginActivationPlan(
        session.document_id, Path(session.project.root) if session.project is not None else None,
        plugin, resolved, sha256(payload).hexdigest(), state.applied_source_digest if state is not None else None,
        text, state is not None, payload, id(session.world), _project_signature(session),
        _registered_signature(session, plugin),
    )
