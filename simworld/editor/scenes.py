"""Versioned scene envelopes around engine saves and editor-only metadata."""

from __future__ import annotations

from copy import deepcopy
from contextlib import ExitStack
import json
import gzip
import os
import shutil
import tempfile
import zlib
from zipfile import BadZipFile
from os import PathLike
from pathlib import Path

import numpy as np

from .. import BUILTIN_MODULES, World
from ..errors import SimWorldError
from ..serialization import FORMAT, world_to_dict, world_from_dict, _encode_array, _decode_array
from ..registry import COMPONENTS, FieldInfo
from .errors import SceneError
from .fields import coerce_value
from .schema import SchemaStore

SCENE_FORMAT = "simworld-scene"
SCENE_VERSION = 1
SCENE_SUFFIX = ".scene.json"
MIGRATIONS = {}
__all__ = ["SCENE_FORMAT", "SCENE_VERSION", "SCENE_SUFFIX", "MIGRATIONS", "new_world", "scene_to_dict", "migrate_scene"]
__all__ += ["scene_from_dict", "load_scene", "save_scene"]
__all__ += ["RecentFiles"]


def new_world(width=64, height=64, *, seed=0, builtin=True, terrain=True):
    world = World(width, height, seed=seed, modules=BUILTIN_MODULES if builtin else ())
    if terrain:
        world.define_terrain("land", 0, color=(90, 140, 70))
        world.fill_terrain("land")
    return world


def scene_to_dict(world, schemas=None, *, name="", editor=None):
    try:
        if not isinstance(name, str) or (editor is not None and not isinstance(editor, dict)):
            raise SceneError("Scene name must be text and editor metadata must be a dictionary.")
        metadata = deepcopy({} if editor is None else editor)
        metadata["system_order"] = {sd.name: sd.order for sd in world._systems.values() if sd.order != sd.base_order}
        data = {"format": SCENE_FORMAT, "scene_version": SCENE_VERSION, "name": name,
                "editor": metadata, "schemas": [] if schemas is None else schemas.to_list(),
                "world": world_to_dict(world)}
        json.dumps(data, allow_nan=False)
        return data
    except (SimWorldError, TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, SceneError):
            raise
        raise SceneError(f"Cannot describe scene: {exc}") from exc


def migrate_scene(data):
    if not isinstance(data, dict):
        raise SceneError("Scene data must be a dictionary.")
    data = deepcopy(data)
    if data.get("format") == FORMAT:
        data = {"format": SCENE_FORMAT, "scene_version": SCENE_VERSION, "name": "",
                "editor": {}, "schemas": [], "world": data}
    if data.get("format") != SCENE_FORMAT:
        raise SceneError(f"Expected scene format {SCENE_FORMAT!r} or a plain world.")
    version = data.get("scene_version")
    if type(version) is not int or version < 0:
        raise SceneError("Scene version must be a nonnegative integer.")
    if version > SCENE_VERSION:
        raise SceneError(f"Scene version {version} is newer than supported version {SCENE_VERSION}.")
    while version < SCENE_VERSION:
        migrate = MIGRATIONS.get(version)
        if migrate is None:
            raise SceneError(f"No migration from scene version {version}.")
        try:
            data = migrate(data)
        except Exception as exc:
            raise SceneError(f"Scene migration from version {version} failed: {exc}") from exc
        if not isinstance(data, dict) or type(data.get("scene_version")) is not int or data["scene_version"] != version + 1:
            raise SceneError("Scene migration must advance exactly one version.")
        version += 1
    if (data.get("format") != SCENE_FORMAT or not isinstance(data.get("name", ""), str)
            or not isinstance(data.get("editor", {}), dict) or not isinstance(data.get("schemas", []), list)
            or not isinstance(data.get("world"), dict)):
        raise SceneError("Malformed scene envelope.")
    data.setdefault("name", "")
    data.setdefault("editor", {})
    data.setdefault("schemas", [])
    return data


