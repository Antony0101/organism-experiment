"""Actual X11 acceptance for the direct-authoring phase, EV2-063."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

pytest.importorskip('PySide6')


def test_real_direct_authoring_phase_workflow(tmp_path):
    runner = Path(__file__).with_name('authoring_phase_native_runner.py')
    result = subprocess.run([sys.executable, str(runner), str(tmp_path)], capture_output=True, text=True,
                            timeout=240, env={**os.environ, 'PYTHONFAULTHANDLER': '1'})
    if result.returncode == 77:
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / 'result.json').read_text())
    assert report['result'] == 'PASS' and report['platform'] == 'xcb'
    assert len(report['checks']) == 17 and set(report['checks'].values()) == {'PASS'}
    assert {'region-selection.png', 'group-translation-preview.png', 'prefab-batch-ghost.png',
            'generation-noise.png', 'generation-blobs.png'} <= report['images'].keys()
    assert report['physical_dual_monitor'] == report['mixed_dpi'] == 'NOT RUN'
    for name, expected_hash in report['images'].items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == expected_hash
