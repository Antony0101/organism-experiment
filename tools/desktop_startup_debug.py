#!/usr/bin/env python3
"""Trace the shipped editor startup before importing its optional dependencies."""
import faulthandler
import os
from pathlib import Path
import sys
from time import monotonic

ROOT = Path(__file__).resolve().parents[1]


class StartupTrace:
    """One bounded traceback for a stall; responsive event loops cancel it."""
    def __init__(self, stream=None, *, wslg_log=Path('/mnt/wslg/weston.log')):
        self.stream = sys.stderr if stream is None else stream
        self.started = monotonic()
        self.armed = False
        self.wslg_log = Path(wslg_log)
        try:
            self.log_offset = self.wslg_log.stat().st_size
        except OSError:
            self.log_offset = 0

    def __call__(self, stage, message):
        print(f'[startup {monotonic() - self.started:5.1f}s] {stage}: {message}',
              file=self.stream, flush=True)
        if stage == 'ready':
            self.close()
            self.check_display_bridge()

    def check_display_bridge(self):
        """A responsive Qt loop cannot certify Windows-side WSLg presentation."""
        try:
            size = self.wslg_log.stat().st_size
            offset = self.log_offset if size >= self.log_offset else 0
            with self.wslg_log.open('rb') as log:
                log.seek(max(offset, size - 65536))
                lines = log.read(65536).decode(errors='replace').splitlines()
        except (OSError, UnicodeError):
            return
        failures = sum('rdp_allocate_shared_memory' in line and 'Input/output error' in line
                       for line in lines)
        if failures:
            self('display-error', f'WSLg reported {failures} new shared-memory I/O failures during startup. '
                 'Qt window exposure does not prove the window reached the Windows desktop.')
            self('display-recovery', 'Save work in all WSL apps, then run wsl --shutdown from Windows PowerShell and reopen WSL.')

    def arm(self):
        faulthandler.enable(file=self.stream)
        faulthandler.dump_traceback_later(12, file=self.stream)
        self.armed = True

    def close(self):
        if self.armed:
            faulthandler.cancel_dump_traceback_later()
            self.armed = False


def main(argv=None):
    trace = StartupTrace()
    trace('python', sys.executable)
    trace('checkout', str(ROOT))
    for name in ('QT_QPA_PLATFORM', 'WAYLAND_DISPLAY', 'DISPLAY', 'XDG_RUNTIME_DIR'):
        trace('environment', name + '=' + os.environ.get(name, '<unset>'))
    trace('watchdog', 'If startup stops, a Python traceback will print after 12 seconds; the editor will not be killed.')
    trace.arm()
    try:
        sys.path.insert(0, str(ROOT))
        trace('imports', 'Loading simworld and its dependencies')
        from simworld.editor.desktop import main as desktop_main
        return desktop_main(argv, startup_reporter=trace)
    finally:
        trace.close()


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
