#!/usr/bin/env python3
"""EV2-003 disposable native-window feasibility probe, not the shipped editor.

Run with the optional PySide6 Essentials package and a real xcb/Wayland display.
--self-test writes observed results/screenshots and exits; offscreen platforms
are explicitly not accepted as native desktop evidence.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--self-test', action='store_true')
    parser.add_argument('--output', type=Path, default=ROOT / 'out/editor-v2/host-probe')
    args = parser.parse_args(argv)
    try:
        import PySide6
        from PySide6.QtCore import QTimer, Qt
        from PySide6.QtGui import QImage, QPixmap
        from PySide6.QtWidgets import QApplication, QMainWindow, QLabel, QLineEdit, QVBoxLayout, QWidget
        from PySide6.QtTest import QTest
    except ImportError as error:
        parser.exit(2, f'The probe needs PySide6 Essentials: {error}\n')
    import numpy as np
    from simworld import Appearance, Position, World
    from simworld.editor import EditorSession, store_order, world_fingerprint

    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    platform = app.platformName()
    session = EditorSession(World(16, 12, seed=7), viewport_size=(512, 384))
    session.world.define_terrain('land', 0, color=(44, 72, 52))
    entity = session.world.spawn(Position(4.5, 5.5), Appearance((240, 160, 40), 2), name='probe marker')
    session.select(entity)
    session.viewport.camera.fit(16, 12)
    original = world_fingerprint(session.world), store_order(session.world)
    pixels = np.ascontiguousarray(session.viewport.render(session.world, session.selection))
    expected = pixels.copy()
    image = QImage(pixels.data, pixels.shape[1], pixels.shape[0], pixels.strides[0], QImage.Format.Format_RGBA8888).copy()
    pixels.fill(0)
    detached = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(image.height(), image.bytesPerLine())[:, :image.width()*4]
    assert np.array_equal(detached.reshape(expected.shape), expected)

    class ProbeWindow(QMainWindow):
        def __init__(self, role):
            super().__init__(None)
            self.role = role
            self.allow_close = role != 'Simulation' or not args.self_test
            self.rejected_closes = 0
            self.setWindowTitle('simworld host probe — ' + role)
            self.resize(400, 220)
            self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
            body = QWidget()
            layout = QVBoxLayout(body)
            layout.addWidget(QLabel(role + ' — disposable native-host prototype'))
            self.text = QLineEdit('')
            self.text.setObjectName('probe_input')
            layout.addWidget(self.text)
            layout.addWidget(QLabel(f'Shared selected entity: {session.primary}'))
            if role == 'Simulation':
                label = QLabel()
                label.setPixmap(QPixmap.fromImage(image))
                layout.addWidget(label)
                self.resize(560, 510)
            self.setCentralWidget(body)

        def closeEvent(self, event):
            if not self.allow_close:
                self.rejected_closes += 1
                event.ignore()
            else:
                event.accept()
                if self.role == 'Simulation':
                    app.quit()

    windows = [ProbeWindow(name) for name in ('Simulation', 'Entities', 'Components', 'Systems', 'World')]
    for index, window in enumerate(windows):
        window.move(30 + index*70, 35 + index*55)
        window.show()
    args.output.mkdir(parents=True, exist_ok=True)
    report = {'platform': platform, 'PySide6': PySide6.__version__, 'Qt': PySide6.QtCore.qVersion(),
              'native_desktop': platform in ('xcb', 'wayland', 'windows', 'cocoa'),
              'checks': {}, 'screens': [], 'physical_multi_monitor': 'NOT RUN',
              'mixed_dpi': 'NOT RUN', 'notes': ['Prototype uses disposable data; no production editor code or scene is changed.']}
    for screen in app.screens():
        rect = screen.geometry()
        report['screens'].append({'name': screen.name(), 'geometry': [rect.x(),rect.y(),rect.width(),rect.height()],
                                  'device_pixel_ratio': screen.devicePixelRatio()})

    def exercise():
        try:
            assert report['native_desktop'], 'Offscreen/minimal does not establish native desktop feasibility.'
            handles = [int(window.winId()) for window in windows]
            assert len(set(handles)) == 5 and all(handles)
            report['handles'] = dict(zip((w.role for w in windows), handles))
            report['checks']['five_distinct_top_level_windows'] = all(w.isWindow() and w.isVisible() for w in windows)
            assert report['checks']['five_distinct_top_level_windows']
            tool = shutil.which('xdotool')
            if platform == 'xcb' and tool:
                names = [subprocess.check_output([tool,'getwindowname',str(handle)],text=True).strip() for handle in handles]
                assert names == [w.windowTitle() for w in windows]
                report['checks']['external_x11_handles'] = 'PASS'
            else:
                report['checks']['external_x11_handles'] = 'NOT RUN'
            target = windows[1]
            target.raise_()
            target.activateWindow()
            target.text.setFocus()
            QTest.qWait(100)
            QTest.keyClicks(target.text, 'typed draft')
            assert target.text.text() == 'typed draft' and target.text.hasFocus()
            report['checks']['qt_focus_and_synthetic_text'] = 'PASS'
            before = target.pos()
            target.move(before.x()+100, before.y()+30)
            QTest.qWait(100)
            if platform in ('xcb','windows','cocoa'):
                assert target.pos() != before
                report['checks']['independent_move'] = 'PASS'
            else:
                report['checks']['independent_move'] = 'OS-managed; manual check required'
            assert windows[3].close() and not windows[3].isVisible() and windows[0].isVisible()
            windows[3].show()
            assert windows[3].isVisible() and session.primary == entity
            report['checks']['auxiliary_close_reopen'] = 'PASS'
            assert not windows[0].close() and windows[0].isVisible() and windows[0].rejected_closes == 1
            report['checks']['native_close_cancel'] = 'PASS'
            assert (world_fingerprint(session.world), store_order(session.world)) == original
            report['checks']['renderer_detached_state_neutral'] = 'PASS'
            for window in windows:
                assert window.grab().save(str(args.output / f'{window.role.lower()}.png'))
            report['result'] = 'PASS'
        except Exception as error:
            report['result'] = 'FAIL'
            report['error'] = f'{type(error).__name__}: {error}'
        finally:
            (args.output / 'result.json').write_text(json.dumps(report,indent=2)+'\n')
            print(json.dumps(report,indent=2), flush=True)
            for window in windows:
                window.allow_close = True
                window.close()
            app.exit(0 if report.get('result') == 'PASS' else 1)

    if args.self_test:
        QTimer.singleShot(250, exercise)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
