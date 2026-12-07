"""Source routing and visible retained conflicts share one desktop document."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from PySide6.QtWidgets import QTableWidgetItem

from simworld import Position, World
from simworld.registry import COMPONENTS
from simworld.editor import EditorSession, world_fingerprint
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.project import ProjectManager
from simworld.editor.schema import ComponentSchema, FieldSchema

SOURCE = '''from simworld import component, system
@component
class OwnershipWidgetData:
    value: float = 1.
@system(name='ownership_widget_system')
def ownership_widget_system(world):
    world.resources['ownership_runs'] = world.resources.get('ownership_runs', 0) + 1
'''


@pytest.fixture
def desktop(tmp_path, clean_components):
    project = ProjectManager.create(tmp_path / 'project')
    path = project.new_plugin_file('ownership', SOURCE)
    session = EditorSession(World(12, 10), project=project)
    project.load_plugins(session.world)
    entity = session.world.spawn(Position(2, 3), COMPONENTS.get('OwnershipWidgetData').cls(7))
    session.define_schema(ComponentSchema('OwnershipUserData', [FieldSchema('value', 'int', 1)]))
    session.select(entity)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._source_path, app._source_entity = path, entity
    app.main.show()
    app.open_window('Entities')
    app.open_window('Components')
    app.open_window('Systems')
    app.qt.processEvents()
    yield app
    app.shutdown()


def choose(tree, name, column=0):
    for index in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(index)
        if item.text(column) == name:
            tree.setCurrentItem(item)
            return
    raise AssertionError(name)


def reload_reviewed_disk(app, systems):
    from simworld.editor.gui_source_activation import SourceActivationDialog

    errors, reviewed = [], []
    timer, watchdog = QTimer(), QTimer()
    timer.setSingleShot(True)
    watchdog.setSingleShot(True)

    def review():
        dialog = QApplication.activeModalWidget()
        try:
            assert isinstance(dialog, SourceActivationDialog)
            assert dialog.plan.path == app._source_path
            assert dialog.saved_text.toPlainText() == app._source_path.read_text()
            reviewed.append(dialog.plan)
            QTest.mouseClick(dialog.reload_button, Qt.MouseButton.LeftButton)
        except Exception as error:
            errors.append(error)
            if dialog is not None:
                dialog.reject()

    def timeout():
        errors.append(AssertionError('Source activation review did not complete.'))
        dialog = QApplication.activeModalWidget()
        if dialog is not None:
            dialog.reject()

    timer.timeout.connect(review)
    watchdog.timeout.connect(timeout)
    timer.start(0)
    watchdog.start(10000)
    try:
        QTest.mouseClick(systems.reload_button, Qt.MouseButton.LeftButton)
        assert reviewed and not errors, errors
    finally:
        timer.stop()
        watchdog.stop()


def test_plugin_component_source_routes_from_entities_types_and_systems_without_execution(desktop):
    app, session = desktop, desktop.session
    before, token = world_fingerprint(session.world), session.history.token
    entities = app.windows['Entities']
    entities.components.setCurrentText('OwnershipWidgetData')
    assert 'Project plugin' in entities.source_note.text()
    assert str(app._source_path) in entities.source_note.text()
    entities.component_source_button.click()
    dialog = app._source_dialog
    assert dialog.source_text.isReadOnly() and 'class OwnershipWidgetData' in dialog.source_text.toPlainText()
    assert dialog.source_location.plugin == 'plugin:ownership'
    dialog.owner_button.click()
    assert app.windows['Systems'].plugins.currentText() == 'plugin:ownership'
    components = app.windows['Components']
    choose(components.catalog, 'OwnershipWidgetData')
    assert components.source.isEnabled() and 'Project plugin' in components.details.toPlainText()
    components.view_source()
    assert app._source_dialog.source_location.path == app._source_path.resolve()
    systems = app.windows['Systems']
    choose(systems.tree, 'ownership_widget_system', 1)
    systems.view_source()
    assert app._source_dialog.source_location.plugin == 'plugin:ownership'
    assert 'ownership_runs' not in session.world.resources
    assert world_fingerprint(session.world) == before and token == session.history.token


def test_user_types_route_to_components_and_builtin_source_is_readonly(desktop):
    app = desktop
    entities = app.windows['Entities']
    entities.components.setCurrentText('OwnershipUserData')
    assert 'User schema' in entities.source_note.text() and not entities.component_source_button.isEnabled()
    entities.open_type_button.click()
    assert app.windows['Components'].chosen == 'OwnershipUserData'
    assert app.windows['Components'].edit_schema_button.isEnabled()
    entities.components.setCurrentText('Position')
    entities.component_source_button.click()
    assert app._source_dialog.source_location.owner == 'Python package'
    assert app._source_dialog.source_text.isReadOnly()


@pytest.mark.parametrize('remove_field', [False, True])
def test_successful_reload_retains_and_exposes_stale_instance_and_system_drafts(desktop, remove_field):
    app, session = desktop, desktop.session
    entities, systems = app.windows['Entities'], app.windows['Systems']
    key = f'entity.{app._source_entity}.OwnershipWidgetData.value'
    instance_row = entities.form.rows[key]
    instance_row.input.setText('9')
    choose(systems.tree, 'ownership_widget_system', 1)
    system_row = systems.form.rows['system.ownership_widget_system.order']
    system_row.input.setText('-5')
    source = SOURCE.replace('    value: float = 1.', '    extra: float = 2.' if remove_field else
                             '    value: float = 1.\n    extra: float = 2.')
    app._source_path.write_text(source)
    systems.plugins.setCurrentText('plugin:ownership')
    reload_reviewed_disk(app, systems)
    assert not app.last_error and instance_row.pending and system_row.pending
    assert instance_row.input.text() == '9' and system_row.input.text() == '-5'
    assert instance_row.stale and system_row.stale
    assert not instance_row.apply.isEnabled() and not system_row.apply.isEnabled()
    assert not session.history.can_undo
    assert app.main.conflict_button.isVisible()
    assert all(window.conflict_button.text().startswith('2 ') for window in app.windows.values())
    if remove_field:
        assert key not in entities.form.rows and instance_row.parent() is app.draft_store
    before = world_fingerprint(session.world)
    instance_row.commit()
    assert app.last_error and before == world_fingerprint(session.world)
    app.main.conflict_button.click()
    review = app._conflict_dialog
    assert key in review.text.toPlainText() and '9' in review.text.toPlainText()
    review.keep_button.click()
    assert instance_row.pending and system_row.pending
    app.review_conflicts()
    app._conflict_dialog.discard_button.click()
    assert not app.conflicting_drafts() and before == world_fingerprint(session.world)


def test_failed_reload_preserves_model_history_and_valid_pending_text_with_diagnostics(desktop):
    app, session = desktop, desktop.session
    row = app.windows['Entities'].form.rows[f'entity.{app._source_entity}.OwnershipWidgetData.value']
    row.input.setText('9')
    before, token, cls = world_fingerprint(session.world), session.history.token, COMPONENTS.get('OwnershipWidgetData').cls
    app._source_path.write_text('this is invalid Python !!!')
    systems = app.windows['Systems']
    systems.plugins.setCurrentText('plugin:ownership')
    reload_reviewed_disk(app, systems)
    assert world_fingerprint(session.world) == before and session.history.token == token
    assert COMPONENTS.get('OwnershipWidgetData').cls is cls
    assert row.pending and not row.stale and row.input.text() == '9'
    assert row.apply.isEnabled() and not app.conflicting_drafts()
    assert 'invalid syntax' in systems.diagnostics.toPlainText()


def test_schema_class_conflict_disables_apply_and_preview_without_losing_draft(desktop):
    app, session = desktop, desktop.session
    components = app.windows['Components']
    choose(components.catalog, 'OwnershipUserData')
    draft = components.edit_schema()
    draft.fields.setItem(0, 2, QTableWidgetItem('9'))
    assert draft.pending
    app.call(session.define_schema, ComponentSchema('OwnershipUserData', [FieldSchema('value', 'int', 2)]))
    assert draft.pending and draft.read_schema().fields[0].default == 9
    assert not draft.apply_button.isEnabled() and not draft.preview_button.isEnabled()
    assert 'reopen' in draft.message.text().casefold()
    assert draft in app.conflicting_drafts() and app.main.conflict_button.isVisible()
    before = world_fingerprint(session.world)
    assert not app.apply_drafts([draft])
    assert world_fingerprint(session.world) == before


def test_usage_change_requests_new_review_but_keeps_preview_available(desktop):
    app, session = desktop, desktop.session
    entity = app._source_entity
    app.call(session.add_component, entity, 'OwnershipUserData')
    components = app.windows['Components']
    choose(components.catalog, 'OwnershipUserData')
    draft = components.edit_schema()
    draft.fields.setItem(0, 2, QTableWidgetItem('3'))
    draft.preview_migration()
    app.call(session.set_field, entity, 'OwnershipUserData', 'value', 8)
    assert draft.pending and not draft.apply_button.isEnabled() and draft.preview_button.isEnabled()
    assert 'preview' in draft.message.text().casefold()
    draft.preview_migration()
    assert draft.apply_button.isEnabled()
