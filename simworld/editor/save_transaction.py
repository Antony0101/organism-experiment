"""Recoverable, root-local file replacement for editor scene/project saves.

Before-images and after-images remain immutable until recovery/cleanup finishes.
Readers use the same OS lock and recover before observing project members.
"""
from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import logging
import os
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import threading
from uuid import uuid4

from .errors import SceneError

JOURNAL = ".simworld-save-journal"
LOCK = ".simworld-save.lock"
FORMAT = "simworld-save-transaction"
_locks = {}
_mutex = threading.Lock()
_local = threading.local()


def checkpoint(event, root, target=None):
    """Fault-injection boundary; production saves perform no extra work here."""


def transaction_root(path, *, directory=False):
    path = Path(path).resolve()
    folder = path if directory else path.parent
    for candidate in (folder, *folder.parents):
        if (candidate / "project.json").is_file():
            return candidate
    return folder


def _fsync_dir(path):
    # Windows does not expose directory fsync through os.open. File flushing and
    # atomic replacement still apply; power-loss durability is platform-specific.
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


@contextmanager
def locked(root):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with _mutex:
        mutex = _locks.setdefault(root, threading.RLock())
    with mutex:
        held = getattr(_local, "held", {})
        if root in held:
            yield
            return
        lock_path = root / LOCK
        if lock_path.is_symlink():
            raise SceneError(f"Save lock cannot be a symbolic link: {lock_path}")
        stream = lock_path.open("a+b")
        acquired = False
        try:
            if os.name == "nt":
                import msvcrt
                stream.seek(0, os.SEEK_END)
                if stream.tell() == 0:
                    stream.write(b"\0")
                    stream.flush()
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            acquired = True
            held[root] = stream
            _local.held = held
            yield
        except (BlockingIOError, PermissionError) as exc:
            raise SceneError(f"Save/recovery is busy or inaccessible in {root}: {exc}") from exc
        finally:
            if acquired:
                held.pop(root, None)
                if os.name == "nt":
                    import msvcrt
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
            stream.close()


def _target(root, relative):
    if not isinstance(relative, str) or "\\" in relative:
        raise SceneError("Invalid save-journal target.")
    name = PurePosixPath(relative)
    if name.is_absolute() or not name.parts or any(p in (".", "..") or p.startswith(".simworld-save") for p in name.parts):
        raise SceneError("Save-journal target escapes its owned root.")
    target = root.joinpath(*name.parts)
    if target.is_symlink() or not target.resolve().is_relative_to(root):
        raise SceneError("Save-journal target escapes its owned root or is a symbolic link.")
    return target


def _role(root, path):
    """Limit journals to scene/project data, never executable project source."""
    relative = path.relative_to(root)
    if relative.as_posix() == 'project.json':
        return 'project'
    if relative.parts[0] == 'schemas' and len(relative.parts) == 2 and path.suffix == '.json':
        return 'schema'
    if relative.parts[0] == 'prefabs' and len(relative.parts) == 2 and path.suffix == '.json':
        return 'prefab'
    if path.name.endswith('.layers.npz'):
        return 'layers'
    if path.name.endswith(('.json', '.json.gz')) and relative.parts[0] not in ('plugins', 'prefabs', 'schemas'):
        return 'scene'
    raise SceneError(f'Unsupported save-journal member: {relative}')


