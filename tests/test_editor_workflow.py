import json
from pathlib import Path
import subprocess
import sys

import pytest

from simworld.editor import EditorSession, inspect_entity
from simworld.editor.scenes import RecentFiles
from simworld.pathfinding import get_pathfinder
from tests.editor_helpers import state


@pytest.mark.parametrize("layers", ["embedded", "sidecar"])
def test_complete_headless_workflow_and_held_path_layer_restore(tmp_path, clean_components, layers):
    from examples.projects.build_demo_project import build_demo_project
    root = build_demo_project(tmp_path / "project")
    s = EditorSession(recent=RecentFiles(tmp_path / "recent.json"))
    s.open_project(root)
    entity = s.world.entities()[0]
    s.select(entity)
    original = state(s.world)
    panel = next(p for p in inspect_entity(s.world, entity).components if p.name == "Position")
    field = next(f for f in panel.fields if f.name == "x")
    s.execute(field.make_command(field.value + .25))
    s.undo()
    assert state(s.world) == original and not s.dirty
    s.redo()
    s.set_active_terrain("land")
    s.fill_region(0, 0, 12, 4)
    painted = state(s.world)
    s.brush.radius = 0
    s.set_active_layer("nutrients", 1.2)
    s.begin_stroke(); s.paint_at(.5, .5); s.paint_at(10.5, .5); s.end_stroke()
    s.undo()
    assert state(s.world) == painted
    s.redo()
    path = s.save_scene(s.project.scene_path("workflow"), layers=layers)
    saved = state(s.world)
    s.open_scene(path)
    assert state(s.world) == saved and not s.dirty
    finder = get_pathfinder(s.world)
    route = finder.find((.5, .5), (8.5, .5))
    assert route and finder.find((.5, .5), (8.5, .5)) == route and finder.stats.cache_hits
    layer, array = s.world.layers["terrain"], s.world.layers["terrain"].data
    token = s.history.token
    s.play()
    s.advance(.2)
    s.world.set_terrain(4, 0, "rock")
    assert finder.find((.5, .5), (8.5, .5)) != route
    s.stop()
    assert state(s.world) == saved and s.history.token == token
    assert s.world.layers["terrain"] is layer and layer.data is array
    assert get_pathfinder(s.world) is finder and finder.find((.5, .5), (8.5, .5)) == route
    assert s.log.error_count == 0
    project = json.loads((root / "project.json").read_text())
    scene = json.loads(path.read_text())
    schema = json.loads((root / "schemas" / "Territory.json").read_text())
    prefab = json.loads((root / "prefabs" / "forager.json").read_text())
    assert (project["format"], project["project_version"]) == ("simworld-project", 1)
    assert (scene["format"], scene["scene_version"], scene["world"]["version"]) == ("simworld-scene", 1, 1)
    assert (schema["format"], schema["format_version"], schema["version"]) == ("simworld-component", 1, 1)
    assert prefab["format"] == "simworld-prefab" and "format_version" not in prefab


def test_session_demo_workflow_does_not_import_gui(tmp_path):
    root = Path(__file__).resolve().parents[1]
    script = '''
import sys
class NoGUI:
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'dearpygui', 'pygame'}:
            raise AssertionError('GUI import: ' + fullname)
sys.meta_path.insert(0, NoGUI())
from simworld.editor import EditorSession, world_fingerprint, store_order
from simworld.editor.scenes import RecentFiles
s = EditorSession(recent=RecentFiles(sys.argv[2]))
s.open_project(sys.argv[1])
before = world_fingerprint(s.world), store_order(s.world)
s.play(); s.advance(.1); s.stop()
assert (world_fingerprint(s.world), store_order(s.world)) == before
print('headless workflow PASS')
'''
    result = subprocess.run([sys.executable, "-c", script, str(root / "examples/projects/demo_project"),
                             str(tmp_path / "recent.json")], cwd=root, text=True, capture_output=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "headless workflow PASS" in result.stdout
