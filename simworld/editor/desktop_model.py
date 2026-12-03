"""Headless adapters for the optional native desktop frontend."""
from __future__ import annotations

import json
from math import isfinite

from .errors import ValidationError
from .gui_model import format_value, parse_text_value
from .fields import coerce_value


def mode_description(session):
    """Explain reversible preview without stepping or inspecting policy caches."""
    if session.mode == 'edit':
        return {'label': 'Edit', 'editable': True,
                'explanation': 'Authoring enabled. Play or Step captures this Edit state for later restoration.'}
    label = 'Preview' if session.mode == 'play' else 'Paused preview'
    ticks = session.world.tick - getattr(session, '_play_tick', session.world.tick)
    return {'label': label, 'editable': False,
            'explanation': f'Authoring disabled. Restore Edit state discards simulated changes ({ticks} ticks) and returns to the captured world.'}


def document_identity(session):
    """Describe authored source identity independently of the last save attempt.

    Save receipts are session feedback, not scene content or autosave timestamps.
    Full paths live in details so long names need not dictate window geometry.
    """
    path, project = session.scene_path, session.project
    kind = 'unsaved' if path is None else 'project' if project else 'standalone'
    filename = path.name if path else session.scene_name
    owner = f'Project {project.name}' if project else 'Standalone'
    state = 'Unsaved changes' if session.dirty else 'Unsaved scene' if path is None else 'Clean'
    summary = f'{owner} · {filename}{" *" if session.dirty else ""} · {state}'
    receipt = session.last_successful_save
    last_save = ('No successful save in this session' if receipt is None else
                 f'Last saved {receipt["saved_at"].strftime("%H:%M:%S UTC")} · {receipt["path"].name}')
    details = (f'Project: {project.name if project else "(standalone)"}\n'
               f'Project root: {project.root if project else "(none)"}\n'
               f'Scene: {path if path else "(unsaved) " + session.scene_name}\n'
               f'{state}\n{last_save}\nLast attempt: {session.save_outcome["message"]}')
    return {'kind': kind, 'filename': filename, 'scene_name': session.scene_name,
            'project_name': project.name if project else None, 'project_root': project.root if project else None,
            'scene_path': path, 'dirty': session.dirty, 'last_successful_save': receipt,
            'summary': summary, 'last_save': last_save, 'details': details}


def value_text(kind, value):
    if kind == "json":
        return json.dumps(value, ensure_ascii=False, allow_nan=False)
    return format_value(kind, value)


def parse_value(kind, text):
    """Parse data without eval; retain complete generational integer IDs."""
    try:
        if kind in ("int", "entity"):
            return int(text.strip())
        if kind == "float":
            value = float(text)
            if not isfinite(value):
                raise ValueError("Expected a finite number.")
            return value
        if kind == "bool":
            if text.casefold() not in ("true", "false"):
                raise ValueError("Expected true or false.")
            return text.casefold() == "true"
        return parse_text_value(kind, text)
    except (TypeError, ValueError, OverflowError) as error:
        raise ValidationError(str(error)) from error


def value_kind(value):
    return {bool: "bool", int: "int", float: "float", str: "text"}.get(type(value), "json")


def action_availability(session):
    edit = session.mode == "edit"
    return {"undo": edit and session.history.can_undo,
            "redo": edit and session.history.can_redo,
            "author": edit, "save": edit, "play": session.mode != "play",
            "pause": session.mode == "play", "stop": not edit, "step": True}


def schema_preflight(session, schema=None, *, delete=None):
    """Reject unsupported migration loss before any command/registration runs."""
    name = delete if delete is not None else schema.name
    session.schemas.check_name_free(name)
    world = session.world
    affected = [key for key, spec in world.prefabs.items() if name in spec]
    if session.project:
        affected += ["project:" + key for key in session.project.prefab_names()
                     if name in session.project.read_prefab(key)]
    if affected:
        raise ValidationError(f"{name} is used by prefabs {affected}. Prefab migration is not supported yet.")
    instances = world._stores.get(name, {})
    if delete is not None:
        if name not in session.schemas.schemas:
            raise ValidationError("Only this scene's user schemas can be deleted.")
        return len(instances)
    candidate, info = session.schemas._prepare(schema, define=True)
    old = session.schemas.schemas.get(name)
    removed = set(f.name for f in old.fields) - set(f.name for f in candidate.fields) if old else set()
    if instances and removed:
        raise ValidationError(f"Removing fields {sorted(removed)} would discard live data; migration is not supported yet.")
    for field in candidate.fields:
        if field.type == "entity" and field.default:
            raise ValidationError("Nonzero entity-reference defaults are not supported by schema migration.")
    for entity, instance in instances.items():
        for field in info.fields:
            if hasattr(instance, field.name):
                value = coerce_value(field, getattr(instance, field.name))
                if field.meta.get("widget") == "entity" and value and not world.is_alive(value):
                    raise ValidationError(f"Entity {entity} has a stale reference in {field.name}.")
    return len(instances)