def scene_from_dict(data, schemas=None, *, plugins=(), base=None):
    """Load schema/plugin definitions before world data; base is a scene folder."""
    store = SchemaStore() if schemas is None else schemas
    registry_before, schemas_before = dict(COMPONENTS.items()), dict(store.schemas)
    try:
        data = migrate_scene(data)
        metadata = deepcopy(data["editor"])
        if isinstance(plugins, (str, bytes, PathLike)):
            raise SceneError("Pass plugin directories as a collection.")
        saved_dirs = metadata.get("plugin_dirs", [])
        if not isinstance(saved_dirs, list) or any(not isinstance(p, str) or not p for p in saved_dirs):
            raise SceneError("editor.plugin_dirs must be a list of directory paths.")
        folder = Path.cwd() if base is None else Path(base)
        dirs = list(dict.fromkeys([str(Path(p).resolve()) for p in plugins]
                                 + [str((folder / p).resolve()) for p in saved_dirs]))
        orders = metadata.get("system_order", {})
        if not isinstance(orders, dict) or any(not isinstance(key, str) for key in orders):
            raise SceneError("editor.system_order must be a dictionary.")
        orders = {key: coerce_value(FieldInfo("order", "float"), value) for key, value in orders.items()}
        store.load_list(data["schemas"])
        _resolve_arrays(data["world"], folder)
        world = world_from_dict(data["world"], plugins=dirs)
        for name, order in orders.items():
            if name not in world._systems:
                raise SceneError(f"Saved system order refers to unknown system {name!r}.")
            world._systems[name].order = order
        world.scheduler._sorted = None
        return world, metadata
    except (SimWorldError, OSError, KeyError, TypeError, ValueError, IndexError, AttributeError,
            OverflowError, BadZipFile, EOFError, zlib.error) as exc:
        COMPONENTS._items.clear()
        COMPONENTS._items.update(registry_before)
        store.schemas.clear()
        store.schemas.update(schemas_before)
        if isinstance(exc, SceneError):
            raise
        raise SceneError(f"Scene data is malformed: {exc}") from exc


def load_scene(path, schemas=None, *, plugins=()):
    path = Path(path)
    try:
        opener = gzip.open if path.suffix == ".gz" else open
        with opener(path, "rt", encoding="utf-8") as stream:
            data = json.load(stream)
    except (OSError, UnicodeError, ValueError, EOFError, zlib.error) as exc:
        raise SceneError(f"Cannot load scene {path}: {exc}") from exc
    return scene_from_dict(data, schemas, plugins=plugins, base=path.parent)


def _scene_stem(path):
    name = path.name.removesuffix(".gz")
    return name[:-len(SCENE_SUFFIX)] if name.endswith(SCENE_SUFFIX) else Path(name).stem


def _sidecar_path(path):
    return path.with_name(_scene_stem(path) + ".layers.npz")


def _resolve_arrays(world_data, folder):
    with ExitStack() as stack:
        archives = {}
        for layer in world_data["layers"]:
            ref = layer["array"]
            if not isinstance(ref, dict) or "sidecar" not in ref:
                continue
            if not isinstance(ref["sidecar"], str) or not isinstance(ref.get("key"), str):
                raise SceneError("Malformed layer sidecar reference.")
            path = (folder / ref["sidecar"]).resolve()
            if path not in archives:
                loaded = np.load(path, allow_pickle=False)
                if not isinstance(loaded, np.lib.npyio.NpzFile):
                    raise SceneError("Layer sidecar must be an NPZ archive.")
                archives[path] = stack.enter_context(loaded)
            layer["array"] = _encode_array(archives[path][ref["key"]])


def _scene_payload(world, path, schemas, name, editor, layers):
    if layers not in ("embedded", "sidecar"):
        raise SceneError("Layer mode must be embedded or sidecar.")
    data = scene_to_dict(world, schemas, name=_scene_stem(path) if name is None else name, editor=editor)
    arrays = {}
    if layers == "sidecar":
        for i, layer in enumerate(data["world"]["layers"]):
            key = f"layer{i}"
            arrays[key] = _decode_array(layer["array"])
            layer["array"] = {"sidecar": _sidecar_path(path).name, "key": key}
    return data, arrays


