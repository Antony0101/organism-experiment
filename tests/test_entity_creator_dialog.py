"""The guided creator reads metadata and constructs components only on Create."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from copy import deepcopy
import pytest
pytest.importorskip("PySide6")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog

from simworld import Position, World
from simworld.registry import COMPONENTS, component, prop
from simworld.editor import EditorSession, store_order, world_fingerprint
from simworld.editor.gui_qt import DesktopApp
from simworld.editor.gui_entity_creator import EntityCreatorDialog


@pytest.fixture
def desktop(tmp_path):
    app = DesktopApp(EditorSession(World(12, 10, seed=7)),
                     settings=QSettings(str(tmp_path / "desktop.ini"), QSettings.Format.IniFormat))
    app.main.show()
    app.qt.processEvents()
    yield app
    app.shutdown()


@pytest.fixture
def custom(desktop):
    calls = {"factory": 0, "constructor": 0, "fail": False}
    world = desktop.session.world

    def factory():
        calls["factory"] += 1
        world.resources["rng"].random()
        if calls["fail"]:
            raise ValueError("deliberately rejected factory")
        return [7, 8]

    @component(name="CreatorDialogCustom", category="tests")
    class CreatorDialogCustom:
        """A required value plus an actual deferred factory."""
        amount: int = prop(min=1, tooltip="A positive amount")
        trail: list = prop(default_factory=factory)
        runtime: object = prop(None, init=False, serialize=False)

        def __post_init__(self):
            calls["constructor"] += 1
            world.resources["rng"].random()

    calls["factory"] = calls["constructor"] = 0
    yield calls
    COMPONENTS._items.pop("CreatorDialogCustom", None)


def snapshot(session):
    return (world_fingerprint(session.world), store_order(session.world),
            deepcopy(session.world.resources["rng"].bit_generator.state), session.history.token, session.dirty)


def dialog(app):
    window = EntityCreatorDialog(app)
    window.show()
    app.qt.processEvents()
    return window


def choose_preset(window, key):
    window.preset.setCurrentIndex(window.preset.findData(key))


def choose_custom(window):
    choose_preset(window, "advanced")
    item = window.components.findItems("CreatorDialogCustom", Qt.MatchFlag.MatchExactly)[0]
    item.setCheckState(Qt.CheckState.Checked)


def override(window, component_name, field, text):
    row = window.field_rows[component_name, field]
    window.fields.item(row, 0).setCheckState(Qt.CheckState.Checked)
    window.fields.item(row, 3).setText(text)


def test_marker_form_explains_presets_defaults_and_explicit_world_position(desktop):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    assert window.preset.currentData() == "marker"
    assert set(window.selected_components()) == {"Position", "Appearance"}
    assert not window.components.isEnabled()
    assert window.x.value() == pytest.approx(6) and window.y.value() == pytest.approx(5)
    assert ("Appearance", "color") in window.field_rows and ("Appearance", "size") in window.field_rows
    assert ("Position", "x") not in window.field_rows and ("Position", "y") not in window.field_rows
    assert "modules" in window.explanation.text() and "component data" in window.explanation.text()
    assert before == snapshot(desktop.session)
    window.reject()


def test_preset_browsing_and_cancel_never_call_constructors_or_factories(desktop, custom):
    before = snapshot(desktop.session)
    window = dialog(desktop)
    choose_preset(window, "organism")
    assert set(window.selected_components()) == {"Position", "Appearance", "Brain", "Mover", "Energy"}
    assert ("Brain", "policy") not in window.field_rows
    choose_custom(window)
    assert window.components.isEnabled()
    position = window.components.findItems("Position", Qt.MatchFlag.MatchExactly)[0]
    position.setCheckState(Qt.CheckState.Unchecked)
    assert position.checkState() == Qt.CheckState.Checked
    row = window.field_rows["CreatorDialogCustom", "trail"]
    assert "factory" in window.fields.item(row, 3).text()
    assert window.fields.item(row, 0).checkState() == Qt.CheckState.Unchecked
    assert ("CreatorDialogCustom", "runtime") not in window.field_rows
    assert custom["factory"] == custom["constructor"] == 0
    QTest.mouseClick(window.cancel_button, Qt.MouseButton.LeftButton)
    assert window.result() == QDialog.DialogCode.Rejected and not window.isVisible()
    assert custom["factory"] == custom["constructor"] == 0
    assert before == snapshot(desktop.session)


@pytest.mark.parametrize("preset,expected", [
    ("marker", {"Position", "Appearance"}),
    ("organism", {"Position", "Appearance", "Brain", "Mover", "Energy"}),
])
def test_create_preset_uses_name_coordinates_defaults_and_one_exact_undo(desktop, preset, expected):
    session = desktop.session
    before = snapshot(session)
    window = dialog(desktop)
    choose_preset(window, preset)
    window.name.setText("Ada")
    window.x.setValue(2.25)
    window.y.setValue(7.5)
    QTest.mouseClick(window.create_button, Qt.MouseButton.LeftButton)
    assert not desktop.last_error and window.result() == QDialog.DialogCode.Accepted
    assert window.created_entity == session.primary
    entity = window.created_entity
    assert set(session.world.components_of(entity)) == expected
    assert session.world.name_of(entity) == "Ada"
    position = session.world.get(entity, Position)
    assert (position.x, position.y) == (2.25, 7.5)
    assert session.world.get(entity, "Appearance").color == (255, 255, 255)
    assert len(session.history) == 1
    app_rng = deepcopy(session.world.resources["rng"].bit_generator.state)
    assert app_rng == before[2]
    desktop.call(session.undo)
    assert before == snapshot(session)
    desktop.call(session.redo)
    assert set(session.world.components_of(entity)) == expected
    assert session.world.name_of(entity) == "Ada"


def test_advanced_required_override_and_factory_construct_once_only_on_create(desktop, custom):
    session = desktop.session
    before = snapshot(session)
    window = dialog(desktop)
    choose_custom(window)
    row = window.field_rows["CreatorDialogCustom", "amount"]
    assert window.fields.item(row, 0).checkState() == Qt.CheckState.Checked
    assert "Required" in window.fields.item(row, 0).text()
    assert "positive" in window.fields.item(row, 3).toolTip()
    override(window, "CreatorDialogCustom", "amount", "4")
    assert custom["factory"] == custom["constructor"] == 0
    assert window.create()
    entity = window.created_entity
    instance = session.world.get(entity, "CreatorDialogCustom")
    assert instance.amount == 4 and instance.trail == [7, 8]
    assert custom["factory"] == custom["constructor"] == 1
    assert before[2] == session.world.resources["rng"].bit_generator.state
    desktop.call(session.undo)
    assert before == snapshot(session)
    desktop.call(session.redo)
    assert custom["factory"] == custom["constructor"] == 1
    assert session.world.get(entity, "CreatorDialogCustom").trail == [7, 8]


def test_explicit_factory_override_avoids_running_factory(desktop, custom):
    window = dialog(desktop)
    choose_custom(window)
    override(window, "CreatorDialogCustom", "amount", "2")
    override(window, "CreatorDialogCustom", "trail", "[1, 2, 3]")
    assert window.create()
    assert custom["factory"] == 0 and custom["constructor"] == 1
    assert desktop.session.world.get(window.created_entity, "CreatorDialogCustom").trail == [1, 2, 3]


@pytest.mark.parametrize("value", ["", "not an integer", "0", "-2"])
def test_invalid_required_fields_stay_open_and_allocate_nothing(desktop, custom, value):
    window = dialog(desktop)
    choose_custom(window)
    override(window, "CreatorDialogCustom", "amount", value)
    before = snapshot(desktop.session)
    assert not window.create()
    assert window.isVisible() and window.message.text() and window.created_entity is None
    assert before == snapshot(desktop.session)
    assert custom["factory"] == custom["constructor"] == 0
    window.reject()


def test_failed_factory_keeps_dialog_open_with_unchanged_allocator_rng_and_history(desktop, custom):
    window = dialog(desktop)
    choose_custom(window)
    override(window, "CreatorDialogCustom", "amount", "3")
    custom["fail"] = True
    before = snapshot(desktop.session)
    assert not window.create()
    assert window.isVisible() and "factory" in window.message.text()
    assert before == snapshot(desktop.session)
    assert custom["factory"] == 1 and custom["constructor"] == 0
    window.reject()


def test_untouched_optional_values_are_not_implicit_overrides(desktop):
    window = dialog(desktop)
    row = window.field_rows["Appearance", "size"]
    assert window.fields.item(row, 0).checkState() == Qt.CheckState.Unchecked
    assert not (window.fields.item(row, 3).flags() & Qt.ItemFlag.ItemIsEditable)
    override(window, "Appearance", "size", "6")
    assert window.fields.item(row, 3).flags() & Qt.ItemFlag.ItemIsEditable
    window.fields.item(row, 0).setCheckState(Qt.CheckState.Unchecked)
    assert window.create()
    assert desktop.session.world.get(window.created_entity, "Appearance").size == 1


def test_preview_blocks_create_even_if_mode_changes_after_dialog_opens(desktop):
    window = dialog(desktop)
    desktop.call(desktop.session.play)
    before = snapshot(desktop.session)
    assert not window.create() and window.isVisible() and window.message.text()
    assert before == snapshot(desktop.session)
    window.reject()
    other = dialog(desktop)
    assert not other.create_button.isEnabled()
    other.reject()


def test_unavailable_preset_reports_inline_and_can_return_to_valid_marker(desktop, monkeypatch):
    window = dialog(desktop)
    monkeypatch.delitem(COMPONENTS._items, "Mover")
    before = snapshot(desktop.session)
    choose_preset(window, "organism")
    assert not window.create_button.isEnabled() and "Mover" in window.message.text()
    assert not window.create() and before == snapshot(desktop.session)
    choose_preset(window, "marker")
    assert window.create_button.isEnabled() and not window.message.text()
    assert set(window.selected_components()) == {"Position", "Appearance"}
    window.reject()
