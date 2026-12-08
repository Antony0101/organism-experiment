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
from io import BytesIO
from uuid import uuid4
from zipfile import BadZipFile
from os import PathLike
from pathlib import Path

import numpy as np

from .. import BUILTIN_MODULES, World
from ..errors import SimWorldError
from ..serialization import FORMAT, world_to_dict, world_from_dict, _encode_array, _decode_array
from ..registry import COMPONENTS, FieldInfo
from ..system_overrides import collect_system_overrides, prepare_system_overrides
from .errors import SceneError
from .fields import coerce_value
from .schema import SchemaStore
from .save_transaction import read_guard, commit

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
        schedule = collect_system_overrides(world)
        metadata["system_schedule"] = schedule
        metadata["system_order"] = {key: record["values"]["order"] for key, record in schedule["systems"].items()
                                    if "order" in record["values"]}
        data = {"format": SCENE_FORMAT, "scene_version": SCENE_VERSION, "name": name,
                "editor": metadata, "schemas": [] if schemas is None else schemas.to_list(),
                "world": world_to_dict(world)}
        # Scene-relative plugin directories are authoritative. Runtime file paths
        # are redundant and become stale when a project is moved. Legacy scenes
        # remain accepted; world_from_dict never executes their saved file paths.
        for module in data['world']['modules']:
            if module['name'].startswith('plugin:'):
                module['options'].pop('file', None)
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
        if "system_schedule" in metadata:
            assignments = prepare_system_overrides(world, metadata["system_schedule"])
            expected_orders = {definition.name: values["order"] for definition, values in assignments if "order" in values}
            if "system_order" in metadata and orders != expected_orders:
                raise SceneError("editor.system_order conflicts with editor.system_schedule; review the duplicated overrides.")
        else:
            assignments = []
            for name, order in orders.items():
                if name not in world._systems:
                    raise SceneError(f"Saved system order refers to unknown system {name!r}.")
                assignments.append((world._systems[name], {"order": order}))
        for definition, values in assignments:
            for property, value in values.items():
                setattr(definition, property, value)
        if assignments:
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
        with read_guard(path):
            opener = gzip.open if path.suffix == ".gz" else open
            with opener(path, "rt", encoding="utf-8") as stream:
                data = json.load(stream)
            return scene_from_dict(data, schemas, plugins=plugins, base=path.parent)
    except (OSError, UnicodeError, ValueError, EOFError, zlib.error) as exc:
        raise SceneError(f"Cannot load scene {path}: {exc}") from exc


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


def _scene_payload(world, path, schemas, name, editor, layers, *, sidecar=None):
    if layers not in ("embedded", "sidecar"):
        raise SceneError("Layer mode must be embedded or sidecar.")
    data = scene_to_dict(world, schemas, name=_scene_stem(path) if name is None else name, editor=editor)
    arrays = {}
    if layers == "sidecar":
        for i, layer in enumerate(data["world"]["layers"]):
            key = f"layer{i}"
            arrays[key] = _decode_array(layer["array"])
            layer["array"] = {"sidecar": (sidecar or _sidecar_path(path)).name, "key": key}
    return data, arrays


def _sidecar_refs(path):
    """Inspect serialized references without registering schemas/executing code."""
    try:
        payload = path.read_bytes()
        data = json.loads(gzip.decompress(payload) if path.suffix == ".gz" else payload)
        if data.get("format") != SCENE_FORMAT:
            return set()
        return {layer["array"]["sidecar"] for layer in data["world"]["layers"]
                if isinstance(layer.get("array"), dict) and "sidecar" in layer["array"]}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, EOFError):
        return set()


def _other_sidecar_refs(path):
    refs = set()
    if path.parent.exists():
        for sibling in path.parent.iterdir():
            if sibling != path and sibling.is_file() and sibling.suffix in (".json", ".gz"):
                refs.update(_sidecar_refs(sibling))
    return refs


def save_scene(world, path, schemas=None, *, name=None, editor=None, layers="embedded", project=None,
               project_prefabs=False, plugin_dirs=None):
    """Save scene/arrays and optional project members as one recoverable commit."""
    path = Path(path).resolve()
    try:
        with read_guard(path) as root:
            if project is not None and (root != project.root or not path.is_relative_to(project.root)):
                raise SceneError("Project save destination must be inside its project root.")
            metadata = deepcopy({} if editor is None else editor)
            if not isinstance(metadata, dict):
                raise SceneError("Editor metadata must be a dictionary.")
            plugin_dirs = (world.plugin_dirs or metadata.get("plugin_dirs", [])) if plugin_dirs is None else plugin_dirs
            if not isinstance(plugin_dirs, list) or any(not isinstance(p, (str, PathLike)) for p in plugin_dirs):
                raise SceneError("Plugin directories must be a list of paths.")
            metadata["plugin_dirs"] = list(dict.fromkeys(os.path.relpath(Path(p).resolve(), path.parent) for p in plugin_dirs))
            own_refs, other_refs = _sidecar_refs(path), _other_sidecar_refs(path)
            sidecar = _sidecar_path(path)
            if sidecar.name in other_refs or (sidecar.exists() and sidecar.name not in own_refs):
                # Gzip/plain siblings can share a legacy stem. Never overwrite
                # an archive belonging to a different scene/unrecognized file.
                sidecar = path.with_name(_scene_stem(path) + "." + uuid4().hex + ".layers.npz")
            data, arrays = _scene_payload(world, path, schemas, name, metadata, layers, sidecar=sidecar)
            payload = (json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
            if path.suffix == ".gz":
                payload = gzip.compress(payload)
            changes = {}
            if layers == "sidecar":
                stream = BytesIO()
                np.savez_compressed(stream, **arrays)
                changes[sidecar] = stream.getvalue()
            changes[path] = payload
            # Remove only recognized archives exclusively referenced by this
            # scene; unrelated/shared NPZ files are never swept by basename.
            prefix = _scene_stem(path)
            for reference in own_refs - other_refs:
                owned = reference == prefix + ".layers.npz" or (
                    reference.startswith(prefix + ".") and reference.endswith(".layers.npz")
                    and len(reference[len(prefix)+1:-len(".layers.npz")]) == 32
                    and all(c in "0123456789abcdef" for c in reference[len(prefix)+1:-len(".layers.npz")]))
                if owned and Path(reference).name == reference and (layers == "embedded" or reference != sidecar.name):
                    changes[path.parent / reference] = None
            next_meta = None
            if project is not None:
                if schemas is not None:
                    changes.update(schemas.save_payloads(project.schemas_dir))
                if project_prefabs:
                    changes.update(project.prefab_payloads(world.prefabs))
                next_meta = deepcopy(project.meta)
                if path.parent == project.scenes_dir.resolve() and not next_meta.get("main_scene"):
                    next_meta["main_scene"] = path.relative_to(project.root).as_posix()
                type(project)(project.root, next_meta)  # Validate without publishing metadata.
                changes[project.root / "project.json"] = (json.dumps(next_meta, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
            commit(root, changes)
            if next_meta is not None:
                project.meta = next_meta
    except (SimWorldError, OSError, TypeError, ValueError, UnicodeError) as exc:
        if isinstance(exc, SceneError):
            raise
        raise SceneError(f"Cannot save scene {path}: {exc}") from exc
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
