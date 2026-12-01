"""Launch parsing is checked without creating a native graphics context."""

import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("dearpygui")

from simworld import World
from simworld.editor import EditorSession, ValidationError
from simworld.editor.gui_dpg import main, open_target
from simworld.editor.scenes import save_scene
from simworld.editor.project import ProjectManager


@pytest.fixture(autouse=True)
def isolated_config(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))


def test_target_loading_and_launch_options(tmp_path, monkeypatch):
    scene = tmp_path / "example.scene.json"
    save_scene(World(11, 7), scene)
    project = ProjectManager.create(tmp_path / "project")
    seen = []
    monkeypatch.setattr("simworld.editor.gui_dpg.EditorApp.run", lambda app: seen.append(app))
    assert main([str(scene), "--size", "1024x640", "--font-size", "17"]) == 0
    assert (seen[-1].session.world.width, seen[-1].session.world.height) == (11, 7)
    assert (seen[-1].width, seen[-1].height, seen[-1].font_size) == (1024, 640, 17)
    assert main([str(project.root)]) == 0
    assert seen[-1].session.project.root == project.root
    assert main([]) == 0 and seen[-1].session.project is None


@pytest.mark.parametrize("args", [["--size", "bad"], ["--size", "0x50"],
                                  ["--font-size", "nan"], ["--font-size", "-1"]])
def test_invalid_launch_options(args):
    with pytest.raises(SystemExit) as error:
        main(args)
    assert error.value.code == 2


def test_bad_target_is_actionable(tmp_path, capsys):
    with pytest.raises(ValidationError, match="project.json"):
        open_target(EditorSession(), tmp_path)
    with pytest.raises(SystemExit) as error:
        main([str(tmp_path / "missing")])
    assert error.value.code == 2
    assert "Target does not exist" in capsys.readouterr().err


@pytest.mark.parametrize("command", [[sys.executable, "-m", "simworld.editor"],
                                     [str(Path(sys.executable).with_name("simworld-editor"))]])
def test_launch_entry_help(command):
    result = subprocess.run([*command, "--help"], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "--font-size" in result.stdout and "project directory" in result.stdout
