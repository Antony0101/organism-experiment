"""Project folder metadata, safe file names and validated prefab files."""

from __future__ import annotations

from copy import deepcopy
import json
import os
from pathlib import Path
import tempfile
import keyword
from weakref import WeakKeyDictionary

from .errors import ProjectError
from .scenes import SCENE_SUFFIX
from ..errors import SimWorldError
from ..world import World
from .save_transaction import read_guard

PROJECT_FORMAT = "simworld-project"
PROJECT_VERSION = 1
PROJECT_FILE = "project.json"
PREFAB_FORMAT = "simworld-prefab"
PLUGIN_TEMPLATE = '''"""Project simulation system."""
from simworld import system

@system(stage="update", order=50)
def {name}_update(world):
    """Update project behaviour once per tick."""
    pass
'''
__all__ = ["PROJECT_FORMAT", "PROJECT_VERSION", "PROJECT_FILE", "PREFAB_FORMAT", "PLUGIN_TEMPLATE", "is_project", "ProjectManager"]


def is_project(folder):
    return (Path(folder) / PROJECT_FILE).is_file()


def _file_name(name):
    if (not isinstance(name, str) or not name.strip() or name.startswith(".")
            or any(c in name for c in "/\\:\x00")):
        raise ProjectError(f"Invalid project file name {name!r}.")
    return name


def _write_json(path, data):
    temp = None
    try:
        text = json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as stream:
            temp = Path(stream.name)
            stream.write(text.encode("utf-8"))
        os.replace(temp, path)
    except (OSError, TypeError, ValueError, UnicodeError) as exc:
        raise ProjectError(f"Cannot write {path}: {exc}") from exc
    finally:
        if temp is not None:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass


def _validated_prefab(name, spec):
    try:
        scratch = World(1, 1)
        scratch.define_prefab(name, spec)
        prepared = scratch.prefabs[name]
        json.dumps(prepared, allow_nan=False)
        return prepared
    except (SimWorldError, TypeError, ValueError) as exc:
        raise ProjectError(f"Invalid prefab {name!r}: {exc}") from exc


