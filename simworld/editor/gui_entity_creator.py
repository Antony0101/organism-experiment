"""Guided native entity creation using metadata until Create is confirmed."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
                              QComboBox, QLineEdit, QDoubleSpinBox, QListWidget,
                              QListWidgetItem, QTableWidget, QTableWidgetItem,
                              QHeaderView, QLabel, QPushButton)

from ..registry import COMPONENTS
from .desktop_model import parse_value, value_text
from .entity_creation import (creator_components, creation_fields, creation_spec,
                              create_from_spec)
from .fields import widget_kind
from .gui_help import set_item_help, set_table_help
from .help_content import COMPONENT_FIELDS, format_help
from .errors import ValidationError
from .gui_keyboard import mark_default_button


class EntityCreatorDialog(QDialog):
    """Collect detached field overrides; construct components only on Create."""

    def __init__(self, desktop, parent=None):
        super().__init__(desktop.main if parent is None else parent)
        self.desktop = desktop
        self.created_entity = None
        self.field_rows = {}
        self._descriptions = {}
        self._form_error = ''
        self.setWindowTitle('Create entity')
        self.resize(820, 680)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.preset = QComboBox()
        for name in ('Marker', 'Organism', 'Advanced'):
            self.preset.addItem(name, name.casefold())
        form.addRow('Preset', self.preset)
        self.name = QLineEdit()
        self.name.setPlaceholderText('Optional entity name')
        form.addRow('Name', self.name)
        coordinates = QHBoxLayout()
        self.x, self.y = QDoubleSpinBox(), QDoubleSpinBox()
        world = desktop.session.world
        camera = desktop.session.viewport.camera
        for label, control, limit, center in (
                ('X', self.x, world.width, camera.cx), ('Y', self.y, world.height, camera.cy)):
            control.setDecimals(6)
            control.setRange(0, max(0, limit - 1e-6))
            control.setValue(max(0, min(control.maximum(), center)))
            coordinate_label = QLabel(label)
            coordinate_label.setBuddy(control)
            control.setAccessibleName('Entity world ' + label)
            coordinates.addWidget(coordinate_label)
            coordinates.addWidget(control, 1)
        form.addRow('World position', coordinates)
        layout.addLayout(form)
        self.explanation = QLabel(
            'Marker adds Position and Appearance. Organism adds Brain, Mover and Energy. '
            'These presets create component data; movement and energy behavior require '
            'the corresponding world modules and systems. Advanced lets you choose registered components.')
        self.explanation.setWordWrap(True)
        self.explanation.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.explanation)
        self.components = QListWidget()
        self.components.setMaximumHeight(140)
        for name in sorted(COMPONENTS.names()):
            item = QListWidgetItem(name)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Unchecked)
            item.setToolTip(COMPONENTS.get(name).doc)
            self.components.addItem(item)
        layout.addWidget(self.components)
        help_text = QLabel(
            'Position is required and uses the coordinates above. Check Override to edit an optional '
            'value. Untouched defaults and default factories are evaluated when you confirm Create.')
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        self.fields = QTableWidget(0, 4)
        self.fields.setHorizontalHeaderLabels(['Override', 'Component field', 'Type', 'Value'])
        set_table_help(self.fields, (
            'Check Override to supply an optional initial value. Required fields must be supplied; unchecked optional fields use their defaults/factories on Create.',
            'Registered component and field that will be attached to the new entity.',
            'Declared field type. Hover its value cell for accepted syntax, limits and choices.',
            'Initial value used only when Override is checked or the field is required. Hover individual cells for type-specific examples. Create entity validates the complete draft.',
        ))
        for index in range(3):
            self.fields.horizontalHeader().setSectionResizeMode(index, QHeaderView.ResizeMode.ResizeToContents)
        self.fields.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        layout.addWidget(self.fields, 1)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setStyleSheet('color: #b42a24')
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton('Cancel')
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_button)
        self.create_button = QPushButton('Create entity')
        mark_default_button(self.create_button)
        self.create_button.setEnabled(desktop.session.mode == 'edit')
        self.create_button.clicked.connect(self.create)
        buttons.addWidget(self.create_button)
        layout.addLayout(buttons)
        self.preset.currentIndexChanged.connect(self.choose_preset)
        self.components.itemChanged.connect(self.choose_components)
        self.fields.itemChanged.connect(self.change_override)
        self.choose_preset()

    def selected_components(self):
        return [self.components.item(index).text() for index in range(self.components.count())
                if self.components.item(index).checkState() == Qt.CheckState.Checked]

    def choose_preset(self, *args):
        try:
            selected = set(creator_components(self.preset.currentData()))
        except Exception as error:
            self._form_error = str(error)
            self.message.setText(self._form_error)
            self.create_button.setEnabled(False)
            return
        self.components.blockSignals(True)
        for index in range(self.components.count()):
            item = self.components.item(index)
            item.setCheckState(Qt.CheckState.Checked if item.text() in selected else Qt.CheckState.Unchecked)
            flags = item.flags() | Qt.ItemFlag.ItemIsEnabled
            item.setFlags(flags & ~Qt.ItemFlag.ItemIsEnabled if item.text() == 'Position' else flags)
        self.components.blockSignals(False)
        self.components.setEnabled(self.preset.currentData() == 'advanced')
        self.refresh_fields()

    def choose_components(self, item=None):
        if item is not None and item.text() == 'Position' and item.checkState() != Qt.CheckState.Checked:
            self.components.blockSignals(True)
            item.setCheckState(Qt.CheckState.Checked)
            self.components.blockSignals(False)
        self.refresh_fields()

    def refresh_fields(self):
        old = {key: (self.fields.item(row, 0).checkState(), self.fields.item(row, 3).text())
               for key, row in self.field_rows.items()}
        self.fields.blockSignals(True)
        self.fields.setRowCount(0)
        self.field_rows.clear()
        self._descriptions.clear()
        self._form_error = ''
        try:
            descriptions = creation_fields(self.selected_components())
            for description in descriptions:
                info, component = description.info, description.component
                if component == 'Position' and info.name in ('x', 'y'):
                    continue
                key = component, info.name
                row = self.fields.rowCount()
                self.fields.insertRow(row)
                override = QTableWidgetItem('Required' if description.required else '')
                override.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if not description.required:
                    override.setFlags(override.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                checked, text = old.get(key, (Qt.CheckState.Unchecked, None))
                override.setCheckState(Qt.CheckState.Checked if description.required else checked)
                label = QTableWidgetItem(f'{component}.{info.name}')
                kind = widget_kind(info)
                type_item = QTableWidgetItem(info.type)
                for item in (label, type_item):
                    item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                if text is None:
                    if description.required:
                        text = ''
                    elif description.factory:
                        text = '<default factory; evaluated on Create>'
                    else:
                        try:
                            text = value_text(kind, info.default)
                        except (TypeError, ValueError):
                            text = '<default; override with a valid value>'
                value = QTableWidgetItem(text)
                value.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                               (Qt.ItemFlag.ItemIsEditable if override.checkState() == Qt.CheckState.Checked
                                else Qt.ItemFlag.NoItemFlags))
                purpose = COMPONENT_FIELDS.get((component, info.name), 'Initial field value for this new component instance.')
                set_item_help(value, purpose + '\n' + format_help(kind, info, info.meta.get('choices', ()), required=description.required) +
                              '\nCheck Override to edit this initial value. Create entity validates and creates the entity; these cells do not change an existing entity.')
                set_item_help(override, 'Required fields must be supplied. For optional fields, check Override to use your entered value; unchecked uses the registered default/factory only when Create is confirmed.')
                set_item_help(type_item, format_help(kind, info, info.meta.get('choices', ()), required=description.required))
                for column, item in enumerate((override, label, type_item, value)):
                    self.fields.setItem(row, column, item)
                self.field_rows[key] = row
                self._descriptions[key] = description
            self.message.clear()
        except Exception as error:
            self._form_error = str(error)
            self.message.setText(self._form_error)
        finally:
            self.fields.blockSignals(False)
            self.create_button.setEnabled(not self._form_error and self.desktop.session.mode == 'edit')

    def change_override(self, item):
        if item.column() != 0:
            return
        value = self.fields.item(item.row(), 3)
        editable = item.checkState() == Qt.CheckState.Checked
        self.fields.blockSignals(True)
        if editable and value.text().startswith('<default'):
            value.setText('')
        value.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable |
                       (Qt.ItemFlag.ItemIsEditable if editable else Qt.ItemFlag.NoItemFlags))
        self.fields.blockSignals(False)

    def create(self):
        def commit():
            self.desktop.session._require_edit('create entities')
            if self._form_error:
                raise ValidationError(self._form_error)
            values = {}
            for key, row in self.field_rows.items():
                if self.fields.item(row, 0).checkState() != Qt.CheckState.Checked:
                    continue
                component, name = key
                kind = widget_kind(self._descriptions[key].info)
                values.setdefault(component, {})[name] = parse_value(kind, self.fields.item(row, 3).text())
            spec = creation_spec(self.desktop.session.world, self.selected_components(), values,
                                 name=self.name.text() or None, position=(self.x.value(), self.y.value()))
            return create_from_spec(self.desktop.session, spec)
        entity = self.desktop.call(commit)
        if self.desktop.last_error:
            self.message.setText(self.desktop.last_error)
            return False
        self.created_entity = entity
        self.accept()
        return True
