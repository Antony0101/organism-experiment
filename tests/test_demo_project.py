import json
from pathlib import Path

from simworld.editor import EditorSession
from simworld.editor.scenes import RecentFiles
from tests.editor_helpers import state


def test_demo_project_regenerates_opens_plays_and_restores(tmp_path, clean_components):
    from examples.projects.build_demo_project import build_demo_project
    root = build_demo_project(tmp_path / "demo")
    scene = root / "scenes" / "main.scene.json"
    original = scene.read_bytes()
    from simworld.editor import ComponentSchema
    unrelated = root / "schemas" / "KeepMe.json"
    unrelated_bytes = (ComponentSchema("KeepMe").to_json() + "\n\n").encode()
    unrelated.write_bytes(unrelated_bytes)
    assert build_demo_project(root) == root and scene.read_bytes() == original
    assert unrelated.read_bytes() == unrelated_bytes
    session = EditorSession(recent=RecentFiles(tmp_path / "recent.json"))
    session.open_project(root)
    w = session.world
    assert (w.width, w.height, w.settings.seed) == (96, 64, 7)
    for comp in ("Position", "Appearance", "Energy", "Mover", "Metabolism", "Brain"):
        assert w.count(comp) == 62
    for comp in ("Territory", "Reproduction", "Genome", "Age"):
        assert w.count(comp) == 55
    assert w.count("Toxin") == 5 and w.plugin_names() == ["plugin:toxin"]
    assert list(w.layers) == ["terrain", "toxin", "nutrients"]
    assert sorted(w.prefabs) == ["forager", "scout", "sensitive_forager"]
    assert session.project.prefab_names() == sorted(w.prefabs)
    assert not session.dirty and session.world.tick == 0
    before = state(w)
    session.play()
    assert session.advance(.3) == 9
    session.stop()
    assert state(w) == before and session.log.error_count == 0
    data = json.loads(scene.read_text())
    assert data["editor"]["overlays"] == []
    assert data["editor"]["plugin_dirs"] == ["../plugins"]
    assert data["editor"]["camera"] == {"cx": 48., "cy": 32., "zoom": 6.333333333333333}
    assert data["world"]["terrains"][0]["props"] == {}


def test_repository_demo_project_is_usable_headlessly(tmp_path, clean_components):
    root = Path(__file__).resolve().parents[1] / "examples" / "projects" / "demo_project"
    session = EditorSession(recent=RecentFiles(tmp_path / "recent.json"))
    session.open_project(root)
    before = state(session.world)
    session.step_once()
    session.stop()
    assert state(session.world) == before and session.world.count("Position") == 62
