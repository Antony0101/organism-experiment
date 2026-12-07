"""Keyboard actions respect local editing, full entity IDs and file boundaries."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from simworld import World, Position, Appearance
from simworld.components import Parent
from simworld.editor import EditorSession, world_fingerprint, store_order
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=91)
    root = world.spawn(Position(1, 1), name='Root')
    child = world.spawn(Position(2, 2), Appearance(), Parent(root), name='Child')
    leaf = world.spawn(Position(3, 3), Parent(child), name='Leaf')
    session = EditorSession(world)
    session.select(child)
    session.save_scene(tmp_path / 'keyboard.scene.json')
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.main.show()
    app.entity_window = app.open_window('Entities')
    app.system_window = app.open_window('Systems')
    app.world_window = app.open_window('World')
    app.entity_window.resize(1100, 900)
    app.fixture_ids = root, child, leaf
    yield app
    app.shutdown()


def focus(app, widget):
    widget.window().show()
    widget.window().activateWindow()
    widget.setFocus()
    app.qt.processEvents()
    assert app.qt.focusWidget() is widget


def state(app):
    session = app.session
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), session.history.token,
            len(session.history), session.dirty)


def modal(app, trigger, expected, handler):
    errors, handled = [], []
    def respond():
        dialog = QApplication.activeModalWidget()
        try:
            assert isinstance(dialog, expected), type(dialog).__name__
            handled.append(dialog)
            handler(dialog)
            assert not dialog.isVisible(), ('Keyboard did not resolve dialog', dialog.windowTitle(),
                                             getattr(dialog, 'message', None).text() if hasattr(dialog, 'message') else '')
        except BaseException as error:
            errors.append(error)
            if dialog is not None:
                dialog.reject()
    QTimer.singleShot(0, respond)
    trigger()
    assert handled
    if errors:
        raise errors[0]
    return handled[0]


@pytest.mark.parametrize('target', ['field', 'entity-filter', 'component-choice', 'system-tree', 'plugin-choice', 'world-button'])
def test_delete_and_duplicate_never_leak_from_other_controls(desktop, target):
    app = desktop
    window = app.entity_window
    controls = {
        'field': window.form.rows[f'entity.{app.fixture_ids[1]}.Position.x'].input,
        'entity-filter': window.search, 'component-choice': window.components,
        'system-tree': app.system_window.tree, 'plugin-choice': app.system_window.plugins,
        'world-button': app.world_window.apply_brush,
    }
    widget = controls[target]
    if not widget.isEnabled():
        # A plugin choice can be empty in a standalone world; inspection still
        # needs to retain ordinary combo keyboard semantics when enabled.
        widget.setEnabled(True)
    focus(app, widget)
    before = state(app)
    QTest.keyClick(widget, Qt.Key.Key_Delete)
    QTest.keyClick(widget, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    assert state(app) == before and len(app.session.world.entities()) == 3


@pytest.mark.parametrize('target', ['field', 'component-choice', 'brush-radius'])
def test_simulation_keys_and_local_text_undo_stay_in_inputs(desktop, target):
    app, window = desktop, desktop.entity_window
    row = window.form.rows[f'entity.{app.fixture_ids[1]}.Position.x']
    controls = {'field': row.input, 'component-choice': window.components,
                'brush-radius': app.world_window.brush_radius}
    widget = controls[target]
    focus(app, widget)
    before = state(app)
    QTest.keyClick(widget, Qt.Key.Key_F5)
    QTest.keyClick(widget, Qt.Key.Key_F10)
    assert app.session.mode == 'edit' and state(app) == before
    if target == 'field':
        QTest.keyClick(widget, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClicks(widget, '7.25')
        QTest.keyClick(widget, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        assert widget.text() != '7.25'
        QTest.keyClick(widget, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
        assert widget.text() == '7.25' and state(app) == before


@pytest.mark.parametrize('target', ['viewport', 'hierarchy'])
def test_entity_shortcuts_work_only_in_entity_context_and_shared_undo_works_elsewhere(desktop, target):
    app = desktop
    widget = app.viewport if target == 'viewport' else app.entity_window.tree
    before_count = len(app.session.world.entities())
    focus(app, widget)
    QTest.keyClick(widget, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
    assert len(app.session.world.entities()) == before_count + 1
    copy = app.session.primary
    assert copy not in app.fixture_ids
    QTest.keyClick(widget, Qt.Key.Key_Delete)
    assert not app.session.world.is_alive(copy)
    focus(app, app.system_window.tree)
    QTest.keyClick(app.system_window.tree, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert app.session.world.is_alive(copy)
    QTest.keyClick(app.system_window.tree, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert len(app.session.world.entities()) == before_count


@pytest.mark.parametrize('enter', [Qt.Key.Key_Return, Qt.Key.Key_Enter])
def test_field_enter_validates_once_and_escape_discards_only_focused_draft(desktop, enter):
    app, window = desktop, desktop.entity_window
    entity = app.fixture_ids[1]
    x, y = [window.form.rows[f'entity.{entity}.Position.{name}'] for name in ('x', 'y')]
    x.input.setText('7.25')
    y.input.setText('8.5')
    before = state(app)
    focus(app, x.input)
    QTest.keyClick(x.input, Qt.Key.Key_Escape)
    assert not x.pending and y.pending and y.input.text() == '8.5' and state(app) == before
    focus(app, y.input)
    token = app.session.history.token
    QTest.keyClick(y.input, enter)
    assert app.session.world.get(entity, Position).y == 8.5
    assert app.session.history.token != token and len(app.session.history) == 1
    y.input.setText('nan')
    token = app.session.history.token
    QTest.keyClick(y.input, enter)
    assert y.pending and y.input.text() == 'nan' and y.error.isVisible()
    assert app.session.history.token == token and app.session.world.get(entity, Position).y == 8.5
    QTest.keyClick(y.input, Qt.Key.Key_Escape)
    assert not y.pending and y.input.text() == '8.5' and app.session.history.token == token


def test_modified_viewport_tool_keys_do_not_change_the_selected_tool(desktop):
    app = desktop
    focus(app, app.viewport)
    for modifier in (Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier):
        QTest.keyClick(app.viewport, Qt.Key.Key_B, modifier)
        assert app.current_tool == 'select'
    QTest.keyClick(app.viewport, Qt.Key.Key_B)
    assert app.current_tool == 'paint'


def test_shared_shortcuts_cannot_bypass_the_modal_operation_guard(desktop):
    app = desktop
    focus(app, app.viewport)
    before = state(app)
    with app.modal_operation():
        QTest.keyClick(app.viewport, Qt.Key.Key_D, Qt.KeyboardModifier.ControlModifier)
        QTest.keyClick(app.viewport, Qt.Key.Key_Delete)
        QTest.keyClick(app.viewport, Qt.Key.Key_F10)
    assert state(app) == before and app.session.mode == 'edit'


def test_keyboard_create_save_open_and_cancel_share_the_normal_dispatcher(desktop, monkeypatch):
    from simworld.editor.gui_entity_creator import EntityCreatorDialog
    from simworld.editor.gui_workspace import NewWorldDialog
    app, session = desktop, desktop.session
    create = app.entity_window.edit_buttons['create']
    focus(app, create)
    def fill(dialog):
        focus(app, dialog.name)
        QTest.keyClicks(dialog.name, 'Keyboard entity')
        focus(app, dialog.create_button)
        QTest.keyClick(dialog.create_button, Qt.Key.Key_Return)
    dialog = modal(app, lambda: QTest.keyClick(create, Qt.Key.Key_Return), EntityCreatorDialog, fill)
    assert dialog.created_entity == session.primary and session.world.name_of(session.primary) == 'Keyboard entity'
    assert len(session.world.entities()) == 4 and session.dirty
    focus(app, app.entity_window.search)
    QTest.keyClick(app.entity_window.search, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert session.scene_path.exists() and not session.dirty
    saved = world_fingerprint(session.world), store_order(session.world)
    document = session.document_id
    monkeypatch.setattr(QFileDialog, 'getOpenFileName', lambda *args, **kwargs: (str(session.scene_path), ''))
    QTest.keyClick(app.entity_window.search, Qt.Key.Key_O, Qt.KeyboardModifier.ControlModifier)
    assert session.document_id != document and (world_fingerprint(session.world), store_order(session.world)) == saved
    focus(app, app.entity_window.search)
    before, document = state(app), session.document_id
    modal(app, lambda: QTest.keyClick(app.entity_window.search, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier),
          NewWorldDialog, lambda dialog: QTest.keyClick(dialog, Qt.Key.Key_Escape))
    assert state(app) == before and session.document_id == document


def test_hierarchy_arrows_collapse_expand_and_navigate_effective_parents(desktop):
    app, window = desktop, desktop.entity_window
    root, child, leaf = app.fixture_ids
    app.call(app.session.select, root)
    focus(app, window.tree)
    QTest.keyClick(window.tree, Qt.Key.Key_Home)
    before = state(app)
    QTest.keyClick(window.tree, Qt.Key.Key_Left)
    assert root in window.collapsed_branches and app.session.primary == root and state(app) == before
    QTest.keyClick(window.tree, Qt.Key.Key_Right)
    assert root not in window.collapsed_branches and state(app) == before
    QTest.keyClick(window.tree, Qt.Key.Key_Right)
    assert app.session.primary == child
    QTest.keyClick(window.tree, Qt.Key.Key_Left)
    assert child in window.collapsed_branches and app.session.primary == child
    QTest.keyClick(window.tree, Qt.Key.Key_Left)
    assert app.session.primary == root
    QTest.keyClick(window.tree, Qt.Key.Key_Right)
    QTest.keyClick(window.tree, Qt.Key.Key_Right)
    QTest.keyClick(window.tree, Qt.Key.Key_Right)
    assert app.session.primary == leaf
    window.search.setText('Leaf')
    QTest.keyClick(window.tree, Qt.Key.Key_Left)
    assert app.session.primary == child and window.hierarchy_model.filter_active


def test_full_model_home_end_pages_and_seam_arrows_reach_unmaterialized_ids(desktop):
    app, window = desktop, desktop.entity_window
    extra = [app.session.world.spawn(Position(), name=f'Extra {i}') for i in range(830)]
    app.refresh()
    before = state(app)
    focus(app, window.tree)
    QTest.keyClick(window.tree, Qt.Key.Key_End)
    assert app.session.primary == extra[-1] and window.tree.topLevelItemCount() <= 400
    assert window.row_window.start > 400
    QTest.keyClick(window.tree, Qt.Key.Key_Up)
    assert app.session.primary == extra[-2] and window.tree.topLevelItemCount() <= 400
    QTest.keyClick(window.tree, Qt.Key.Key_PageUp)
    index = next(i for i, row in enumerate(window.hierarchy_model.rows) if row.entity == app.session.primary)
    assert index < len(window.hierarchy_model.rows) - 3
    QTest.keyClick(window.tree, Qt.Key.Key_PageDown)
    QTest.keyClick(window.tree, Qt.Key.Key_Home)
    assert app.session.primary == app.fixture_ids[0] and window.row_window.start == 0
    assert state(app) == before


def test_tab_traversal_and_core_buddies_names_survive_passive_refresh(desktop):
    app, window = desktop, desktop.entity_window
    focus(app, window.search)
    QTest.keyClick(window.search, Qt.Key.Key_Tab)
    assert app.qt.focusWidget() is window.component_filter
    QTest.keyClick(window.component_filter, Qt.Key.Key_Backtab)
    assert app.qt.focusWidget() is window.search
    row = window.form.rows[f'entity.{app.fixture_ids[1]}.Position.x']
    assert row.label.buddy() is row.input and row.input.accessibleName()
    assert 'Escape' in row.input.accessibleDescription()
    assert app.viewport.accessibleName() and app.system_window.plugins.accessibleName()
    focus(app, window.tree)
    QTest.keyClick(window.tree, Qt.Key.Key_Tab)
    assert app.qt.focusWidget() is not window.tree


def test_source_multiline_return_local_undo_and_save_shortcut_do_not_touch_scene(desktop):
    from simworld.editor.project import ProjectManager
    app, session = desktop, desktop.session
    project = ProjectManager.create(session.scene_path.parent / 'source-project')
    path = project.new_plugin_file('keyboard_source', 'from simworld import system\n@system\ndef source_probe(world):\n    pass\n')
    session.project = project
    project.load_plugins(session.world)
    editor = app.open_source_draft('keyboard_source')
    focus(app, editor.editor)
    before = state(app)
    original = editor.draft.text
    editor.editor.moveCursor(editor.editor.textCursor().MoveOperation.End)
    QTest.keyClicks(editor.editor, '# keyboard')
    QTest.keyClick(editor.editor, Qt.Key.Key_Return)
    assert editor.draft.text.endswith('# keyboard\n') and editor.draft.pending
    QTest.keyClick(editor.editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert editor.draft.text.endswith('# keyboard') and state(app) == before
    QTest.keyClick(editor.editor, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert not editor.draft.pending and path.read_text() == editor.draft.text and state(app) == before
    assert editor.draft.text != original
    QTest.keyClicks(editor.editor, ' edited')
    pending = editor.draft.text
    QTest.keyClick(editor.editor, Qt.Key.Key_Escape)
    assert not editor.isVisible() and editor.draft.text == pending and editor.draft.pending
    assert state(app) == before
