"""EV2-077 native acceptance; skipped checks cannot establish the phase gate."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

pytest.importorskip('PySide6')


def test_native_inspector_phase_acceptance(tmp_path):
    output = tmp_path
    runner = Path(__file__).with_name('inspector_phase_native_runner.py')
    result = subprocess.run([sys.executable, str(runner), str(output)], capture_output=True, text=True,
                            timeout=420, env={**os.environ, 'PYTHONFAULTHANDLER': '1'})
    if result.returncode == 77:
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((output / 'result.json').read_text())
    assert report['result'] == 'PASS' and report['platform'] == 'xcb'
    required = {
        'physical_instance_search_inline_validation_open_type_and_exact_undo',
        'physical_field_and_component_reset_use_defaults_and_exact_undo',
        'physical_mixed_selection_invalid_then_atomic_common_field_edit_exact_undo',
        'physical_component_copy_paste_review_reference_policy_wrong_type_and_exact_undo',
        'physical_full_width_reference_search_frame_and_stale_rejection',
        'physical_typed_brains_choices_validation_decisions_stop_and_runtime_cache_undo',
        'physical_structured_conditions_advanced_cancel_order_draft_apply_decision_and_exact_undo',
        'physical_ordinary_int_bool_text_choice_vec2_color_validation_exact_undo_redo',
        'physical_parent_cycle_rejection_changes_no_data_history_or_rng',
        'physical_rule_actions_delegation_presets_child_outer_cancel_apply_step_stop_exact_undo_redo',
        'physical_migration_preview_cancel_review_apply_live_explicit_implicit_prefabs_exact_identity_order_undo_redo',
        'physical_schema_draft_class_replacement_visible_conflict_keep_discard',
        'physical_delete_type_review_cancel_apply_all_scene_usages_exact_identity_order_undo_redo',
        'physical_project_prefab_migration_rejection_preserves_disk_scene_and_history',
        'physical_python_component_source_without_sys_modules_routes_owner_without_execution',
        'physical_failed_plugin_reload_keeps_live_code_world_history_valid_drafts_and_diagnostics',
        'physical_successful_plugin_reload_retains_visible_instance_system_conflicts_keep_discard_step_stop',
    }
    assert required <= report['checks'].keys() and set(report['checks'].values()) == {'PASS'}
    assert report['check_count'] == len(report['checks']) and report['image_count'] == len(report['images'])
    assert report['screens'] == [{'width': 1800, 'height': 1000, 'DPR': 1.}]
    assert report['physical_dual_monitor'] == report['mixed_dpi'] == report['Wayland_Windows_macOS'] == 'NOT RUN'
    assert report['images']
    for name, digest in report['images'].items():
        assert hashlib.sha256((output / name).read_bytes()).hexdigest() == digest
