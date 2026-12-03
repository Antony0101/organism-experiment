"""Conservative retention of complete, owned editor recovery generations.

The current, validated generation is never deleted, even after a manual save or
when it exceeds the age limit. Unknown files, corrupt bundles and unfinished
staging directories remain untouched for inspection. Retention never reads or
changes a project's source files.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from math import isfinite
import os
import re
import shutil
from uuid import uuid4

from .errors import SceneError
from .recovery import RecoveryCapture, validate_capture
from .save_transaction import _fsync_dir, locked

_UUID = re.compile(r"[0-9a-f]{32}")
_MEMBERS = {"manifest.json", "scene.scene.json", "layers.npz"}


def _report():
    return {"removed": [], "retained": [], "errors": []}


def _limits(max_generations, max_age_days, now):
    if type(max_generations) is not int or max_generations < 1:
        raise ValueError("Recovery retention requires at least one generation.")
    if (isinstance(max_age_days, bool) or not isinstance(max_age_days, (int, float))
            or not isfinite(max_age_days) or max_age_days < 0):
        raise ValueError("Recovery retention age must be a finite, nonnegative number of days.")
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Recovery retention now must be a timezone-aware datetime.")
    try:
        cutoff = now.astimezone(timezone.utc) - timedelta(days=max_age_days)
    except OverflowError as error:
        raise ValueError("Recovery retention age exceeds the supported date range.") from error
    return max_generations, cutoff


def _read_owned_bundle(path, document_id):
    """Require exactly the known regular members before deleting a directory."""
    if path.is_symlink() or not path.is_dir() or not _UUID.fullmatch(path.name):
        raise SceneError("Not an owned recovery generation directory.")
    members = list(path.iterdir())
    if {member.name for member in members} != _MEMBERS:
        raise SceneError("Recovery generation contains unknown or incomplete members.")
    if any(member.is_symlink() or not member.is_file() for member in members):
        raise SceneError("Recovery generation members must be regular files.")
    manifest = json.loads((path / "manifest.json").read_bytes())
    if manifest.get("document_id") != document_id or manifest.get("bundle_id") != path.name:
        raise SceneError("Recovery generation identity does not match its owned directory.")
    capture = validate_capture(RecoveryCapture(manifest, {
        name: (path / name).read_bytes() for name in _MEMBERS - {"manifest.json"}}))
    captured = datetime.fromisoformat(capture.manifest["captured_at"])
    if captured.tzinfo is None or captured.utcoffset() is None:
        raise SceneError("Recovery capture time has no timezone; preserved for inspection.")
    return captured.astimezone(timezone.utc)


def retention_checkpoint(event, path):
    """Fault-injection boundary after a generation has been detached safely."""


def _remove_bundle(path, report):
    # A reader sees immutable generation directories or their absence. A crash
    # during cleanup cannot corrupt the current pointer or another generation.
    trash = path.parent / (".retention-trash-" + path.name + "-" + uuid4().hex)
    try:
        os.replace(path, trash)
        _fsync_dir(path.parent)
        retention_checkpoint("detached", trash)
        shutil.rmtree(trash)
        _fsync_dir(path.parent)
        report["removed"].append(path)
    except OSError as error:
        report["errors"].append(f"Cannot finish recovery retention for {path}: {error}")
        report["retained"].append(trash if trash.exists() else path)


def _prune_document(store, document_id, max_generations, cutoff, report):
    """Called under the document lock, which current() also uses reentrantly."""
    folder = store._document(document_id)
    current = store.current(document_id)
    if current is None:
        report["errors"].append(f"No complete current recovery in {folder}; nothing pruned.")
        return
    current_id = current.manifest["bundle_id"]
    bundles = folder / "bundles"
    valid = []
    for path in sorted(bundles.iterdir()):
        if not _UUID.fullmatch(path.name):
            continue
        try:
            valid.append((_read_owned_bundle(path, document_id), path))
        except (SceneError, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            report["retained"].append(path)
            report["errors"].append(f"Preserved recovery {path}: {error}")
    # Count includes the current generation, even when its timestamp is older
    # than an orphan which was completed without publishing its pointer.
    keep = {current_id}
    for _, path in sorted(valid, reverse=True):
        if len(keep) >= max_generations:
            break
        keep.add(path.name)
    for captured, path in valid:
        if path.name == current_id or (path.name in keep and captured >= cutoff):
            report["retained"].append(path)
        else:
            _remove_bundle(path, report)


def prune_store(store, *, max_generations=5, max_age_days=30, now=None):
    """Apply age/count limits per document, preserving each valid current head.

    Returns removed/retained Path lists and diagnostic strings. Corrupt document
    pointers stop pruning that document. Foreign names, symbolic links and
    interrupted staging/trash directories are never traversed or removed.
    """
    max_generations, cutoff = _limits(max_generations, max_age_days, now)
    report = _report()
    if not store.root.exists():
        return report
    for folder in sorted(store.root.iterdir()):
        if not _UUID.fullmatch(folder.name):
            continue
        try:
            if folder.is_symlink() or not folder.is_dir():
                raise SceneError("Recovery document is not an owned regular directory.")
            safe_folder = store._document(folder.name)
            with locked(safe_folder):
                _prune_document(store, folder.name, max_generations, cutoff, report)
        except (SceneError, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
            report["retained"].append(folder)
            report["errors"].append(f"Preserved recovery document {folder}: {error}")
    return report


def cleanup_saved(store, document_id):
    """Dismiss a durably saved document's current capture and prune older ones.

    The caller must invoke this only after the complete manual save succeeded.
    Dismissal keeps the latest usable recovery bytes; it only hides that exact
    generation from startup discovery. Other documents are never inspected.
    """
    report = _report()
    try:
        folder = store._document(document_id)
        if not folder.exists():
            return report
        with locked(folder):
            capture = store.current(document_id)
            if capture is None:
                return report
            store.dismiss(document_id, capture.manifest["bundle_id"])
            _prune_document(store, document_id, 1, datetime.max.replace(tzinfo=timezone.utc), report)
    except (SceneError, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        report["errors"].append(f"Cannot clean saved recovery {document_id}: {error}")
    return report


__all__ = ["prune_store", "cleanup_saved"]