def save_scene(world, path, schemas=None, *, name=None, editor=None, layers="embedded"):
    path = Path(path)
    staged, backup, sidecar_written, preserve_backup = [], None, False, False
    sidecar = _sidecar_path(path)
    try:
        metadata = deepcopy({} if editor is None else editor)
        if not isinstance(metadata, dict):
            raise SceneError("Editor metadata must be a dictionary.")
        plugin_dirs = world.plugin_dirs or metadata.get("plugin_dirs", [])
        if not isinstance(plugin_dirs, list) or any(not isinstance(p, (str, PathLike)) for p in plugin_dirs):
            raise SceneError("Plugin directories must be a list of paths.")
        metadata["plugin_dirs"] = list(dict.fromkeys(os.path.relpath(Path(p).resolve(), path.parent.resolve()) for p in plugin_dirs))
        data, arrays = _scene_payload(world, path, schemas, name, metadata, layers)
        text = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        payload = text.encode("utf-8")
        if path.suffix == ".gz":
            payload = gzip.compress(payload)
        path.parent.mkdir(parents=True, exist_ok=True)
        def temporary():
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as stream:
                candidate = Path(stream.name)
            staged.append(candidate)
            return candidate
        scene_temp = temporary()
        scene_temp.write_bytes(payload)
        if layers == "sidecar":
            array_temp = temporary()
            with array_temp.open("wb") as stream:
                np.savez_compressed(stream, **arrays)
            if sidecar.exists():
                backup = temporary()
                shutil.copyfile(sidecar, backup)
            os.replace(array_temp, sidecar)
            sidecar_written = True
        try:
            os.replace(scene_temp, path)
        except BaseException:
            if sidecar_written:
                try:
                    if backup is not None:
                        os.replace(backup, sidecar)
                    else:
                        sidecar.unlink(missing_ok=True)
                except OSError as rollback_error:
                    preserve_backup = backup is not None
                    raise SceneError(f"Scene commit failed; sidecar recovery copy retained at {backup}: {rollback_error}") from rollback_error
            raise
        if layers == "embedded":
            try:
                sidecar.unlink(missing_ok=True)
            except OSError:
                pass  # The committed embedded scene is valid; an orphan is harmless.
    except (SimWorldError, OSError, TypeError, ValueError, UnicodeError) as exc:
        if isinstance(exc, SceneError):
            raise
        raise SceneError(f"Cannot save scene {path}: {exc}") from exc
    finally:
        for candidate in staged:
            if preserve_backup and candidate == backup:
                continue
            try:
                candidate.unlink(missing_ok=True)
            except OSError:
                pass
    return path


class RecentFiles:
    """Best-effort user configuration, independent of scene/world operations."""

    def __init__(self, path=None, limit=10):
        if type(limit) is not int or limit < 1:
            raise ValueError("Recent-file limit must be a positive integer.")
        self.path = self.default_path() if path is None else Path(path)
        self.limit, self.paths = limit, []
        self.load()

    @staticmethod
    def default_path():
        root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return root / "simworld-editor" / "recent.json"

    @staticmethod
    def _canonical(path):
        return str(Path(path).expanduser().resolve())

    def load(self):
        self.paths = []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                for p in data:
                    if not isinstance(p, str) or not p:
                        continue
                    try:
                        canonical = self._canonical(p)
                    except (OSError, ValueError, TypeError, RuntimeError):
                        continue
                    if canonical not in self.paths:
                        self.paths.append(canonical)
                    if len(self.paths) == self.limit:
                        break
        except (OSError, ValueError, TypeError):
            pass
        return list(self.paths)

    def _save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.paths, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except (OSError, UnicodeError):
            pass

    def add(self, path):
        path = self._canonical(path)
        self.paths = [path, *(p for p in self.paths if p != path)][:self.limit]
        self._save()
        return path

    def remove(self, path):
        path = self._canonical(path)
        self.paths = [p for p in self.paths if p != path]
        self._save()

    def existing(self):
        return [p for p in self.paths if Path(p).exists()]