def _write(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    _fsync_dir(path.parent)


def _replace(path, payload):
    if payload is None:
        if path.exists():
            path.unlink()
            _fsync_dir(path.parent)
        return
    if path.is_file() and path.read_bytes() == payload:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".simworld-write-", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _fsync_dir(path.parent)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _manifest(journal, data):
    _replace(journal / "manifest.json", (json.dumps(data, sort_keys=True, indent=2) + "\n").encode())


def _cleanup(root):
    # Detach the finished journal atomically before recursive cleanup. A crash
    # while deleting payloads must not leave a corrupt *active* manifest.
    trash = root / (".simworld-save-complete-" + uuid4().hex)
    os.replace(root / JOURNAL, trash)
    _fsync_dir(root)
    shutil.rmtree(trash)


def _read_manifest(root):
    journal = root / JOURNAL
    if journal.is_symlink():
        raise SceneError("Save journal cannot be a symbolic link.")
    try:
        data = json.loads((journal / "manifest.json").read_text(encoding="utf-8"))
        if (data.get("format") != FORMAT or type(data.get("version")) is not int or data["version"] != 1
                or data.get("state") not in ("prepared", "committed") or not isinstance(data.get("entries"), list)):
            raise ValueError("unsupported manifest")
        prepared, seen = [], set()
        for index, entry in enumerate(data["entries"]):
            target = _target(root, entry["target"])
            if entry.get('role') != _role(root, target):
                raise ValueError('invalid member role')
            if target in seen:
                raise ValueError("duplicate target")
            seen.add(target)
            values = {}
            for phase in ("before", "after"):
                spec = entry[phase]
                if spec is None:
                    values[phase] = None
                    continue
                if spec["file"] != f"{phase}/{index}":
                    raise ValueError("invalid payload name")
                payload_path = journal / spec["file"]
                if payload_path.is_symlink() or not payload_path.resolve().is_relative_to(journal):
                    raise ValueError("payload escapes journal")
                payload = payload_path.read_bytes()
                if sha256(payload).hexdigest() != spec["sha256"]:
                    raise ValueError("payload checksum mismatch")
                values[phase] = payload
            prepared.append((target, values))
        return data, prepared
    except (OSError, ValueError, TypeError, AttributeError, KeyError) as exc:
        raise SceneError(f"Save journal is incomplete or corrupt; preserved at {journal}: {exc}") from exc


def recover_locked(root):
    """Recover under the root lock; never load a partially recovered project."""
    root = Path(root).resolve()
    journal = root / JOURNAL
    if not journal.exists():
        return
    if not (journal / "manifest.json").exists():
        # Destinations cannot change before the prepared manifest is durable.
        if journal.is_symlink():
            raise SceneError("Save journal cannot be a symbolic link.")
        _cleanup(root)
        return
    data, prepared = _read_manifest(root)
    phase = "after" if data["state"] == "committed" else "before"
    try:
        for index, (path, values) in enumerate(prepared):
            _replace(path, values[phase])
            checkpoint(f"recover.{phase}.{index}", root, path)
        _cleanup(root)
    except OSError as exc:
        raise SceneError(f"Cannot recover save; journal retained at {journal}: {exc}") from exc


@contextmanager
def read_guard(path, *, directory=False):
    root = transaction_root(path, directory=directory)
    with locked(root):
        recover_locked(root)
        yield root


def commit(root, changes):
    """Commit {absolute destination: bytes or None}; None deletes owned files."""
    root = Path(root).resolve()
    with locked(root):
        recover_locked(root)
        entries, payloads = [], []
        for destination, after in changes.items():
            path = Path(destination)
            relative = path.relative_to(root).as_posix()
            path = _target(root, relative)
            if after is not None and not isinstance(after, bytes):
                raise TypeError("Save payloads must be bytes or None.")
            before = path.read_bytes() if path.exists() else None
            if before != after:
                payloads.append((path, before, after))
        if not payloads:
            return
        journal = root / JOURNAL
        journal.mkdir()
        _fsync_dir(root)
        committed = False
        try:
            for index, (path, before, after) in enumerate(payloads):
                entry = {"target": path.relative_to(root).as_posix(), "role": _role(root, path)}
                for phase, value in (("before", before), ("after", after)):
                    entry[phase] = None
                    if value is not None:
                        file = f"{phase}/{index}"
                        _write(journal / file, value)
                        entry[phase] = {"file": file, "sha256": sha256(value).hexdigest()}
                        checkpoint(f"payload.{phase}.{index}", root, path)
                entries.append(entry)
            data = {"format": FORMAT, "version": 1, "state": "prepared", "entries": entries}
            _manifest(journal, data)
            _fsync_dir(root)
            checkpoint("prepared", root)
            for index, (path, before, after) in enumerate(payloads):
                _replace(path, after)
                checkpoint(f"apply.{index}", root, path)
            data["state"] = "committed"
            _manifest(journal, data)
            committed = True
            checkpoint("committed", root)
        except BaseException:
            if not committed:
                recover_locked(root)
                raise
            # All destinations and the commit marker are durable. Cleanup failure
            # must not report that this successful save was rolled back.
            logging.getLogger(__name__).warning("Committed save retained its journal at %s", journal, exc_info=True)
        try:
            checkpoint("cleanup", root)
            _cleanup(root)
        except OSError:
            logging.getLogger(__name__).warning("Committed save retained its journal at %s", journal, exc_info=True)
