"""Type drafts expose reviewed whole-usage values before a reversible Apply."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QMessageBox, QTableWidgetItem

from simworld import Position, World
from simworld.registry import COMPONENTS
from simworld.editor import EditorSession, world_fingerprint, store_order
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.schema import ComponentSchema, FieldSchema


@pytest.fixture
def desktop(tmp_path, clean_components):
    session = EditorSession(World(12, 10))
    session.define_schema(ComponentSchema('MigrationWidgetData', [FieldSchema('value', 'float', 5),
                                                                  FieldSchema('old', 'str', 'retained')]))
    cls = COMPONENTS.get('MigrationWidgetData').cls
    first = session.world.spawn(Position(1, 2), cls(9, 'first'))
    second = session.world.spawn(cls(2, 'second'))
    session.world.define_prefab('full', {'Position': {'x': 1}, 'MigrationWidgetData': {'value': 9, 'old': 'prefab'}})
    session.world.define_prefab('partial', {'MigrationWidgetData': {}})
    session.history.clear()
    session._clean_token = session.history.token
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app._migration_ids = first, second
    app.main.show()
    window = app.open_window('Components')
    for index in range(window.catalog.topLevelItemCount()):
        item = window.catalog.topLevelItem(index)
        if item.text(0) == 'MigrationWidgetData':
            window.catalog.setCurrentItem(item)
            break
    app.qt.processEvents()
    yield app
    app.shutdown()


def snapshot(app):
    return (world_fingerprint(app.session.world), store_order(app.session.world),
            app.session.schemas.to_list(), app.session.history.token)


def draft(app):
    dialog = app.windows['Components'].edit_schema()
    dialog.fields.removeRow(1)
    dialog.fields.setItem(0, 2, QTableWidgetItem('1'))
    dialog.fields.setItem(0, 4, QTableWidgetItem('4'))
    dialog.add_field(FieldSchema('added', 'int', 7))
    return dialog


def test_first_apply_previews_then_second_apply_commits_all_supported_usages(desktop):
    app, session = desktop, desktop.session
    before = snapshot(app)
    info = COMPONENTS.get('MigrationWidgetData')
    originals = dict(session.world._stores['MigrationWidgetData'])
    prefabs = deepcopy(session.world.prefabs)
    dialog = draft(app)
    dialog.apply()
    assert snapshot(app) == before and dialog.isVisible()
    assert dialog.review_plan is not None and dialog.migration_preview.isReadOnly()
    text = dialog.migration_preview.toPlainText()
    assert all(word in text for word in ('value', 'old', 'added', 'full', 'partial'))
    assert str(app._migration_ids[0]) in text
    dialog.apply()
    assert not app.last_error and len(session.history) == 1
    assert [session.world.get(e, 'MigrationWidgetData').value for e in app._migration_ids] == [1, 2]
    assert all(session.world.get(e, 'MigrationWidgetData').added == 7 for e in app._migration_ids)
    assert 'old' not in session.world.prefabs['full']['MigrationWidgetData']
    assert session.world.prefabs['full']['MigrationWidgetData']['value'] == 1
    assert session.world.prefabs['partial']['MigrationWidgetData'] == {}
    after = snapshot(app)
    for _ in range(2):
        app.call(session.undo)
        assert snapshot(app) == before and COMPONENTS.get('MigrationWidgetData') is info
        assert all(session.world.get(e, 'MigrationWidgetData') is instance for e, instance in originals.items())
        assert session.world.prefabs == prefabs
        app.call(session.redo)
        assert snapshot(app) == after


def test_preview_cancel_and_changed_definition_do_not_publish(desktop):
    before = snapshot(desktop)
    dialog = draft(desktop)
    dialog.preview_migration()
    dialog.fields.setItem(0, 2, QTableWidgetItem('2'))
    dialog.apply()  # A changed candidate needs a fresh review, never an old approval.
    assert snapshot(desktop) == before and dialog.review_definition == dialog.read_schema().to_dict()
    dialog.reject()
    assert snapshot(desktop) == before


@pytest.mark.parametrize('change', ['instance', 'prefab'])
def test_changed_usage_after_preview_rejects_before_any_type_publication(desktop, change):
    app, session = desktop, desktop.session
    dialog = draft(app)
    dialog.preview_migration()
    if change == 'instance':
        session.world.get(app._migration_ids[1], 'MigrationWidgetData').value = 3
    else:
        session.world._prefabs['full']['MigrationWidgetData']['value'] = 2
    before, info = snapshot(app), COMPONENTS.get('MigrationWidgetData')
    dialog.apply()
    assert snapshot(app) == before and COMPONENTS.get('MigrationWidgetData') is info
    assert dialog.isVisible() and dialog.message.text()


def test_global_apply_cannot_bypass_migration_review(desktop):
    app = desktop
    dialog = draft(app)
    before = snapshot(app)
    assert not app.apply_drafts([dialog]) and app.last_error
    assert snapshot(app) == before
    dialog.preview_migration()
    assert app.apply_drafts([dialog])
    assert len(app.session.history) == 1 and not dialog.pending


def test_apply_cannot_substitute_a_definition_different_from_the_review(desktop):
    app = desktop
    dialog = draft(app)
    dialog.preview_migration()
    before = snapshot(app)
    replacement = ComponentSchema('MigrationWidgetData', [FieldSchema('unexpected', 'int', 8)])
    app.windows['Components'].apply_schema(dialog, replacement)
    assert app.last_error and snapshot(app) == before and dialog.isVisible()


def test_delete_preview_cancel_and_confirm_cover_prefab_usages_and_exact_undo(desktop, monkeypatch):
    app, session = desktop, desktop.session
    before, info = snapshot(app), COMPONENTS.get('MigrationWidgetData')
    messages = []
    def cancel(parent, title, text, *args):
        messages.append(text)
        return QMessageBox.StandardButton.Cancel
    monkeypatch.setattr(QMessageBox, 'question', cancel)
    app.windows['Components'].delete_schema()
    assert snapshot(app) == before and 'full' in messages[0] and 'partial' in messages[0]
    monkeypatch.setattr(QMessageBox, 'question', lambda *args: QMessageBox.StandardButton.Yes)
    app.windows['Components'].delete_schema()
    assert not app.last_error and 'MigrationWidgetData' not in COMPONENTS
    assert all('MigrationWidgetData' not in spec for spec in session.world.prefabs.values())
    assert 'Position' in session.world.prefabs['full']
    app.call(session.undo)
    assert snapshot(app) == before and COMPONENTS.get('MigrationWidgetData') is info
