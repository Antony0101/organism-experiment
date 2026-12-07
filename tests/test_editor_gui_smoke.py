"""Run real GUI checks in child processes so native failures cannot kill pytest."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

pytest.importorskip("dearpygui", reason="Install the optional editor dependency to run real-window checks.")
ROOT = Path(__file__).resolve().parents[1]
_GL_ERRORS = ("X11: Failed to open display", "GLX: Failed to create context", "GLXBadFBConfig",
              "GLX: No GLXFBConfigs returned", "GLFW library is not initialized")


def run_gui(tmp_path, scenario):
    command = [sys.executable, str(ROOT / "tests/editor_gui_runner.py"), scenario, str(tmp_path)]
    if shutil.which("xvfb-run"):
        command = ["xvfb-run", "-a", "-s", "-screen 0 1400x800x24", *command]
    elif not os.environ.get("DISPLAY"):
        pytest.skip("Real GUI check needs xvfb-run or DISPLAY.")
    env = {**os.environ, "LIBGL_ALWAYS_SOFTWARE": "1", "PYTHONFAULTHANDLER": "1", "XDG_CONFIG_HOME": str(tmp_path / "config"),
           "PYTHONPATH": str(ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")}
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
    output = result.stdout + result.stderr
    if result.returncode == 77 or any(message in output for message in _GL_ERRORS):
        pytest.skip("Real GUI infrastructure unavailable: " + output.strip()[-1200:])
    assert result.returncode == 0, f"GUI subprocess exited {result.returncode}:\n{output}"
    rows = [line.removeprefix("SIMWORLD_GUI_RESULT=") for line in result.stdout.splitlines()
            if line.startswith("SIMWORLD_GUI_RESULT=")]
    assert len(rows) == 1, output
    return json.loads(rows[0])


def test_real_window_probe(tmp_path):
    result = run_gui(tmp_path, "probe")
    assert result["probe"] == "pass" and result["frames"] == 5
    assert result["client_size"] == [320, 240]


def test_real_application_lifecycle_and_callback_guard(tmp_path):
    result = run_gui(tmp_path, "lifecycle")
    assert result["lifecycle"] == "pass" and result["frames"] == 5
    assert result["callback_errors"] == 1


def test_partial_setup_failure_cleans_native_context(tmp_path):
    assert run_gui(tmp_path, "partial_setup")["partial_setup"] == "pass"


def test_real_application_fixed_layout_and_shell_tags(tmp_path):
    result = run_gui(tmp_path, "layout")
    assert result["layout"] == "pass" and result["windows"] == 7
    assert result["viewport"][0:2] == [270, 58]


def test_real_viewport_texture_upload_resize_and_capture(tmp_path):
    result = run_gui(tmp_path, "texture")
    assert result["texture"] == "pass" and min(result["first_size"]) > 100
    assert result["final_size"] == [512, 300]
    assert Path(result["screenshot"]).is_file()


def test_frame_loop_order_dirty_flags_play_throttle_and_idle_rendering(tmp_path):
    result = run_gui(tmp_path, "frame_loop")
    assert result["frame_loop"] == "pass" and result["renders"] >= 2


def test_real_65_frame_demo_play_stop_workflow(tmp_path):
    result = run_gui(tmp_path, "workflow")
    assert result["workflow"] == "pass" and result["frames"] == 65
    assert result["played_tick"] > 0 and result["stopped_tick"] == 0
    assert min(result["texture_size"]) > 100


def test_toolbar_and_menu_simulation_history_controls(tmp_path):
    result = run_gui(tmp_path, "controls")
    assert result["controls"] == "pass" and result["speed"] == 4 and result["errors"] == 1


def test_hierarchy_selection_rename_drop_filter_and_command_actions(tmp_path):
    result = run_gui(tmp_path, "hierarchy")
    assert result["hierarchy"] == "pass" and result["limit"] == 400 and result["errors"] == 2


def test_palette_terrain_brush_overlay_and_undoable_fill(tmp_path):
    result = run_gui(tmp_path, "palette")
    assert result["palette"] == "pass" and result["errors"] == 3
    assert Path(result["screenshot"]).is_file()


def test_inspector_widgets_validated_edits_focus_and_mode_guard(tmp_path):
    result = run_gui(tmp_path, "inspector")
    assert result["inspector"] == "pass" and result["kinds"] == 12 and result["errors"] == 2


def test_world_and_prefab_panels_command_routing_and_restore(tmp_path):
    result = run_gui(tmp_path, "world_prefabs")
    assert result["world_prefabs"] == "pass" and result["errors"] == 0


def test_scene_project_dialogs_save_recents_and_cancel(tmp_path):
    result = run_gui(tmp_path, "files")
    assert result["files"] == "pass" and result["saved"] and result["errors"] >= 1


def test_schema_dialog_validation_migration_delete_and_undo(tmp_path):
    result = run_gui(tmp_path, "schema")
    assert result["schema"] == "pass" and result["errors"] == 2


def test_plugin_reload_new_file_and_help_menus(tmp_path):
    result = run_gui(tmp_path, "plugins_help")
    assert result["plugins_help"] == "pass" and result["errors"] == 3
    assert Path(result["screenshot"]).is_file()


def test_pointer_capture_shortcuts_and_typing_guards(tmp_path):
    result = run_gui(tmp_path, "input")
    assert result["input"] == "pass" and result["errors"] == 0


def test_console_replay_filter_bound_clear_and_status(tmp_path):
    result = run_gui(tmp_path, "console")
    assert result["console"] == "pass" and result["bound"] == 400


@pytest.mark.parametrize("scenario", ["cli_scene", "cli_project"])
def test_launch_entry_opens_target_in_native_window(tmp_path, scenario):
    result = run_gui(tmp_path, scenario)
    assert result["launch"] == "pass" and result["frames"] == 5


def test_native_text_focus_blocks_and_blur_restores_destructive_shortcuts(tmp_path):
    assert run_gui(tmp_path, "native_focus")["native_focus"] == "pass"
