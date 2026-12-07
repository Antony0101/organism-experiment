"""Full hierarchy presentation preserves scene and draft identities."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from copy import deepcopy
import pytest
pytest.importorskip('PySide6')
from PySide6.QtCore import QSettings, Qt, QPoint
from PySide6.QtTest import QTest

from simworld import World, Position, Appearance
from simworld.components import Parent
from simworld.editor import EditorSession, world_fingerprint, store_order
from simworld.editor.gui_qt import DesktopApp


@pytest.fixture
def desktop(tmp_path):
    world = World(12, 10, seed=89)
    root = world.spawn(Position(1, 1), name='Canopy')
    child = world.spawn(Position(2, 2), Appearance(), Parent(root), name='Mira')
    grandchild = world.spawn(Position(3, 3), Parent(child), name='Twig')
    other = world.spawn(Position(4, 4), name='Other')
    session = EditorSession(world)
    session.select(grandchild)
    app = DesktopApp(session, settings=QSettings(str(tmp_path / 'desktop.ini'), QSettings.Format.IniFormat))
    app.main.show()
    app.entities_window = app.open_window('Entities')
    app.entities_window.resize(1000, 900)
    app.qt.processEvents()
    app.fixture_ids = root, child, grandchild, other
    yield app
    app.shutdown()


def snapshot(app):
    session = app.session
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.rng.bit_generator.state), session.history.token,
            session.dirty, tuple(session.selection))


def shown(window):
    return [int(window.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole))
            for i in range(window.tree.topLevelItemCount())]


def item_for(window, entity):
    return next(window.tree.topLevelItem(i) for i in range(window.tree.topLevelItemCount())
                if int(window.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole)) == entity)


def click_branch(window, item):
    window.tree.scrollToItem(item)
    point = QPoint(window.tree.header().sectionViewportPosition(2)
                   + window.tree.header().sectionSize(2) // 2,
                   window.tree.visualItemRect(item).center().y())
    QTest.mouseClick(window.tree.viewport(), Qt.MouseButton.LeftButton, pos=point)


def test_branch_cell_collapse_keeps_hidden_primary_and_draft(desktop):
    app, window = desktop, desktop.entities_window
    root, child, grandchild, other = app.fixture_ids
    row = window.form.rows[f'entity.{grandchild}.Position.x']
    row.input.setText('8.125')
    before = snapshot(app)
    click_branch(window, item_for(window, root))
    assert shown(window) == [root, other]
    assert app.session.primary == grandchild and snapshot(app) == before
    assert window.form.rows[row.key] is row and row.pending and row.input.text() == '8.125'
    assert '2 hidden by collapsed branches' in window.hierarchy_count.text()
    click_branch(window, item_for(window, root))
    assert shown(window) == [root, child, grandchild, other]
    assert snapshot(app) == before


def test_filter_retains_context_and_temporarily_reveals_saved_collapses(desktop):
    app, window = desktop, desktop.entities_window
    root, child, grandchild, other = app.fixture_ids
    before = snapshot(app)
    window.collapse_all_button.click()
    assert window.collapsed_branches == {root, child} and shown(window) == [root, other]
    window.search.setText('tWiG')
    assert shown(window) == [root, child, grandchild]
    assert window.hierarchy_model.matching_entities == 1 and window.hierarchy_model.context_rows == 2
    assert window.tree.topLevelItem(0).text(3) == 'Ancestor context'
    assert window.tree.topLevelItem(2).text(3) == 'Match'
    assert not window.collapse_all_button.isEnabled() and not window.expand_all_button.isEnabled()
    assert not window.toggle_branch(item_for(window, root))
    assert window.collapsed_branches == {root, child} and snapshot(app) == before
    window.search.clear()
    assert shown(window) == [root, other] and snapshot(app) == before
    window.expand_all_button.click()
    assert shown(window) == [root, child, grandchild, other] and not window.collapsed_branches


def test_branch_release_outside_cannot_become_an_entity_selection(desktop):
    app, window = desktop, desktop.entities_window
    item = item_for(window, app.fixture_ids[0])
    before = snapshot(app)
    point = QPoint(window.tree.header().sectionViewportPosition(2) + 10,
                   window.tree.visualItemRect(item).center().y())
    QTest.mousePress(window.tree.viewport(), Qt.MouseButton.LeftButton, pos=point)
    QTest.mouseRelease(window.tree.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(-5, -5))
    assert snapshot(app) == before


def test_component_and_name_filters_are_combined_without_changing_selection(desktop):
    app, window = desktop, desktop.entities_window
    root, child, grandchild, other = app.fixture_ids
    before = snapshot(app)
    window.component_filter.setText(' Position , Appearance, Position ')
    assert shown(window) == [root, child]
    assert window.hierarchy_model.matching_entities == 1
    window.search.setText('Twig')
    assert shown(window) == [] and window.hierarchy_model.total_entities == 4
    window.search.clear()
    window.component_filter.setText('MissingHierarchyType')
    assert shown(window) == []
    assert 'Unknown components: MissingHierarchyType' in window.hierarchy_count.text()
    assert 'MissingHierarchyType' not in app.session.world._stores
    assert snapshot(app) == before


def test_matching_parent_does_not_implicitly_match_descendants(desktop):
    window = desktop.entities_window
    window.search.setText('Canopy')
    assert shown(window) == [desktop.fixture_ids[0]]
    assert window.hierarchy_model.matching_entities == 1


def test_passive_filters_refresh_keep_focused_field_text_caret_and_local_undo(desktop):
    app, window = desktop, desktop.entities_window
    row = window.form.rows[f'entity.{app.fixture_ids[2]}.Position.x']
    row.input.setFocus()
    QTest.keyClick(row.input, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClicks(row.input, '8.125')
    row.input.setSelection(1, 3)
    before = snapshot(app)
    selected, cursor = row.input.selectedText(), row.input.cursorPosition()
    window.search.setText('Other')
    window.component_filter.setText('Position')
    app.refresh()
    assert app.qt.focusWidget() is row.input
    assert window.form.rows[row.key] is row and row.input.text() == '8.125'
    assert row.input.selectedText() == selected and row.input.cursorPosition() == cursor
    assert row.input.isUndoAvailable() and snapshot(app) == before


def test_passive_rebuild_keeps_all_hidden_selected_ids_and_primary(desktop):
    app, window = desktop, desktop.entities_window
    root, child, grandchild, other = app.fixture_ids
    app.call(app.session.select, [child, grandchild, other])
    before = snapshot(app)
    window.search.setText('Canopy')
    assert not window.tree.selectedItems() and snapshot(app) == before
    window.search.clear()
    assert {int(i.data(0, Qt.ItemDataRole.UserRole)) for i in window.tree.selectedItems()} == {child, grandchild, other}
    assert app.session.primary == other and snapshot(app) == before


def test_additive_selection_retains_ids_hidden_by_filters(desktop):
    app, window = desktop, desktop.entities_window
    root, child, grandchild, other = app.fixture_ids
    window.search.setText('Other')
    item = item_for(window, other)
    QTest.mouseClick(window.tree.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.ControlModifier, window.tree.visualItemRect(item).center())
    assert app.session.selection == [grandchild, other]
    window.search.clear()
    assert {int(i.data(0, Qt.ItemDataRole.UserRole)) for i in window.tree.selectedItems()} == {grandchild, other}


def test_document_replacement_clears_collapse_and_rejects_old_item(desktop):
    app, window = desktop, desktop.entities_window
    old = item_for(window, app.fixture_ids[0])
    window.collapse_all()
    app.call(app.session.new_scene, 12, 10, seed=89)
    app.call(app.session.create_entity, name='Replacement')
    before = snapshot(app)
    assert not window.collapsed_branches and not window.toggle_branch(old)
    assert snapshot(app) == before


def test_stale_generation_collapse_does_not_collapse_reused_slot(desktop):
    app, window = desktop, desktop.entities_window
    root, child, grandchild, other = app.fixture_ids
    window.collapsed_branches.add(other)
    app.call(app.session.select, other)
    app.call(app.session.delete_entities)
    replacement = app.call(app.session.create_entity, name='Reused slot')
    assert replacement != other and other not in window.collapsed_branches
    assert replacement not in window.collapsed_branches


def test_complete_model_and_exact_id_context_include_entities_beyond_old_cap(desktop):
    app, window = desktop, desktop.entities_window
    root = app.fixture_ids[0]
    extra = [app.session.world.spawn(Position(), name=f'Extra {i}') for i in range(620)]
    target = extra[-1]
    app.session.world.add(target, Parent(root))
    app.refresh()
    assert window.hierarchy_model.total_entities == window.hierarchy_model.visible_rows == 624
    before = snapshot(app)
    window.search.setText(str(target))
    assert shown(window) == [root, target]
    assert window.hierarchy_model.matching_entities == 1 and snapshot(app) == before


def test_collapse_expand_is_available_in_preview_without_world_changes(desktop):
    app, window = desktop, desktop.entities_window
    app.call(app.session.step_once)
    before = snapshot(app)
    window.collapse_all_button.click()
    window.expand_all_button.click()
    assert snapshot(app) == before and app.session.mode == 'paused'
