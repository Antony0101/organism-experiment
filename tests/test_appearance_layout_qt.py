"""Large native fonts retain real controls and make overflow reachable."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QScrollArea

from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_appearance import AppearanceDialog
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.project import ProjectManager


@pytest.fixture
def desktop(tmp_path):
    project = ProjectManager.create(tmp_path / 'project')
    project.new_plugin_file('readability', 'from simworld import system\n@system\ndef readable(world):\n    pass\n')
    world = World(12, 10, seed=92)
    project.load_plugins(world)
    entity = world.spawn(Position(2, 3), name='Readable entity')
    session = EditorSession(world, project=project)
    session.select(entity)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat),
                     recovery_root=tmp_path / 'recovery')
    app.main.show()
    for role in ('Entities', 'Components', 'Systems', 'World'):
        app.open_window(role)
    app.qt.processEvents()
    yield app
    app.shutdown()


def state(app):
    session = app.session
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), session.history.token,
            session.dirty, session.document_id, tuple(session.selection), session.world.tick)


def reach(app, widget):
    """Scroll retained nested content as a keyboard focus transition would."""
    widget.window().show()
    widget.window().activateWindow()
    app.qt.processEvents()  # Let font/resize events update scrollbar ranges.
    widget.setFocus()
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea) and parent.widget().isAncestorOf(widget):
            parent.ensureWidgetVisible(widget, 4, 4)
        parent = parent.parentWidget()
    app.qt.processEvents()
    parent = widget.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea) and parent.widget().isAncestorOf(widget):
            point = widget.mapTo(parent.viewport(), widget.rect().center())
            assert parent.viewport().rect().contains(point), (widget.objectName(), parent.objectName())
        parent = parent.parentWidget()
    assert widget.hasFocus()


@pytest.mark.parametrize('role', ['Simulation', 'Entities', 'Components', 'Systems', 'World'])
def test_large_font_controls_remain_reachable_in_small_windows(desktop, role):
    app = desktop
    app.appearance.apply('high_contrast', 22)
    window = app.windows[role]
    window.resize(760, 620)
    app.qt.processEvents()
    assert window.width() <= 760 and window.height() <= 620
    assert window.minimumSizeHint().width() < 760 and window.minimumSizeHint().height() < 620
    targets = {
        'Simulation': app.context_tools.tool,
        'Entities': app.windows['Entities'].open_type_button,
        'Components': app.windows['Components'].catalog,
        'Systems': app.windows['Systems'].source_draft_button,
        'World': app.windows['World'].apply_brush,
    }
    before = state(app)
    reach(app, targets[role])
    assert state(app) == before and not app.timer.isActive()


def test_large_font_source_actions_and_editor_keep_local_undo(desktop):
    app = desktop
    dialog = app.open_source_draft('readability')
    editor = dialog.editor
    editor.setFocus()
    QTest.keyClick(editor, Qt.Key.Key_End, Qt.KeyboardModifier.ControlModifier)
    original = editor.toPlainText()
    QTest.keyClicks(editor, '# retained text')
    text, before = editor.toPlainText(), state(app)
    cursor = editor.textCursor().position()
    app.appearance.apply('high_contrast', 22)
    app.qt.processEvents()
    assert dialog.editor is editor and editor.hasFocus()
    assert editor.toPlainText() == text and editor.textCursor().position() == cursor
    dialog.resize(760, 620)
    for button in (dialog.check_button, dialog.save_button, dialog.reload_button,
                   dialog.external_button, dialog.discard_button, dialog.hide_button):
        reach(app, button)
    reach(app, editor)
    QTest.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert editor.toPlainText() == original and not dialog.draft.pending
    assert state(app) == before


def test_field_draft_focus_caret_and_text_selection_survive_appearance(desktop):
    app, window = desktop, desktop.windows['Entities']
    entity = app.session.primary
    row = window.form.rows[f'entity.{entity}.Position.x']
    reach(app, row.input)
    row.input.selectAll()
    QTest.keyClicks(row.input, '7.625')
    row.input.setSelection(1, 3)
    selection = row.input.selectionStart(), row.input.selectedText(), row.input.cursorPosition()
    before = state(app)
    for theme, points in [('high_contrast', 22), ('light', 8), ('light', 14)]:
        app.appearance.apply(theme, points)
        app.qt.processEvents()
        assert window.form.rows[row.key] is row and row.input.hasFocus()
        assert row.pending and row.input.text() == '7.625'
        assert (row.input.selectionStart(), row.input.selectedText(), row.input.cursorPosition()) == selection
        assert state(app) == before


def test_growing_font_reveals_the_same_focused_field_after_layout(desktop):
    app, window = desktop, desktop.windows['Entities']
    app.appearance.apply('light', 8)
    window.resize(760, 620)
    app.qt.processEvents()
    row = window.form.rows[f'entity.{app.session.primary}.Position.y']
    reach(app, row.input)
    row.input.selectAll()
    QTest.keyClicks(row.input, '8.25')
    before = state(app)
    app.appearance.apply('high_contrast', 22)
    for _ in range(6):
        app.qt.processEvents()
    assert row.input.hasFocus() and row.pending and row.input.text() == '8.25'
    parent = row.input.parentWidget()
    while parent is not None:
        if isinstance(parent, QScrollArea) and parent.widget().isAncestorOf(row.input):
            assert parent.viewport().rect().contains(row.input.mapTo(parent.viewport(), row.input.rect().center()))
        parent = parent.parentWidget()
    assert state(app) == before


def test_tool_feedback_grows_with_font_and_keeps_two_lines(desktop):
    app, label = desktop, desktop.context_tools.message
    app.appearance.apply('light', 8)
    app.qt.processEvents()
    small = label.height()
    app.appearance.apply('light', 22)
    app.qt.processEvents()
    assert label.height() > small and label.height() >= label.fontMetrics().lineSpacing() * 2
    height = label.height()
    label.setText('A longer diagnostic that can wrap across the reserved feedback lines.')
    app.qt.processEvents()
    assert label.height() == height


def test_preferences_action_shared_by_all_editors_is_presentation_only(desktop):
    app = desktop
    action = app.get_action('preferences')
    assert all(action in window.edit_menu.actions() for window in app.windows.values())
    before, handled, errors = state(app), [], []
    def choose():
        try:
            dialog = app.qt.activeModalWidget()
            assert isinstance(dialog, AppearanceDialog)
            dialog.theme.setCurrentIndex(dialog.theme.findData('high_contrast'))
            dialog.font_points.setValue(18)
            dialog.apply_button.click()
            handled.append(dialog)
            dialog.close_button.click()
        except BaseException as error:
            errors.append(error)
            modal = app.qt.activeModalWidget()
            if modal is not None:
                modal.reject()
    QTimer.singleShot(0, choose)
    assert app.invoke_action('preferences')
    if errors:
        raise errors[0]
    assert handled and app.appearance.current.font_points == 18
    assert app.appearance.current.theme == 'high_contrast'
    assert state(app) == before
