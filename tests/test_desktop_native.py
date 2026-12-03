"""Native gate is a subprocess so a Qt/X11 crash is an ordinary test failure."""
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
pytest.importorskip("PySide6")


def test_real_five_window_desktop_workflow(tmp_path):
    runner = Path(__file__).with_name("desktop_native_runner.py")
    result = subprocess.run([sys.executable, str(runner), str(tmp_path)], capture_output=True,
                            text=True, timeout=180, env={**os.environ, "PYTHONFAULTHANDLER": "1"})
    if result.returncode == 77:
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / "result.json").read_text())
    assert report["result"] == "PASS" and len(report["checks"]) >= 18
    for name in ("physical_brain_configuration_decision_undo_redo",
                 "physical_repeated_step_stop_stateful_policy_rng_order",
                 "physical_failed_save_preserves_authored_scene",
                 "physical_interrupted_recovery_keep_dismiss_restore_shared_identity"):
        assert report["checks"][name] == "PASS"
    assert report["interrupted_writer"] == {"exit_code": 73, "boundary": "member.layers.npz", "restored_version": 11}
