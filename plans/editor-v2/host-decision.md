# Native host decision — EV2-004

Use PySide6 Qt Widgets for the independent desktop frontend. The EV2-003
probe passed on Python 3.12.3 / PySide6 and Qt 6.12.1, using authenticated
X11 at 1800×1000, DPR 1. Five separate native handles were observed externally.
The renderer image stayed valid after its source array was overwritten.
Qt focus/text, movement and cancelable close passed. Screenshots and the fresh
JSON report are under `out/editor-v2/host-probe/`.

The project supports Python >=3.10. The optional `desktop` extra requests
`PySide6-Essentials>=6.8,<7`; the exact tested version is 6.12.1. Other allowed
versions/platforms still need testing. Essentials supplies Qt Widgets/Core/Gui;
Addons are unnecessary. See [Qt package details](https://doc.qt.io/qtforpython-6/package_details.html).
Linux also needs the operating system's Qt platform/X11 or Wayland libraries.

Core installation remains NumPy-only. Qt imports belong in the optional native
frontend; session, commands and adapters must stay headless. Add a separate
`simworld-desktop` launcher and `python -m simworld.editor.desktop` entry in
EV2-006. Preserve `simworld-editor` and `python -m simworld.editor` for DPG.

Reuse EditorSession, commands/history, inspection models and the software RGBA
renderer. Port widget construction, native events, file/close dialogs and window
lifetime; do not fork model or persistence logic. There will be two frontends
during transition, increasing GUI maintenance/testing, but the shared model
contracts limit that cost. One QApplication, session and advance timer own all
five windows. Buffer ownership is explicit through a detached QImage copy.

Physical dual-monitor/mixed-DPI and Wayland/Windows/macOS are NOT RUN. Wayland
compositors may ignore requested positions; window placement is best effort.
No claim of exact cross-monitor placement follows from single-screen X11 proof.
Offscreen tests supplement native evidence and cannot replace it.
