"""New-world input validation is independent of scene allocation/publication."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QDialog

from simworld import World, COMPONENTS
from simworld.editor import EditorSession, ValidationError
from simworld.editor.gui_workspace import NewWorldDialog


@pytest.fixture(autouse=True)
def qt():
    app = QApplication.instance() or QApplication([])
    yield app


def test_default_specification_and_empty_preview():
    dialog = NewWorldDialog()
    assert dialog.specification() == {"width": 64, "height": 64, "seed": 0, "example": False}
    assert "64 × 64" in dialog.summary.text() and "4,096 total" in dialog.summary.text()
    assert "Empty world" in dialog.summary.text() and "Agents: 0" in dialog.summary.text()
    assert not dialog.message.text()


def test_dimensions_seed_and_template_update_preview_and_specification():
    dialog = NewWorldDialog(width=8, height=6, seed=17)
    dialog.width.setValue(3)
    dialog.height.setValue(2)
    dialog.seed.setText("  42  ")
    dialog.template.setCurrentIndex(dialog.template.findData("agents"))
    assert dialog.specification() == {"width": 3, "height": 2, "seed": 42, "example": True}
    assert "3 × 2" in dialog.summary.text() and "6 total" in dialog.summary.text()
    assert "Seed: 42" in dialog.summary.text() and "Moving agents" in dialog.summary.text()
    assert "Agents: 6" in dialog.summary.text()
    dialog.width.setValue(10)
    dialog.height.setValue(10)
    assert "Agents: 12" in dialog.summary.text()
    dialog.template.setCurrentIndex(dialog.template.findData("empty"))
    assert "Agents: 0" in dialog.summary.text() and not dialog.specification()["example"]


@pytest.mark.parametrize("seed", ["", " ", "1.5", "-1", "words", "1e3", "nan", "１２"])
def test_invalid_seed_is_readable_and_cannot_accept(seed):
    dialog = NewWorldDialog()
    dialog.show()
    dialog.seed.setText(seed)
    with pytest.raises(ValidationError, match="non-negative whole number"):
        dialog.specification()
    dialog.create_button.click()
    assert dialog.isVisible() and dialog.result() != QDialog.DialogCode.Accepted
    assert "Seed must be" in dialog.message.text()
    dialog.seed.setText("7")
    assert not dialog.message.text() and "Seed: 7" in dialog.summary.text()
    dialog.create_button.click()
    assert not dialog.isVisible() and dialog.result() == QDialog.DialogCode.Accepted


def test_large_integer_seed_is_preserved_without_float_conversion():
    seed = 2**100 + 37
    dialog = NewWorldDialog(seed=seed)
    assert dialog.specification()["seed"] == seed
    assert str(seed) in dialog.summary.text()


def test_dimension_controls_bound_values_before_world_creation():
    dialog = NewWorldDialog()
    assert (dialog.width.minimum(), dialog.width.maximum()) == (1, 1024)
    assert (dialog.height.minimum(), dialog.height.maximum()) == (1, 1024)
    dialog.width.setValue(0)
    dialog.height.setValue(3000)
    assert dialog.specification()["width"] == 1 and dialog.specification()["height"] == 1024


def test_cancel_does_not_allocate_session_world_or_change_registrations(monkeypatch):
    registrations = dict(COMPONENTS.items())
    def unexpected(*args, **kwargs):
        pytest.fail("A settings dialog cannot allocate a session or world")
    monkeypatch.setattr(World, "__init__", unexpected)
    monkeypatch.setattr(EditorSession, "__init__", unexpected)
    dialog = NewWorldDialog(width=12, height=10, seed=7)
    dialog.show()
    dialog.template.setCurrentIndex(dialog.template.findData("agents"))
    dialog.seed.setText("9")
    dialog.cancel_button.click()
    assert dialog.result() == QDialog.DialogCode.Rejected and not dialog.isVisible()
    assert dict(COMPONENTS.items()) == registrations
