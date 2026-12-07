"""EV2-093 isolated actual-X11 scale/accessibility observations."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep

import pytest
pytest.importorskip('PySide6')


def run_private_process(command, *, env, timeout=240):
    """Stop this isolated process group even if the private-bus wrapper hangs."""
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               text=True, env=env, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)
    finally:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        else:
            sleep(.05)
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        process.wait(timeout=3)
        process.stdout.close()
        process.stderr.close()


@pytest.mark.skipif(not hasattr(os, 'killpg'), reason='Private X11 process groups require POSIX')
def test_private_probe_timeout_stops_its_child_process_group(tmp_path):
    child_pid = tmp_path / 'child.pid'
    script = ('import pathlib,subprocess,sys,time; '
              'child=subprocess.Popen([sys.executable,"-c","import time; time.sleep(60)"]); '
              'pathlib.Path(sys.argv[1]).write_text(str(child.pid)); time.sleep(60)')
    with pytest.raises(subprocess.TimeoutExpired):
        run_private_process([sys.executable, '-c', script, str(child_pid)], env=os.environ.copy(), timeout=.5)
    assert child_pid.exists()
    stat = Path('/proc') / child_pid.read_text() / 'stat'
    # A dead orphan can briefly remain a zombie until its adopter reaps it.
    assert not stat.exists() or stat.read_text().split()[2] == 'Z'


@pytest.mark.skipif(not hasattr(os, 'killpg'), reason='Private X11 process groups require POSIX')
@pytest.mark.parametrize('scale', ['1', '1.5'])
def test_native_scale_and_accessibility_boundaries(tmp_path, scale):
    runner = Path(__file__).with_name('accessibility_native_runner.py')
    evidence = os.environ.get('SIMWORLD_ACCESSIBILITY_EVIDENCE_ROOT')
    output = Path(evidence).resolve() / ('scale-' + scale) if evidence else tmp_path / 'evidence'
    command = [sys.executable, str(runner), str(output), '--scale', scale]
    private_bus = shutil.which('dbus-run-session') is not None
    if private_bus:
        command = ['dbus-run-session', '--', *command]
    with TemporaryDirectory(prefix='simworld-accessibility-runtime-') as runtime:
        Path(runtime).chmod(0o700)
        env = {**os.environ, 'PYTHONFAULTHANDLER': '1', 'QT_QPA_PLATFORM': 'xcb', 'QT_SCALE_FACTOR': scale,
               'QT_LINUX_ACCESSIBILITY_ALWAYS_ON': '1', 'XDG_RUNTIME_DIR': runtime}
        env.pop('AT_SPI_BUS_ADDRESS', None)
        env.pop('DBUS_SESSION_BUS_ADDRESS', None)
        result = run_private_process(command, env=env)
    if result.returncode == 77:
        pytest.skip(result.stdout.strip())
    assert result.returncode == 0, result.stdout + result.stderr
    report = json.loads((output / 'result.json').read_text())
    assert report['result'] == 'PASS' and report['platform'] == 'xcb'
    assert report['requested_scale'] == float(scale)
    assert abs(report['screens'][0]['device_pixel_ratio'] - float(scale)) < .01
    assert len(report['screens']) == 1
    required = {'native_move_resize_logical_physical_mapping', 'offscreen_native_move_then_api_placement_recovery',
                'native_independent_window_focus_and_form_draft', 'qt_accessible_roles_names_states_and_action_exposure',
                'private_atspi_export_observation', 'native_escape_cancel_keeps_world_and_focus',
                'state_rng_order_history_and_idle_timer_neutrality'}
    assert set(report['checks']) == required and report['check_count'] == len(required)
    assert all(value == 'PASS' for name, value in report['checks'].items() if name != 'private_atspi_export_observation')
    assert report['atspi']['status'] in ('PASS', 'NOT RUN')
    if private_bus and shutil.which('gdbus') and shutil.which('busctl') and Path('/usr/share/dbus-1/services/org.a11y.Bus.service').is_file():
        assert report['atspi']['status'] == 'PASS'
    assert report['large_font_presentation_api']['focus_retained']
    assert report['large_font_presentation_api']['font_points'] == 22
    assert all(points == 22 for points in report['large_font_presentation_api']['widget_font_points'].values())
    assert all(viewport['center_visible'] for viewport in report['large_font_presentation_api']['focus_viewports'])
    assert report['invariants']['controller_advance_calls'] == report['invariants']['active_app_qtimers'] == 0
    assert report['invariants']['world_tick'] == 0 and report['invariants']['mode'] == 'edit'
    assert report['invariants']['fingerprint_order_rng_history_dirty_selection_unchanged']
    assert report['physical_dual_monitor'] == report['physical_mixed_dpi'] == report['Wayland'] == 'NOT RUN'
    assert report['Windows'] == report['macOS'] == report['Orca_screen_reader_acceptance'] == 'NOT RUN'
    assert len(report['native_points']) == 2 and len(report['images']) == report['image_count'] == 4
    for name, image in report['images'].items():
        assert sha256((output / name).read_bytes()).hexdigest() == image['sha256']
        assert abs(image['device_pixel_ratio'] - float(scale)) < .01
    for point in report['native_points']:
        assert point['physical'] == [round(value * float(scale)) for value in point['logical']]
