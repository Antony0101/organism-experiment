"""Bounded Qt row ranges browse complete models without retargeting selection."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest

from simworld import World, Position
from simworld.editor import EditorSession, world_fingerprint, store_order
from simworld.editor.gui_qt import DesktopApp
from tests.test_hierarchy_qt import shown, snapshot


@pytest.fixture
def factory(tmp_path):
    apps = []
    def make(population=1003):
        world = World(12, 10, seed=90)
        entities = [world.spawn(Position(i % 12, i % 10), name=f'Row {i:05d}') for i in range(population)]
        session = EditorSession(world)
        session.select(entities[-1])
        app = DesktopApp(session, settings=QSettings(str(tmp_path / f'app{len(apps)}.ini'), QSettings.Format.IniFormat))
        app.main.show()
        window = app.open_window('Entities')
        window.resize(1000, 950)
        app.qt.processEvents()
        apps.append(app)
        return app, window, entities
    yield make
    for app in apps:
        app.shutdown()


def data(app):
    return world_fingerprint(app.session.world), store_order(app.session.world), deepcopy(app.session.world.rng.bit_generator.state)


def test_range_controls_reach_complete_model_and_materialize_at_most400(factory):
    app, window, entities = factory()
    before = snapshot(app)
    assert len(window.hierarchy_model.rows) == 1003 and shown(window) == entities[:400]
    for start in (399, 400, 700, 1002, 90000, -1):
        assert window.set_row_start(start)
        bounded = max(0, min(start, 1002))
        assert window.row_window.start == bounded
        assert shown(window) == entities[bounded:bounded + 400]
        assert window.tree.topLevelItemCount() <= 400 and snapshot(app) == before
    window.later_rows_button.click()
    assert window.row_window.start == 400 and window.first_row.value() == 401
    window.range_scroll.setValue(1000)
    assert shown(window) == entities[1000:]
    window.first_row.setValue(402)
    assert shown(window)[0] == entities[401]
    assert 'Showing rows 402–801 of 1003' in window.range_label.text()
    assert snapshot(app) == before


def test_reveal_primary_keeps_hidden_selection_and_retained_focused_draft(factory):
    app, window, entities = factory()
    row = window.form.rows[f'entity.{entities[-1]}.Position.x']
    row.input.setFocus()
    row.input.setText('8.125')
    row.input.setSelection(1, 3)
    before = snapshot(app)
    assert not window.tree.selectedItems()
    assert window.set_row_start(700)
    assert app.qt.focusWidget() is row.input and row.input.selectedText() == '.12'
    assert row.pending and window.form.rows[row.key] is row and snapshot(app) == before
    assert window.reveal_primary()
    assert entities[-1] in shown(window)
    assert window.tree.selectedItems()[0].data(0, Qt.ItemDataRole.UserRole) == str(entities[-1])
    assert window.tree.visualItemRect(window.tree.selectedItems()[0]).intersects(window.tree.viewport().rect())
    assert snapshot(app) == before


def test_ctrl_selection_preserves_selected_ids_in_other_row_ranges(factory):
    app, window, entities = factory()
    item = window.tree.topLevelItem(3)
    QTest.mouseClick(window.tree.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.ControlModifier, window.tree.visualItemRect(item).center())
    assert app.session.selection == [entities[-1], entities[3]]
    before = snapshot(app)
    window.set_row_start(1000)
    assert snapshot(app) == before
    assert [int(item.data(0, Qt.ItemDataRole.UserRole)) for item in window.tree.selectedItems()] == [entities[-1]]


def test_exact_filter_and_empty_result_keep_full_model_counts_and_selection(factory):
    app, window, entities = factory()
    before = snapshot(app)
    window.set_row_start(800)
    window.search.setText(str(entities[900]))
    assert shown(window) == [entities[900]] and window.row_window.start == 0
    assert window.hierarchy_model.total_entities == 1003
    window.search.setText('no such row')
    assert not shown(window) and window.first_row.value() == 1
    assert not window.first_row.isEnabled() and not window.later_rows_button.isEnabled()
    window.search.clear()
    assert shown(window) == entities[:400] and snapshot(app) == before


def test_stale_item_and_old_document_range_request_cannot_target_replacements(factory):
    app, window, entities = factory()
    old_item = window.tree.topLevelItem(0)
    old_document = window._hierarchy_document
    window.set_row_start(600)
    before = snapshot(app)
    assert not window.toggle_branch(old_item) and snapshot(app) == before
    app.call(app.session.new_scene, 12, 10)
    app.call(app.session.create_entity, name='Replacement')
    before = snapshot(app)
    assert not window.set_row_start(900, document=old_document)
    assert window.row_window.start == 0 and snapshot(app) == before


def test_delete_undo_and_reparent_undo_keep_complete_order_and_stable_anchor(factory):
    app, window, entities = factory()
    app.call(app.session.select, entities[700])
    window.set_row_start(400)
    before, token = data(app), app.session.history.token
    app.call(app.session.reparent_entity, entities[700], entities[0])
    assert window.row_window.rows[0].entity == entities[400]
    app.call(app.session.undo)
    assert data(app) == before and app.session.history.token == token
    app.call(app.session.delete_entities)
    assert window.hierarchy_model.total_entities == 1002
    app.call(app.session.undo)
    assert data(app) == before and app.session.history.token == token
    assert app.session.world.is_alive(entities[700])


def test_10k_rows_stay_bounded_and_last_full_id_is_reachable(factory):
    app, window, entities = factory(10000)
    before = data(app)
    assert window.hierarchy_model.total_entities == 10000 and window.tree.topLevelItemCount() == 400
    window.reveal_primary_button.click()
    assert shown(window) == [entities[-1]] and data(app) == before
