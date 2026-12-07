"""Qt keyboard policy for editor-owned controls and detached dialogs.

The desktop's existing event filter remains the single shared action router.
These helpers keep dialog defaults and local field editing separate from it.
"""
from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtWidgets import (QAbstractSpinBox, QComboBox, QDialog, QLineEdit,
                              QPlainTextEdit, QPushButton, QTextEdit, QWidget)

_DEFAULT_MARKER = 'simworld_intentional_default'


def mark_default_button(button):
    """Retain an explicitly chosen dialog default when normalizing other buttons."""
    button.setProperty(_DEFAULT_MARKER, True)
    button.setAutoDefault(True)
    button.setDefault(True)


def editor_dialog(desktop, widget):
    """Whether this is an editor-owned custom dialog, excluding Qt file/prompts."""
    if not isinstance(widget, QDialog) or not type(widget).__module__.startswith('simworld.editor.'):
        return False
    current = widget
    while current is not None:
        if getattr(current, 'desktop', None) is desktop or current is desktop.main:
            return True
        current = current.parentWidget()
    return False


def configure_dialog_keyboard(dialog):
    """Suppress implicit first-button actions while retaining marked defaults."""
    for button in dialog.findChildren(QPushButton):
        if button.window() is dialog:
            intended = bool(button.property(_DEFAULT_MARKER))
            button.setAutoDefault(intended)
            button.setDefault(intended)


def plain_modifiers(event):
    """Treat keypad Enter like Return, without accepting Ctrl/Alt/Meta variants."""
    return event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier


def text_input(widget):
    """Inputs keep text Undo/Delete and never receive simulation shortcuts."""
    return isinstance(widget, (QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QAbstractSpinBox))


def focus_order(*widgets):
    """Make a short explicit focus path without replacing native Tab behavior."""
    for first, second in zip(widgets, widgets[1:]):
        QWidget.setTabOrder(first, second)


class ValueInputKeys(QObject):
    """Enter validates one field once; Escape discards only that field's draft."""
    def __init__(self, widget, commit, discard):
        super().__init__(widget)
        self.commit, self.discard = commit, discard
        widget.installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() != QEvent.Type.KeyPress or plain_modifiers(event):
            return False
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not event.isAutoRepeat():
                self.commit()
        elif event.key() == Qt.Key.Key_Escape:
            if not event.isAutoRepeat():
                self.discard()
        else:
            return False
        event.accept()
        return True
