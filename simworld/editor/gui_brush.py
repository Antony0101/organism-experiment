"""Live brush preferences shared by the Simulation and World windows."""
from PySide6.QtWidgets import QDoubleSpinBox, QLineEdit

from ..errors import SimWorldError
from .commands_world import Brush, PaintLayer
from .desktop_model import parse_value, value_text
from .errors import ValidationError
from .gui_help import set_help


class LiveBrushControls:
    """Validate tool preferences without writing grid data or scene history."""

    def __init__(self, desktop, *, value, radius, shape, mode, feedback):
        self.desktop = desktop
        self.controls = dict(value=value, radius=radius, shape=shape, mode=mode)
        self.feedback = feedback
        self.error = ''
        self._seen = {}
        self._context = None
        self._invalid = None
        self._help = {}
        for control in (value, radius):
            control.setStyleSheet(control.styleSheet() + '\n'
                                  '*[invalidBrush="true"] { border: 2px solid #c62828; }')
        for control in self.controls.values():
            signal = (control.textChanged if isinstance(control, QLineEdit) else
                      control.valueChanged if isinstance(control, QDoubleSpinBox) else
                      control.currentTextChanged)
            signal.connect(self.changed)

    def _values(self):
        brush = self.desktop.session.brush
        return dict(value=value_text('json', brush.value),
                    radius=brush.radius if isinstance(self.controls['radius'], QDoubleSpinBox) else str(brush.radius),
                    shape=brush.shape, mode=brush.mode)

    def _candidate(self):
        session = self.desktop.session
        self._invalid = self.controls['radius']
        radius = self.controls['radius']
        radius = radius.value() if isinstance(radius, QDoubleSpinBox) else parse_value('float', radius.text())
        brush = Brush(self.controls['shape'].currentText(), radius, self.controls['mode'].currentText())
        self._invalid = self.controls['value']
        brush.value = parse_value('json', self.controls['value'].text())
        if session.active_layer not in session.world.layers:
            raise ValidationError('Choose an existing layer before painting.')
        # Reuse painting's dtype, vector, terrain and finite-number checks.
        # Preparation captures a possible diff; it does not change the grid.
        probe = PaintLayer(session.active_layer, .5, .5, brush)
        probe._prepare(session.world, [(0, 0)], brush.value, brush.mode)
        return brush

    def _set_error(self, error=''):
        self.error = error
        for control in (self.controls['value'], self.controls['radius']):
            invalid = bool(error) and control is self._invalid
            if control.property('invalidBrush') != invalid:
                control.setProperty('invalidBrush', invalid)
                control.style().unpolish(control)
                control.style().polish(control)
            text = control.property('simworld_context_help')
            if text:
                self._help[control] = text
            if control in self._help:
                set_help(control, self._help[control], reason=error if invalid else '')
        self.feedback(error)

    def changed(self, *args):
        try:
            self.desktop.session._require_edit('configure painting')
            brush = self._candidate()
        except SimWorldError as error:
            self._set_error(f'Brush not ready: {error} Painting is paused until the input is valid.')
            self.desktop.viewport.finish_gesture()
            return
        self._set_error()
        self.desktop.viewport.finish_gesture()
        self.desktop.session.brush = brush
        # Preserve the user's valid text (and caret), rather than reformatting
        # JSON after every keystroke. Other windows receive the new value.
        self._seen = self._values()
        self.desktop.refresh()

    def refresh(self, *, force=()):
        session = self.desktop.session
        context = (session.document_id, session.active_layer)
        reset = context != self._context
        for name, value in self._values().items():
            control = self.controls[name]
            if reset or name in force or name not in self._seen or value != self._seen[name]:
                blocked = control.blockSignals(True)
                try:
                    if isinstance(control, QLineEdit):
                        control.setText(value)
                    elif isinstance(control, QDoubleSpinBox):
                        control.setValue(value)
                    else:
                        control.setCurrentText(value)
                finally:
                    control.blockSignals(blocked)
            self._seen[name] = value
        self._context = context
        try:
            self._candidate()
        except SimWorldError as error:
            self._set_error(f'Brush not ready: {error} Painting is paused until the input is valid.')
        else:
            self._set_error()

    def require_valid(self):
        if self.error:
            raise ValidationError(self.error)
