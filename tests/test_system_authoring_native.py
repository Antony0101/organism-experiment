"""EV2-087 native acceptance; optional skips cannot establish the phase gate."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
pytest.importorskip('PySide6')


def test_native_system_authoring_acceptance(tmp_path):
    runner = Path(__file__).with_name('system_authoring_native_runner.py')
    result = subprocess.run([sys.executable, str(runner), str(tmp_path)], capture_output=True, text=True,
                            timeout=660, env={**os.environ, 'PYTHONFAULTHANDLER': '1'})
    if result.returncode == 77:
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / 'result.json').read_text())
    assert report['result'] == 'PASS' and report['platform'] == 'xcb'
    required = {
        'physical_template_cancel_name_conflict_create_file_only_no_registration',
        'physical_syntax_check_and_failed_valid_source_save_never_execute_or_dirty_scene',
        'physical_created_buffer_hide_reopen_retention_and_local_ctrl_s_source_only',
        'physical_external_change_cancel_and_use_reviewed_disk_no_execution',
        'physical_external_overwrite_and_stale_review_digest_rejection_preserve_text_file_world',
        'physical_first_activation_cancel_stale_digest_guard_and_explicit_saved_code_load',
        'physical_stage_frequency_apply_validation_cross_window_exact_undo_redo',
        'physical_step_observes_actual_run_frequency_skip_profile_reset_and_exact_stop_retention',
        'physical_system_and_module_disabled_actual_gates_restore_and_exact_undo',
        'physical_runtime_activation_failure_preserves_registrations_history_world_and_applied_hash',
        'physical_incompatible_source_schedule_override_activation_rejects_without_partial_changes',
        'physical_pending_save_and_reload_and_reload_saved_disk_keep_source_versions_distinct',
        'physical_class_replacement_history_boundary_retains_visible_field_system_conflicts_keep_discard',
        'physical_scene_save_all_and_reopen_persist_schedule_execute_saved_code_keep_old_buffer_readonly',
    }
    assert required <= report['checks'].keys() and set(report['checks'].values()) == {'PASS'}
    assert report['check_count'] == len(report['checks']) and report['image_count'] == len(report['images'])
    assert report['screens'] == [{'width': 1800, 'height': 1000, 'DPR': 1.}]
    assert report['physical_dual_monitor'] == report['mixed_dpi'] == report['Wayland_Windows_macOS'] == 'NOT RUN'
    assert report['images']
    for name, digest in report['images'].items():
        assert sha256((tmp_path / name).read_bytes()).hexdigest() == digest