class ProjectManager:
    def __init__(self, root, meta):
        self.root = Path(root).resolve()
        self.meta = deepcopy(meta)
        self._plugin_mtimes = WeakKeyDictionary()
        self._validate_meta()

    def _validate_meta(self):
        if not isinstance(self.meta, dict) or self.meta.get("format") != PROJECT_FORMAT:
            raise ProjectError(f"Expected project format {PROJECT_FORMAT!r}.")
        version = self.meta.get("project_version")
        if type(version) is not int or version != PROJECT_VERSION:
            raise ProjectError(f"Unsupported project version {version!r}; supported version is {PROJECT_VERSION}.")
        if not isinstance(self.meta.get("name"), str):
            raise ProjectError("Project name must be text.")
        main = self.meta.get("main_scene")
        if main:
            self._main_path(main)
        elif main not in (None, ""):
            raise ProjectError("main_scene must be a scene path.")

    @classmethod
    def create(cls, root, name=None):
        root = Path(root).resolve()
        if (root / PROJECT_FILE).exists():
            raise ProjectError(f"A project already exists in {root}.")
        meta = {"format": PROJECT_FORMAT, "project_version": PROJECT_VERSION,
                "name": root.name if name is None else name, "main_scene": ""}
        project = cls(root, meta)
        try:
            payload = (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            root.mkdir(parents=True, exist_ok=True)
            for folder in ("scenes", "prefabs", "plugins", "schemas"):
                (root / folder).mkdir(exist_ok=True)
            with (root / PROJECT_FILE).open("xb") as stream:
                stream.write(payload)
        except (OSError, TypeError, ValueError, UnicodeError) as exc:
            raise ProjectError(f"Cannot create project {root}: {exc}") from exc
        return project

    @classmethod
    def open(cls, root):
        root = Path(root).resolve()
        try:
            with read_guard(root, directory=True):
                meta = json.loads((root / PROJECT_FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError, UnicodeError) as exc:
            raise ProjectError(f"Cannot open project {root}: {exc}") from exc
        return cls(root, meta)

    @property
    def name(self):
        return self.meta["name"]

    @property
    def scenes_dir(self):
        return self.root / "scenes"

    @property
    def prefabs_dir(self):
        return self.root / "prefabs"

    @property
    def plugins_dir(self):
        return self.root / "plugins"

    @property
    def schemas_dir(self):
        return self.root / "schemas"

    def scene_path(self, name):
        name = _file_name(name)
        if not (name.endswith(SCENE_SUFFIX) or name.endswith(SCENE_SUFFIX + ".gz")):
            name += SCENE_SUFFIX
        return self.scenes_dir / name

    def _main_path(self, main):
        if not isinstance(main, str) or not main.startswith("scenes/"):
            raise ProjectError("main_scene must be a path inside scenes/.")
        path = self.scene_path(main[len("scenes/"):])
        if not path.resolve().is_relative_to(self.scenes_dir.resolve()):
            raise ProjectError("main_scene escapes the project scene folder.")
        return path

    def scenes(self):
        return sorted([*self.scenes_dir.glob("*" + SCENE_SUFFIX), *self.scenes_dir.glob("*" + SCENE_SUFFIX + ".gz")])

    def main_scene_path(self):
        main = self.meta.get("main_scene")
        return self._main_path(main) if main else next(iter(self.scenes()), None)

    def save_meta(self):
        self._validate_meta()
        _write_json(self.root / PROJECT_FILE, self.meta)

    def _prefab_path(self, name):
        return self.prefabs_dir / (_file_name(name) + ".json")

    def prefab_names(self):
        return sorted(path.stem for path in self.prefabs_dir.glob("*.json") if path.is_file())

    def read_prefab(self, name):
        path = self._prefab_path(name)
        try:
            with read_guard(self.root, directory=True):
                data = json.loads(path.read_text(encoding="utf-8"))
                if (not isinstance(data, dict) or data.get("format") != PREFAB_FORMAT
                        or data.get("name") != name or "components" not in data):
                    raise ProjectError(f"Malformed prefab file {path}.")
                return _validated_prefab(name, data["components"])
        except (OSError, ValueError, UnicodeError) as exc:
            raise ProjectError(f"Cannot read prefab {path}: {exc}") from exc

    def save_prefab(self, name, spec):
        path = self._prefab_path(name)
        prepared = _validated_prefab(name, spec)
        _write_json(path, {"format": PREFAB_FORMAT, "name": name, "components": prepared})
        return path

    def prefab_payloads(self, prefabs):
        """Stage current templates and remove only recognized absent prefab files."""
        changes = {}
        for name, spec in prefabs.items():
            path = self._prefab_path(name)
            if path.exists():
                try:
                    previous = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError) as error:
                    raise ProjectError(f"Cannot replace an unrecognized prefab file: {path}") from error
                if not isinstance(previous, dict) or previous.get("format") != PREFAB_FORMAT or previous.get("name") != name:
                    raise ProjectError(f"Cannot replace an unrelated file with a prefab: {path}")
            # World templates were validated when authored. Persistence must not
            # instantiate custom components or re-run their default factories.
            payload = {"format": PREFAB_FORMAT, "name": name, "components": deepcopy(spec)}
            changes[path] = (json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")
        for path in self.prefabs_dir.glob("*.json"):
            if path.stem not in prefabs:
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if isinstance(data, dict) and data.get("format") == PREFAB_FORMAT and data.get("name") == path.stem:
                    changes[path] = None
        return changes

    def update_settings(self, *, name, main_scene):
        """Commit project identity/startup scene without altering the open scene."""
        from .save_transaction import commit
        if not isinstance(name, str) or not name.strip():
            raise ProjectError("Enter a nonempty project name.")
        updated = {**self.meta, "name": name.strip(), "main_scene": main_scene}
        candidate = type(self)(self.root, updated)
        if main_scene and not candidate.main_scene_path().is_file():
            raise ProjectError("Choose an existing scene inside the project's scenes folder.")
        with read_guard(self.root, directory=True) as root:
            self.require_current()
            commit(root, {self.root / PROJECT_FILE:
                          (json.dumps(updated, ensure_ascii=False, allow_nan=False, indent=2) + "\n").encode("utf-8")})
        self.meta = updated
        return self

    def require_current(self):
        """Reject overwriting project metadata changed by another editor."""
        if type(self).open(self.root).meta != self.meta:
            raise ProjectError("Project metadata changed on disk. Reopen the project before updating it.")

    def delete_prefab_file(self, name):
        try:
            self._prefab_path(name).unlink(missing_ok=True)
        except OSError as exc:
            raise ProjectError(f"Cannot delete prefab {name!r}: {exc}") from exc

    def load_prefabs(self, world):
        # Validate the entire batch before publishing any project template.
        with read_guard(self.root, directory=True):
            specs = {name: self.read_prefab(name) for name in self.prefab_names()}
            additions = {name: spec for name, spec in specs.items() if name not in world._prefabs}
            world._prefabs.update(deepcopy(additions))
            return list(additions)

    def load_schemas(self, store):
        return store.load_dir(self.schemas_dir)

    def save_schemas(self, store):
        store.save_dir(self.schemas_dir)

    def plugin_files(self):
        return sorted(p for p in self.plugins_dir.glob("*.py")
                      if p.is_file() and not p.name.startswith("_"))

    def plugin_dirs(self):
        return [self.plugins_dir]

    def load_plugins(self, world):
        names = world.load_plugins(self.plugins_dir)
        self.note_plugins_loaded(world)
        return names

    @staticmethod
    def _mtime(path):
        try:
            return Path(path).stat().st_mtime_ns
        except OSError:
            return None

    def note_plugins_loaded(self, world):
        self._plugin_mtimes[world] = {
            name: self._mtime(world.modules[name].options["file"])
            for name in world.plugin_names()
        }

    def changed_plugins(self, world):
        stamps = self._plugin_mtimes.get(world, {})
        return [name for name in world.plugin_names()
                if name not in stamps or self._mtime(world.modules[name].options["file"]) != stamps[name]]

    def reload_plugin(self, world, name, *, path=None, _source_bytes=None):
        result = world.reload_plugin(name, path=path, _source_bytes=_source_bytes)
        name = name if name.startswith("plugin:") else "plugin:" + name
        self._plugin_mtimes.setdefault(world, {})[name] = self._mtime(world.modules[name].options["file"])
        return result

    def new_plugin_file(self, name, template=None):
        name = _file_name(name)
        stem = name.removesuffix(".py")
        if not stem.isidentifier() or keyword.iskeyword(stem) or stem.startswith("_"):
            raise ProjectError(f"Invalid plugin name {name!r}.")
        path = self.plugins_dir / (stem + ".py")
        try:
            text = PLUGIN_TEMPLATE.format(name=stem) if template is None else template
            payload = text.encode("utf-8")
            self.plugins_dir.mkdir(parents=True, exist_ok=True)
            with path.open("xb") as stream:
                stream.write(payload)
        except (OSError, AttributeError, UnicodeError) as exc:
            raise ProjectError(f"Cannot create plugin {path}: {exc}") from exc
        return path

    def new_scene_world(self, store, w, h, seed=1):
        from .scenes import new_world
        with read_guard(self.root, directory=True):
            self.load_schemas(store)
            world = new_world(w, h, seed=seed)
            self.load_plugins(world)
            self.load_prefabs(world)
            return world

    def load_scene(self, name_or_path, store):
        from .scenes import load_scene
        with read_guard(self.root, directory=True):
            self.load_schemas(store)
            path = Path(name_or_path)
            if not path.is_absolute():
                path = (self.root / path if path.parent != Path(".")
                        else self.scene_path(str(name_or_path)))
            world, meta = load_scene(path, store, plugins=self.plugin_dirs())
            self.load_prefabs(world)
            self.note_plugins_loaded(world)
            return world, meta

    def save_scene(self, world, name, store, *, layers="embedded", editor=None):
        from .scenes import save_scene
        path = self.scene_path(name)
        save_scene(world, path, store, name=Path(name).name.removesuffix(".gz").removesuffix(SCENE_SUFFIX),
                   layers=layers, editor=editor, project=self)
        return path
