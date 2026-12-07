"""Supplemental EV2-064–073 actual input; the EV2-077 gate remains separate."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

pytest.importorskip('PySide6')


def test_native_inspector_batch_workflows(tmp_path):
    runner = Path(__file__).with_name('inspector_batch_native_runner.py')
    result = subprocess.run([sys.executable, str(runner), str(tmp_path)], capture_output=True, text=True,
                            timeout=240, env={**os.environ, 'PYTHONFAULTHANDLER': '1'})
    if result.returncode == 77:
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / 'result.json').read_text())
    assert report['result'] == 'PASS' and report['platform'] == 'xcb'
    required = {
        'physical_instance_search_inline_validation_open_type_and_exact_undo',
        'physical_field_and_component_reset_use_defaults_and_exact_undo',
        'physical_mixed_selection_invalid_then_atomic_common_field_edit_exact_undo',
        'physical_component_copy_paste_review_reference_policy_wrong_type_and_exact_undo',
        'physical_full_width_reference_search_frame_and_stale_rejection',
        'physical_typed_brains_choices_validation_decisions_stop_and_runtime_cache_undo',
        'physical_structured_conditions_advanced_cancel_order_draft_apply_decision_and_exact_undo',
    }
    assert required <= report['checks'].keys() and set(report['checks'].values()) == {'PASS'}
    assert report['images'], 'Native inspector workflows must include inspectable captures'
    assert report['physical_dual_monitor'] == report['mixed_dpi'] == 'NOT RUN'
    for name, expected_hash in report['images'].items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == expected_hash
