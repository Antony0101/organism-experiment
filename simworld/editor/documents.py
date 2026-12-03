"""Detached document preparation and reversible global registration publication."""
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..registry import COMPONENTS
from ..brains import BRAINS, BRAIN_FUNCTIONS
from ..modules import MODULES


def registration_state():
    return [(registry, dict(registry.items())) for registry in (COMPONENTS, BRAINS, BRAIN_FUNCTIONS, MODULES)]


def publish_registrations(state):
    for registry, values in state:
        registry._items.clear()
        registry._items.update(values)


@contextmanager
def isolated_registrations():
    before = registration_state()
    try:
        yield
    finally:
        publish_registrations(before)


@dataclass
class PreparedDocument:
    world: object
    schemas: object
    meta: dict
    path: object
    name: str
    project: object
    registrations: object
    recovery_origin: object = None

    def validate(self, session):
        from .session import EditorSession
        trial = EditorSession(self.world, schemas=self.schemas,
                              viewport_size=(session.viewport.camera.width, session.viewport.camera.height))
        trial._apply_meta(self.meta, world=self.world)
        return self

    def adopt(self, session, *, recovered=False):
        session.history._outside_transaction()
        self.validate(session)
        publish_registrations(self.registrations)
        session._adopt(self.world, self.meta, path=self.path, name=self.name,
                       schemas=self.schemas, project=self.project)
        if recovered:
            session.recovery_origin = self.recovery_origin
            session._misc_dirty = True
            session.report_save('recovered', 'Recovered edit data; save explicitly to keep it.', self.path)
            session._emit('world')
        return session.world


def prepare_project(session, folder):
    from .project import ProjectManager
    from .schema import SchemaStore
    from .save_transaction import read_guard
    with isolated_registrations(), read_guard(folder, directory=True):
        project = ProjectManager.open(folder)
        schemas = SchemaStore()
        path = project.main_scene_path()
        world, meta = ((project.new_scene_world(schemas, 64, 64, 0), {}) if path is None
                       else project.load_scene(path, schemas))
        return PreparedDocument(world, schemas, meta, path, 'untitled' if path is None else session._scene_name(path),
                                project, registration_state()).validate(session)


def prepare_scene(session, path):
    """Validate a scene and its registrations without stopping the live preview."""
    from .schema import SchemaStore
    from .scenes import load_scene
    path = Path(path).expanduser().resolve()
    project = (session.project if session.project is not None
               and path.is_relative_to(session.project.root) else None)
    with isolated_registrations():
        schemas = SchemaStore()
        world, meta = (load_scene(path, schemas) if project is None
                       else project.load_scene(path, schemas))
        return PreparedDocument(world, schemas, meta, path, session._scene_name(path),
                                project, registration_state()).validate(session)


def prepare_new_world(session, *, example=False, width=64, height=64, seed=0, project=None):
    from .schema import SchemaStore
    from .scenes import new_world
    from .. import Position, Appearance, Brain
    from ..modules import Mover
    with isolated_registrations():
        schemas = SchemaStore()
        world = (new_world(width, height, seed=seed) if project is None
                 else project.new_scene_world(schemas, width, height, seed))
        if example:
            for index in range(min(12, width * height)):
                x, y = world.rng.uniform(0, width), world.rng.uniform(0, height)
                world.spawn(Position(float(x), float(y)), Appearance((240, 180, 70), 2),
                            Mover(speed=0.5), Brain.of('random_walk'), name=f'Agent {index + 1}')
        return PreparedDocument(world, schemas, {}, None, 'Moving agents' if example else 'untitled',
                                project, registration_state()).validate(session)
