"""Fresh source descriptions without importing or executing inspected Python."""
from __future__ import annotations

from dataclasses import dataclass
import inspect
from pathlib import Path

from ..registry import COMPONENTS
from .schema import SCHEMA_MODULE

__all__ = ['SourceLocation', 'component_source', 'system_source', 'source_location']


@dataclass(frozen=True)
class SourceLocation:
    owner: str
    module: str
    path: Path | None
    line: int | None
    plugin: str | None
    reason: str

    def describe(self) -> str:
        location = str(self.path) + (f':{self.line}' if self.line is not None else '') if self.path else '(unavailable)'
        lines = [f'Owner: {self.owner}', f'Module: {self.module or "(unavailable)"}', f'Source: {location}']
        if self.plugin:
            lines.append(f'Plugin: {self.plugin}')
        if self.reason:
            lines.append(self.reason)
        return '\n'.join(lines)


def _path(value):
    if not isinstance(value, (str, Path)) or not str(value) or str(value).startswith('<'):
        return None
    try:
        return Path(value).resolve()
    except (OSError, RuntimeError, TypeError, ValueError):
        return None


def _existing(path):
    try:
        return path is not None and path.is_file()
    except (OSError, ValueError):
        return False


def _schema_location():
    return SourceLocation('User schema', SCHEMA_MODULE, None, None, None,
                          'Generated from the current scene user schema. Edit this type in Components; '
                          'it has no Python source file.')


def _python_path(obj):
    # These are definition objects, not their instances. Inspecting them never
    # constructs a component or calls a system, descriptor, or callable object.
    if inspect.isfunction(obj):
        return _path(obj.__code__.co_filename)
    if inspect.ismethod(obj):
        return _path(obj.__func__.__code__.co_filename)
    try:
        return _path(inspect.getsourcefile(obj))
    except (OSError, TypeError):
        return None


def _line(obj, path):
    if path is None:
        return None
    if inspect.isfunction(obj):
        return obj.__code__.co_firstlineno if _path(obj.__code__.co_filename) == path else None
    if inspect.ismethod(obj):
        return _line(obj.__func__, path)
    try:
        if _path(inspect.getsourcefile(obj)) == path:
            return inspect.getsourcelines(obj)[1]
    except (OSError, TypeError, IndexError):
        pass
    return None


def source_location(session, obj, *, module=None) -> SourceLocation:
    """Describe a definition using current world ownership and existing files.

    ``module`` is an optional engine module ownership hint, as carried by a
    SystemDef. Loaded plugin file metadata takes precedence over Python source
    inspection. Plugin class modules exist only during execution, so resolving
    their synthetic module name must not depend on importing that module again.
    ``path`` is None when the source is missing; ``reason`` keeps its location.
    """
    if not (inspect.isclass(obj) or inspect.isfunction(obj) or inspect.ismethod(obj) or inspect.isbuiltin(obj)):
        return SourceLocation('Python', '', None, None, None,
                              'Source unavailable: select a registered class or function definition.')
    python_module = getattr(obj, '__module__', '') or ''
    if python_module == SCHEMA_MODULE:
        for name, info in COMPONENTS.items():
            if info.cls is obj and name in session.schemas.schemas:
                return _schema_location()
    inspected_path = _python_path(obj)
    plugins = {name: state for name, state in session.world.modules.items() if name.startswith('plugin:')}
    plugin = module if module in plugins else None
    if plugin is None and python_module.startswith('simworld_plugin_'):
        candidate = 'plugin:' + python_module[len('simworld_plugin_'):]
        if candidate in plugins:
            plugin = candidate
    if plugin is None and inspected_path is not None:
        plugin = next((name for name, state in plugins.items()
                       if _path(state.options.get('file')) == inspected_path), None)
    if plugin is not None:
        # The filename can differ from the plugin registration name; do not
        # invent <plugin-name>.py when its authoritative file is unavailable.
        candidate = _path(plugins[plugin].options.get('file'))
        project = session.project
        project_owned = bool(project is not None and candidate is not None
                             and candidate.is_relative_to(project.root.resolve()))
        owner = 'Project plugin' if project_owned else 'External plugin'
        note = ('Python owned by the current project.' if project_owned else
                'Python outside the current project.' if project is not None else 'Python loaded from an external plugin file.')
        path = candidate if _existing(candidate) else None
        reason = note + ' View source read-only; use Systems for explicit reload and plugin diagnostics.'
        if path is None:
            reason += f' Source file is missing or unavailable: {candidate or plugins[plugin].options.get("file") or "(no file recorded)"}.'
        return SourceLocation(owner, python_module, path, _line(obj, path), plugin, reason)
    path = inspected_path if _existing(inspected_path) else None
    owner = 'Python package' if python_module == 'simworld' or python_module.startswith('simworld.') else 'Python'
    reason = 'Python-owned definition. Source inspection is read-only.'
    if path is None:
        reason += f' Source file is missing or unavailable{": " + str(inspected_path) if inspected_path else ""}.'
    return SourceLocation(owner, python_module, path, _line(obj, path), None, reason)


def component_source(session, name) -> SourceLocation:
    """Resolve the current registered component class, including user schemas."""
    if name in session.schemas.schemas:
        return _schema_location()
    if name not in COMPONENTS:
        return SourceLocation('Unavailable', '', None, None, None,
                              f'Component {name!r} is no longer registered. Select a current type in Components.')
    return source_location(session, COMPONENTS.get(name).cls)


def system_source(session, name) -> SourceLocation:
    """Resolve the current system function and authoritative module ownership."""
    definition = session.world._systems.get(name)
    if definition is None:
        return SourceLocation('Unavailable', '', None, None, None,
                              f'System {name!r} is no longer registered. Select a current system in Systems.')
    return source_location(session, definition.fn, module=definition.module)
