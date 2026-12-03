"""Supplemental native paint probe; EV2-063 remains its own later gate."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
pytest.importorskip('PySide6')


def test_native_supplemental_paint_authoring(tmp_path):
    runner = Path(__file__).with_name('authoring_native_runner.py')
    result = subprocess.run([sys.executable, str(runner), str(tmp_path)], capture_output=True, text=True,
                            timeout=180, env={**os.environ, 'PYTHONFAULTHANDLER': '1'})
    if result.returncode == 77:
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((tmp_path / 'result.json').read_text())
    assert report['result'] == 'PASS' and report['platform'] == 'xcb'
    assert len(report['checks']) == 7 and set(report['checks'].values()) == {'PASS'}
    assert report['baseline_layer_sha256'] == report['final_layer_sha256']
    assert {'brush-footprint.png', 'rectangle-preview.png', 'line-preview.png'} <= report['images'].keys()
    for name, expected_hash in report['images'].items():
        assert hashlib.sha256((tmp_path / name).read_bytes()).hexdigest() == expected_hash
