"""Native desktop orchestration; importable without a graphics dependency.

Launch with ``python -m simworld.editor.desktop [project-or-scene]``.
"""
from __future__ import annotations

from uuid import uuid4

from .session import EditorSession
from .errors import ValidationError
from ..registry import COMPONENTS


class DesktopController:
    """One session, batched notifications and one model-operation boundary."""

    def __init__(self, session=None):
        self.session = EditorSession() if session is None else session
        self._busy = False
        self._publishing = False
        self._topics = set()
        self._listeners = []
        self.epoch = 0
        self.document_token = uuid4().hex
        self.revision = 0
        self.publications = 0
        self._world = self.session.world
        self._mode = self.session.mode
        self._unsubscribe = self.session.subscribe(self._on_topic)

    def subscribe(self, callback):
        self._listeners.append(callback)
        def unsubscribe():
            if callback in self._listeners:
                self._listeners.remove(callback)
        return unsubscribe

    def _on_topic(self, topic):
        self._topics.add(topic)
        if not self._busy and self.session.history._group is None:
            self._publish()

    def _publish(self):
        if self._publishing or not self._topics:
            return
        topics, self._topics = frozenset(self._topics), set()
        if self._world is not self.session.world or (self._mode != "edit" and self.session.mode == "edit"):
            self.epoch += 1
        self._world, self._mode = self.session.world, self.session.mode
        if topics & {"world", "scene", "code"}:
            self.revision += 1
        self.publications += 1
        self._publishing = True
        try:
            for callback in tuple(self._listeners):
                try:
                    callback(topics)
                except Exception as error:
                    self.session.log.error(f"Desktop view refresh failed after model operation: {error}")
        finally:
            self._publishing = False

    def perform(self, function, *args, seal=True, **kwargs):
        if self._busy or self._publishing:
            raise ValidationError("Another desktop operation is in progress.")
        self._busy = True
        if seal:
            self.session.history.seal()
        try:
            return function(*args, **kwargs)
        finally:
            if seal:
                self.session.history.seal()
            self._busy = False
            self._publish()

    def advance(self, seconds):
        return self.perform(self.session.advance, min(max(seconds, 0), .25), seal=False)

    def binding_identity(self, key):
        """Resolve logical targets afresh, never a cached inspector/class object."""
        world = self.session.world
        parts = key.split(".")
        identity = (self.epoch,)
        if parts[0] == "entity":
            entity = int(parts[1])
            component = ".".join(parts[2:-1])
            world._alloc.check(entity)
            instance = world.get(entity, component)
            if instance is None:
                raise ValidationError("The component instance was removed.")
            identity += (entity, id(instance), id(COMPONENTS.get(component).cls))
        elif parts[0] == "system":
            definition = world._systems[key[len("system."):].rsplit(".", 1)[0]]
            identity += (id(definition), id(definition.fn))
        elif parts[0] == "layer":
            name = max((name for name in world.layers if key.startswith("layer."+name+".")), key=len)
            identity += (id(world.layers[name]),)
        elif parts[0] == "terrain":
            identity += (id(world.terrains.get(key[len("terrain."):].rsplit(".", 1)[0])),)
        return identity

    def close(self):
        self._unsubscribe()
        self._listeners.clear()


def main(argv=None):
    import argparse
    from pathlib import Path
    parser = argparse.ArgumentParser(description="Simworld independent desktop editor")
    parser.add_argument("target", nargs="?", help="Project directory or scene file")
    args = parser.parse_args(argv)
    try:
        from .gui_qt import DesktopApp
    except ImportError as error:
        parser.exit(2, f"Desktop editor needs the optional Qt dependency: pip install -e '.[desktop]'\n{error}\n")
    session = EditorSession()
    if args.target:
        target = Path(args.target)
        from ..errors import SimWorldError
        try:
            if target.is_dir():
                session.open_project(target)
            else:
                session.open_scene(target)
        except (SimWorldError, OSError, ValueError) as error:
            parser.error(str(error))
    return DesktopApp(session).run()


if __name__ == "__main__":
    raise SystemExit(main())
