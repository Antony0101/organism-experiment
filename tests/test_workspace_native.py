"""Actual-picker project gate runs isolated so Qt/X11 crashes fail normally."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
pytest.importorskip('PySide6')


def test_real_project_workspace_workflow(tmp_path):
    runner = Path(__file__).with_name('workspace_native_runner.py')
    result = subprocess.run([sys.executable, str(runner), str(tmp_path)], capture_output=True, text=True,
                            timeout=180, env={**os.environ, 'PYTHONFAULTHANDLER': '1'})
    if result.returncode == 77:
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / 'result.json').read_text())
    assert report['result'] == 'PASS'
    assert len(report['checks']) == 8
    for name in ('physical_project_folder_picker', 'physical_world_wizard_preserves_project',
                 'physical_save_as_picker_shared_five_window_identity', 'physical_moved_project_reopen_without_original_path',
                 'physical_plugin_execution_and_shared_mode_restore', 'physical_reload_executes_moved_plugin_source',
                 'physical_picker_replacement_cancel_preserves_raw_draft_and_document',
                 'physical_scene_picker_cancel_preserves_document'):
        assert report['checks'][name] == 'PASS'
    assert report['platform'] == 'xcb'
    assert [picker['mode'] for picker in report['pickers']] == ['Directory', 'AnyFile', 'Directory', 'ExistingFile']
