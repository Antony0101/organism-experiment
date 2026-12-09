"""Tooltips, accessible descriptions and keyboard help for Qt editor controls."""
from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QAbstractButton, QAbstractSpinBox, QComboBox,
                              QLineEdit, QPlainTextEdit, QTextEdit, QLabel,
                              QTreeWidget, QListWidget, QTableWidget, QTabWidget,
                              QScrollBar, QWhatsThis, QMessageBox)

from .help_content import BUTTON_HELP, CONTROL_HELP, PROMPT_HELP, format_help

_TEXT = 'simworld_context_help'
_TIP = 'simworld_context_help_tip'
_ACCESSIBLE = 'simworld_context_help_original_accessible'
_AUTOMATIC = 'simworld_context_help_automatic'
_ITEM_TEXT = Qt.ItemDataRole.UserRole + 215


def _rich(text):
    # Qt wraps rich-text tooltips to fit the screen. Plain text can produce
    # one very wide line, and user metadata must never become HTML markup.
    return '<p>' + escape(text).replace('\n', '<br>') + '</p>'


def set_item_help(item, text):
    """Give table headers/cells the same escaped help as ordinary controls."""
    item.setData(_ITEM_TEXT, text)
    item.setToolTip(_rich(text))
    item.setWhatsThis(_rich(text))


def set_table_help(table, descriptions):
    for column, text in enumerate(descriptions):
        item = table.horizontalHeaderItem(column)
        if item is not None:
            set_item_help(item, text)


def _cell_help(widget):
    target = widget
    while target is not None:
        if isinstance(target, QTableWidget):
            item = target.currentItem()
            header = target.horizontalHeaderItem(target.currentColumn())
            return (((item.data(_ITEM_TEXT) or item.toolTip()) if item is not None else '') or
                    ((header.data(_ITEM_TEXT) or header.toolTip()) if header is not None else ''))
        target = target.parentWidget()
    return ''


def set_help(widget, text, *, reason=None):
    """Attach presentation metadata only; keep current availability explanations."""
    old = widget.property(_TEXT)
    original = widget.property(_ACCESSIBLE)
    if original is None:
        original = widget.accessibleDescription()
        widget.setProperty(_ACCESSIBLE, original)
    current_tip = widget.toolTip()
    previous_tip = widget.property(_TIP)
    extra = reason if reason is not None else (
        current_tip if current_tip and current_tip != previous_tip and current_tip != old else '')
    description = (extra + '\n\n' + text) if extra and extra not in text else text
    tooltip = _rich(description)
    if old == text and current_tip == tooltip:
        return
    widget.setProperty(_TEXT, text)
    widget.setProperty(_AUTOMATIC, False)
    widget.setProperty(_TIP, tooltip)
    widget.setToolTip(tooltip)
    widget.setWhatsThis(tooltip)
    widget.setAccessibleDescription((original + '\n\n' if original and original not in description else '') + description)
    widget.setStatusTip(description.split('\n', 1)[0])


def context_description(widget):
    """Find the closest real form owner, including a spinbox's inner line edit."""
    target = widget
    window = widget.window()
    if type(window).__name__ == 'QInputDialog':
        title = window.windowTitle().casefold()
        if isinstance(widget, (QLineEdit, QPlainTextEdit, QComboBox)):
            if title in PROMPT_HELP:
                return PROMPT_HELP[title]
            for kind in ('layer', 'terrain'):
                if title == 'define ' + kind:
                    return BUTTON_HELP['Define ' + kind] + '\n' + format_help('json')
        if isinstance(widget, QAbstractButton) and widget.text().replace('&', '').casefold() == 'ok':
            return 'Confirm the values in this ' + window.windowTitle() + ' dialog and run its validated operation. Review the input’s help for accepted values. Cancel leaves it unapplied.'
    while target is not None:
        owner = target
        while owner is not None:
            descriptions = CONTROL_HELP.get(type(owner).__name__, {})
            if descriptions:
                for name, value in vars(owner).items():
                    if value is target and name in descriptions:
                        return descriptions[name]
            owner = owner.parentWidget()
        # Do not inherit an unrelated neighbor's purpose through a whole form.
        if isinstance(target.parentWidget(), (QAbstractSpinBox, QComboBox)):
            target = target.parentWidget()
        else:
            break
    return _cell_help(widget) if isinstance(widget, QLineEdit) else ''


def _label(widget):
    if widget.accessibleName():
        return widget.accessibleName()
    if isinstance(widget, QAbstractButton):
        return widget.text().replace('&', '')
    if isinstance(widget, (QLineEdit, QPlainTextEdit)) and widget.placeholderText():
        return widget.placeholderText()
    # Qt forms already associate labels with inputs through buddies.
    window = widget.window()
    for label in window.findChildren(QLabel):
        if label.buddy() is widget:
            return label.text().replace('&', '')
    return widget.objectName() or 'this control'


