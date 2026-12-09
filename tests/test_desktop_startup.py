"""Diagnostic launches preserve arguments and make blocked startup observable."""
import json
from io import StringIO
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('debug', (False, True))
def test_bash_launcher_keeps_paths_arguments_and_explicit_display(tmp_path, debug):
    checkout = tmp_path / 'checkout with spaces'
    checkout.mkdir()
    shutil.copy2(ROOT / 'run_editor.sh', checkout / 'run_editor.sh')
    python = checkout / '.venv/bin/python'
    python.parent.mkdir(parents=True)
    python.write_text('#!' + sys.executable + '\nimport json,os,sys\n'
                      'print(json.dumps([sys.argv[1:],os.getcwd(),os.environ.get("QT_QPA_PLATFORM")]))\n')
    python.chmod(0o755)
    args = [str(checkout / 'run_editor.sh'), 'project with spaces', '--reset-layout']
    if debug:
        args.append('--debug')
    result = subprocess.run(args, cwd=tmp_path, env=dict(os.environ, QT_QPA_PLATFORM='xcb'),
                            capture_output=True, text=True, timeout=10, check=True)
    forwarded, cwd, platform = json.loads(result.stdout)
    expected = (['-u', str(checkout / 'tools/desktop_startup_debug.py')] if debug else
                ['-m', 'simworld.editor.desktop'])
    assert forwarded == [*expected, 'project with spaces', '--reset-layout']
    assert cwd == str(checkout) and platform == 'xcb'


def test_debug_help_reports_interpreter_checkout_and_new_flag_without_opening_gui():
    result = subprocess.run([str(ROOT / 'run_editor.sh'), '--debug', '--help'], cwd=ROOT,
                            capture_output=True, text=True, timeout=10, check=True)
    assert '--reset-layout' in result.stdout
    assert 'python:' in result.stderr and 'checkout:' in result.stderr
    assert 'Loading simworld' in result.stderr and 'QT_QPA_PLATFORM=' in result.stderr
    assert 'visible-window:' not in result.stderr


@pytest.mark.parametrize('ready', (False, True))
def test_startup_watchdog_reports_blocking_and_cancels_for_responsive_editor(ready):
    # Exercise the actual faulthandler timer in a child process, using a shorter
    # deadline than the interactive 12-second timeout.
    code = '''import faulthandler,time
from tools.desktop_startup_debug import StartupTrace
original=faulthandler.dump_traceback_later
faulthandler.dump_traceback_later=lambda delay,**kwargs: original(.08,**kwargs)
trace=StartupTrace()
trace.arm()
if READY: trace('ready','event loop responsive')
time.sleep(.25)
trace.close()
'''.replace('READY', repr(ready))
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT,
                            capture_output=True, text=True, timeout=5, check=True)
    assert ('Timeout' in result.stderr) is (not ready)
    assert ('Current thread' in result.stderr or 'Thread 0x' in result.stderr) is (not ready)


def test_responsive_qt_still_reports_fresh_wslg_presentation_failure(tmp_path):
    from tools.desktop_startup_debug import StartupTrace
    log = tmp_path / 'weston.log'
    failure = 'rdp_allocate_shared_memory: Failed to open shared memory: Input/output error\n'
    log.write_text(failure)  # Old errors are excluded from this startup.
    stream = StringIO()
    trace = StartupTrace(stream, wslg_log=log)
    with log.open('a') as file:
        file.write(failure * 2)
    trace('ready', 'The editor event loop is responsive.')
    text = stream.getvalue()
    assert '2 new shared-memory I/O failures' in text
    assert 'does not prove' in text and 'wsl --shutdown' in text
    assert 'Save work in all WSL apps' in text


def test_old_or_unavailable_wslg_logs_do_not_report_a_new_failure(tmp_path):
    from tools.desktop_startup_debug import StartupTrace
    log = tmp_path / 'weston.log'
    log.write_text('rdp_allocate_shared_memory: Input/output error\n')
    stream = StringIO()
    trace = StartupTrace(stream, wslg_log=log)
    trace('ready', 'Responsive')
    log.unlink()
    trace('ready', 'Responsive again')
    assert 'display-error' not in stream.getvalue()
