"""Read-only project file discovery; listing never imports Python sources."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ProjectEntry:
    kind: str
    relative_path: str
    path: Path
    status: str = 'Available'

    @property
    def key(self):
        return self.kind, self.relative_path

    @property
    def can_open(self):
        return self.kind == 'scene' and self.status == 'Available'


def project_entries(project):
    """Index the same flat directories used by project loading, without loading.

    An escaping symlink is visible as a diagnostic but cannot be opened here.
    NPZ layer sidecars belong to their scene and are not separate documents.
    """
    entries = []
    for kind, folder, patterns in (
        ('scene', project.scenes_dir, ('*.scene.json', '*.scene.json.gz')),
        ('prefab', project.prefabs_dir, ('*.json',)),
        ('schema', project.schemas_dir, ('*.json',)),
        ('plugin', project.plugins_dir, ('*.py',)),
    ):
        paths = {path for pattern in patterns for path in folder.glob(pattern)}
        for path in sorted(paths):
            if kind == 'plugin' and path.name.startswith('_'):
                continue
            status = 'Available'
            if not path.is_file():
                status = 'Missing or not a regular file'
            elif not path.resolve().is_relative_to(project.root):
                status = 'Link points outside this project'
            entries.append(ProjectEntry(kind, path.relative_to(project.root).as_posix(), path, status))
    return entries


def entry_details(entry):
    purpose = {
        'scene': 'Open this authored scene in all editor windows. Pending work is reviewed before replacement.',
        'prefab': 'A reusable entity template. This browser lists its source file; scene prefab authoring remains in the editor.',
        'schema': 'A user component type definition. Use Components to edit the active scene’s user types.',
        'plugin': 'Executable simulation Python. Browsing does not execute it. Use Systems for source inspection and explicit reload.',
    }[entry.kind]
    return f'{entry.kind.title()}: {entry.relative_path}\n{entry.path}\nStatus: {entry.status}\n\n{purpose}'
