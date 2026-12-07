"""Contextual viewport controls; tool preferences are separate from authored data."""
from copy import deepcopy
from PySide6.QtCore import Qt, QSize, QEvent
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QComboBox,
                              QLineEdit, QDoubleSpinBox, QSpinBox, QPushButton, QSizePolicy, QCheckBox)
from .commands_world import Brush, PaintLayer
from .desktop_model import parse_value, value_text
from .errors import ValidationError

TOOL_LABELS = {'select': 'Select', 'paint': 'Paint', 'spawn': 'Place prefab', 'eyedropper': 'Sample cell',
               'rectangle': 'Paint rectangle', 'line': 'Paint line', 'region': 'Select fill region',
               'box': 'Box select entities'}


class _ToolFeedback(QLabel):
    """Reserve two lines without making canvas geometry depend on the text."""

    def reserve_lines(self):
        self.setFixedHeight(self.fontMetrics().lineSpacing() * 2 + 4)
        self.updateGeometry()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.ApplicationFontChange):
            self.reserve_lines()

    def sizeHint(self):
        return QSize(0, self.minimumHeight())

    def minimumSizeHint(self):
        return self.sizeHint()

    def heightForWidth(self, width):
        return self.minimumHeight()

    def setText(self, text):
        super().setText(text)
        policy = self.sizePolicy()
        policy.setHeightForWidth(False)
        self.setSizePolicy(policy)


