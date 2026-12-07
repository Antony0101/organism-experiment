"""Headless adapters for the optional native desktop frontend."""
from __future__ import annotations

import json
from math import isfinite

from .errors import ValidationError
from .gui_model import format_value, parse_text_value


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
    """Keep the count API while sharing the exhaustive migration preflight."""
    from .schema_migration import plan_schema_migration
    plan = plan_schema_migration(session, schema, delete=delete).require_supported()
    return len(plan.entity_ids)
