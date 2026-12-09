"""Help is available across windows/dialogs and preserves pending authored work."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QInputDialog, QLineEdit, QPlainTextEdit, QWhatsThis

from simworld import Brain, Position, World
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.gui_qt import DesktopApp, SchemaDraftDialog
from simworld.editor.gui_help import ensure_help, set_help, show_help


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=7)
    world.define_terrain('land', 0)
    world.fill_terrain('land')
    world.define_layer('food', dtype='float32', default=.5)
    world.define_layer('heat', dtype='float32')
    world.add_system(lambda world: None, name='help_probe')
    entity = world.spawn(Position(4, 3), Brain(), name='Help example')
    session = EditorSession(world)
    session.select(entity)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat),
                     recovery_root=tmp_path / 'recovery')
    app.main.show()
    app.qt.processEvents()
    yield app, entity
    QWhatsThis.hideText()
    QWhatsThis.leaveWhatsThisMode()
    app.shutdown()


def snapshot(app):
    return (world_fingerprint(app.session.world), app.session.history.token,
            deepcopy(app.session.world.rng.bit_generator.state), tuple(app.session.selection), app.session.dirty)


def assert_help(control, *phrases):
    assert all(phrase.casefold() in control.toolTip().casefold() for phrase in phrases), control.toolTip()
    assert control.whatsThis() and control.accessibleDescription()


def test_main_windows_offer_purposeful_help_and_keep_scene_neutral(desktop):
    app, entity = desktop
    before = snapshot(app)
    windows = {role: app.open_window(role) for role in ('Entities', 'Components', 'Systems', 'World')}
    app.qt.processEvents()
    entities, world, systems = windows['Entities'], windows['World'], windows['Systems']
    assert_help(entities.search, 'Filter entities', 'ID')
    assert_help(entities.component_filter, 'Position, Brain')
    assert_help(entities.form.rows[f'entity.{entity}.Position.x'].input, 'Horizontal', 'finite', 'Apply', 'Save')
    assert_help(world.form.rows['setting.dt'].input, 'greater than 0', 'simulated time')
    assert_help(world.layer_form.rows['layer.heat.min'].input, 'float32', '4 bytes', 'shape ()', 'null')
    assert_help(world.form.rows['resource.rng'].input, 'PCG64', 'Read-only')
    assert 'Enter applies' not in world.form.rows['resource.rng'].input.accessibleDescription()
    assert_help(world.brush_radius, '0 to 512')
    assert_help(windows['Components'].catalog, 'type definitions')
    assert_help(systems.tree, 'schedule order', 'Every')
    for window in app.windows.values():
        assert window.help_menu.title() == 'Help'
        for action in window.edit_menu.actions():
            if not action.isSeparator():
                assert action.whatsThis()
    assert snapshot(app) == before


def test_f1_and_shift_f1_preserve_a_pending_value_without_apply_or_rng_draw(desktop, monkeypatch):
    app, entity = desktop
    window = app.open_window('Entities')
    row = window.form.rows[f'entity.{entity}.Position.x']
    row.input.setFocus()
    row.input.setText('6.25')
    before = snapshot(app)
    calls = []
    monkeypatch.setattr(QWhatsThis, 'showText', lambda *args: calls.append(args))
    QTest.keyClick(row.input, Qt.Key.Key_F1)
    assert calls and 'Horizontal' in calls[0][1]
    assert row.pending and row.input.text() == '6.25' and snapshot(app) == before
    QTest.keyClick(row.input, Qt.Key.Key_F1, Qt.KeyboardModifier.ShiftModifier)
    assert QWhatsThis.inWhatsThisMode()
    QWhatsThis.leaveWhatsThisMode()
    assert row.pending and row.input.text() == '6.25' and snapshot(app) == before
    row.discard()


def test_help_works_inside_modal_brain_and_dynamic_rule_forms(desktop, monkeypatch):
    from simworld.editor.gui_brain_config import BrainConfigDialog
    from simworld.editor.gui_rule_actions import RuleActionsDialog
    from simworld.editor.gui_rule_conditions import RuleConditionsDialog
    app, entity = desktop
    before = snapshot(app)
    brain = BrainConfigDialog(app, entity)
    brain.show()
    brain.kind.setCurrentText('seek_field')
    app.qt.processEvents()
    assert_help(brain.controls['bite'], 'Maximum amount', 'Minimum: 0')
    assert_help(brain.controls['field'], 'scalar grid layer', 'food')
    assert_help(brain.controls['eat'], 'Unchecked', 'false')
    seen = []
    monkeypatch.setattr(QWhatsThis, 'showText', lambda *args: seen.append(args))
    with app.modal_operation():
        brain.controls['bite'].setFocus()
        QTest.keyClick(brain.controls['bite'], Qt.Key.Key_F1)
    assert seen
    params = {'rules': [{'when': 'energy < 20', 'do': {'action': 'move', 'dx': .5}}]}
    actions = RuleActionsDialog(app, params)
    actions.show()
    conditions = RuleConditionsDialog(app, params)
    conditions.show()
    app.qt.processEvents()
    assert_help(actions.controls['dx'], 'displacement', 'Positive moves right')
    assert_help(conditions.conditions.cellWidget(0, 0), 'Energy.value', 'field:food', 'quoted')
    assert_help(conditions.conditions.cellWidget(0, 1), 'less than', 'AND')
    for dialog in (conditions, actions, brain):
        dialog.reject()
    assert snapshot(app) == before


def test_pointing_at_apply_in_help_mode_does_not_commit_the_field(desktop):
    app, entity = desktop
    window = app.open_window('Entities')
    app.qt.processEvents()
    row = window.form.rows[f'entity.{entity}.Position.x']
    row.input.setText('6.25')
    before = snapshot(app)
    QWhatsThis.enterWhatsThisMode()
    QTest.mouseClick(row.apply, Qt.MouseButton.LeftButton)
    assert row.pending and row.input.text() == '6.25' and snapshot(app) == before
    QWhatsThis.hideText()
    QWhatsThis.leaveWhatsThisMode()
    row.discard()


def test_creation_schema_and_project_forms_explain_formats_before_commit(desktop):
    from simworld.editor.gui_entity_creator import EntityCreatorDialog
    from simworld.editor.gui_project_save import ProjectDestinationDialog
    from simworld.editor.gui_workspace import NewWorldDialog
    app, entity = desktop
    before = snapshot(app)
    creator, schema = EntityCreatorDialog(app), SchemaDraftDialog(app, parent=app.main)
    project, new_world = ProjectDestinationDialog(app), NewWorldDialog(app.main)
    for dialog in (creator, schema, project, new_world):
        dialog.show()
    schema.add_field()
    app.qt.processEvents()
    assert_help(creator.x, 'horizontal', 'excluding')
    color_row = creator.field_rows['Appearance', 'color']
    assert '255, 128, 0' in creator.fields.item(color_row, 3).toolTip()
    assert 'JSON' in schema.fields.horizontalHeaderItem(2).toolTip()
    assert 'double quotes' in schema.fields.item(0, 2).toolTip()
    assert_help(schema.fields.cellWidget(0, 1), 'Available types')
    assert_help(schema.apply_button, 'migration', 'Preview')
    assert_help(project.folder, 'does not already exist')
    assert_help(new_world.create_button, 'new-world specification')
    schema.discard()
    for dialog in (creator, schema, project, new_world):
        dialog.reject()
    assert snapshot(app) == before


def test_define_json_help_does_not_describe_cancel_as_a_definition(desktop):
    app, _ = desktop
    dialog = QInputDialog(app.main)
    dialog.setWindowTitle('Define layer')
    dialog.setOption(QInputDialog.InputDialogOption.UsePlainTextEditForTextInput)
    dialog.show()
    app.qt.processEvents()
    control = dialog.findChild(QPlainTextEdit)
    assert_help(control, 'float32', 'JSON')
    cancel = next(button for button in dialog.findChildren(QAbstractButton) if button.text() == 'Cancel')
    assert_help(cancel, 'Close this dialog')
    assert 'float32' not in cancel.toolTip()
    dialog.reject()


def test_repeated_help_keeps_availability_reason_and_escapes_user_metadata(desktop):
    app, _ = desktop
    control = QLineEdit(app.main)
    set_help(control, 'A field with <b>user text</b> & values')
    assert '&lt;b&gt;user text&lt;/b&gt; &amp; values' in control.whatsThis()
    control.setToolTip('Unavailable: target has changed.')
    ensure_help(control)
    ensure_help(control)
    assert 'target has changed' in control.toolTip() and 'A field with' in control.toolTip()
    assert control.toolTip().count('A field with') == 1
    assert 'target has changed' in control.whatsThis() and 'target has changed' in control.accessibleDescription()
    assert show_help(None) is False


def test_field_help_refreshes_after_metadata_and_choice_changes(desktop):
    app, entity = desktop
    entities = app.open_window('Entities')
    row = entities.form.rows[f'entity.{entity}.Position.x']
    row.field_info.tooltip = 'A new explanation for this coordinate'
    row.field_info.max = 11
    row.update_help()
    assert_help(row.input, 'new explanation', 'Maximum: 11')
    systems = app.open_window('Systems')
    for index in range(systems.tree.topLevelItemCount()):
        item = systems.tree.topLevelItem(index)
        if item.text(1) == 'help_probe':
            systems.tree.setCurrentItem(item)
            break
    row = systems.form.rows['system.help_probe.stage']
    assert_help(row.stage_choices, 'adjacent field draft', 'Available stages')
    app.session.world.scheduler.add_stage('help_stage')
    systems.refresh()
    assert_help(row.stage_choices, 'help_stage')