class ContextTools(QWidget):
    def __init__(self, desktop):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.desktop = desktop
        self._base = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        top = QHBoxLayout()
        self.tool = QComboBox()
        self.tool.setObjectName('viewport_tool')
        for key, label in TOOL_LABELS.items():
            self.tool.addItem(label, key)
        top.addWidget(QLabel('Tool'))
        top.addWidget(self.tool)
        self.snap = QCheckBox('Snap to cell centers')
        self.snap.setObjectName('snap_to_cells')
        self.snap.setToolTip('Snap the primary entity or placement to a cell center, preserving group offsets.')
        self.snap.toggled.connect(self.choose_snap)
        top.addWidget(self.snap)
        self.selection_help = QLabel('Click to select; Shift adds/removes. Drag moves the primary entity.')
        self.selection_help.setWordWrap(True)
        top.addWidget(self.selection_help, 1)
        self.prefab_controls = QWidget()
        prefab_layout = QHBoxLayout(self.prefab_controls)
        prefab_layout.setContentsMargins(0, 0, 0, 0)
        self.prefabs = QComboBox()
        self.prefabs.setMinimumWidth(180)
        prefab_layout.addWidget(QLabel('Prefab'))
        prefab_layout.addWidget(self.prefabs)
        self.count = QSpinBox()
        self.count.setObjectName('prefab_count')
        self.count.setRange(1, 100)
        self.count.setValue(desktop.viewport.placement_count)
        prefab_layout.addWidget(QLabel('Count'))
        prefab_layout.addWidget(self.count)
        top.addWidget(self.prefab_controls, 1)
        top.addStretch(1)
        layout.addLayout(top)
        self.spacing_controls = QWidget()
        spacing = QHBoxLayout(self.spacing_controls)
        spacing.setContentsMargins(0, 0, 0, 0)
        self.spacing_x, self.spacing_y = QDoubleSpinBox(), QDoubleSpinBox()
        for axis, control, value in zip(('x', 'y'), (self.spacing_x, self.spacing_y), desktop.viewport.placement_spacing):
            control.setObjectName('prefab_spacing_' + axis)
            control.setRange(-1e9, 1e9)
            control.setDecimals(6)
            control.setValue(value)
            spacing.addWidget(QLabel('Spacing ' + axis))
            spacing.addWidget(control)
            control.valueChanged.connect(self.choose_batch)
        spacing.addWidget(QLabel('World units between instances; all placements must fit.'), 1)
        layout.addWidget(self.spacing_controls)
        self.count.valueChanged.connect(self.choose_batch)
        self.paint_controls = QWidget()
        paint = QHBoxLayout(self.paint_controls)
        paint.setContentsMargins(0, 0, 0, 0)
        self.layers = QComboBox()
        self.layers.setMinimumWidth(90)
        self.value = QLineEdit()
        self.value.setMaximumWidth(140)
        self.value.setToolTip('A number or JSON numeric vector, such as 1 or [1, 0]. Apply brush commits these tool preferences.')
        self.radius = QDoubleSpinBox()
        self.radius.setRange(0, 512)
        self.radius.setDecimals(4)
        self.shape = QComboBox()
        self.shape.addItems(['circle', 'square'])
        self.mode = QComboBox()
        self.mode.addItems(['set', 'add', 'erase'])
        self.field_labels = {}
        for title, control in [('Layer', self.layers), ('Value', self.value), ('Radius', self.radius),
                               ('Shape', self.shape), ('Mode', self.mode)]:
            self.field_labels[title] = QLabel(title)
            paint.addWidget(self.field_labels[title])
            paint.addWidget(control)
        self.apply_button = QPushButton('Apply brush')
        paint.addWidget(self.apply_button)
        paint.addStretch(1)
        layout.addWidget(self.paint_controls)
        self.region_controls = QWidget()
        region = QHBoxLayout(self.region_controls)
        region.setContentsMargins(0, 0, 0, 0)
        self.region_label = QLabel('Drag inside the world to select cells, then fill.')
        region.addWidget(self.region_label, 1)
        self.fill_button = QPushButton('Fill selected region')
        self.fill_button.clicked.connect(lambda: desktop.invoke_action('fill_region'))
        region.addWidget(self.fill_button)
        self.clear_region = QPushButton('Clear region')
        self.clear_region.clicked.connect(lambda: desktop.viewport.clear_region())
        region.addWidget(self.clear_region)
        layout.addWidget(self.region_controls)
        self.sample_controls = QWidget()
        sample_layout = QHBoxLayout(self.sample_controls)
        sample_layout.setContentsMargins(0, 0, 0, 0)
        self.sample_layers = QComboBox()
        sample_layout.addWidget(QLabel('Sample layer'))
        sample_layout.addWidget(self.sample_layers)
        sample_layout.addWidget(QLabel('Click a cell to use its value in the brush.'), 1)
        layout.addWidget(self.sample_controls)
        self.message = _ToolFeedback()
        self.message.setWordWrap(True)
        self.message.reserve_lines()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.message)
        self.tool.activated.connect(self.choose_tool)
        self.layers.activated.connect(self.choose_layer)
        self.sample_layers.activated.connect(self.choose_sample_layer)
        self.prefabs.activated.connect(self.choose_prefab)
        self.apply_button.clicked.connect(self.apply_brush)
        self.refresh()

    def choose_tool(self, *args):
        self.desktop.invoke_action('tool.' + self.tool.currentData())

    def choose_snap(self, checked):
        self.desktop.viewport.finish_gesture()
        self.desktop.viewport.snap_enabled = bool(checked)
        self.desktop.settings.setValue('tools/snap', bool(checked))
        self.desktop.settings.sync()
        self.desktop.refresh()

    def choose_batch(self, *args):
        self.desktop.viewport.finish_gesture()
        self.desktop.viewport.placement_count = self.count.value()
        self.desktop.viewport.placement_spacing = (self.spacing_x.value(), self.spacing_y.value())
        self.desktop.refresh()

    def choose_layer(self, *args):
        self.desktop.viewport.finish_gesture()
        self.desktop.call(self.desktop.session.set_active_layer, self.layers.currentText())

    def choose_sample_layer(self, *args):
        self.layers.setCurrentText(self.sample_layers.currentText())
        self.choose_layer()

    def choose_prefab(self, *args):
        self.desktop.viewport.finish_gesture()
        self.desktop.call(self.desktop.session.set_active_prefab, self.prefabs.currentText())

    def apply_brush(self):
        def apply():
            session = self.desktop.session
            session._require_edit('configure painting')
            brush = Brush(self.shape.currentText(), self.radius.value(), self.mode.currentText(),
                          parse_value('json', self.value.text()))
            if session.active_layer not in session.world.layers:
                raise ValidationError('Choose an existing layer before configuring painting.')
            # Prepare a one-cell value check using the command's normal dtype /
            # vector / terrain rules. Preparation retains diffs but writes none.
            probe = PaintLayer(session.active_layer, .5, .5, brush)
            probe._prepare(session.world, [(0, 0)], brush.value, brush.mode)
            self.desktop.viewport.finish_gesture()
            session.brush = brush
            session.set_tool('paint')
        self.desktop.call(apply)
        if self.desktop.last_error:
            self.message.setText(self.desktop.last_error)
        else:
            self.refresh(force=True)
            self.message.setText('Brush ready. Drag in the viewport to paint; one stroke is one Undo.')

    def refresh(self, *, force=False):
        session = self.desktop.session
        self.tool.blockSignals(True)
        tool = self.desktop.current_tool
        self.tool.setCurrentIndex(self.tool.findData(tool))
        for index in range(self.tool.count()):
            self.tool.model().item(index).setEnabled(session.mode == 'edit' or self.tool.itemData(index) in ('select', 'box'))
        self.tool.blockSignals(False)
        self.snap.blockSignals(True)
        self.snap.setChecked(self.desktop.viewport.snap_enabled)
        self.snap.blockSignals(False)
        self.snap.setVisible(tool in ('select', 'spawn'))
        painting = tool in ('paint', 'rectangle', 'line', 'region')
        self.paint_controls.setVisible(painting)
        for title, control in [('Radius', self.radius), ('Shape', self.shape)]:
            control.setVisible(tool not in ('rectangle', 'region'))
            self.field_labels[title].setVisible(tool not in ('rectangle', 'region'))
        self.region_controls.setVisible(tool == 'region')
        bounds = self.desktop.viewport.region_bounds
        self.region_label.setText(f'Selected bounds {bounds} (upper edges excluded)' if bounds else 'Drag to select a fill region.')
        self.fill_button.setEnabled(bool(bounds) and session.mode == 'edit')
        self.prefab_controls.setVisible(tool == 'spawn')
        self.spacing_controls.setVisible(tool == 'spawn' and self.desktop.viewport.placement_count > 1)
        self.spacing_controls.setEnabled(session.mode == 'edit')
        self.sample_controls.setVisible(tool == 'eyedropper')
        self.sample_controls.setEnabled(session.mode == 'edit')
        self.selection_help.setVisible(tool in ('select', 'box'))
        self.selection_help.setText('Drag a box to select visible entity centers; Shift adds. Escape cancels.' if tool == 'box'
                                    else 'Click to select; Shift adds/removes. Drag previews moving the selected entities together.')
        self.paint_controls.setEnabled(session.mode == 'edit')
        self.prefab_controls.setEnabled(session.mode == 'edit')
        for control, items, selected in ((self.layers, session.world.layers, session.active_layer),
                                         (self.sample_layers, session.world.layers, session.active_layer),
                                         (self.prefabs, session.world.prefabs, session.active_prefab)):
            control.blockSignals(True)
            control.clear()
            control.addItems(sorted(items))
            control.setCurrentIndex(control.findText(selected or ''))
            control.blockSignals(False)
        fields = {'value': (self.value, value_text('json', session.brush.value)),
                  'radius': (self.radius, session.brush.radius),
                  'shape': (self.shape, session.brush.shape), 'mode': (self.mode, session.brush.mode)}
        for key, (control, value) in fields.items():
            current = (control.text() if isinstance(control, QLineEdit) else control.value()
                       if isinstance(control, QDoubleSpinBox) else control.currentText())
            if force or key not in self._base or current == self._base[key]:
                if isinstance(control, QLineEdit):
                    control.setText(value)
                elif isinstance(control, QDoubleSpinBox):
                    control.setValue(value)
                else:
                    control.setCurrentText(value)
                self._base[key] = deepcopy(value)
        if session.tool == 'spawn' and not session.active_prefab:
            self.message.setText('Choose a prefab before placing an entity.')
