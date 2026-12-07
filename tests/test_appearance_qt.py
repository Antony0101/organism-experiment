"""Appearance is persisted desktop presentation, separate from scene/text history."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
from dataclasses import FrozenInstanceError
from types import SimpleNamespace

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QCoreApplication, QEvent, QSettings, Qt
from PySide6.QtGui import QColor, QFont, QPalette, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QLineEdit, QVBoxLayout, QWidget
from shiboken6 import isValid

from simworld import Position, World
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.errors import ValidationError
from simworld.editor.gui_appearance import AppearanceDialog, AppearancePreferences, AppearanceSettings
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.project import ProjectManager


@pytest.fixture
def qt():
    app = QApplication.instance() or QApplication([])
    app.setQuitOnLastWindowClosed(False)
    original = QFont(app.font()), QPalette(app.palette()), app.styleSheet()
    yield app
    app.setFont(original[0])
    app.setPalette(original[1])
    app.setStyleSheet(original[2])
    app.processEvents()


@pytest.fixture
def services(qt, tmp_path):
    created = []
    def create(theme=None, points=None, settings=None):
        settings = settings or QSettings(str(tmp_path / f'appearance-{len(created)}.ini'), QSettings.Format.IniFormat)
        if theme is not None:
            settings.setValue('appearance/theme', theme)
        if points is not None:
            settings.setValue('appearance/font_points', points)
        service = AppearancePreferences(qt, settings)
        created.append(service)
        return service
    yield create
    for service in reversed(created):
        service.close()


def presentation(qt):
    return QFont(qt.font()), QPalette(qt.palette()), qt.styleSheet()


def contrast(first, second):
    def luminance(color):
        channels = [channel / 12.92 if channel <= .04045 else ((channel + .055) / 1.055) ** 2.4
                    for channel in (color.redF(), color.greenF(), color.blueF())]
        return sum(value * coefficient for value, coefficient in zip(channels, (.2126, .7152, .0722)))
    high, low = sorted((luminance(first), luminance(second)), reverse=True)
    return (high + .05) / (low + .05)


@pytest.mark.parametrize('theme', ['light', 'high_contrast'])
def test_actual_application_palette_has_readable_active_inactive_disabled_and_selection_pairs(qt, services, theme):
    service = services(theme, 14)
    palette = qt.palette()
    pairs = [('Text', 'Base'), ('WindowText', 'Window'), ('ButtonText', 'Button'),
             ('ToolTipText', 'ToolTipBase'), ('HighlightedText', 'Highlight'),
             ('PlaceholderText', 'Base'), ('Link', 'Base'), ('LinkVisited', 'Base')]
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive, QPalette.ColorGroup.Disabled):
        for foreground, background in pairs:
            ratio = contrast(palette.color(group, getattr(QPalette.ColorRole, foreground)),
                             palette.color(group, getattr(QPalette.ColorRole, background)))
            assert ratio >= 4.5, (theme, group, foreground, background, ratio)
    for color in ('#b42a24', '#286b33', '#924f16'):
        assert contrast(QColor(color), palette.color(QPalette.ColorRole.Base)) >= 4.5
    assert service.current == AppearanceSettings(theme, 14) and qt.font().pointSize() == 14


def test_leases_restore_last_live_owner_and_exact_original_presentation(qt, services):
    font = QFont(qt.font())
    font.setPointSize(13)
    font.setItalic(True)
    palette = QPalette(qt.palette())
    palette.setColor(QPalette.ColorRole.Window, QColor('#dbe6ef'))
    qt.setFont(font)
    qt.setPalette(palette)
    qt.setStyleSheet('QLabel { margin: 1px; }')
    original = presentation(qt)
    first, second, third = services('light', 9), services('high_contrast', 18), services('light', 12)
    top = presentation(qt)
    second.close()  # Releasing an inactive lease must not alter the active one.
    assert presentation(qt) == top
    third.close()
    assert qt.font().pointSize() == 9 and qt.font().italic()
    assert qt.palette().color(QPalette.ColorRole.Highlight) == QColor('#005a9c')
    first.close()
    assert presentation(qt) == original
    first.close()
    assert presentation(qt) == original


def test_applying_an_older_live_lease_becomes_owner_without_losing_newer_settings(qt, services):
    original = presentation(qt)
    first, second = services('light', 8), services('high_contrast', 22)
    notifications = []
    first.changed.connect(notifications.append)
    candidate = first.apply('high_contrast', 15)
    assert first.current is candidate and notifications == [candidate]
    assert second.current == AppearanceSettings('high_contrast', 22) and qt.font().pointSize() == 15
    first.close()
    assert qt.font().pointSize() == 22
    second.close()
    assert presentation(qt) == original


def test_stylesheet_caches_follow_font_palette_and_last_lease_restoration(qt, services):
    qt.setStyleSheet('QLabel { margin: 1px; }')
    original = presentation(qt)
    body = QWidget()
    layout = QVBoxLayout(body)
    plain, bold, error = QLabel('Plain'), QLabel('Heading'), QLabel('Error')
    bold.setStyleSheet('font-weight: bold')
    error.setStyleSheet('color: #b42a24')
    line = QLineEdit('Retained input')
    for widget in (plain, bold, error, line):
        layout.addWidget(widget)
    body.show()
    qt.processEvents()
    original_fonts = [QFont(widget.font()) for widget in (plain, bold, error, line)]
    first = services('light', 8)
    second = services('high_contrast', 22)
    for theme, points in [('light', 8), ('high_contrast', 22), ('light', 22), ('light', 8)]:
        second.apply(theme, points)
        qt.processEvents()
        assert all(widget.font().pointSize() == points for widget in (plain, bold, error, line))
        assert bold.font().bold() and not plain.font().bold()
        assert error.palette().color(QPalette.ColorRole.WindowText) == QColor('#b42a24')
        expected_selection = '#ffd800' if theme == 'high_contrast' else '#005a9c'
        assert line.palette().color(QPalette.ColorRole.Highlight) == QColor(expected_selection)
        assert qt.styleSheet() == original[2]
    first.apply('high_contrast', 14)
    first.close()
    qt.processEvents()
    assert all(widget.font().pointSize() == 8 for widget in (plain, bold, error, line))
    second.close()
    qt.processEvents()
    assert presentation(qt) == original
    assert [widget.font() for widget in (plain, bold, error, line)] == original_fonts
    assert line.text() == 'Retained input'
    body.close()
    body.deleteLater()


@pytest.mark.parametrize('failure_phase', ['first_window', 'context_tools'])
def test_failed_desktop_construction_restores_prior_live_owner_and_releases_resources(qt, tmp_path, monkeypatch,
                                                                                      failure_phase):
    from simworld.editor import gui_qt, gui_tools

    qt.setStyleSheet('QLabel { margin: 1px; }')
    prior_settings = QSettings(str(tmp_path / 'prior.ini'), QSettings.Format.IniFormat)
    prior_settings.setValue('appearance/theme', 'light')
    prior_settings.setValue('appearance/font_points', 10)
    prior = DesktopApp(EditorSession(World(8, 8, seed=92)), settings=prior_settings,
                       recovery_root=tmp_path / 'prior-recovery')
    prior.main.show()
    qt.processEvents()
    before = presentation(qt)
    registry = qt._simworld_appearance_leases
    live_leases = tuple(registry.leases)
    prior_state = (world_fingerprint(prior.session.world), store_order(prior.session.world),
                   deepcopy(prior.session.world.rng.bit_generator.state), prior.session.history.token,
                   prior.session.dirty)
    failed_session = EditorSession(World(8, 8, seed=93))
    original_listeners = tuple(failed_session._listeners)
    failed_settings = QSettings(str(tmp_path / 'failed.ini'), QSettings.Format.IniFormat)
    failed_settings.setValue('appearance/theme', 'high_contrast')
    failed_settings.setValue('appearance/font_points', 22)
    controllers, closed_controllers, constructed_windows = [], [], []
    controller_type, window_type = gui_qt.DesktopController, gui_qt.NativeWindow

    def tracked_controller(*args, **kwargs):
        controller = controller_type(*args, **kwargs)
        controllers.append(controller)
        original_close = controller.close
        def close():
            closed_controllers.append(controller)
            return original_close()
        controller.close = close
        return controller

    def first_window(*args, **kwargs):
        if failure_phase == 'first_window':
            raise RuntimeError('deliberate first window construction failure')
        window = window_type(*args, **kwargs)
        constructed_windows.append(window)
        return window

    def context_tools(*args, **kwargs):
        raise RuntimeError('deliberate context tools construction failure')

    monkeypatch.setattr(gui_qt, 'DesktopController', tracked_controller)
    monkeypatch.setattr(gui_qt, 'NativeWindow', first_window)
    if failure_phase == 'context_tools':
        monkeypatch.setattr(gui_tools, 'ContextTools', context_tools)
    try:
        with pytest.raises(RuntimeError, match='deliberate .* construction failure'):
            DesktopApp(failed_session, settings=failed_settings, recovery_root=tmp_path / 'failed-recovery')
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qt.processEvents()
        assert presentation(qt) == before
        assert tuple(registry.leases) == live_leases
        assert len(controllers) == 1 and closed_controllers == controllers
        assert tuple(failed_session._listeners) == original_listeners
        assert all(not isValid(window) for window in constructed_windows)
        assert prior.main.isVisible() and not prior._closed
        assert (world_fingerprint(prior.session.world), store_order(prior.session.world),
                deepcopy(prior.session.world.rng.bit_generator.state), prior.session.history.token,
                prior.session.dirty) == prior_state
    finally:
        # Keep a failing regression isolated while the constructor fix is under review.
        for lease in tuple(registry.leases):
            if lease not in live_leases:
                lease.close()
        for controller in controllers:
            if controller not in closed_controllers:
                controller.close()
        for window in constructed_windows:
            if isValid(window):
                window.hide()
                window.deleteLater()
        prior.shutdown()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize('theme,points', [('dark', 12), ([], 12), ('light', 7), ('light', 23),
                                         ('light', 12.5), ('light', True), ('light', '14')])
def test_invalid_apply_leaves_settings_presentation_and_notifications_unchanged(qt, services, theme, points):
    service = services('light', 11)
    before = presentation(qt)
    saved = {key: service.settings.value(key) for key in service.settings.allKeys()}
    changed = []
    service.changed.connect(changed.append)
    with pytest.raises(ValidationError):
        service.apply(theme, points)
    assert presentation(qt) == before and service.current == AppearanceSettings('light', 11)
    assert {key: service.settings.value(key) for key in service.settings.allKeys()} == saved and not changed


@pytest.mark.parametrize('theme,points,expected_theme', [('missing-theme', 'broken', 'light'),
                                                       (['light'], True, 'light'),
                                                       ('high_contrast', 100, 'high_contrast')])
def test_invalid_saved_preferences_fall_back_independently_without_rewriting(qt, services, theme, points, expected_theme):
    original_font = qt.font().pointSize()
    service = services(theme, points)
    expected_points = min(22, max(8, original_font)) if original_font > 0 else 10
    assert service.current == AppearanceSettings(expected_theme, expected_points)
    assert service.settings.value('appearance/theme') == theme
    assert service.settings.value('appearance/font_points') == points


def test_preferences_persist_only_their_keys_and_reopen_after_closing(qt, services, tmp_path):
    path = tmp_path / 'persisted.ini'
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    settings.setValue('workspace/unrelated', 'keep')
    service = services(settings=settings)
    result = service.apply('high_contrast', 17)
    with pytest.raises(FrozenInstanceError):
        result.font_points = 9
    service.close()
    with pytest.raises(ValidationError, match='closed'):
        service.apply('light', 8)
    reopened = services(settings=QSettings(str(path), QSettings.Format.IniFormat))
    assert reopened.current == AppearanceSettings('high_contrast', 17)
    assert reopened.settings.value('workspace/unrelated') == 'keep'
    assert set(reopened.settings.allKeys()) == {'appearance/theme', 'appearance/font_points', 'workspace/unrelated'}


def test_dialog_stages_controls_until_explicit_apply_and_close_keeps_applied_settings(qt, services):
    service = services('light', 10)
    parent = QWidget()
    desktop = SimpleNamespace(main=parent, appearance=service)
    dialog = AppearanceDialog(desktop)
    dialog.show()
    dialog.activateWindow()
    dialog.theme.setCurrentIndex(dialog.theme.findData('high_contrast'))
    dialog.font_points.setFocus()
    dialog.font_points.selectAll()
    QTest.keyClicks(dialog.font_points, '17')
    QTest.keyClick(dialog.font_points, Qt.Key.Key_Return)
    qt.processEvents()
    assert dialog.isVisible() and service.current == AppearanceSettings('light', 10)
    QTest.mouseClick(dialog.apply_button, Qt.MouseButton.LeftButton)
    assert dialog.isVisible() and service.current == AppearanceSettings('high_contrast', 17)
    assert 'Applied' in dialog.message.text()
    dialog.font_points.setValue(8)
    QTest.keyClick(dialog, Qt.Key.Key_Escape)
    assert not dialog.isVisible() and service.current == AppearanceSettings('high_contrast', 17)
    parent.close()


def test_dialog_error_keeps_staged_controls_and_service_state(qt, services):
    service = services('light', 10)
    parent = QWidget()
    dialog = AppearanceDialog(SimpleNamespace(main=parent, appearance=service))
    dialog.show()
    dialog.theme.setCurrentIndex(dialog.theme.findData('high_contrast'))
    dialog.font_points.setValue(22)
    service.close()
    QTest.mouseClick(dialog.apply_button, Qt.MouseButton.LeftButton)
    assert dialog.isVisible() and 'closed' in dialog.message.text()
    assert dialog.theme.currentData() == 'high_contrast' and dialog.font_points.value() == 22
    assert service.current == AppearanceSettings('light', 10)
    dialog.close()
    parent.close()


SOURCE = '''from simworld import system
@system
def appearance_source_probe(world):
    world.resources['appearance_runs'] = world.resources.get('appearance_runs', 0) + 1
'''


@pytest.fixture
def desktop(tmp_path, request):
    qt = QApplication.instance() or QApplication([])
    old_stylesheet = qt.styleSheet()
    if getattr(request, 'param', None) == 'global_stylesheet':
        qt.setStyleSheet('QLabel { margin: 1px; }')
    project = ProjectManager.create(tmp_path / 'project')
    source = project.new_plugin_file('appearance', SOURCE)
    session = EditorSession(World(12, 10, seed=92), project=project)
    project.load_plugins(session.world)
    session.select(session.world.spawn(Position(2, 3)))
    session.save_scene(project.scene_path('appearance'))
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat),
                     recovery_root=tmp_path / 'recovery')
    # The service can be tested before/independently of the desktop hook.
    if not hasattr(app, 'appearance'):
        app.appearance = AppearancePreferences(app.qt, app.settings)
    app._appearance_path = source
    app.main.show()
    app.open_window('Entities')
    app.open_window('Systems')
    app.qt.processEvents()
    yield app
    app.shutdown()
    app.appearance.close()
    qt.setStyleSheet(old_stylesheet)


def scene_state(app):
    session, history = app.session, app.session.history
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), history.token, history.revision,
            tuple(map(id, history._undo)), tuple(map(id, history._redo)), history._sealed,
            session.dirty, session._clean_token, session._misc_dirty,
            session.document_id, tuple(session.selection), session.world.tick, session.mode,
            app._appearance_path.read_bytes(), tuple((name, id(definition), id(definition.fn))
                                                    for name, definition in session.world._systems.items()))


def test_font_and_theme_keep_focused_field_object_draft_selection_caret_and_local_undo(desktop):
    app = desktop
    window = app.windows['Entities']
    key = f'entity.{app.session.primary}.Position.x'
    row = window.form.rows[key]
    window.activateWindow()
    row.input.setFocus()
    app.qt.processEvents()
    original = row.input.text()
    row.input.setCursorPosition(len(original))
    QTest.keyClicks(row.input, '.25')
    text = row.input.text()
    row.input.setSelection(1, 2)
    cursor = row.input.cursorPosition(), row.input.selectionStart(), row.input.selectedText()
    assert row.pending and row.input.hasFocus() and row.input.isUndoAvailable()
    app.session.history._sealed = False
    before = scene_state(app)
    app.appearance.apply('high_contrast', 22)
    app.qt.processEvents()
    assert window.form.rows[key] is row and app.drafts[key] is row
    assert row.input.hasFocus() and row.input.text() == text and row.pending
    assert (row.input.cursorPosition(), row.input.selectionStart(), row.input.selectedText()) == cursor
    assert scene_state(app) == before
    QTest.keyClick(row.input, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert row.input.text() == original and scene_state(app) == before
    QTest.keyClick(row.input, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    assert row.input.text() == text and scene_state(app) == before


def test_existing_source_document_caret_undo_and_other_pending_drafts_survive_appearance(desktop):
    app = desktop
    entity_window = app.windows['Entities']
    key = f'entity.{app.session.primary}.Position.x'
    row = entity_window.form.rows[key]
    row.input.setText('pending field')
    dialog = app.open_source_draft('appearance')
    dialog.activateWindow()
    dialog.editor.setFocus()
    app.qt.processEvents()
    original = dialog.editor.toPlainText()
    dialog.editor.moveCursor(QTextCursor.MoveOperation.End)
    QTest.keyClicks(dialog.editor, '# retained source text')
    typed, document = dialog.editor.toPlainText(), dialog.editor.document()
    cursor = dialog.editor.textCursor()
    cursor.setPosition(cursor.position() - 3, QTextCursor.MoveMode.KeepAnchor)
    dialog.editor.setTextCursor(cursor)
    position = cursor.position(), cursor.anchor()
    app.session.history._sealed = False
    before = scene_state(app)
    app.appearance.apply('high_contrast', 18)
    app.appearance.apply('light', 8)
    app.qt.processEvents()
    assert dialog.editor.document() is document and dialog.editor.toPlainText() == typed
    assert dialog.editor.hasFocus() and (dialog.editor.textCursor().position(), dialog.editor.textCursor().anchor()) == position
    assert dialog.draft.text == typed and dialog.draft.pending and document.isUndoAvailable()
    assert entity_window.form.rows[key] is row and row.input.text() == 'pending field' and row.pending
    assert scene_state(app) == before
    QTest.keyClick(dialog.editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert dialog.editor.toPlainText() == original and not dialog.draft.pending and scene_state(app) == before
    QTest.keyClick(dialog.editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
    assert dialog.editor.toPlainText() == typed and dialog.draft.pending and scene_state(app) == before


@pytest.mark.parametrize('desktop', ['global_stylesheet'], indirect=True)
def test_styled_field_feedback_and_source_controls_resize_without_losing_drafts_or_local_undo(desktop):
    app = desktop
    window = app.windows['Entities']
    row = window.form.rows[f'entity.{app.session.primary}.Position.x']
    window.activateWindow()
    row.input.setFocus()
    row.input.selectAll()
    QTest.keyClicks(row.input, 'invalid retained draft')
    QTest.keyClick(row.input, Qt.Key.Key_Return)
    assert row.error.isVisible() and row.error.text() and row.pending
    header = window.form.group_headers['Position']
    dialog = app.open_source_draft('appearance')
    dialog.activateWindow()
    dialog.editor.setFocus()
    app.qt.processEvents()
    original = dialog.editor.toPlainText()
    dialog.editor.moveCursor(QTextCursor.MoveOperation.End)
    QTest.keyClicks(dialog.editor, '# styled appearance draft')
    text, document = dialog.editor.toPlainText(), dialog.editor.document()
    cursor = dialog.editor.textCursor()
    cursor.setPosition(cursor.position() - 3, QTextCursor.MoveMode.KeepAnchor)
    dialog.editor.setTextCursor(cursor)
    position = cursor.position(), cursor.anchor()
    app.session.history._sealed = False
    before = scene_state(app)
    stylesheet = app.qt.styleSheet()
    widgets = (header, row.label, row.hint, row.error, row.input, dialog.editor,
               dialog.reason_label, dialog.action_error)
    for theme, points in [('light', 8), ('high_contrast', 22), ('light', 22), ('light', 8)]:
        app.appearance.apply(theme, points)
        app.qt.processEvents()
        assert all(widget.font().pointSize() == points for widget in widgets)
        assert header.font().bold()
        assert row.error.palette().color(QPalette.ColorRole.WindowText) == QColor('#b42a24')
        assert dialog.reason_label.palette().color(QPalette.ColorRole.WindowText) == QColor('#924f16')
        assert app.qt.styleSheet() == stylesheet
        assert dialog.editor.document() is document and dialog.editor.toPlainText() == text
        assert dialog.editor.hasFocus()
        assert (dialog.editor.textCursor().position(), dialog.editor.textCursor().anchor()) == position
        assert row.input.text() == 'invalid retained draft' and row.pending and row.error.text()
        assert dialog.draft.text == text and dialog.draft.pending and scene_state(app) == before
    QTest.keyClick(dialog.editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert dialog.editor.toPlainText() == original and not dialog.draft.pending
    assert row.pending and scene_state(app) == before
