"""Build complete project copies before publishing a new project directory."""
from __future__ import annotations

from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
import os
import logging
import shutil
import tempfile

from .errors import ProjectError
from .project import ProjectManager
from .save_transaction import read_guard, _fsync_dir
from .scenes import save_scene


def validate_destination(folder, source=None):
    """A new project must have a new directory outside the source project."""
    raw = Path(folder).expanduser().absolute()
    if raw.is_symlink():
        raise ProjectError("Choose a new project folder, not a symbolic link.")
    target = raw.resolve()
    if target.exists():
        raise ProjectError("That folder already exists. Choose a new folder name; use Save project to update an existing project.")
    if not target.parent.is_dir():
        raise ProjectError("The parent folder does not exist. Choose an existing parent directory.")
    if source is not None and target.is_relative_to(source.root):
        raise ProjectError("Choose a destination outside the current project.")
    if any((parent / "project.json").is_file() for parent in target.parents):
        raise ProjectError("A new project cannot be nested inside another project.")
    return target


def _tree_files(folder):
    if folder.is_symlink():
        raise ProjectError(f"Project copies require regular directories: {folder}")
    if not folder.exists():
        return
    for path in sorted(folder.rglob("*")):
        if ("__pycache__" in path.parts or path.suffix in (".pyc", ".pyo")
                or any(part.startswith('.simworld-save') for part in path.relative_to(folder).parts)):
            continue
        if path.is_symlink():
            raise ProjectError(f"Project copies cannot include symbolic links: {path}")
        if path.is_file():
            yield path
        elif not path.is_dir():
            raise ProjectError(f"Project member is not a regular file: {path}")


def export_project(world, schemas, folder, *, name=None, source=None, scene_path=None,
                   editor=None, layers="embedded"):
    """Save current data and owned files in a staged directory, then rename it.

    No Python source is executed. Existing project scenes and plugin files are
    copied; only the active scene/shared definitions are updated. External flat
    plugin directories are copied into plugins with collision checks. Installed
    Python/package dependencies remain prerequisites rather than copied code.
    """
    target = validate_destination(folder, source)
    name = target.name if name is None else name
    if not isinstance(name, str) or not name.strip():
        raise ProjectError("Enter a nonempty project name.")
    files = {}
    guard = read_guard(source.root, directory=True) if source is not None else nullcontext()
    with guard:
        if source is not None:
            source.require_current()
            for kind in ("scenes", "prefabs", "plugins", "schemas"):
                for path in _tree_files(source.root / kind):
                    files[path.relative_to(source.root)] = path.read_bytes()
        # Include complete flat source folders, including helpers, without imports.
        plugin_dirs = list(world.plugin_dirs)
        for module_name in world.plugin_names():
            path = Path(world.modules[module_name].options["file"])
            if not path.is_file():
                raise ProjectError(f"The loaded plugin source is missing: {path}. Restore it before copying the project.")
            if path.parent not in [Path(item) for item in plugin_dirs]:
                plugin_dirs.append(path.parent)
        for directory in plugin_dirs:
            directory = Path(directory).resolve()
            if source is not None and directory == source.plugins_dir:
                continue
            if not directory.is_dir():
                raise ProjectError(f"Plugin source folder is missing: {directory}")
            for path in _tree_files(directory):
                relative = Path("plugins") / path.relative_to(directory)
                payload = path.read_bytes()
                if relative in files and files[relative] != payload:
                    raise ProjectError(f"Plugin source names collide: {relative}. Choose distinct names before saving a project copy.")
                files[relative] = payload
    relative_scene = Path("scenes/main.scene.json")
    replace_current = False
    if source is not None and scene_path is not None:
        original = Path(scene_path).resolve()
        if original.is_relative_to(source.scenes_dir) and original.name.endswith((".scene.json", ".scene.json.gz")):
            relative_scene = original.relative_to(source.root)
            replace_current = True
        else:
            relative_scene = Path("scenes/untitled.scene.json")
    if not replace_current and relative_scene in files:
        stem, index = relative_scene.name.removesuffix(".scene.json"), 2
        while relative_scene in files:
            relative_scene = Path("scenes") / f"{stem}-{index}.scene.json"
            index += 1
    stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.simworld-project-", dir=target.parent))
    try:
        project = ProjectManager.create(stage, name=name.strip())
        if source is not None:
            project.meta = {**source.meta, "name": name.strip()}
            project.save_meta()
        for relative, payload in files.items():
            destination = stage / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open('wb') as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
        path = stage / relative_scene
        # Serialize final-relative plugin locations without changing the live world.
        metadata = dict(editor or {})
        metadata["plugin_dirs"] = [str(stage / "plugins")]
        save_scene(world, path, schemas, editor=metadata, layers=layers,
                   project=project, project_prefabs=True, plugin_dirs=[str(stage / "plugins")])
        # The first new-project scene is always a usable startup scene.
        if not project.meta.get("main_scene"):
            project.update_settings(name=name.strip(), main_scene=relative_scene.as_posix())
        if not project.main_scene_path().is_file():
            raise ProjectError("The project's startup scene is missing. Update Project settings before copying it.")
        for directory in sorted((path for path in stage.rglob('*') if path.is_dir()), reverse=True):
            _fsync_dir(directory)
        _fsync_dir(stage)
        validate_destination(target, source)
        os.rename(stage, target)
        try:
            _fsync_dir(target.parent)
        except OSError:
            # Publication already happened. Report success rather than encouraging
            # a second copy over a destination which now contains the whole project.
            logging.getLogger(__name__).warning('Project published at %s; parent directory flush failed', target, exc_info=True)
    except BaseException:
        if stage.exists():
            shutil.rmtree(stage)
        raise
    project.root = target
    project._plugin_mtimes.clear()
    return project, target / relative_scene


def bind_project_sources(world, project):
    """Rebase source authority after a successful copy without reloading code."""
    world.plugin_dirs = [str(project.plugins_dir)]
    for name in world.plugin_names():
        state = world.modules[name]
        state.options["file"] = str(project.plugins_dir / Path(state.options["file"]).name)
    project.note_plugins_loaded(world)
    # A copy must not acknowledge saved-but-unapplied Python as loaded code.
    for name in world.plugin_names():
        state = world.modules[name]
        try:
            digest = sha256(Path(state.options['file']).read_bytes()).hexdigest()
        except OSError:
            digest = None
        if digest != state.applied_source_digest:
            project._plugin_mtimes[world][name] = None