def _button_description(button):
    label = button.text().replace('&', '').replace('…', '').removesuffix('...').strip()
    if label.startswith('Edit all '):
        return BUTTON_HELP['Apply to all']
    return BUTTON_HELP.get(label, '')


def ensure_help(widget):
    """Decorate a new control once; specialized rows can replace this later."""
    if not isinstance(widget, QWidget):
        return
    if widget.property(_TEXT) and not widget.property(_AUTOMATIC):
        # A refresh may replace a tooltip with an availability explanation.
        if widget.toolTip() != widget.property(_TIP):
            set_help(widget, widget.property(_TEXT))
        return
    text = context_description(widget)
    if not text and isinstance(widget, QAbstractButton):
        text = _button_description(widget)
    specialized = bool(text)
    supported = (QAbstractSpinBox, QComboBox, QLineEdit, QPlainTextEdit,
                 QTextEdit, QTableWidget, QTreeWidget, QListWidget,
                 QAbstractButton, QTabWidget, QScrollBar)
    if not text and not isinstance(widget, supported) and type(widget).__name__ != 'ViewportWidget':
        return
    if not text:
        text = widget.property(_TEXT) if widget.toolTip() == widget.property(_TIP) else widget.toolTip()
    if not text:
        name = _label(widget)
        if isinstance(widget, QAbstractSpinBox):
            text = f'{name}: choose a value between {widget.minimum()} and {widget.maximum()}.'
        elif isinstance(widget, QComboBox):
            text = f'{name}: choose a value from the available dropdown entries.'
        elif isinstance(widget, QLineEdit):
            text = f'{name}. ' + format_help('text')
        elif isinstance(widget, (QPlainTextEdit, QTextEdit)):
            text = f'{name}: ' + ('read-only details; select text to copy it.' if widget.isReadOnly() else 'edit text here; use this dialog’s explicit Apply or Save action to commit it.')
        elif isinstance(widget, QTableWidget):
            text = f'{name}: select a cell to inspect its value. Column headers describe the field; use the form’s Apply action to commit changes.'
        elif isinstance(widget, (QTreeWidget, QListWidget)):
            text = f'{name}: select an entry to inspect its details or use the actions beside this list.'
        elif isinstance(widget, QAbstractButton):
            action = getattr(widget, 'defaultAction', lambda: None)()
            text = action.toolTip() if action is not None else ''
        elif isinstance(widget, QTabWidget):
            text = 'Choose a tab to inspect that group of controls. Switching tabs does not Apply or save values.'
        elif isinstance(widget, QScrollBar):
            text = 'Move through the existing content. Scrolling does not edit the scene.'
        elif type(widget).__name__ == 'ViewportWidget':
            text = ('Simulation view. Use the selected tool with the left mouse button. '
                    'Scroll to zoom; middle-drag or Space-drag pans. Shift-click changes selection. '
                    'Escape cancels a tool preview. Focus this view for tool shortcuts.')
    if text:
        set_help(widget, text)
        widget.setProperty(_AUTOMATIC, not specialized)


def install_help(root):
    """Describe the existing tree without recreating controls or changing focus."""
    ensure_help(root)
    for widget in root.findChildren(QWidget):
        ensure_help(widget)


def show_help(widget):
    """Show focused-control help without committing text or publishing a model event."""
    if widget is None:
        return False
    ensure_help(widget)
    cell = _cell_help(widget) if isinstance(widget, (QTableWidget, QLineEdit)) else ''
    if cell:
        QWhatsThis.showText(widget.mapToGlobal(widget.rect().center()),
                            _rich(cell), widget)
        return True
    target = widget
    while target is not None and not target.property(_TEXT):
        target = target.parentWidget()
    if target is None:
        return False
    QWhatsThis.showText(widget.mapToGlobal(widget.rect().center()), target.whatsThis(), widget)
    return True


def add_help_menu(window):
    menu = window.menuBar().addMenu('Help')
    point = menu.addAction('Explain a field or button (Shift+F1)')
    point.setToolTip('Enter help mode, then click a field or button. Escape leaves help mode without changing a draft.')
    point.triggered.connect(QWhatsThis.enterWhatsThisMode)
    formats = menu.addAction('Input formats and help…')
    def explain():
        QMessageBox.information(window, 'Editor help',
            'Hover over a field or button to read its purpose and expected values.\n'
            'Focus a control and press F1 for a longer explanation.\n'
            'Shift+F1 lets you click a control for help, including disabled controls.\n\n'
            'Numbers: 1, 0.25, -2.5 (finite values only).\n'
            'Booleans: true or false.\n'
            'Text: ordinary text without quotes.\n'
            'Colors: [255, 128, 0] (three RGB channels, each 0–255).\n'
            'JSON objects: {"amount": 5}; arrays: [1, 2].\n'
            'JSON null means no value where that field allows it.\n'
            'Entity references: a full live ID, or 0 for no target.\n\n'
            'Apply commits a field in memory. Save scene/project writes data to disk. '
            'Python source has its separate Save source and explicit Reload actions.')
    formats.triggered.connect(explain)
    return menu
