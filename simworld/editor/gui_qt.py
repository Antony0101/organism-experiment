"""Optional Qt Widgets frontend. All native windows share one controller."""
from __future__ import annotations

from time import monotonic
import numpy as np
from copy import deepcopy
import json
import dataclasses as dc
import inspect
import weakref
from pathlib import Path
from contextlib import contextmanager, suppress

from PySide6.QtCore import Qt, QTimer, Signal, QSettings, QObject, QEvent, QRectF, QPointF, QItemSelectionModel
from PySide6.QtGui import QAction, QImage, QPainter, QColor, QPen
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                              QLabel, QToolBar, QMessageBox, QLineEdit, QTreeWidget,
                              QTreeWidgetItem, QAbstractItemView, QSplitter)
from PySide6.QtWidgets import QPushButton, QHBoxLayout, QInputDialog
from PySide6.QtWidgets import QScrollArea, QComboBox
from PySide6.QtWidgets import QPlainTextEdit, QDialog
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QFormLayout
from PySide6.QtWidgets import QTabWidget, QCheckBox, QScrollBar, QSpinBox
from PySide6.QtWidgets import QFileDialog, QSizePolicy

from .desktop import DesktopController
from .desktop_model import action_availability, value_text, parse_value, schema_preflight, value_kind, document_identity, mode_description
from .hierarchy_model import build_hierarchy_model
from .hierarchy_window import hierarchy_window, HIERARCHY_WINDOW_LIMIT
from .inspector import inspect_entity, world_panel
from ..registry import COMPONENTS
from ..errors import SimWorldError
from .schema import ComponentSchema, FieldSchema, FIELD_TYPES
from .commands_world import DefineLayer, Brush
from .viewport import Overlay
from .errors import ValidationError
from .fields import coerce_value
from .editor_actions import ACTION_CATALOG, action_state
from .gui_keyboard import (ValueInputKeys, configure_dialog_keyboard, editor_dialog,
                           focus_order, plain_modifiers, text_input)
from .gui_layout import scroll_content, reveal_in_scroll_areas
from .gui_help import (add_help_menu, ensure_help, install_help, set_help, show_help,
                       set_item_help, set_table_help)
from .help_content import field_help, SCHEMA_COLUMNS, preview

ROLES = ("Simulation", "Entities", "Components", "Systems", "World")


class DesktopShortcuts(QObject):
    def __init__(self, desktop):
        super().__init__(desktop.main)
        self.desktop = desktop

    def eventFilter(self, watched, event):
        app = self.desktop
        if app._closed:
            return False
        help_key = (event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_F1
                    and plain_modifiers(event) in (Qt.KeyboardModifier.NoModifier,
                                                  Qt.KeyboardModifier.ShiftModifier))
        if event.type() in (QEvent.Type.Show, QEvent.Type.ToolTip, QEvent.Type.WhatsThis) or help_key:
            owner = watched.window() if isinstance(watched, QWidget) else None
            help_owned = owner in app.windows.values() or editor_dialog(app, owner)
            if isinstance(owner, QInputDialog):
                parent = owner.parentWidget()
                while parent is not None:
                    if parent in app.windows.values():
                        help_owned = True
                        break
                    parent = parent.parentWidget()
            if help_owned:
                if help_key:
                    from PySide6.QtWidgets import QWhatsThis
                    if plain_modifiers(event) == Qt.KeyboardModifier.ShiftModifier:
                        QWhatsThis.enterWhatsThisMode()
                    else:
                        # Use the key's actual receiver, including during a
                        # newly raised window's asynchronous focus transfer.
                        show_help(watched if isinstance(watched, QWidget) else app.qt.focusWidget())
                    event.accept()
                    return True
                if event.type() == QEvent.Type.Show and watched is owner:
                    install_help(owner)
                else:
                    ensure_help(watched)
        if event.type() == QEvent.Type.Show and editor_dialog(app, watched):
            configure_dialog_keyboard(watched)
            return False
        focus = app.qt.focusWidget()
        if (event.type() == QEvent.Type.KeyPress
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and focus is not None and editor_dialog(app, focus.window())):
            # Typed policy/action forms can create new buttons after Show.
            # Normalize again before Return can reach a newly implicit default.
            configure_dialog_keyboard(focus.window())
        if (event.type() == QEvent.Type.KeyPress and not plain_modifiers(event)
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and isinstance(focus, QPushButton)
                and (editor_dialog(app, focus.window())
                     or (not app._modal_depth and focus.window() in app.windows.values()))):
            if focus.isEnabled() and not event.isAutoRepeat():
                focus.click()
            event.accept()
            return True
        if event.type() != QEvent.Type.KeyPress or app._modal_depth or app._closed:
            return False
        if focus is None or focus.window() not in app.windows.values():
            return False
        key, modifiers = event.key(), plain_modifiers(event)
        if modifiers & (Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier):
            return False
        control = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        text = text_input(focus)
        entities = app.windows.get('Entities')
        entity_target = focus is app.viewport or (entities is not None and focus is entities.tree)
        if control and shift and key == Qt.Key.Key_P:
            app.invoke_action('search')
        elif control and key in (Qt.Key.Key_S, Qt.Key.Key_N, Qt.Key.Key_O):
            app.invoke_action({Qt.Key.Key_S: "save_as" if shift else "save", Qt.Key.Key_N: "new", Qt.Key.Key_O: "open"}[key])
        elif not text and control and key in (Qt.Key.Key_Z, Qt.Key.Key_Y):
            app.invoke_action({Qt.Key.Key_Z: 'redo' if shift else 'undo', Qt.Key.Key_Y: 'redo'}[key])
        elif entity_target and control and not shift and key == Qt.Key.Key_D:
            app.invoke_action('duplicate')
        elif entity_target and not modifiers and key == Qt.Key.Key_Delete:
            app.invoke_action('delete')
        elif not text and not control and key in (Qt.Key.Key_F5, Qt.Key.Key_F10):
            app.invoke_action('step' if key == Qt.Key.Key_F10 else 'stop' if shift else 'pause' if app.session.mode == 'play' else 'play')
        else:
            return False
        event.accept()
        return True


class ValueRow(QWidget):
    """An explicit Enter/Apply commit; refresh never overwrites typed text."""
    def __init__(self, desktop, key, label, kind, getter, setter, readonly=False, choices=(), parent=None):
        super().__init__(parent)
        self.desktop, self.key, self.kind = desktop, key, kind
        self.getter, self.setter, self.readonly = getter, setter, readonly
        self.choices = deepcopy(choices)
        self.field_info = None
        self.base = deepcopy(getter())
        self.identity = desktop.controller.binding_identity(key)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        layout = QHBoxLayout()
        outer.addLayout(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(label)
        self.label.setWordWrap(True)
        layout.addWidget(self.label)
        self.input = QLineEdit()
        self.input.setObjectName(key)
        self.input.setAccessibleName(label)
        self.input.setAccessibleDescription('Read-only inspection value.' if readonly else
                                            'Enter applies this field. Escape discards this field draft. Tab moves without applying.')
        self.label.setBuddy(self.input)
        self.input.setText(value_text(kind, self.base))
        self.keyboard = ValueInputKeys(self.input, self.commit, lambda: self.discard() if self.pending else None)
        self.input.setReadOnly(readonly)
        if choices:
            self.input.setToolTip("Choices: " + str(choices))
        layout.addWidget(self.input, 1)
        self.apply = QPushButton("Apply", self)
        self.apply.clicked.connect(self.commit)
        self.apply.setVisible(not readonly)
        layout.addWidget(self.apply)
        self.discard_button = QPushButton("Discard")
        self.discard_button.clicked.connect(self.discard)
        layout.addWidget(self.discard_button)
        self.reset_button = QPushButton('Reset field', self)
        self.reset_button.setObjectName(key + '.reset')
        self.reset_button.clicked.connect(self.reset_default)
        self.reset_button.hide()
        layout.addWidget(self.reset_button)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setTextFormat(Qt.TextFormat.PlainText)
        self.hint.hide()
        outer.addWidget(self.hint)
        self.reference_panel = QWidget(self)
        reference_layout = QHBoxLayout(self.reference_panel)
        reference_layout.setContentsMargins(0, 0, 0, 0)
        self.reference_status = QLabel()
        self.reference_status.setTextFormat(Qt.TextFormat.PlainText)
        self.reference_status.setWordWrap(True)
        reference_layout.addWidget(self.reference_status, 1)
        self.reference_button = QPushButton('Choose target…', self.reference_panel)
        self.frame_reference_button = QPushButton('Frame target', self.reference_panel)
        self.clear_reference_button = QPushButton('Clear', self.reference_panel)
        for button, callback in ((self.reference_button, self.choose_reference),
                                 (self.frame_reference_button, self.frame_reference),
                                 (self.clear_reference_button, self.clear_reference)):
            reference_layout.addWidget(button)
            button.clicked.connect(callback)
        self.reference_panel.hide()
        outer.addWidget(self.reference_panel)
        self.error = QLabel()
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b42a24")
        self.error.hide()
        outer.addWidget(self.error)
        self.input.textChanged.connect(self.text_changed)
        self.refresh()

    def set_metadata(self, info):
        self.field_info = info
        self.update_help()
        if info is None:
            self.hint.hide()
            self.reset_button.hide()
            self.reference_panel.hide()
            return
        parts = [f'Type: {info.type}']
        if info.min is not None:
            parts.append(f'min {info.min}')
        if info.max is not None:
            parts.append(f'max {info.max}')
        if info.kind == 'choice':
            parts.append(f'choices: {info.choices}')
        if info.readonly:
            parts.append('read-only')
        if info.tooltip:
            parts.append(info.tooltip)
        self.hint.setText(' · '.join(parts))
        self.hint.show()
        self.update_reset()
        self.refresh_reference()
        self.validate_draft()

    def update_help(self):
        info = self.field_info
        world = self.desktop.session.world
        metadata = None if info is None else (info.type, info.min, info.max, info.tooltip, preview(info.default))
        storage = tuple((name, str(layer.dtype), layer.shape) for name, layer in world.layers.items()
                        if self.key.startswith('layer.' + name + '.'))
        choices = () if self.kind == 'entity' else tuple(self.choices[:8])
        signature = (self.kind, self.readonly, metadata, preview(choices), len(self.choices), storage)
        if signature == getattr(self, '_help_signature', None):
            return
        self._help_signature = signature
        text = field_help(self.key, self.kind, info=info, choices=self.choices,
                          readonly=self.readonly, world=world)
        for widget in (self, self.label, self.input):
            set_help(widget, text)
        set_help(self.discard_button, 'Discard the unapplied draft for this field and reload its current value. This does not undo an already applied edit.')
        set_help(self.reset_button, 'Restore this component instance field to its registered default. Apply or discard pending text first. Undo restores the previous value.')
        set_help(self.reference_button, 'Choose a live entity by name and complete generational ID. Confirming applies the reference; 0 means no target.')
        set_help(self.clear_reference_button, 'Set the reference to 0. Clearing Parent removes the Parent component. Undo restores the previous reference.')

    def reference_value(self):
        if not self.pending:
            return self.base
        try:
            return parse_value('entity', self.input.text())
        except ValidationError:
            return self.input.text()

    def refresh_reference(self):
        visible = self.field_info is not None and self.kind == 'entity'
        self.reference_panel.setVisible(visible)
        if not visible:
            return
        from .reference_tools import describe_reference
        state = describe_reference(self.desktop.session.world, self.reference_value())
        self.reference_status.setText(state.label)
        editable = not self.readonly and not self.stale and self.desktop.session.mode == 'edit'
        self.reference_button.setEnabled(editable)
        self.clear_reference_button.setEnabled(editable)
        self.frame_reference_button.setEnabled(state.can_frame)
        self.frame_reference_button.setToolTip('Center the Simulation view on this target; the scene is unchanged.'
                                             if state.can_frame else 'Choose a live target with a finite Position to frame it.')

    def choose_reference(self):
        if self.readonly or self.desktop.session.mode != 'edit' or self.desktop._modal_depth:
            return
        from .gui_entity_reference import EntityReferenceDialog
        info = self.field_info
        with self.desktop.modal_operation():
            self.reference_dialog = EntityReferenceDialog(self.desktop, self.reference_value(),
                                                          exclude=info.entity if info.component == 'Parent' else None,
                                                          parent=self.window())
            accepted = self.reference_dialog.exec() == QDialog.DialogCode.Accepted
        if accepted:
            self.input.setText(str(self.reference_dialog.selected_id))
            self.commit(force=True)

    def clear_reference(self):
        if self.readonly or self.desktop.session.mode != 'edit':
            return
        self.input.setText('0')
        self.commit(force=True)

    def frame_reference(self):
        from .reference_tools import describe_reference
        target = self.reference_value()
        if not describe_reference(self.desktop.session.world, target).can_frame:
            return
        position = self.desktop.session.world.get(target, 'Position')
        camera = self.desktop.session.viewport.camera
        camera.cx, camera.cy = position.x, position.y
        self.desktop.open_window('Simulation')
        self.desktop.viewport.update()

    def update_reset(self):
        if self.field_info is None:
            return
        from .inspector_tools import reset_plan
        info = self.field_info
        try:
            plan = reset_plan(self.desktop.session.world, info.entity, info.component, info.name)
            reason = plan.unavailable.get(info.name, '')
        except Exception as error:
            reason = str(error)
        self.reset_button.show()
        self.reset_button.setEnabled(not reason and not self.pending and self.desktop.session.mode == 'edit')
        self.reset_button.setToolTip(reason or ('Apply or discard this field draft first.' if self.pending else
                                               'Restore the registered default; Undo restores this instance value.'))

    def reset_default(self):
        def reset():
            if self.pending:
                raise ValidationError('Apply or discard this field draft before resetting it.')
            from .inspector_tools import reset_command
            info = self.field_info
            self.desktop.session.execute(reset_command(self.desktop.session.world, info.entity, info.component, info.name))
        self.desktop.call(reset)

    def text_changed(self, text):
        self.desktop.track_draft(self)
        self.update_reset()
        self.refresh_reference()
        self.validate_draft()

    def validate_draft(self):
        if not self.pending:
            self.error.clear()
            self.error.hide()
            return True
        try:
            self.prepared_value()
        except Exception as error:
            self.error.setText(str(error))
            self.error.show()
            return False
        self.error.clear()
        self.error.hide()
        return True

    @property
    def pending(self):
        return not self.readonly and self.input.text() != value_text(self.kind, self.base)

    def refresh(self):
        if not self.pending:
            try:
                self.base = deepcopy(self.getter())
                self.identity = self.desktop.controller.binding_identity(self.key)
                rendered = value_text(self.kind, self.base)
                if self.input.text() != rendered:
                    self.input.setText(rendered)
            except Exception:
                self.apply.setEnabled(False)
                self.input.setReadOnly(True)
                return
        conflict = self.stale
        self.apply.setText("Conflict" if conflict else "Apply")
        reason = ("Target or base value changed. Discard this draft and reload current data." if conflict else
                  'Stop / Restore to Edit before applying values.' if self.desktop.session.mode != 'edit' else '')
        set_help(self.apply, 'Apply this field draft after validation as an undoable scene edit. Enter does the same. Save the scene/project separately to write it to disk.', reason=reason)
        self.apply.setEnabled(not self.readonly and not conflict and self.desktop.session.mode == "edit")
        self.input.setReadOnly(self.readonly or self.desktop.session.mode != "edit")
        self.discard_button.setVisible(self.pending)
        self.update_reset()
        self.refresh_reference()
        if conflict and self.pending:
            self.error.setText("Target or base value changed. Discard this draft and reload current data.")
            self.error.show()
        else:
            self.validate_draft()

    def discard(self):
        self.desktop.drafts.pop(self.key, None)
        # Clear against the original base first. A replacement type may need a
        # different formatter; the current form specs supply that during rebind.
        self.input.setText(value_text(self.kind, self.base))
        self.error.clear()
        self.error.hide()
        self.desktop.refresh()
        if self.parent() is self.desktop.draft_store:
            self.deleteLater()

    def rebind(self, spec):
        """Clean controls follow current metadata; pending drafts keep their base."""
        if self.pending:
            self.refresh()
            return
        key, label, unused, kind, getter, setter, readonly, choices = spec
        self.kind, self.getter, self.setter = kind, getter, setter
        self.readonly, self.choices = readonly, deepcopy(choices)
        self.set_metadata(unused)
        self.label.setText(label)
        self.input.setAccessibleName(label)
        self.base = deepcopy(getter())
        self.identity = self.desktop.controller.binding_identity(key)
        rendered = value_text(kind, self.base)
        if self.input.text() != rendered:
            self.input.setText(rendered)
        self.refresh()

    def prepared_value(self):
        if self.stale:
            raise ValidationError("Draft target/base changed. Discard and reload this field before applying.")
        if self.kind == "choice":
            matching = [value for value in self.choices if str(value) == self.input.text()]
            if len(matching) != 1:
                raise ValidationError(f"Choose one of {self.choices!r}.")
            value = deepcopy(matching[0])
        else:
            value = parse_value(self.kind, self.input.text())
        if self.field_info is not None:
            metadata = next(field for field in COMPONENTS.get(self.field_info.component).fields
                            if field.name == self.field_info.name)
            value = coerce_value(metadata, value, clamp=False,
                                 label=f'{self.field_info.component}.{self.field_info.name}')
            if self.kind == 'entity':
                if value and not self.desktop.session.world.is_alive(value):
                    raise ValidationError(f'Reference {value} is missing. Choose a live replacement or clear it.')
                if self.field_info.component == 'Parent':
                    from .hierarchy import would_cycle
                    if would_cycle(self.desktop.session.world, self.field_info.entity, value or None):
                        raise ValidationError('Reparenting would create a hierarchy cycle.')
        return value

    @property
    def stale(self):
        try:
            return (self.identity != self.desktop.controller.binding_identity(self.key)
                    or (self.pending and value_text(self.kind, self.getter()) != value_text(self.kind, self.base)))
        except Exception:
            return True

    def commit(self, force=False):
        if self.readonly or (not self.pending and not force):
            return
        def commit():
            self.setter(self.prepared_value())
        self.desktop.call(commit)
        if self.desktop.last_error:
            self.error.setText(self.desktop.last_error)
            self.error.show()
            self.window().statusBar().showMessage(self.desktop.last_error)
        else:
            info = self.field_info
            if (info is not None and info.component == 'Parent' and info.name == 'entity'
                    and not self.desktop.session.world.has(info.entity, 'Parent')):
                self.base = 0
                self.input.setText('0')
                self.desktop.drafts.pop(self.key, None)
                if self.parent() is self.desktop.draft_store:
                    self.deleteLater()
                return
            self.base = deepcopy(self.getter())
            self.input.setText(value_text(self.kind, self.base))
            self.desktop.track_draft(self)
            self.refresh()


class ValueForm(QScrollArea):
    def __init__(self, desktop, *, grouped=False):
        super().__init__()
        self.desktop = desktop
        self.rows = {}
        self.signature = None
        self.grouped = grouped
        self.group_headers = {}
        self.filter_text = ''
        self.setWidgetResizable(True)

    def bind(self, specs):
        signature = tuple((spec[0], spec[3], spec[6]) for spec in specs)
        if signature != self.signature:
            previous = self.rows
            keys = {spec[0] for spec in specs}
            body = self.widget()
            if body is None:
                body = QWidget()
                layout = QVBoxLayout(body)
                self.setWidget(body)
            else:
                layout = body.layout()
                while layout.count():
                    layout.takeAt(0)
                for header in self.group_headers.values():
                    header.hide()
                    header.deleteLater()
            self.rows = {}
            self.group_headers = {}
            for key, row in previous.items():
                if key not in keys:
                    row.hide()
                    if row.pending:
                        row.setParent(self.desktop.draft_store)
                    else:
                        row.deleteLater()
            for key, label, unused, kind, getter, setter, readonly, choices in specs:
                if self.grouped:
                    group = label.rsplit('.', 1)[0]
                    if group not in self.group_headers:
                        header = QLabel(group + ' — instance values', body)
                        header.setStyleSheet('font-weight: bold')
                        self.group_headers[group] = header
                        layout.addWidget(header)
                row = previous.get(key, self.desktop.drafts.get(key))
                if row is None:
                    row = ValueRow(self.desktop, key, label, kind, getter, setter, readonly, choices, parent=body)
                    row.set_metadata(unused)
                else:
                    row.rebind((key, label, unused, kind, getter, setter, readonly, choices))
                layout.addWidget(row)
                row.show()
                self.rows[key] = row
            layout.addStretch()
            self.signature = signature
        else:
            for spec in specs:
                self.rows[spec[0]].rebind(spec)
        self.set_filter(self.filter_text)

    def set_filter(self, text):
        self.filter_text = text
        words = text.casefold().split()
        visible_groups = set()
        focused = self.desktop.qt.focusWidget()
        for row in self.rows.values():
            match = all(word in row.label.text().casefold() for word in words)
            match = match or focused is row.input or (focused is not None and row.isAncestorOf(focused))
            row.setVisible(match)
            if match:
                visible_groups.add(row.label.text().rsplit('.', 1)[0])
        for group, header in self.group_headers.items():
            header.setVisible(group in visible_groups)


def frame_image(pixels):
    """Own the RGBA bytes independently of the renderer's reusable array."""
    pixels = np.ascontiguousarray(pixels, dtype=np.uint8)
    height, width, channels = pixels.shape
    if channels != 4:
        raise ValueError("Expected RGBA pixels.")
    return QImage(pixels.data, width, height, pixels.strides[0], QImage.Format.Format_RGBA8888).copy()


class ViewportWidget(QWidget):
    """Camera/render coordinates use Qt logical pixels, independent of DPR.

    The renderer produces one pixel per logical pixel. Qt scales the detached
    image into the physical backing store; pointer positions use the same logical
    rectangle, with no letterboxing or extra devicePixelRatio multiplication.
    """
    def __init__(self, desktop):
        super().__init__()
        self.desktop = desktop
        self.setObjectName("viewport")
        self.setMinimumSize(160, 120)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.image = QImage()
        self._gesture = None
        self._previous = None
        self._space = False
        self._hover = None
        self._preview_message = ''
        self._sample_feedback = None
        self._shape_start = self._shape_end = None
        self._shape_tool = self._shape_layer = self._shape_brush = None
        self.region_bounds = None
        self._region_layer = None
        self._box_start = self._box_end = None
        self._box_shift = False
        self._gesture_mode = None
        self._move_start = None
        self._move_entities = ()
        self._move_origins = {}
        self._move_delta = (0.0, 0.0)
        self.placement_count = 1
        self.placement_spacing = (1.0, 0.0)
        try:
            self.snap_enabled = desktop.settings.value('tools/snap', False, type=bool)
        except (TypeError, ValueError):
            self.snap_enabled = False
        self.native_tool = None
        self._tool_document = desktop.session.document_id
        self.setMouseTracking(True)

    def paint_preview(self):
        session = self.desktop.session
        if session.mode == 'edit' and self.desktop.current_tool in ('paint', 'rectangle', 'line', 'region'):
            self.desktop.require_valid_brush()
        if self._gesture == 'shape' and session.mode == 'edit':
            from .painting_tools import rectangle_preview, line_preview
            preview = line_preview if self._shape_tool == 'line' else rectangle_preview
            return preview(session.world, self._shape_layer, self._shape_start,
                           self._shape_end, self._shape_brush)
        if session.mode == 'edit' and self.desktop.current_tool == 'region' and self.region_bounds:
            from .painting_tools import rectangle_preview
            x0, y0, x1, y1 = self.region_bounds
            return rectangle_preview(session.world, session.active_layer, (x0, y0), (x1 - .5, y1 - .5), session.brush)
        if session.mode != 'edit' or self.desktop.current_tool != 'paint' or self._hover is None or self._gesture == 'pan':
            return None
        x, y = self._hover.x(), self._hover.y()
        if self._gesture != 'edit' and session.viewport.cell_at(session.world, x, y) is None:
            return None
        from .painting_tools import brush_preview
        return brush_preview(session.world, session.active_layer, session.viewport.camera.screen_to_world(x, y), session.brush)

    def preview_cells(self):
        try:
            preview = self.paint_preview()
            return preview.cells if preview else ()
        except ValidationError:
            return ()

    def moved_positions(self):
        if self._gesture != 'translate':
            return ()
        from .commands_authoring import translation_preview
        return translation_preview(self.desktop.session.world, self._move_entities,
                                   self.translation_delta(self._move_delta), origins=self._move_origins)

    def translation_delta(self, delta):
        if not self.snap_enabled:
            return delta
        from .placement_tools import snapped_translation_delta
        return snapped_translation_delta(self.desktop.session.world, self._move_entities, delta,
                                         origins=self._move_origins, primary=self.desktop.session.primary)

    def placement_position(self, sx, sy):
        from .placement_tools import placement_point
        session = self.desktop.session
        if session.viewport.cell_at(session.world, sx, sy) is None:
            raise ValidationError('Choose a placement inside the world and viewport.')
        return placement_point(session.world, session.viewport.camera.screen_to_world(sx, sy), snap=self.snap_enabled)

    def place_at(self, sx, sy):
        session = self.desktop.session
        session._require_edit('place a prefab')
        if session.active_prefab is None:
            raise ValidationError('Choose a prefab before placing an entity.')
        from .commands_authoring import SpawnPrefabBatch
        from .placement_tools import prefab_batch_positions
        positions = prefab_batch_positions(session.world, self.placement_position(sx, sy),
                                           self.placement_count, self.placement_spacing)
        command = SpawnPrefabBatch(session.active_prefab, positions)
        session.execute(command)
        session.select(command.entities)
        return command.entities[0] if len(command.entities) == 1 else command.entities

    def placement_preview(self):
        previews = self.placement_previews()
        return previews[0] if previews else None

    def placement_previews(self):
        session = self.desktop.session
        if session.mode != 'edit' or self.desktop.current_tool != 'spawn' or self._hover is None or self._gesture == 'pan':
            return ()
        from .placement_tools import prefab_preview, prefab_batch_positions
        positions = prefab_batch_positions(session.world, self.placement_position(self._hover.x(), self._hover.y()),
                                           self.placement_count, self.placement_spacing)
        return tuple(prefab_preview(session.world, session.active_prefab, point) for point in positions)

    def update_preview(self):
        controls = getattr(self.desktop, 'context_tools', None)
        if controls is not None:
            try:
                preview = self.paint_preview()
                message = preview.description if preview else ''
                if self.desktop.current_tool == 'spawn':
                    placements = self.placement_previews()
                    message = placements[0].description if placements else ''
                    if len(placements) > 1:
                        message += f' Batch of {len(placements)}; spacing {self.placement_spacing}; one Undo.'
                if self._gesture == 'translate':
                    positions = self.moved_positions()
                    if positions:
                        entity, x, y = positions[0]
                        ox, oy = self._move_origins[entity]
                        message = f'Move {len(positions)} selected entities; delta ({x - ox:g}, {y - oy:g}). Release applies; Escape cancels.'
            except SimWorldError as error:
                message = str(error)
            if self._sample_feedback:
                message = self._sample_feedback
            if self.desktop.session.mode == 'edit' and self.desktop.current_tool in ('paint', 'rectangle', 'line', 'region'):
                try:
                    self.desktop.require_valid_brush()
                except ValidationError as error:
                    message = str(error)
            if message or controls.message.text() == self._preview_message:
                controls.message.setText(message)
                controls.message.setToolTip(message)
            self._preview_message = message
        self.update()

    def sample_at(self, sx, sy):
        def sample():
            from .painting_tools import sample_cell
            session = self.desktop.session
            session._require_edit('sample paint values')
            if session.viewport.cell_at(session.world, sx, sy) is None:
                raise ValidationError('Choose a cell inside the world to sample.')
            result = sample_cell(session.world, session.active_layer, session.viewport.camera.screen_to_world(sx, sy))
            session.pointer_up()
            session.brush = Brush(session.brush.shape, session.brush.radius, 'set', result.value)
            self.native_tool = None
            session.set_tool('paint')
            return result
        result = self.desktop.call(sample)
        if self.desktop.last_error:
            self.desktop.context_tools.message.setText(self.desktop.last_error)
            return False
        self.desktop.context_tools.refresh(force=True)
        self._sample_feedback = result.description
        self.desktop.context_tools.message.setText(result.description)
        self.desktop.context_tools.message.setToolTip(result.description)
        return True

    def clear_region(self):
        self.finish_gesture()
        self.region_bounds = self._region_layer = None
        self.desktop.refresh()

    def fill_region(self):
        session = self.desktop.session
        session._require_edit('fill a selected region')
        self.desktop.require_valid_brush()
        if not self.region_bounds or self._region_layer != session.active_layer:
            raise ValidationError('Drag to select a region on the active layer before filling.')
        return session.fill_region(*self.region_bounds)

    def finish_gesture(self):
        self.desktop.session.pointer_up()
        self._gesture = self._previous = None
        self._shape_start = self._shape_end = None
        self._shape_tool = self._shape_layer = self._shape_brush = None
        self._box_start = self._box_end = None
        self._gesture_mode = None
        self._move_start = None
        self._move_entities, self._move_origins = (), {}
        self._move_delta = (0.0, 0.0)
        self._space = False
        if QWidget.mouseGrabber() is self:
            self.releaseMouse()
        self.update_preview()

    def mousePressEvent(self, event):
        self.setFocus()
        point = event.position()
        self._hover = point
        self._previous = point
        if (event.button() == Qt.MouseButton.LeftButton and not self._space
                and self.desktop.current_tool in ('paint', 'rectangle', 'line', 'region')
                and not self.desktop.call(self.desktop.require_valid_brush)):
            event.accept()
            return
        if event.button() == Qt.MouseButton.MiddleButton or (self._space and event.button() == Qt.MouseButton.LeftButton):
            self._gesture = "pan"
        elif event.button() == Qt.MouseButton.LeftButton and self.desktop.current_tool == 'eyedropper':
            self.sample_at(point.x(), point.y())
            event.accept()
            return
        elif event.button() == Qt.MouseButton.LeftButton and self.desktop.current_tool == 'box':
            self.finish_gesture()
            self._box_start = self._box_end = point
            self._box_shift = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._gesture_mode = self.desktop.session.mode
            self._gesture = 'box'
        elif event.button() == Qt.MouseButton.LeftButton and self.desktop.current_tool == 'select':
            def select_and_prepare():
                from .commands_authoring import translation_preview
                session = self.desktop.session
                session.pointer_down(point.x(), point.y(),
                                     shift=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier))
                if session.mode == 'edit' and session._pointer_active:
                    entities = tuple(session.selection)
                    origins = {e: (session.world.get(e, 'Position').x, session.world.get(e, 'Position').y) for e in entities}
                    session.pointer_up()
                    translation_preview(session.world, entities, (0, 0), origins=origins)
                    self._move_entities, self._move_origins = entities, origins
                    self._move_start = session.viewport.camera.screen_to_world(point.x(), point.y())
                    self._move_delta = (0.0, 0.0)
                    self._gesture_mode, self._gesture = session.mode, 'translate'
            self.desktop.call(select_and_prepare, seal=False)
            if self.desktop.last_error:
                self.finish_gesture()
                return
        elif event.button() == Qt.MouseButton.LeftButton and self.desktop.current_tool == 'spawn':
            self.desktop.call(self.place_at, point.x(), point.y())
            event.accept()
            return
        elif event.button() == Qt.MouseButton.LeftButton and self.desktop.current_tool in ('rectangle', 'line', 'region'):
            def begin_shape():
                from .painting_tools import rectangle_preview, line_preview
                session = self.desktop.session
                session._require_edit('paint a shape')
                if session.viewport.cell_at(session.world, point.x(), point.y()) is None:
                    raise ValidationError('Start the shape inside the world.')
                start = session.viewport.camera.screen_to_world(point.x(), point.y())
                brush = deepcopy(session.brush)
                preview = line_preview if self.desktop.current_tool == 'line' else rectangle_preview
                preview(session.world, session.active_layer, start, start, brush)
                self._shape_start = self._shape_end = start
                self._shape_tool = self.desktop.current_tool
                self._shape_layer, self._shape_brush = session.active_layer, brush
                self._gesture = 'shape'
            self.desktop.call(begin_shape)
            if self.desktop.last_error:
                self.finish_gesture()
                return
        elif event.button() == Qt.MouseButton.LeftButton:
            self._gesture = "edit"
            self.desktop.call(self.desktop.session.pointer_down, point.x(), point.y(),
                              shift=bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier), seal=False)
            if self.desktop.last_error:
                self.finish_gesture()
                return
        if self._gesture:
            self.grabMouse()
            event.accept()

    def mouseMoveEvent(self, event):
        point = event.position()
        self._sample_feedback = None
        self._hover = point
        if self._gesture == "pan":
            delta = point - self._previous
            self.desktop.session.viewport.camera.pan(delta.x(), delta.y())
            self.update()
        elif self._gesture == "edit":
            self.desktop.call(self.desktop.session.pointer_move, point.x(), point.y(), seal=False)
            if self.desktop.last_error:
                self.finish_gesture()
        elif self._gesture == 'shape':
            self._shape_end = self.desktop.session.viewport.camera.screen_to_world(point.x(), point.y())
        elif self._gesture == 'box':
            self._box_end = point
        elif self._gesture == 'translate':
            x, y = self.desktop.session.viewport.camera.screen_to_world(point.x(), point.y())
            self._move_delta = x - self._move_start[0], y - self._move_start[1]
        self._previous = point
        self.update_preview()

    def mouseReleaseEvent(self, event):
        self._hover = event.position()
        if self._gesture == 'translate' and event.button() == Qt.MouseButton.LeftButton:
            x, y = self.desktop.session.viewport.camera.screen_to_world(self._hover.x(), self._hover.y())
            delta = x - self._move_start[0], y - self._move_start[1]
            def commit_move():
                from .commands_authoring import TranslateEntities
                command = TranslateEntities(self._move_entities, self.translation_delta(delta), origins=self._move_origins)
                self.finish_gesture()
                return self.desktop.session.execute(command)
            self.desktop.call(commit_move)
        if self._gesture == 'box' and event.button() == Qt.MouseButton.LeftButton:
            start, end, additive = self._box_start, event.position(), self._box_shift
            self.finish_gesture()
            def select_box():
                session = self.desktop.session
                hits = session.viewport.pick_rect(session.world, start.x(), start.y(), end.x(), end.y())
                return session.select(hits, additive=additive)
            self.desktop.call(select_box, seal=False)
        if self._gesture == 'shape' and event.button() == Qt.MouseButton.LeftButton:
            self._shape_end = self.desktop.session.viewport.camera.screen_to_world(self._hover.x(), self._hover.y())
            def commit_shape():
                from .commands_world import PaintCells
                preview = self.paint_preview()
                if preview is None:
                    return
                if self._shape_tool == 'region':
                    self.region_bounds, self._region_layer = preview.bounds, self._shape_layer
                    self.finish_gesture()
                    return
                command = PaintCells(self._shape_layer, preview.cells, self._shape_brush,
                                     label='Paint line' if self._shape_tool == 'line' else 'Paint rectangle')
                # Clear the transient preview before publishing the edit. Every
                # other gesture exit cancels without constructing a command.
                self.finish_gesture()
                self.desktop.session.execute(command)
            self.desktop.call(commit_shape)
        self.finish_gesture()
        self.desktop.refresh()

    def focusOutEvent(self, event):
        self._hover = None
        self.finish_gesture()
        self.update_preview()
        super().focusOutEvent(event)

    def hideEvent(self, event):
        self._hover = None
        self.finish_gesture()
        super().hideEvent(event)

    def wheelEvent(self, event):
        self.finish_gesture()
        point = event.position()
        self.desktop.session.viewport.camera.zoom_at(point.x(), point.y(), 1.15 ** (event.angleDelta().y() / 120))
        self._hover = point
        self.update_preview()
        event.accept()

    def keyPressEvent(self, event):
        key = event.key()
        modifiers = plain_modifiers(event)
        if not modifiers and key == Qt.Key.Key_Space:
            self._space = True
        elif not modifiers and key == Qt.Key.Key_Escape:
            self.finish_gesture()
        elif not modifiers and key == Qt.Key.Key_F:
            self.desktop.invoke_action('fit_world')
        elif not modifiers and key in (Qt.Key.Key_Q, Qt.Key.Key_B, Qt.Key.Key_P, Qt.Key.Key_I, Qt.Key.Key_R, Qt.Key.Key_L, Qt.Key.Key_G, Qt.Key.Key_M):
            self.desktop.invoke_action({Qt.Key.Key_Q: 'tool.select', Qt.Key.Key_B: 'tool.paint', Qt.Key.Key_P: 'tool.spawn',
                                       Qt.Key.Key_I: 'tool.eyedropper', Qt.Key.Key_R: 'tool.rectangle', Qt.Key.Key_L: 'tool.line', Qt.Key.Key_G: 'tool.region', Qt.Key.Key_M: 'tool.box'}[key])
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self._space = False
        super().keyReleaseEvent(event)

    def resizeEvent(self, event):
        self._hover = None
        session = self.desktop.session
        if (self._gesture or session._pointer_active or session._stroke is not None
                or QWidget.mouseGrabber() is self):
            self.finish_gesture()
        else:
            # Font/layout changes can resize an idle canvas. They must not
            # call pointer_up(), which seals an unrelated scene merge group.
            self._space = False
        self.desktop.session.viewport.resize(max(1, self.width()), max(1, self.height()))
        self.update_preview()
        super().resizeEvent(event)

    def leaveEvent(self, event):
        if not self._gesture:
            self._hover = None
            self.update_preview()
        super().leaveEvent(event)

    def paintEvent(self, event):
        session = self.desktop.session
        self.image = frame_image(session.viewport.render(session.world, session.selection))
        painter = QPainter(self)
        painter.drawImage(0, 0, self.image)
        cells = self.preview_cells()
        if cells:
            # Draw horizontal runs so a large footprint needs at most a few
            # rectangles per row. World data and the headless render stay pure.
            from itertools import groupby
            camera = session.viewport.camera
            painter.setPen(QPen(QColor(255, 255, 255, 180), 1))
            painter.setBrush(QColor(255, 255, 255, 60))
            for y, row in groupby(cells, key=lambda cell: cell[1]):
                xs = [cell[0] for cell in row]
                start = previous = xs[0]
                for x in [*xs[1:], None]:
                    if x is not None and x == previous + 1:
                        previous = x
                        continue
                    sx, sy = camera.world_to_screen(start, y)
                    painter.drawRect(QRectF(sx, sy, (previous - start + 1) * camera.zoom, camera.zoom))
                    start = previous = x
        if self._gesture == 'box' and self._box_start is not None:
            painter.setPen(QPen(QColor(100, 190, 255), 1, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(70, 150, 255, 35))
            painter.drawRect(QRectF(self._box_start, self._box_end).normalized())
        if self._gesture == 'translate':
            try:
                moved = self.moved_positions()
            except SimWorldError:
                moved = ()
            painter.setPen(QPen(QColor(100, 220, 255), 2, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(100, 220, 255, 55))
            for entity, x, y in moved:
                sx, sy = session.viewport.camera.world_to_screen(x, y)
                radius = session.viewport.entity_radius_px(session.world, entity) + 2
                painter.drawEllipse(QRectF(sx - radius, sy - radius, radius * 2, radius * 2))
        try:
            placements = self.placement_previews()
        except SimWorldError:
            placements = ()
        for index, placement in enumerate(placements):
            sx, sy = session.viewport.camera.world_to_screen(*placement.position)
            factor = session.viewport.camera.zoom * .4
            maximum = session.viewport.settings.entity_max_px
            radius = maximum if placement.size >= maximum / factor else round(placement.size * factor)
            radius = max(session.viewport.settings.entity_min_px, radius)
            painter.setPen(QPen(QColor(*placement.color), 2, Qt.PenStyle.DashLine))
            painter.setBrush(QColor(*placement.color, 90))
            painter.drawEllipse(QRectF(sx - radius, sy - radius, radius * 2, radius * 2))
            if index == 0:
                label = placement.prefab + (f' × {len(placements)}' if len(placements) > 1 else '')
                painter.drawText(QPointF(sx + radius + 4, sy), label)
        painter.end()


class NativeWindow(QMainWindow):
    def __init__(self, desktop, role):
        super().__init__(None)
        self.desktop, self.role = desktop, role
        self.setWindowTitle(f"Simworld — {role}")
        self.setObjectName(role)
        self.resize(720, 650)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.mode_banner = QLabel()
        self.mode_banner.setTextFormat(Qt.TextFormat.PlainText)
        self.conflict_button = QPushButton('Review conflicting drafts', self)
        self.conflict_button.clicked.connect(desktop.review_conflicts)
        self.conflict_button.hide()
        self.statusBar().addPermanentWidget(self.conflict_button)
        self.source_drafts_button = QPushButton('Python buffers', self)
        self.source_drafts_button.clicked.connect(desktop.show_source_drafts)
        self.source_drafts_button.hide()
        self.statusBar().addPermanentWidget(self.source_drafts_button)
        self.statusBar().addPermanentWidget(self.mode_banner)
        edit = self.edit_menu = self.menuBar().addMenu("Edit")
        self.history_actions = {}
        for label, method in (("Undo", "undo"), ("Redo", "redo")):
            action = desktop.get_action(method, parent=self)
            edit.addAction(action)
            self.history_actions[method] = action
        self.window_menu = self.menuBar().addMenu("Window")
        for target in ROLES:
            self.window_menu.addAction(desktop.get_action('window.' + target, parent=self))
        self.window_menu.addSeparator()
        self.window_menu.addAction(desktop.get_action('reset_layout', parent=self))
        presets = self.window_menu.addMenu('Workspace presets')
        for name in ('Build', 'Inspect', 'Code'):
            presets.addAction(desktop.get_action('workspace.' + name, parent=self))
        edit.addAction(desktop.get_action('search', parent=self))
        edit.addAction(desktop.get_action('create_entity', parent=self))
        edit.addAction(desktop.get_action('generate_terrain', parent=self))
        edit.addSeparator()
        edit.addAction(desktop.get_action('preferences', parent=self))
        self.help_menu = add_help_menu(self)

    def showEvent(self, event):
        # Role-specific menus are constructed after the shared Help menu.
        action = self.help_menu.menuAction()
        if self.menuBar().actions()[-1] is not action:
            self.menuBar().removeAction(action)
            self.menuBar().addAction(action)
        super().showEvent(event)

    def configure_workspace(self, panels):
        """Resize/hide existing controls without replacing their draft bindings."""
        self.workspace_panels = dict(panels)
        self.workspace_actions = {}
        self.workspace_splitter = QSplitter(Qt.Orientation.Vertical)
        self.workspace_splitter.setChildrenCollapsible(False)
        view = self.menuBar().addMenu('View')
        layout = self.centralWidget().layout()
        first = min(layout.indexOf(widget) for name, widget in panels if layout.indexOf(widget) >= 0)
        for name, widget in panels:
            layout.removeWidget(widget)
            widget.setMinimumSize(120, 70)
            self.workspace_splitter.addWidget(widget)
            self.workspace_splitter.setStretchFactor(self.workspace_splitter.count() - 1, 1)
            action = view.addAction(name)
            action.setCheckable(True)
            action.setChecked(True)
            action.setToolTip('Show or hide the ' + name + ' panel in this window. Hiding retains drafts; at least one panel must stay visible.')
            action.setWhatsThis(action.toolTip())
            action.toggled.connect(lambda visible, key=name: self.set_panel_visible(key, visible))
            self.workspace_actions[name] = action
        layout.insertWidget(first, self.workspace_splitter, 1)
        # The entire existing panel tree can overflow at a large logical font.
        # Scrolling retains the same controls, splitter, focus and draft owners.
        self.content_scroll = scroll_content(self.takeCentralWidget(), name=self.role.lower() + '_content')
        self.setCentralWidget(self.content_scroll)

    def set_panel_visible(self, name, visible):
        action = self.workspace_actions[name]
        if not visible and not any(a.isChecked() for key, a in self.workspace_actions.items() if key != name):
            action.blockSignals(True)
            action.setChecked(True)
            action.blockSignals(False)
            return False
        widget = self.workspace_panels[name]
        focus = self.desktop.qt.focusWidget()
        if not visible and focus and (focus is widget or widget.isAncestorOf(focus)):
            focus.clearFocus()
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        widget.setVisible(visible)
        action.blockSignals(True)
        action.setChecked(visible)
        action.blockSignals(False)
        return True

    def closeEvent(self, event):
        if self.role == "Simulation" and not self.desktop.request_quit():
            event.ignore()
        elif self.role != "Simulation" and not self.desktop.close_editor(self.role):
            event.ignore()
        else:
            self.desktop.save_window(self, visible=False)
            event.accept()


class HierarchyTree(QTreeWidget):
    """Branch cells are presentation actions, separate from entity selection."""
    branch_requested = Signal(object)
    navigation_requested = Signal(object)

    def keyPressEvent(self, event):
        if not plain_modifiers(event) and event.key() in (
                Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down,
                Qt.Key.Key_Home, Qt.Key.Key_End, Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
            self.navigation_requested.emit(event.key())
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.columnAt(round(event.position().x())) == 2:
            self._branch_press = True
            item = self.itemAt(event.position().toPoint())
            if item is not None:
                self.branch_requested.emit(item)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and (getattr(self, '_branch_press', False)
                                                         or self.columnAt(round(event.position().x())) == 2):
            self._branch_press = False
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.columnAt(round(event.position().x())) == 2:
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class EntitiesWindow(NativeWindow):
    def __init__(self, desktop):
        super().__init__(desktop, "Entities")
        body = QWidget()
        layout = QVBoxLayout(body)
        self.hierarchy_panel = QWidget()
        self.hierarchy_layout = QVBoxLayout(self.hierarchy_panel)
        self.hierarchy_layout.setContentsMargins(0, 0, 0, 0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name or complete entity ID")
        self.search.setObjectName("entity_search")
        self.search.setAccessibleName('Entity name or full ID filter')
        self.hierarchy_layout.addWidget(self.search)
        filters = QHBoxLayout()
        self.component_filter = QLineEdit()
        self.component_filter.setObjectName('entity_component_filter')
        self.component_filter.setAccessibleName('Required entity components')
        self.component_filter.setPlaceholderText('Require all components: Position, Brain')
        filters.addWidget(self.component_filter, 1)
        self.expand_all_button = QPushButton('Expand all')
        self.expand_all_button.setObjectName('hierarchy_expand_all')
        self.expand_all_button.clicked.connect(self.expand_all)
        self.collapse_all_button = QPushButton('Collapse all')
        self.collapse_all_button.setObjectName('hierarchy_collapse_all')
        self.collapse_all_button.clicked.connect(self.collapse_all)
        filters.addWidget(self.expand_all_button)
        filters.addWidget(self.collapse_all_button)
        self.hierarchy_layout.addLayout(filters)
        buttons = QHBoxLayout()
        self.edit_buttons = {}
        for label, method in (("Create", "create"), ("Duplicate", "duplicate"), ("Rename", "rename"),
                              ("Parent", "parent"), ("Delete", "delete")):
            button = QPushButton(label)
            button.setObjectName("entity_" + method)
            button.clicked.connect(lambda checked=False, m=method: self.lifecycle(m))
            buttons.addWidget(button)
            self.edit_buttons[method] = button
        layout.addLayout(buttons)
        self.tree = HierarchyTree()
        self.tree.setHeaderLabels(["Entity", "Full ID", "Branch", "Filter"])
        self.tree.setObjectName("entity_tree")
        self.tree.setAccessibleName('Entity hierarchy')
        self.tree.header().setStretchLastSection(False)
        self.tree.setColumnWidth(0, 245)
        self.tree.setColumnWidth(1, 140)
        self.tree.setColumnWidth(2, 100)
        self.tree.setColumnWidth(3, 140)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tree.setTabKeyNavigation(False)
        self.tree.branch_requested.connect(self.toggle_branch)
        self.tree.navigation_requested.connect(self.navigate_hierarchy)
        self.hierarchy_layout.addWidget(self.tree, 1)
        self.row_range = QWidget()
        ranges = QHBoxLayout(self.row_range)
        ranges.setContentsMargins(0, 0, 0, 0)
        self.earlier_rows_button, self.later_rows_button = QPushButton('Earlier rows'), QPushButton('Later rows')
        self.earlier_rows_button.clicked.connect(lambda: self.set_row_start(self._row_start - HIERARCHY_WINDOW_LIMIT))
        self.later_rows_button.clicked.connect(lambda: self.set_row_start(self._row_start + HIERARCHY_WINDOW_LIMIT))
        ranges.addWidget(self.earlier_rows_button)
        ranges.addWidget(self.later_rows_button)
        first_row_label = QLabel('First row')
        self.first_row = QSpinBox()
        self.first_row.setObjectName('hierarchy_first_row')
        self.first_row.setAccessibleName('First hierarchy row')
        self.first_row.setKeyboardTracking(False)
        first_row_label.setBuddy(self.first_row)
        ranges.addWidget(first_row_label)
        ranges.addWidget(self.first_row)
        self.reveal_primary_button = QPushButton('Reveal primary')
        self.reveal_primary_button.clicked.connect(self.reveal_primary)
        ranges.addWidget(self.reveal_primary_button)
        ranges.addStretch(1)
        self.hierarchy_layout.addWidget(self.row_range)
        self.range_scroll = QScrollBar(Qt.Orientation.Horizontal)
        self.range_scroll.setObjectName('hierarchy_row_range')
        self.range_scroll.setAccessibleName('Hierarchy row range')
        self.range_scroll.setToolTip('Choose the first row of the next hierarchy range. Scroll inside the tree within that range.')
        self.range_scroll.setTracking(False)
        self.range_scroll.setSingleStep(1)
        self.range_scroll.setPageStep(HIERARCHY_WINDOW_LIMIT)
        self.first_row.valueChanged.connect(lambda value: self.set_row_start(value - 1))
        self.range_scroll.valueChanged.connect(self.set_row_start)
        self.hierarchy_layout.addWidget(self.range_scroll)
        self.range_label = QLabel()
        self.range_label.setObjectName('hierarchy_range_description')
        self.range_label.setWordWrap(True)
        self.range_label.setTextFormat(Qt.TextFormat.PlainText)
        self.hierarchy_layout.addWidget(self.range_label)
        self.hierarchy_count = QLabel()
        self.hierarchy_count.setObjectName('hierarchy_result_count')
        self.hierarchy_count.setAccessibleName('Hierarchy results')
        self.hierarchy_count.setWordWrap(True)
        self.hierarchy_count.setTextFormat(Qt.TextFormat.PlainText)
        self.hierarchy_layout.addWidget(self.hierarchy_count)
        layout.addWidget(self.hierarchy_panel, 1)
        self.identity = QLabel()
        self.identity.setWordWrap(True)
        self.identity.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.identity)
        self.field_search = QLineEdit()
        self.field_search.setObjectName('entity_field_search')
        self.field_search.setAccessibleName('Instance component or field filter')
        self.field_search.setPlaceholderText('Search component or instance field')
        layout.addWidget(self.field_search)
        component_bar = QHBoxLayout()
        self.components = QComboBox()
        self.components.setObjectName("component_name")
        self.components.setAccessibleName('Component type for the selected entity')
        self.components.currentTextChanged.connect(lambda text: self.update_component_buttons())
        component_bar.addWidget(self.components, 1)
        self.add_button = QPushButton("Add component")
        self.add_button.clicked.connect(self.add_component)
        component_bar.addWidget(self.add_button)
        self.remove_button = QPushButton("Remove component")
        self.remove_button.clicked.connect(self.remove_component)
        component_bar.addWidget(self.remove_button)
        self.open_type_button = QPushButton('Open type in Components')
        self.open_type_button.clicked.connect(self.open_type)
        component_bar.addWidget(self.open_type_button)
        self.reset_component_button = QPushButton('Reset component')
        self.reset_component_button.clicked.connect(self.reset_component)
        component_bar.addWidget(self.reset_component_button)
        layout.addLayout(component_bar)
        clipboard_bar = QHBoxLayout()
        self.copy_component_button, self.paste_component_button = QPushButton('Copy component data'), QPushButton('Paste component data…')
        self.copy_component_button.clicked.connect(self.copy_component)
        self.paste_component_button.clicked.connect(self.paste_component)
        clipboard_bar.addWidget(self.copy_component_button)
        clipboard_bar.addWidget(self.paste_component_button)
        self.configure_brain_button = QPushButton('Configure Brain…')
        self.configure_brain_button.setObjectName('configure_brain')
        self.configure_brain_button.clicked.connect(self.configure_brain)
        clipboard_bar.addWidget(self.configure_brain_button)
        self.component_source_button = QPushButton('View component source')
        self.component_source_button.clicked.connect(self.view_component_source)
        clipboard_bar.addWidget(self.component_source_button)
        layout.addLayout(clipboard_bar)
        self.source_note = QLabel()
        self.source_note.setWordWrap(True)
        self.source_note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.source_note)
        self.reset_note = QLabel()
        self.reset_note.setWordWrap(True)
        self.reset_note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.reset_note)
        self.selection_note = QLabel()
        self.selection_note.setWordWrap(True)
        self.selection_note.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.selection_note)
        self.multi_fields = QTableWidget(0, 3, body)
        self.multi_fields.setObjectName('shared_instance_fields')
        self.multi_fields.setHorizontalHeaderLabels(['Shared field', 'Selection value', 'Edit selection'])
        self.multi_fields.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.multi_fields.hide()
        self.multi_model = None
        self.field_search.textChanged.connect(self.filter_multi)
        self.form = ValueForm(desktop, grouped=True)
        self.field_search.textChanged.connect(self.form.set_filter)
        layout.addWidget(self.form, 2)
        self.setCentralWidget(body)
        self.configure_workspace([('Entities', self.hierarchy_panel), ('Instance properties', self.form)])
        self.search.textChanged.connect(lambda text: self.refresh())
        self.component_filter.textChanged.connect(lambda text: self.refresh())
        self.tree.itemSelectionChanged.connect(self.select_rows)
        self._rows = None
        self._hierarchy_document = None
        self.collapsed_branches = set()
        self.hierarchy_model = None
        self.row_window = None
        self._materialized_rows = ()
        self._row_start = 0
        self._filter_key = None
        focus_order(self.search, self.component_filter, self.expand_all_button, self.collapse_all_button,
                    *self.edit_buttons.values(), self.tree, self.earlier_rows_button,
                    self.later_rows_button, self.first_row, self.reveal_primary_button,
                    self.range_scroll, self.field_search, self.components)
        self.refresh()

    def navigate_hierarchy(self, key):
        """Navigate full-model rows; branch arrows change presentation only."""
        session = self.desktop.session
        document = (session.document_id, id(session.world))
        model = self.hierarchy_model
        if document != self._hierarchy_document or model is None or not model.rows:
            return False
        item = self.tree.currentItem()
        current = None
        if item is not None and item.data(0, Qt.ItemDataRole.UserRole + 1) == document:
            current = int(item.data(0, Qt.ItemDataRole.UserRole))
        positions = {row.entity: i for i, row in enumerate(model.rows)}
        index = positions.get(current, positions.get(session.primary, 0))
        row = model.rows[index]
        if key == Qt.Key.Key_Left:
            if row.has_children and row.expanded and not model.filter_active and item is not None:
                return self.toggle_branch(item)
            index = positions.get(row.parent, index)
        elif key == Qt.Key.Key_Right:
            if row.has_children and not row.expanded and not model.filter_active and item is not None:
                return self.toggle_branch(item)
            if row.has_children:
                index += 1
        elif key == Qt.Key.Key_Home:
            index = 0
        elif key == Qt.Key.Key_End:
            index = len(model.rows) - 1
        else:
            step = 1
            if key in (Qt.Key.Key_PageUp, Qt.Key.Key_PageDown):
                height = max(1, self.tree.sizeHintForRow(0))
                step = max(1, self.tree.viewport().height() // height - 1)
            index += -step if key in (Qt.Key.Key_Up, Qt.Key.Key_PageUp) else step
        index = min(max(index, 0), len(model.rows) - 1)
        target = model.rows[index].entity
        if not session.world.is_alive(target):
            return False
        if target not in {row.entity for row in self._materialized_rows}:
            self.set_row_start(index, document=document)
        item = next((self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())
                     if self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) == str(target)), None)
        if item is None or item.data(0, Qt.ItemDataRole.UserRole + 1) != document:
            return False
        previous = self.tree.blockSignals(True)
        try:
            self.tree.setCurrentItem(item, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            self.tree.scrollToItem(item)
        finally:
            self.tree.blockSignals(previous)
        self.desktop.call(session.select, target)
        return True

    def select_rows(self):
        session = self.desktop.session
        document = (session.document_id, id(session.world))
        if document != self._hierarchy_document:
            return
        entities = [int(item.data(0, Qt.ItemDataRole.UserRole)) for item in self.tree.selectedItems()
                    if item.data(0, Qt.ItemDataRole.UserRole + 1) == document
                    and session.world.is_alive(int(item.data(0, Qt.ItemDataRole.UserRole)))]
        if self.desktop.qt.keyboardModifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            shown = {row.entity for row in self._materialized_rows}
            entities = [e for e in session.selection if e not in shown and session.world.is_alive(e)] + entities
        current = self.tree.currentItem()
        if current is not None:
            primary = int(current.data(0, Qt.ItemDataRole.UserRole))
            if primary in entities:
                entities.remove(primary)
                entities.append(primary)
        self.desktop.call(self.desktop.session.select, entities)

    def toggle_branch(self, item):
        """Validate the item's document/full ID before changing presentation."""
        session = self.desktop.session
        document = (session.document_id, id(session.world))
        try:
            if (item.treeWidget() is not self.tree
                    or item.data(0, Qt.ItemDataRole.UserRole + 1) != document):
                return False
            entity = int(item.data(0, Qt.ItemDataRole.UserRole))
        except (RuntimeError, TypeError, ValueError):
            return False
        model = self.hierarchy_model
        row = next((row for row in model.rows if row.entity == entity), None) if model else None
        if not session.world.is_alive(entity) or row is None or not row.has_children or model.filter_active:
            return False
        if entity in self.collapsed_branches:
            self.collapsed_branches.remove(entity)
        else:
            self.collapsed_branches.add(entity)
        self.refresh()
        return True

    def expand_all(self):
        if self.hierarchy_model is not None and not self.hierarchy_model.filter_active:
            self.collapsed_branches.clear()
            self.refresh()

    def collapse_all(self):
        if self.hierarchy_model is not None and not self.hierarchy_model.filter_active:
            complete = build_hierarchy_model(self.desktop.session.world)
            self.collapsed_branches = {row.entity for row in complete.rows if row.has_children}
            self.refresh()

    def set_row_start(self, start, *, document=None):
        session = self.desktop.session
        current = (session.document_id, id(session.world))
        if (document or self._hierarchy_document) != current or self.hierarchy_model is None:
            return False
        self._row_start = hierarchy_window(self.hierarchy_model, start=start).start
        self.refresh()
        return True

    def reveal_primary(self):
        primary = self.desktop.session.primary
        rows = self.hierarchy_model.rows if self.hierarchy_model is not None else ()
        index = next((i for i, row in enumerate(rows) if row.entity == primary), None)
        if index is None:
            return False
        if primary not in {row.entity for row in self._materialized_rows}:
            self.set_row_start(index)
        item = next((self.tree.topLevelItem(i) for i in range(self.tree.topLevelItemCount())
                     if self.tree.topLevelItem(i).data(0, Qt.ItemDataRole.UserRole) == str(primary)), None)
        if item is not None:
            self.tree.scrollToItem(item)
            return True
        return False

    def update_component_buttons(self):
        session = self.desktop.session
        name = self.components.currentText()
        present = session.world.components_of(session.primary) if session.primary is not None else {}
        single = len(session.selection) == 1
        self.add_button.setEnabled(session.mode == "edit" and single and bool(name) and name not in present)
        self.remove_button.setEnabled(session.mode == "edit" and single and name in present)
        self.open_type_button.setEnabled(name in COMPONENTS)
        self.copy_component_button.setEnabled(single and name in present)
        self.paste_component_button.setEnabled(session.mode == 'edit' and single and name in present)
        self.configure_brain_button.setEnabled(session.mode == 'edit' and single and session.world.has(session.primary, 'Brain'))
        from .source_ownership import component_source
        source = component_source(session, name)
        self.source_note.setText(f'{source.owner}: {source.plugin or source.module}\n{source.path or source.reason}')
        self.source_note.setToolTip(source.describe())
        self.source_note.setAccessibleDescription(source.describe())
        self.component_source_button.setEnabled(source.path is not None)
        reason, values = '', {}
        if name in present:
            from .inspector_tools import reset_plan
            try:
                plan = reset_plan(session.world, session.primary, name)
                values = plan.values
                reason = '; '.join(f'{field}: {message}' for field, message in plan.unavailable.items())
            except Exception as error:
                reason = str(error)
        self.reset_note.setText(('Reset uses registered defaults. ' + reason) if name in present else '')
        self.reset_component_button.setEnabled(session.mode == 'edit' and single and bool(values))
        self.reset_component_button.setToolTip('Select exactly one entity for component reset.' if not single else
                                             reason or 'Restore supported fields in one undoable edit.')

    def reset_component(self):
        def reset():
            session, name = self.desktop.session, self.components.currentText()
            if len(session.selection) != 1:
                raise ValidationError('Select exactly one entity for component reset.')
            prefix = f'entity.{session.primary}.{name}.'
            if any(key.startswith(prefix) and row.pending for key, row in self.desktop.drafts.items()):
                raise ValidationError('Apply or discard this component draft before resetting it.')
            from .inspector_tools import reset_command
            session.execute(reset_command(session.world, session.primary, name))
        self.desktop.call(reset)

    def copy_component(self):
        def copy():
            session = self.desktop.session
            if len(session.selection) != 1:
                raise ValidationError('Select exactly one entity to copy component data.')
            from .component_clipboard import copy_component_data
            from .gui_component_clipboard import clipboard_document_id
            text = copy_component_data(session.world, session.primary, self.components.currentText(),
                                       clipboard_document_id(self.desktop))
            self.desktop.qt.clipboard().setText(text)
        self.desktop.call(copy)

    def paste_component(self):
        session = self.desktop.session
        if session.mode != 'edit' or len(session.selection) != 1 or self.desktop._modal_depth:
            return
        from .gui_component_clipboard import ComponentPasteDialog
        with self.desktop.modal_operation():
            self.paste_dialog = ComponentPasteDialog(self.desktop, session.primary, self.components.currentText(),
                                                    self.desktop.qt.clipboard().text(), self)
            self.paste_dialog.exec()

    def configure_brain(self):
        session = self.desktop.session
        if session.mode != 'edit' or len(session.selection) != 1 or self.desktop._modal_depth:
            return
        from .gui_brain_config import BrainConfigDialog
        with self.desktop.modal_operation():
            self.brain_dialog = BrainConfigDialog(self.desktop, session.primary, self)
            self.brain_dialog.exec()

    def open_type(self):
        name = self.components.currentText()
        if name not in COMPONENTS:
            return
        window = self.desktop.open_window('Components')
        for index in range(window.catalog.topLevelItemCount()):
            item = window.catalog.topLevelItem(index)
            if item.text(0) == name:
                window.catalog.setCurrentItem(item)
                window.catalog.scrollToItem(item)
                break

    def view_component_source(self):
        from .source_ownership import component_source
        self.desktop.show_source(component_source(self.desktop.session, self.components.currentText()))

    def add_component(self):
        session = self.desktop.session
        entity, name = session.primary, self.components.currentText()
        text, ok = QInputDialog.getMultiLineText(self, "Add component instance", "Constructor field values as JSON ({} uses defaults)", "{}")
        if ok:
            self.desktop.call(lambda: session.add_component(entity, name, parse_value("json", text)))

    def remove_component(self):
        session = self.desktop.session
        self.desktop.call(session.remove_component, session.primary, self.components.currentText())

    def lifecycle(self, method):
        session, app = self.desktop.session, self.desktop
        if method == "create":
            app.invoke_action('create_entity')
        elif method == "duplicate":
            app.call(session.duplicate_entities)
        elif method == "delete":
            app.call(session.delete_entities)
        elif session.primary is not None:
            entity = session.primary
            if method == "rename":
                text, accepted = QInputDialog.getText(self, "Rename entity", f"Name for full ID {entity}",
                                                     text=session.world.name_of(entity) or "")
                if accepted:
                    app.call(session.rename_entity, entity, text)
            elif method == "parent":
                choices = ["(none)"] + [f"{e} — {session.world.name_of(e) or 'Entity'}" for e in session.world.entities() if e != entity]
                text, accepted = QInputDialog.getItem(self, "Parent entity", f"Parent for {entity}", choices, editable=False)
                if accepted:
                    app.call(session.reparent_entity, entity, None if text == "(none)" else int(text.split(" — ")[0]))

    def refresh(self):
        session = self.desktop.session
        document = (session.document_id, id(session.world))
        old_model = self.hierarchy_model
        anchor = self.row_window.rows[0].entity if self.row_window is not None and self.row_window.rows else None
        if document != self._hierarchy_document:
            self.collapsed_branches.clear()
            self._hierarchy_document = document
            self._row_start, self._filter_key, anchor = 0, None, None
        self.collapsed_branches = {e for e in self.collapsed_branches if session.world.is_alive(e)}
        components = tuple(name.strip() for name in self.component_filter.text().split(',') if name.strip())
        model = self.hierarchy_model = build_hierarchy_model(
            session.world, text_filter=self.search.text(), components=components, collapsed=self.collapsed_branches)
        filter_key = (self.search.text().strip().casefold(), components)
        if filter_key != self._filter_key:
            first_match = next((i for i, row in enumerate(model.rows) if row.matched), 0)
            self._row_start = max(0, first_match - 4) if model.filter_active else 0
            self._filter_key = filter_key
        elif old_model is not None and old_model.rows != model.rows and anchor is not None:
            self._row_start = next((i for i, row in enumerate(model.rows) if row.entity == anchor), self._row_start)
        self.row_window = hierarchy_window(model, start=self._row_start)
        self._row_start = self.row_window.start
        self._materialized_rows = self.row_window.rows
        signature = (document, self._materialized_rows)
        previous = self.tree.blockSignals(True)
        try:
            current = self.tree.currentItem()
            current_id = current.data(0, Qt.ItemDataRole.UserRole) if current is not None else None
            if signature != self._rows:
                self.tree.clear()
                for row in self._materialized_rows:
                    branch = 'Filter path' if row.has_children and model.filter_active else (
                        'Collapse' if row.expanded else 'Expand') if row.has_children else '—'
                    label = '  ' * min(row.depth, 20) + ('… ' if row.depth > 20 else '') + row.label
                    item = QTreeWidgetItem([label, str(row.entity), branch,
                                           'Ancestor context' if row.context_only else 'Match' if model.filter_active else ''])
                    item.setData(0, Qt.ItemDataRole.UserRole, str(row.entity))
                    item.setData(0, Qt.ItemDataRole.UserRole + 1, document)
                    item.setToolTip(0, f'{row.label} [{row.entity}] · depth {row.depth}'
                                    + (' · ancestor context; does not match the filters' if row.context_only else ''))
                    item.setToolTip(2, 'Matching paths are shown while filters are active; clearing filters restores collapsed branches.'
                                    if model.filter_active else 'Click to expand/collapse this branch without changing entity selection.')
                    self.tree.addTopLevelItem(item)
                self._rows = signature
            items = {}
            for i in range(self.tree.topLevelItemCount()):
                item = self.tree.topLevelItem(i)
                entity = int(item.data(0, Qt.ItemDataRole.UserRole))
                items[str(entity)] = item
                item.setSelected(entity in session.selection)
            current = items.get(current_id) or items.get(str(session.primary))
            if current is not None:
                self.tree.setCurrentItem(current, 0, QItemSelectionModel.SelectionFlag.NoUpdate)
            else:
                self.tree.selectionModel().clearCurrentIndex()
            self.tree.setColumnHidden(3, not model.filter_active)
        finally:
            self.tree.blockSignals(previous)
        self.hierarchy_count.setText(
            f'{model.matching_entities} matches of {model.total_entities} entities · {model.context_rows} ancestor context rows · '
            f'{model.visible_rows} rows after filters/collapse · {model.collapsed_rows} hidden by collapsed branches'
            + (' · Unknown components: ' + ', '.join(model.unknown_components) if model.unknown_components else ''))
        window = self.row_window
        for control, lower, upper, value in ((self.first_row, 1, max(1, window.total), window.start + 1),
                                              (self.range_scroll, 0, window.max_start, window.start)):
            blocked = control.blockSignals(True)
            control.setRange(lower, upper)
            control.setValue(value)
            control.setEnabled(bool(window.total))
            control.blockSignals(blocked)
        self.range_scroll.setVisible(window.total > HIERARCHY_WINDOW_LIMIT)
        self.range_label.setText(f'Showing rows {window.start + 1 if window.total else 0}–{window.stop} of {window.total}. '
                                 'Scroll within this range; use Earlier/Later or First row to browse the complete result.')
        self.earlier_rows_button.setEnabled(window.start > 0)
        self.later_rows_button.setEnabled(window.stop < window.total)
        can_reveal = any(row.entity == session.primary for row in model.rows)
        self.reveal_primary_button.setEnabled(can_reveal)
        self.reveal_primary_button.setToolTip('Scroll to the primary full ID without changing selection.' if can_reveal else
                                              'The primary is absent or hidden by filters/collapse. Clear the filter or expand its branch first.')
        for button in (self.expand_all_button, self.collapse_all_button):
            button.setEnabled(bool(model.total_entities) and not model.filter_active)
            button.setToolTip('Clear filters to change saved branch expansion; filters temporarily reveal matching paths.'
                              if model.filter_active else 'Changes hierarchy presentation only.')
        primary_name = session.world.name_of(session.primary) if session.primary is not None else None
        self.identity.setText(f"Instance values · Primary: {primary_name or '(unnamed)'} [{session.primary if session.primary is not None else 'none'}]\n"
                              f"Selected full IDs: {', '.join(map(str, session.selection)) or '(none)'}")
        for method, button in self.edit_buttons.items():
            button.setEnabled(session.mode == "edit" and (method == "create" or bool(session.selection)))
        present, addable, specs = [], [], []
        if session.primary is not None:
            entity = session.primary
            model = inspect_entity(session.world, entity)
            present = [component.name for component in model.components]
            addable = model.addable
            common = ('Position', 'Appearance', 'Brain', 'Energy', 'Mover')
            ordered = sorted(model.components, key=lambda panel: common.index(panel.name) if panel.name in common else len(common))
            for component in ordered:
                for field in component.fields:
                    name, attr = component.name, field.name
                    key = f"entity.{entity}.{name}.{attr}"
                    getter = lambda e=entity, n=name, a=attr: getattr(session.world.get(e, n), a)
                    if name == "Parent" and attr == "entity":
                        setter = lambda value, e=entity: session.reparent_entity(e, value or None)
                    elif field.kind == 'entity':
                        def setter(value, e=entity, n=name, a=attr):
                            from .reference_tools import set_reference_command
                            session.execute(set_reference_command(session.world, e, n, a, value))
                    else:
                        setter = lambda value, e=entity, n=name, a=attr: session.set_field(e, n, a, value)
                    specs.append((key, f"{name}.{attr}", field, field.kind, getter, setter, field.readonly, field.choices))
        current = self.components.currentText()
        self.components.blockSignals(True)
        self.components.clear()
        self.components.addItems(present + addable)
        self.components.setCurrentText(current)
        self.components.blockSignals(False)
        self.update_component_buttons()
        multiple = len(session.selection) > 1
        self.form.bind([] if multiple else specs)
        if multiple and self.form.widget().layout().indexOf(self.multi_fields) < 0:
            self.form.widget().layout().insertWidget(0, self.multi_fields)
        self.multi_fields.setVisible(multiple)
        self.selection_note.setVisible(multiple)
        if multiple:
            self.refresh_multi()
        else:
            self.multi_model = None

    def refresh_multi(self):
        from .selection_tools import inspect_selection
        self.multi_model = inspect_selection(self.desktop.session.world, self.desktop.session.selection)
        model = self.multi_model
        excluded = '; '.join(f'{item.name}: {item.present}/{item.total} selected' for item in model.excluded)
        self.selection_note.setText(f'{len(model.entities)} entities selected. Only shared fields are listed. '
                                    '<mixed> means values differ. Excluded components: ' + (excluded or '(none)'))
        self.multi_fields.setRowCount(len(model.fields))
        for index, field in enumerate(model.fields):
            text = '<mixed>' if field.mixed else value_text(field.kind, field.value)
            for column, value in enumerate((f'{field.component}.{field.name}', text)):
                item = QTableWidgetItem(value)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
                self.multi_fields.setItem(index, column, item)
            button = QPushButton(f'Edit all {len(model.entities)}', self.multi_fields)
            button.setObjectName(f'multi.{field.component}.{field.name}')
            button.setEnabled(self.desktop.session.mode == 'edit' and field.kind != 'readonly')
            button.clicked.connect(lambda checked=False, item=field: self.edit_shared(item))
            self.multi_fields.setCellWidget(index, 2, button)
        self.multi_fields.resizeColumnsToContents()
        self.filter_multi()

    def edit_shared(self, field):
        from .gui_multi_fields import MultiFieldDialog
        if self.desktop.session.mode != 'edit' or self.desktop._modal_depth:
            return
        with self.desktop.modal_operation():
            self.shared_dialog = MultiFieldDialog(self.desktop, field, self)
            self.shared_dialog.exec()

    def filter_multi(self, text=None):
        words = self.field_search.text().casefold().split()
        for index in range(self.multi_fields.rowCount()):
            label = self.multi_fields.item(index, 0).text().casefold()
            self.multi_fields.setRowHidden(index, not all(word in label for word in words))


class SchemaDraftDialog(QDialog):
    schemaReady = Signal(object)

    def __init__(self, desktop, schema=None, parent=None):
        super().__init__(parent)
        self.desktop = desktop
        self.original = ComponentSchema.from_dict(schema.to_dict()) if schema else None
        self.epoch = desktop.controller.epoch
        self.class_identity = id(COMPONENTS.get(schema.name).cls) if schema else None
        self.review_plan = None
        self.review_definition = None
        self._resolved = False
        self.setWindowTitle("User component definition — detached draft")
        self.resize(1000, 740)
        layout = QVBoxLayout(self)
        self.name = QLineEdit(schema.name if schema else "")
        self.name.setReadOnly(schema is not None)
        self.name.setObjectName("schema_name")
        self.category = QLineEdit(schema.category if schema else "user")
        self.doc = QLineEdit(schema.doc if schema else "")
        form = QFormLayout()
        form.addRow("Component name", self.name)
        form.addRow("Category", self.category)
        form.addRow("Documentation", self.doc)
        layout.addLayout(form)
        self.fields = QTableWidget(0, 7)
        self.fields.setHorizontalHeaderLabels(["Name", "Type", "Default (JSON)", "Min", "Max", "Tooltip", "Choices (JSON)"])
        set_table_help(self.fields, SCHEMA_COLUMNS)
        layout.addWidget(self.fields, 1)
        self.migration_preview = QPlainTextEdit()
        self.migration_preview.setObjectName('schema_migration_preview')
        self.migration_preview.setReadOnly(True)
        self.migration_preview.setPlaceholderText('Preview migration to review fields, defaults, entities and prefab values before Apply.')
        self.migration_preview.setMaximumHeight(190)
        layout.addWidget(self.migration_preview)
        buttons = QHBoxLayout()
        for label, method in (("Add field", self.add_field), ("Remove field", self.remove_field),
                              ("Preview migration", self.preview_migration),
                              ("Apply", self.apply), ("Cancel", self.reject)):
            button = QPushButton(label)
            button.clicked.connect(method)
            buttons.addWidget(button)
            if label == "Apply":
                self.apply_button = button
            elif label == "Preview migration":
                self.preview_button = button
        layout.addLayout(buttons)
        self.message = QLabel("Typing changes no live registrations. Apply validates the complete definition.")
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        if schema:
            for field in schema.fields:
                self.add_field(field)
        self.initial = self.raw_snapshot()

    def raw_snapshot(self):
        rows = [list(self.fields.cellWidget(row, col).currentText() if col == 1 else self.fields.item(row, col).text()
                     for col in range(7)) for row in range(self.fields.rowCount())]
        # Qt's active delegate may not have committed its text to the table item
        # yet. Read that detached text without stealing focus or losing text Undo.
        editor = self.fields.focusWidget()
        row, column = self.fields.currentRow(), self.fields.currentColumn()
        if isinstance(editor, QLineEdit) and self.fields.isAncestorOf(editor) and 0 <= row < len(rows) and column != 1:
            rows[row][column] = editor.text()
        return (self.name.text(), self.category.text(), self.doc.text(),
                tuple(tuple(row) for row in rows))

    @property
    def pending(self):
        return not self._resolved and self.raw_snapshot() != self.initial

    def prepared_schema(self, *, require_review=True):
        session = self.desktop.session
        candidate = self.read_schema()
        reason = self.conflict_reason()
        if reason:
            raise ValidationError(reason)
        if require_review:
            if self.review_plan is None or candidate.to_dict() != self.review_definition:
                raise ValidationError('Preview this migration and review its values before applying the type draft.')
            self.review_plan.require_supported()
            self.review_plan.validate_current(session)
        return candidate

    def conflict_reason(self):
        if self.epoch != self.desktop.controller.epoch:
            return 'This schema draft belongs to a replaced/restored document. Discard and reopen.'
        if self.original:
            current = self.desktop.session.schemas.schemas.get(self.original.name)
            info = COMPONENTS._items.get(self.original.name)
            if (current is None or current.to_dict() != self.original.to_dict()
                    or info is None or id(info.cls) != self.class_identity):
                return 'Schema definition changed. Discard and reopen this draft.'
        elif self.name.text() in COMPONENTS:
            return 'That type already exists. Discard this draft and open its user-type editor.'
        return ''

    def refresh_state(self):
        reason = self.conflict_reason()
        enabled = self.desktop.session.mode == 'edit' and not reason
        self.apply_button.setEnabled(enabled)
        self.preview_button.setEnabled(enabled)
        if reason:
            self.message.setText(reason)
        elif self.review_plan is not None and getattr(self, 'review_revision', None) != self.desktop.controller.revision:
            try:
                self.review_plan.validate_current(self.desktop.session)
            except ValidationError as error:
                self.message.setText(str(error))
                self.apply_button.setEnabled(False)
            else:
                self.review_revision = self.desktop.controller.revision

    def preview_migration(self):
        from .schema_migration import plan_schema_migration
        self.review_plan = None
        try:
            candidate = self.prepared_schema(require_review=False)
            plan = plan_schema_migration(self.desktop.session, candidate)
            self.migration_preview.setPlainText(plan.describe())
            plan.require_supported()
            self.review_plan, self.review_definition = plan, candidate.to_dict()
            self.review_revision = self.desktop.controller.revision
            self.message.setText('Review the proposed values above. Apply commits this reviewed migration as one Undo step.')
            self.apply_button.setText('Apply reviewed migration')
            self.refresh_state()
        except Exception as error:
            self.message.setText(str(error))

    def discard(self):
        self._resolved = True
        self.desktop.schema_drafts.discard(self)
        QDialog.reject(self)

    def reject(self):
        self.discard()

    def closeEvent(self, event):
        if self.pending and not self.desktop.resolve_drafts([self]):
            event.ignore()
            return
        self.discard()
        event.accept()

    def add_field(self, field=None):
        if not isinstance(field, FieldSchema):
            field = FieldSchema(f"field_{self.fields.rowCount()+1}")
        row = self.fields.rowCount()
        self.fields.insertRow(row)
        values = [field.name, field.type, json.dumps(field.default), "" if field.min is None else str(field.min),
                  "" if field.max is None else str(field.max), field.tooltip, json.dumps(field.choices)]
        for col, value in enumerate(values):
            item = QTableWidgetItem(value)
            set_item_help(item, SCHEMA_COLUMNS[col])
            self.fields.setItem(row, col, item)
        types = QComboBox()
        types.addItems(FIELD_TYPES)
        types.setCurrentText(field.type)
        set_help(types, SCHEMA_COLUMNS[1] + '\nAvailable types: ' + ', '.join(FIELD_TYPES))
        self.fields.setCellWidget(row, 1, types)

    def remove_field(self):
        row = self.fields.currentRow()
        if row >= 0:
            self.fields.removeRow(row)

    def read_schema(self):
        fields = []
        name, category, doc, rows = self.raw_snapshot()
        for values in rows:
            fields.append(FieldSchema(values[0], values[1],
                                      None if not values[2].strip() else parse_value("json", values[2]),
                                      None if not values[3].strip() else parse_value("float", values[3]),
                                      None if not values[4].strip() else parse_value("float", values[4]),
                                      values[5], parse_value("json", values[6] or "[]")))
        return ComponentSchema(name, fields, category, doc)

    def apply(self):
        try:
            if self.review_plan is None or self.read_schema().to_dict() != self.review_definition:
                self.preview_migration()
                return
            schema = self.prepared_schema()
            self.message.setText(f"Validated {schema.name}: {len(schema.fields)} fields. Pending Apply.")
            self.schemaReady.emit(schema)
        except Exception as error:
            self.message.setText(str(error))


class ComponentsWindow(NativeWindow):
    def __init__(self, desktop):
        super().__init__(desktop, "Components")
        body = QWidget()
        layout = QVBoxLayout(body)
        self.catalog = QTreeWidget()
        self.catalog.setAccessibleName('Registered component types')
        self.catalog.setObjectName("component_catalog")
        self.catalog.setHeaderLabels(["Type", "Owner", "Live instances", "Prefabs"])
        layout.addWidget(self.catalog, 1)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        layout.addWidget(self.details, 1)
        self.source = QPushButton("View Python source")
        self.source.clicked.connect(self.view_source)
        layout.addWidget(self.source)
        buttons = QHBoxLayout()
        self.new_schema = QPushButton("New user type")
        self.new_schema.clicked.connect(lambda: self.edit_schema(new=True))
        self.edit_schema_button = QPushButton("Edit user type")
        self.edit_schema_button.clicked.connect(lambda: self.edit_schema())
        self.delete_schema_button = QPushButton("Delete user type")
        self.delete_schema_button.clicked.connect(self.delete_schema)
        buttons.addWidget(self.new_schema)
        buttons.addWidget(self.edit_schema_button)
        buttons.addWidget(self.delete_schema_button)
        layout.addLayout(buttons)
        self.setCentralWidget(body)
        self.configure_workspace([('Component types', self.catalog), ('Type details', self.details)])
        self.catalog.currentItemChanged.connect(lambda *args: self.refresh_details())
        self.refresh()

    def edit_schema(self, new=False):
        if hasattr(self, "draft") and self.draft.isVisible() and not self.draft._resolved:
            self.draft.raise_()
            return self.draft
        schema = None if new else self.desktop.session.schemas.schemas.get(self.chosen)
        if not new and schema is None:
            return
        self.draft = SchemaDraftDialog(self.desktop, schema, self)
        self.desktop.schema_drafts.add(self.draft)
        name = schema.name if schema else "(new)"
        world = self.desktop.session.world
        self.draft.message.setText(f"{name}: {len(world._stores.get(name, {}))} live instances; "
                                   f"{sum(name in spec for spec in world.prefabs.values())} affected prefabs. Detached draft.")
        self.draft.schemaReady.connect(lambda candidate, dialog=self.draft: self.apply_schema(dialog, candidate))
        self.draft.show()
        return self.draft

    def apply_schema(self, dialog, schema):
        def apply():
            candidate = dialog.prepared_schema()
            if candidate.to_dict() != schema.to_dict():
                raise ValidationError('The type definition differs from the reviewed draft. Preview it again.')
            self.desktop.session.define_schema(candidate)
        self.desktop.call(apply)
        if self.desktop.last_error:
            dialog.message.setText(self.desktop.last_error)
        else:
            dialog._resolved = True
            self.desktop.schema_drafts.discard(dialog)
            dialog.accept()

    def delete_schema(self):
        from .schema_migration import plan_schema_migration
        name = self.chosen
        def delete():
            plan = plan_schema_migration(self.desktop.session, delete=name)
            plan.require_supported()
            answer = QMessageBox.question(self, "Review user type deletion", plan.describe() + '\n\nDelete these usages? Undo restores them.',
                                           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                           QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Yes:
                plan.validate_current(self.desktop.session)
                self.desktop.session.remove_schema(name)
        self.desktop.call(delete)

    @property
    def chosen(self):
        item = self.catalog.currentItem()
        return item.text(0) if item else None

    def refresh(self):
        name = self.chosen
        session, world = self.desktop.session, self.desktop.session.world
        self.catalog.blockSignals(True)
        self.catalog.clear()
        for key, info in sorted(COMPONENTS.items()):
            owner = "User schema" if key in session.schemas.schemas else info.cls.__module__
            item = QTreeWidgetItem([key, owner, str(len(world._stores.get(key, {}))),
                                   str(sum(key in spec for spec in world.prefabs.values()))])
            self.catalog.addTopLevelItem(item)
            if key == name:
                self.catalog.setCurrentItem(item)
        self.catalog.blockSignals(False)
        if self.catalog.currentItem() is None and self.catalog.topLevelItemCount():
            self.catalog.setCurrentItem(self.catalog.topLevelItem(0))
        self.refresh_details()
        edit = session.mode == "edit"
        self.new_schema.setEnabled(edit)
        self.edit_schema_button.setEnabled(edit and self.chosen in session.schemas.schemas)
        self.delete_schema_button.setEnabled(edit and self.chosen in session.schemas.schemas)

    def refresh_details(self):
        name = self.chosen
        editable = self.desktop.session.mode == "edit" and name in self.desktop.session.schemas.schemas
        self.edit_schema_button.setEnabled(editable)
        self.delete_schema_button.setEnabled(editable)
        if name not in COMPONENTS.names():
            self.details.clear()
            self.source.setEnabled(False)
            return
        info = COMPONENTS.get(name)
        required = {f.name for f in dc.fields(info.cls) if f.default is dc.MISSING and f.default_factory is dc.MISSING}
        lines = [f"{name} | category: {info.category}", info.doc, "", "Fields (type definition, not one instance):"]
        for field in info.fields:
            default = "<required>" if field.name in required else repr(field.default)
            lines.append(f"{field.name}: {field.type}; default={default}; min={field.min}; max={field.max}; serialize={field.serialize}")
            lines.append(f"  {field.tooltip}  metadata={field.meta}")
        from .source_ownership import component_source
        source = component_source(self.desktop.session, name)
        lines += ['', source.describe()]
        self.details.setPlainText("\n".join(lines))
        self.source.setEnabled(source.path is not None)

    def view_source(self):
        if self.chosen:
            from .source_ownership import component_source
            self.desktop.show_source(component_source(self.desktop.session, self.chosen))


class SystemsWindow(NativeWindow):
    def __init__(self, desktop):
        super().__init__(desktop, "Systems")
        body = QWidget()
        self.layout = QVBoxLayout(body)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName('Registered systems')
        self.tree.setObjectName("system_tree")
        self.tree.setHeaderLabels(["Execution rank", "System", "Stage", "Order", "Module", "Every", "Gate"])
        self.layout.addWidget(self.tree, 1)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.layout.addWidget(self.details, 1)
        self.execution_preview = QLabel()
        self.execution_preview.setObjectName('system_execution_preview')
        self.execution_preview.setWordWrap(True)
        self.execution_preview.setTextFormat(Qt.TextFormat.PlainText)
        self.layout.addWidget(self.execution_preview)
        from .gui_system_observations import SystemObservationsWidget
        self.observed_execution = SystemObservationsWidget(desktop, body)
        self.layout.addWidget(self.observed_execution)
        self.form = ValueForm(desktop)
        self.layout.addWidget(self.form, 1)
        template_bar = QHBoxLayout()
        self.create_system_button = QPushButton('Create custom system…')
        self.create_system_button.setObjectName('create_custom_system')
        self.create_system_button.clicked.connect(self.create_system_template)
        template_bar.addWidget(self.create_system_button)
        template_note = QLabel('Create a project Python file, then explicitly Reload to activate it.')
        template_note.setWordWrap(True)
        template_bar.addWidget(template_note, 1)
        self.layout.addLayout(template_bar)
        source_bar = QHBoxLayout()
        self.source_button = QPushButton("View system Python source")
        self.source_button.clicked.connect(self.view_source)
        source_bar.addWidget(self.source_button)
        self.plugins = QComboBox()
        self.plugins.setAccessibleName('Plugin to inspect, edit or reload')
        self.plugins.currentTextChanged.connect(lambda *args: self.refresh_diagnostics())
        source_bar.addWidget(self.plugins, 1)
        self.source_draft_button = QPushButton('Edit selected plugin source')
        self.source_draft_button.clicked.connect(lambda: desktop.open_source_draft(self.plugins.currentText()))
        source_bar.addWidget(self.source_draft_button)
        self.plugins.currentTextChanged.connect(lambda *args: self.refresh_source_access())
        self.reload_button = QPushButton("Reload plugin")
        self.reload_button.clicked.connect(self.reload_plugin)
        source_bar.addWidget(self.reload_button)
        self.layout.addLayout(source_bar)
        notice = QLabel("Source inspection is read-only. Edit selected plugin source opens a separate project-file buffer. "
                        "Scene Save does not save Python. Reload reviews and executes saved Python. Component-class changes or removed systems clear incompatible Undo history. "
                        "Plugin rollback covers engine state; external Python side effects cannot be rolled back.")
        notice.setWordWrap(True)
        self.layout.addWidget(notice)
        self.diagnostics = QPlainTextEdit()
        self.diagnostics.setReadOnly(True)
        self.diagnostics.setMaximumHeight(120)
        self.layout.addWidget(self.diagnostics)
        self.setCentralWidget(body)
        self.configure_workspace([('Schedule', self.tree), ('System details', self.details),
                                  ('System properties', self.form), ('Diagnostics', self.diagnostics)])
        self.tree.currentItemChanged.connect(lambda *args: self.refresh_details())
        self.refresh()

    @property
    def chosen(self):
        item = self.tree.currentItem()
        return item.text(1) if item else None

    def refresh(self):
        name = self.chosen
        session, world = self.desktop.session, self.desktop.session.world
        self.tree.blockSignals(True)
        self.tree.clear()
        from .system_preview import system_execution
        for row in world_panel(world, session.viewport.settings).systems:
            gate = system_execution(world, row.name).gate
            item = QTreeWidgetItem([str(row.position+1), row.name, row.stage, str(row.order), row.module or "—", str(row.every), gate])
            self.tree.addTopLevelItem(item)
            if row.name == name:
                self.tree.setCurrentItem(item)
        self.tree.blockSignals(False)
        if self.tree.currentItem() is None and self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.refresh_details()
        selected_plugin = self.plugins.currentText()
        self.plugins.blockSignals(True)
        self.plugins.clear()
        available = {name: world.modules[name].options.get('file') for name in world.plugin_names()}
        if session.project is not None:
            for path in session.project.plugin_files():
                available.setdefault('plugin:' + path.stem, str(path))
        for plugin, path in available.items():
            self.plugins.addItem(plugin, path)
        self.plugins.setCurrentText(selected_plugin)
        self.plugins.blockSignals(False)
        self.reload_button.setEnabled(session.mode == "edit" and bool(available))
        self.create_system_button.setEnabled(session.mode == 'edit' and session.project is not None)
        self.create_system_button.setToolTip(
            'Open a project to create a custom system file.' if session.project is None else
            'Stop / Restore to Edit before creating a source file.' if session.mode != 'edit' else
            'Review a unique project plugin template. Creating its file does not load or run it.')
        self.refresh_source_access()
        self.refresh_diagnostics()

    def refresh_source_access(self):
        if not hasattr(self, 'source_draft_button'):
            return
        from .source_drafts import owned_plugin_path
        try:
            session, plugin = self.desktop.session, self.plugins.currentText()
            draft = next((draft for draft in self.desktop.source_drafts.values()
                          if draft.document_id == session.document_id and draft.plugin == plugin), None)
            path = draft.owned_path(session) if draft is not None else owned_plugin_path(session, plugin)
            editable = self.desktop.session.mode == 'edit'
            reason = (f'Draft {path}. Typing changes no world or file.' if editable else 'Stop / Restore before editing Python.')
        except ValidationError as error:
            editable, reason = False, str(error)
        self.source_draft_button.setEnabled(editable)
        self.source_draft_button.setToolTip(reason)

    def refresh_diagnostics(self):
        if not hasattr(self, 'diagnostics'):
            return
        plugin = self.plugins.currentText()
        entries = self.desktop.session.log.entries(source=plugin) if plugin else self.desktop.session.log.entries()
        text = '\n'.join(entry.format() for entry in entries[-30:])
        self.diagnostics.setPlainText(text or ('No diagnostics for ' + plugin if plugin else 'No editor diagnostics.'))

    def view_source(self):
        if self.chosen in self.desktop.session.world._systems:
            from .source_ownership import system_source
            self.desktop.show_source(system_source(self.desktop.session, self.chosen))

    def reload_plugin(self):
        return self.desktop.activate_plugin(self.plugins.currentText(), path=self.plugins.currentData())

    def create_system_template(self):
        if self.desktop._modal_depth or self.desktop.controller._busy:
            return False
        from .gui_system_template import SystemTemplateDialog
        with self.desktop.modal_operation():
            self.template_dialog = SystemTemplateDialog(self.desktop, self)
            if not self.template_dialog.exec():
                return False
        try:
            draft = self.desktop.source_drafts.open_created(self.desktop.session, self.template_dialog.created_plan)
            self.desktop.show_source_buffer(draft)
            self.refresh()
            self.plugins.setCurrentText(draft.plugin)
        except ValidationError as error:
            self.desktop.last_error = str(error)
            self.desktop.main.statusBar().showMessage(str(error))
            return False
        self.desktop.main.statusBar().showMessage(f'Created {draft.path}. Save edits and explicitly Reload to activate.')
        return True

    def refresh_details(self):
        world = self.desktop.session.world
        if self.chosen not in world._systems:
            self.details.clear()
            self.execution_preview.clear()
            self.observed_execution.refresh(None)
            self.form.bind([])
            return
        definition = world._systems[self.chosen]
        from .source_ownership import system_source
        source = system_source(self.desktop.session, self.chosen)
        self.details.setPlainText(f"{definition.name}\n{definition.doc}\n\nStage: {definition.stage}\n"
                                 f"Frequency: every {definition.every} ticks\n"
                                 f"Registration sequence: {definition.seq}\n"
                                 f"Module: {definition.module}\n{source.describe()}\n\n"
                                 f"Reads (declarations): {definition.reads}\nWrites (declarations): {definition.writes}\n"
                                 "These declarations do not infer dependency scheduling.\n"
                                 "Execution uses stage/order/registration sequence, enabled gates and tick frequency.")
        from .system_preview import system_execution
        self.execution_preview.setText(system_execution(world, definition.name).description)
        self.observed_execution.refresh(definition.name)
        session, name = self.desktop.session, definition.name
        specs = [(f"system.{name}.enabled", "System enabled", None, "bool",
                  lambda n=name: session.world._systems[n].enabled,
                  lambda value, n=name: session.set_system_enabled(n, value), False, ()),
                 (f"system.{name}.order", "Numeric order", None, "float",
                  lambda n=name: session.world._systems[n].order,
                  lambda value, n=name: session.set_system_order(n, value), False, ()),
                 (f"system.{name}.stage", "Existing stage", None, "choice",
                  lambda n=name: session.world._systems[n].stage,
                  lambda value, n=name: session.set_system_stage(n, value), False, tuple(world.scheduler.stages)),
                 (f"system.{name}.every", "Every (positive whole ticks)", None, "int",
                  lambda n=name: session.world._systems[n].every,
                  lambda value, n=name: session.set_system_every(n, value), False, ())]
        for module in world.modules:
            specs.append((f"module.{module}.enabled", f"Module {module} enabled", None, "bool",
                          lambda n=module: session.world.modules[n].enabled,
                          lambda value, n=module: session.set_module_enabled(n, value), False, ()))
        self.form.bind(specs)
        row = self.form.rows[f'system.{name}.stage']
        row.choices = tuple(world.scheduler.stages)
        if not hasattr(row, 'stage_choices'):
            row.stage_choices = QComboBox(row)
            row.stage_choices.setObjectName(row.key + '.choices')
            row.stage_choices.textActivated.connect(row.input.setText)
            row.layout().itemAt(0).layout().insertWidget(2, row.stage_choices)
        row.stage_choices.blockSignals(True)
        if [row.stage_choices.itemText(i) for i in range(row.stage_choices.count())] != world.scheduler.stages:
            row.stage_choices.clear()
            row.stage_choices.addItems(world.scheduler.stages)
        row.stage_choices.setCurrentIndex(row.stage_choices.findText(row.input.text()))
        row.stage_choices.blockSignals(False)
        row.stage_choices.setEnabled(session.mode == 'edit' and not row.stale)
        row.update_help()
        set_help(row.stage_choices, 'Choose an existing scheduler stage. This fills the adjacent field draft; Apply or Enter in that field commits it. It does not create a stage or run a system.\nAvailable stages: ' + ', '.join(world.scheduler.stages))


class WorldWindow(NativeWindow):
    def __init__(self, desktop):
        super().__init__(desktop, "World")
        body = QWidget()
        self.layout = QVBoxLayout(body)
        self.identity = QLabel()
        self.identity.setWordWrap(True)
        self.layout.addWidget(self.identity)
        note = QLabel("Dimensions and reserved runtime resources are read-only. Changing seed affects future random draws; it does not regenerate the world.")
        note.setWordWrap(True)
        self.layout.addWidget(note)
        self.form = ValueForm(desktop)
        self.tabs = QTabWidget()
        self.tabs.addTab(self.form, "Settings / resources")
        self.layer_form = ValueForm(desktop)
        self.terrain_form = ValueForm(desktop)
        self.tabs.addTab(self.layer_form, "Layers")
        self.tabs.addTab(self.terrain_form, "Terrain")
        self.layout.addWidget(self.tabs, 1)
        painting = QWidget()
        painting_layout = QVBoxLayout(painting)
        painting_layout.setContentsMargins(0, 0, 0, 0)
        self.layout.addWidget(painting)
        palette = QHBoxLayout()
        self.layers = QComboBox()
        self.terrains = QComboBox()
        self.layers.setAccessibleName('Paint layer')
        self.terrains.setAccessibleName('Paint terrain')
        self.layers.activated.connect(lambda index: self.desktop.call(self.desktop.session.set_active_layer, self.layers.currentText()))
        self.terrains.activated.connect(lambda index: self.choose_terrain())
        layer_label = QLabel("Paint layer")
        layer_label.setBuddy(self.layers)
        palette.addWidget(layer_label)
        palette.addWidget(self.layers)
        terrain_label = QLabel("Terrain")
        terrain_label.setBuddy(self.terrains)
        palette.addWidget(terrain_label)
        palette.addWidget(self.terrains)
        self.overlay = QCheckBox("Layer overlay")
        self.overlay.clicked.connect(self.set_overlay)
        palette.addWidget(self.overlay)
        painting_layout.addLayout(palette)
        brush_bar = QHBoxLayout()
        self.brush_value = QLineEdit("1")
        self.brush_radius = QLineEdit("1.5")
        self.brush_mode = QComboBox()
        self.brush_mode.setAccessibleName('Brush operation')
        self.brush_mode.addItems(["set", "add", "erase"])
        self.brush_shape = QComboBox()
        self.brush_shape.setAccessibleName('Brush shape')
        self.brush_shape.addItems(["circle", "square"])
        for text, widget in (("Value (JSON)", self.brush_value), ("Radius", self.brush_radius)):
            label = QLabel(text)
            label.setBuddy(widget)
            widget.setAccessibleName('Brush ' + text)
            brush_bar.addWidget(label)
            brush_bar.addWidget(widget)
        brush_bar.addWidget(self.brush_mode)
        brush_bar.addWidget(self.brush_shape)
        self.apply_brush = QPushButton("Paint in Simulation")
        self.apply_brush.clicked.connect(self.set_brush)
        brush_bar.addWidget(self.apply_brush)
        painting_layout.addLayout(brush_bar)
        self.brush_feedback = QLabel('Brush settings update automatically. Paint in Simulation selects the Paint tool.')
        self.brush_feedback.setWordWrap(True)
        self.brush_feedback.setTextFormat(Qt.TextFormat.PlainText)
        painting_layout.addWidget(self.brush_feedback)
        definitions = QHBoxLayout()
        self.definition_buttons = []
        for kind in ("layer", "terrain"):
            button = QPushButton("Define " + kind)
            button.clicked.connect(lambda checked=False, k=kind: self.define(k))
            definitions.addWidget(button)
            self.definition_buttons.append(button)
        painting_layout.addLayout(definitions)
        self.generate_terrain = QPushButton('Generate terrain…')
        self.generate_terrain.setObjectName('generate_terrain')
        self.generate_terrain.clicked.connect(lambda: desktop.invoke_action('generate_terrain'))
        painting_layout.addWidget(self.generate_terrain)
        self.setCentralWidget(body)
        self.configure_workspace([('World properties', self.tabs), ('Painting', painting)])
        from .gui_brush import LiveBrushControls
        self.brush_editor = LiveBrushControls(desktop, value=self.brush_value, radius=self.brush_radius,
                                             shape=self.brush_shape, mode=self.brush_mode,
                                             feedback=lambda error: self.brush_feedback.setText(error or
                                                 'Brush settings update automatically. Paint in Simulation selects the Paint tool.'))
        self.refresh()

    def refresh(self):
        session = self.desktop.session
        panel = world_panel(session.world, session.viewport.settings)
        self.identity.setText(f"Project: {session.project.root if session.project else '(standalone)'}\n"
                              f"Scene: {session.scene_path or session.scene_name}\n"
                              f"Runtime: {panel.width}×{panel.height}, tick {panel.tick}, time {session.world.time}")
        specs = []
        for setting in panel.settings:
            name = setting.name
            def getter(n=name):
                settings = session.world.settings
                return settings.extra[n[6:]] if n.startswith("extra.") else getattr(settings, n)
            specs.append((f"setting.{name}", name, None, value_kind(setting.value), getter,
                          lambda value, n=name: session.set_setting(n, value), setting.readonly, ()))
        for resource in panel.resources:
            name = resource.key
            def getter(n=name):
                return next(row.value for row in world_panel(session.world, session.viewport.settings).resources if row.key == n)
            specs.append((f"resource.{name}", "Resource " + name, None, value_kind(resource.value), getter,
                          lambda value, n=name: session.execute(next(row for row in world_panel(session.world, session.viewport.settings).resources
                                                                     if row.key == n).make_command(value)), resource.readonly, ()))
        self.form.bind(specs)
        layer_specs, terrain_specs = [], []
        for layer in panel.layers:
            name = layer.name
            for attr in ("min", "max", "decay", "diffusion", "tooltip", "color"):
                value = getattr(layer, attr)
                def getter(n=name, a=attr):
                    return getattr(next(row for row in world_panel(session.world, session.viewport.settings).layers if row.name == n), a)
                setter = lambda value, n=name, a=attr: session.execute(next(row for row in world_panel(session.world, session.viewport.settings).layers
                                                                          if row.name == n).property_command(a, value))
                layer_specs.append((f"layer.{name}.{attr}", f"{name}.{attr} ({layer.dtype}, {layer.shape})", None,
                                    "json" if attr in ("min", "max", "color") else value_kind(value), getter, setter, False, ()))
            for prop in layer.props:
                layer_specs.append((f"layer.{name}.props.{prop}", f"{name}.{prop}", None, "json",
                                    lambda n=name, p=prop: session.world.layers[n].props[p],
                                    lambda value, n=name, p=prop: session.execute(next(row for row in world_panel(session.world, session.viewport.settings).layers
                                                                                     if row.name == n).property_command("props."+p, value)), False, ()))
        for terrain in panel.terrains:
            name = terrain.name
            for attr in ("id", "move_cost", "passable", "color", "props"):
                getter = lambda n=name, a=attr: getattr(session.world.terrains.get(n), a)
                setter = lambda value, n=name, a=attr: session.edit_terrain(n, **{a: value})
                terrain_specs.append((f"terrain.{name}.{attr}", f"{name}.{attr}" + (" (merges keys)" if attr == "props" else ""),
                                      None, value_kind(getattr(terrain, attr)), getter, setter, attr == "id", ()))
        self.layer_form.bind(layer_specs)
        self.terrain_form.bind(terrain_specs)
        selected_terrain = self.terrains.currentText()
        self.layers.blockSignals(True)
        self.layers.clear()
        self.layers.addItems(session.world.layers.keys())
        self.layers.setCurrentIndex(self.layers.findText(session.active_layer or ""))
        self.layers.blockSignals(False)
        self.terrains.clear()
        self.terrains.addItems([row.name for row in panel.terrains])
        self.terrains.setCurrentText(selected_terrain)
        overlay = session.viewport.settings.overlays.get(self.layers.currentText())
        self.overlay.setChecked(bool(overlay and overlay.visible))
        self.apply_brush.setEnabled(session.mode == "edit")
        for control in self.brush_editor.controls.values():
            control.setEnabled(session.mode == 'edit')
        self.generate_terrain.setEnabled(session.mode == 'edit')
        for button in self.definition_buttons:
            button.setEnabled(session.mode == "edit")
        self.refresh_brush()

    def refresh_brush(self, force=()):
        self.brush_editor.refresh(force=force)

    def choose_terrain(self):
        self.desktop.call(self.desktop.session.set_active_terrain, self.terrains.currentText())
        self.refresh_brush(force=("value", "mode"))

    def set_overlay(self, visible):
        session = self.desktop.session
        name = self.layers.currentText()
        if name:
            if session.world.layers[name].dtype.kind not in "biuf":
                self.desktop.main.statusBar().showMessage("Overlay requires a real numeric layer.")
                self.refresh()
                return
            old = session.viewport.settings.overlays.get(name)
            session.viewport.settings.overlays[name] = dc.replace(old, visible=visible) if old else Overlay(name, visible=visible)
            self.desktop.refresh()

    def set_brush(self):
        def apply():
            session = self.desktop.session
            session._require_edit("configure paint")
            self.desktop.require_valid_brush()
            self.desktop.viewport.finish_gesture()
            self.desktop.viewport.native_tool = None
            session.set_tool("paint")
        self.desktop.call(apply)

    def define(self, kind):
        sample = '{"name":"heat","dtype":"float32","default":0}' if kind == "layer" else '{"name":"land","id":0,"color":[80,120,60]}'
        text, accepted = QInputDialog.getMultiLineText(self, "Define " + kind, "Definition as JSON", sample)
        if accepted:
            def apply():
                values = parse_value("json", text)
                if kind == "layer":
                    self.desktop.session.execute(DefineLayer(**values))
                else:
                    self.desktop.session.define_terrain(**values)
            self.desktop.call(apply)



class DesktopApp:
    def __init__(self, session=None, *, settings=None, recovery_root=None):
        try:
            self._initialize(session, settings=settings, recovery_root=recovery_root)
        except BaseException:
            # A constructor that never returns cannot be shut down by its
            # caller. In particular it must not keep a global appearance lease
            # over another live desktop after a widget/setup failure.
            self._closed = True
            qt = getattr(self, 'qt', None)
            if qt is not None and hasattr(self, 'shortcuts'):
                with suppress(Exception):
                    qt.removeEventFilter(self.shortcuts)
            for cleanup in (getattr(getattr(self, 'timer', None), 'stop', None),
                            getattr(self, '_unsubscribe', None),
                            getattr(getattr(self, 'autosave', None), 'close', None),
                            getattr(getattr(self, 'controller', None), 'close', None)):
                if cleanup is not None:
                    with suppress(Exception):
                        cleanup()
            if qt is not None:
                for window in qt.topLevelWidgets():
                    if getattr(window, 'desktop', None) is self:
                        with suppress(Exception):
                            window.hide()
                            window.deleteLater()
            appearance = getattr(self, 'appearance', None)
            if appearance is not None:
                with suppress(Exception):
                    appearance.close()
            raise

    def _initialize(self, session=None, *, settings=None, recovery_root=None):
        self.qt = QApplication.instance() or QApplication([])
        self.qt.setQuitOnLastWindowClosed(False)
        self.controller = DesktopController(session)
        self.session = self.controller.session
        self.windows = {}
        self.action_catalog = ACTION_CATALOG
        self.qt_actions = {}
        self.actions = {}
        self.last_error = ""
        self.drafts = {}
        self.schema_drafts = set()
        from .source_drafts import SourceDraftStore
        self.source_drafts = SourceDraftStore()
        self.source_dialogs = {}
        self._modal_depth = 0
        self.settings = settings if settings is not None else QSettings("simworld", "desktop-v2")
        from .gui_appearance import AppearancePreferences
        self.appearance = AppearancePreferences(self.qt, self.settings)
        self.active_workspace_preset = self.settings.value('workspace/preset', 'Custom')
        from .scenes import RecentFiles
        self.recent_projects = RecentFiles(Path(self.settings.fileName()).parent / 'recent-projects.json')
        if self.session.project:
            self.recent_projects.add(self.session.project.root)
        self.main = NativeWindow(self, "Simulation")
        self.draft_store = QWidget(self.main)
        self.draft_store.hide()
        self.windows["Simulation"] = self.main
        files = self.main.menuBar().addMenu("File")
        for label, operation in (("New scene", "new"), ("Open scene…", "open"), ("Save scene", "save"),
                                 ("Save scene as…", "save_as"), ("Save All review…", "save_all"), ("Quit", "quit")):
            files.addAction(self.get_action(operation))
        for key in ('recovery', 'welcome', 'open_project', 'browser'):
            files.addAction(self.get_action(key))
        files.addSeparator()
        for key in ('new_project', 'save_project', 'save_project_as', 'project_settings'):
            files.addAction(self.get_action(key))
        paths = files.addMenu('Enter a path')
        for label, operation in (('Open scene by path…', 'open_path'), ('Open project by path…', 'open_project_path'),
                                 ('Save scene by path…', 'save_as_path')):
            paths.addAction(self.get_action(operation))
        self.window_menu = self.main.window_menu
        self.main.resize(1000, 760)
        self.body = QWidget()
        self.layout = QVBoxLayout(self.body)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.status.setMinimumWidth(0)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.layout.addWidget(self.status)
        self.source_summary = QLabel()
        self.source_summary.setWordWrap(True)
        self.source_summary.setTextFormat(Qt.TextFormat.PlainText)
        self.source_summary.hide()
        self.layout.addWidget(self.source_summary)
        self.viewport = ViewportWidget(self)
        self.viewport.setAccessibleName('Simulation viewport')
        self.viewport.setAccessibleDescription('Focus this view for tool shortcuts. Escape cancels a tool preview; Delete acts on selected entities.')
        from .gui_tools import ContextTools
        self.context_tools = ContextTools(self)
        self.layout.addWidget(self.context_tools)
        self.layout.addWidget(self.viewport, 1)
        self.main.content_scroll = scroll_content(self.body, name='simulation_content')
        self.main.setCentralWidget(self.main.content_scroll)
        bar = self.toolbar = QToolBar("Simulation and history")
        self.main.addToolBar(bar)
        for key, label, method in (("undo", "Undo", "undo"), ("redo", "Redo", "redo"),
                                   ("play", "Play", "play"), ("pause", "Pause", "pause"),
                                   ("step", "Step", "step_once"), ("stop", "Stop / Restore", "stop")):
            action = self.get_action(key)
            bar.addAction(action)
            self.actions[key] = action
        self.mode_hint = QLabel()
        self.mode_hint.setWordWrap(True)
        self.mode_hint.setMaximumWidth(340)
        self.mode_hint.setTextFormat(Qt.TextFormat.PlainText)
        bar.addWidget(self.mode_hint)
        self._unsubscribe = self.controller.subscribe(self.refresh)
        self.timer = QTimer(self.main)
        self.timer.setInterval(33)
        self.timer.timeout.connect(self.tick)
        self._last_time = monotonic()
        self._last_source_poll = self._last_time
        self._closed = False
        from .recovery import AutosaveScheduler, RecoveryStore
        recovery_root = Path(self.settings.fileName()).parent / 'recovery' if recovery_root is None else recovery_root
        self.autosave = AutosaveScheduler(self.controller, RecoveryStore(recovery_root),
                                          blocked=lambda: bool(self._modal_depth or self.viewport._gesture))
        self.shortcuts = DesktopShortcuts(self)
        self.qt.installEventFilter(self.shortcuts)
        self.appearance.changed.connect(self.appearance_changed)
        self.appearance_changed(self.appearance.current)
        self.refresh()

    def appearance_changed(self, preferences):
        """Presentation-only relayout; never rebind inputs or publish a session."""
        self.mode_hint.setMaximumWidth(self.mode_hint.fontMetrics().averageCharWidth() * 42)
        for window in self.windows.values():
            window.updateGeometry()
            window.update()
        focused = self.qt.focusWidget()
        if focused is not None:
            desktop_ref, focused_ref = weakref.ref(self), weakref.ref(focused)
            def reveal():
                # Font/layout requests settle before scrolling. A later focus
                # change or shutdown must not pull the view back to old input.
                # Qt may retain a canceled singleShot's Python callable after
                # deleting its context. Never let that callable own the whole
                # desktop or a dead input wrapper.
                desktop, target = desktop_ref(), focused_ref()
                if desktop is not None and not desktop._closed and target is not None and desktop.qt.focusWidget() is target:
                    reveal_in_scroll_areas(target)
            QTimer.singleShot(0, self.main, reveal)

    def show_preferences(self):
        if self._modal_depth or self._closed:
            return False
        from .gui_appearance import AppearanceDialog
        parent = self.qt.activeWindow()
        if parent not in self.windows.values():
            parent = self.main
        with self.modal_operation():
            self.appearance_dialog = AppearanceDialog(self, parent)
            self.appearance_dialog.exec()
        return True

    def get_action(self, identity, parent=None):
        if identity not in self.qt_actions:
            spec = next(s for s in self.action_catalog if s.id == identity)
            action = QAction(spec.label + ('\t' + spec.shortcut if spec.shortcut else ''), parent or self.main)
            action.setIconText(spec.label)
            action.setObjectName(identity)
            action.setToolTip(spec.help + (' (' + spec.shortcut + ')' if spec.shortcut else ''))
            # QAction help also serves native menu items in Shift+F1 mode.
            from html import escape
            action.setWhatsThis('<p>' + escape(action.toolTip()) + '</p>')
            action.triggered.connect(lambda checked=False, key=identity: self.invoke_action(key))
            self.qt_actions[identity] = action
        return self.qt_actions[identity]

    @property
    def current_tool(self):
        native = self.viewport.native_tool
        expected = 'select' if native == 'box' else 'paint'
        return native if native and self.session.tool == expected else self.session.tool

    def require_valid_brush(self):
        tools = getattr(self, 'context_tools', None)
        world = self.windows.get('World')
        for panel in (tools, world):
            if panel is not None:
                panel.brush_editor.require_valid()
        return True

    def invoke_action(self, identity):
        spec = next(s for s in self.action_catalog if s.id == identity)
        state = action_state(spec, self.session, busy=bool(self._modal_depth or getattr(self, '_closed', False)))
        if not state.enabled:
            self.main.statusBar().showMessage(state.reason)
            return False
        if identity.startswith('window.'):
            return self.open_window(identity.split('.', 1)[1])
        if identity.startswith('workspace.'):
            return self.apply_workspace_preset(identity.split('.', 1)[1])
        if identity.startswith('tool.'):
            self.viewport.finish_gesture()
            self.viewport._sample_feedback = None
            tool = identity.split('.', 1)[1]
            self.viewport.native_tool = tool if tool in ('eyedropper', 'rectangle', 'line', 'region', 'box') else None
            self.call(self.session.set_tool, 'select' if tool == 'box' else 'paint' if self.viewport.native_tool else tool)
            return not self.last_error
        if identity == 'fit_world':
            self.viewport.finish_gesture()
            self.session.viewport.camera.fit(self.session.world.width, self.session.world.height)
            self.viewport.update()
            return True
        if identity == 'fill_region':
            self.viewport.finish_gesture()
            self.call(self.viewport.fill_region)
            return not self.last_error
        methods = {'undo': 'undo', 'redo': 'redo', 'duplicate': 'duplicate_entities', 'delete': 'delete_entities',
                   'play': 'play', 'pause': 'pause', 'step': 'step_once', 'stop': 'stop'}
        if identity in methods:
            self.viewport.finish_gesture()
            self.call(getattr(self.session, methods[identity]))
            return not self.last_error
        ui = {'search': self.show_action_search, 'recovery': self.show_recovery, 'welcome': self.show_welcome,
              'preferences': self.show_preferences,
              'browser': self.open_project_browser, 'reset_layout': self.reset_layout,
              'create_entity': self.show_entity_creator, 'generate_terrain': self.show_terrain_generator}
        return ui[identity]() if identity in ui else self.document_action(identity)

    def show_entity_creator(self):
        if self._modal_depth or self.session.mode != 'edit':
            return False
        from .gui_entity_creator import EntityCreatorDialog
        parent = self.qt.activeWindow()
        if parent not in self.windows.values():
            parent = self.main
        with self.modal_operation():
            self.entity_creator = EntityCreatorDialog(self, parent)
            return self.entity_creator.exec() == QDialog.DialogCode.Accepted

    def show_terrain_generator(self):
        if self._modal_depth or self.session.mode != 'edit':
            return False
        from .gui_terrain_generator import TerrainGeneratorDialog
        parent = self.qt.activeWindow()
        if parent not in self.windows.values():
            parent = self.main
        with self.modal_operation():
            self.terrain_generator = TerrainGeneratorDialog(self, parent)
            return self.terrain_generator.exec() == QDialog.DialogCode.Accepted

    def show_action_search(self):
        if self._modal_depth:
            return False
        from .gui_action_search import ActionSearchDialog
        with self.modal_operation():
            self.action_search = ActionSearchDialog(self)
            self.action_search.exec()
            identity = self.action_search.action_id
        if identity:
            return self.invoke_action(identity)
        return False

    def call(self, function, *args, **kwargs):
        try:
            if (getattr(function, "__self__", None) is self.session
                    and getattr(function, "__name__", "") in ("play", "step_once") and self.session.mode == "edit"):
                if not self.resolve_drafts():
                    return None
            before = self.controller.publications
            result = self.controller.perform(function, *args, **kwargs)
            self.last_error = ""
            if before == self.controller.publications:
                self.refresh()
            return result
        except Exception as error:
            self.last_error = f"{type(error).__name__}: {error}"
            self.session.log.error(self.last_error)
            self.main.statusBar().showMessage(self.last_error)
            active = self.qt.activeWindow()
            if isinstance(active, QMainWindow) and active in self.windows.values():
                active.statusBar().showMessage(self.last_error)
            return None

    def refresh(self, topics=()):
        if self.viewport._gesture == 'translate' and (self.current_tool != 'select'
                or self.session.mode != 'edit' or tuple(self.session.selection) != self.viewport._move_entities):
            self.viewport.finish_gesture()
        if self.viewport._gesture == 'box' and (self.current_tool != 'box' or self.session.mode != self.viewport._gesture_mode):
            self.viewport.finish_gesture()
        if self.viewport._region_layer != self.session.active_layer:
            self.viewport.region_bounds = self.viewport._region_layer = None
        if self.viewport._gesture == 'shape' and (self.session.mode != 'edit'
                or self.current_tool != self.viewport._shape_tool
                or self.session.active_layer != self.viewport._shape_layer
                or self.session.brush != self.viewport._shape_brush):
            self.viewport.finish_gesture()
        if self.viewport._tool_document != self.session.document_id:
            self.viewport.finish_gesture()
            self.viewport.native_tool = None
            self.viewport._hover = None
            self.viewport._sample_feedback = None
            self.viewport.region_bounds = self.viewport._region_layer = None
            self.viewport._tool_document = self.session.document_id
        if hasattr(self, 'autosave'):
            self.autosave.notice(topics)
        recovery = self.autosave.feedback if hasattr(self, 'autosave') else 'No recovery capture yet'
        identity = document_identity(self.session)
        mode = mode_description(self.session)
        self.mode_hint.setText(mode['label'].upper() + ' — ' + mode['explanation'])
        self.mode_hint.setToolTip(mode['explanation'])
        self.status.setText(f'{identity["summary"]} · Mode: {self.session.mode}\n'
                            f'{identity["last_save"]} · {self.session.save_outcome["message"]}\n{recovery}')
        self.status.setToolTip(identity['details'] + '\n' + recovery)
        available = action_availability(self.session)
        for key, action in self.qt_actions.items():
            spec = next(s for s in self.action_catalog if s.id == key)
            state = action_state(spec, self.session, busy=bool(self._modal_depth))
            action.setEnabled(state.enabled)
            action.setStatusTip(state.reason or spec.help)
        for key, action in self.actions.items():
            action.setEnabled(available[key])
        self.viewport.update()
        self.context_tools.refresh()
        for role, window in self.windows.items():
            window.setWindowTitle(f"Simworld — {role} — {self.session.title} — {mode['label']}")
            window.mode_banner.setText(mode['label'].upper() + (' · Authoring enabled' if mode['editable'] else ' · Authoring disabled'))
            window.mode_banner.setToolTip(mode['explanation'])
            window.statusBar().showMessage(f'{identity["summary"]} · {self.session.mode} · {self.session.save_outcome["state"]}')
            window.statusBar().setToolTip(identity['details'] + '\n' + recovery)
            for key, action in window.history_actions.items():
                action.setEnabled(available[key])
            if role != "Simulation":
                window.refresh()
        self.viewport.update_preview()
        for dialog in self.schema_drafts:
            for widget in (dialog.name, dialog.category, dialog.doc, dialog.fields):
                widget.setEnabled(self.session.mode == "edit")
            dialog.refresh_state()
        for row in tuple(self.drafts.values()):
            if row.pending:
                row.refresh()
        conflicts = self.conflicting_drafts()
        for window in self.windows.values():
            window.conflict_button.setText(f'{len(conflicts)} conflicting drafts — Review')
            window.conflict_button.setVisible(bool(conflicts))
            window.conflict_button.setToolTip('\n'.join(item.key if isinstance(item, ValueRow)
                                                       else 'Type: ' + item.name.text() for item in conflicts))
        if getattr(self, 'project_browser', None) is not None:
            self.project_browser.sync_project(topics)
        self.source_drafts_changed()

    def open_window(self, role):
        # A window-manager activation request may complete asynchronously (or
        # be refused). Opening another editor always settles the canvas now.
        self.viewport.finish_gesture()
        if role not in self.windows:
            self.windows[role] = {"Entities": EntitiesWindow, "Components": ComponentsWindow,
                                  "Systems": SystemsWindow, "World": WorldWindow}[role](self)
            self.windows[role].destroyed.connect(lambda obj=None, r=role: self.windows.pop(r, None))
            self.restore_window(self.windows[role])
        window = self.windows[role]
        window.show()
        window.raise_()
        window.activateWindow()
        self.refresh()
        return window

    def save_window(self, window, *, visible=None):
        self.settings.setValue(window.role + "/geometry", window.saveGeometry())
        self.settings.setValue(window.role + "/visible", window.isVisible() if visible is None else visible)
        if hasattr(window, 'workspace_splitter'):
            self.settings.setValue(window.role + '/splitter', window.workspace_splitter.saveState())
            for name, action in window.workspace_actions.items():
                self.settings.setValue(window.role + '/panels/' + name, action.isChecked())

    def restore_window(self, window):
        geometry = self.settings.value(window.role + "/geometry")
        if geometry is not None:
            try:
                window.restoreGeometry(geometry)
            except (TypeError, ValueError):
                pass
        if hasattr(window, 'workspace_splitter'):
            state = self.settings.value(window.role + '/splitter')
            if state is not None:
                try:
                    window.workspace_splitter.restoreState(state)
                except (TypeError, ValueError):
                    pass
            for name in window.workspace_panels:
                window.set_panel_visible(name, self.settings.value(window.role + '/panels/' + name, True, type=bool))
        self.ensure_reachable(window)

    def ensure_reachable(self, window):
        frame = window.frameGeometry()
        screen = max(self.qt.screens(), key=lambda screen: (frame & screen.availableGeometry()).width() *
                     (frame & screen.availableGeometry()).height()).availableGeometry()
        window.resize(min(window.width(), screen.width()), min(window.height(), screen.height()))
        window.move(max(screen.left(), min(window.x(), screen.right()-window.frameGeometry().width()+1)),
                    max(screen.top(), min(window.y(), screen.bottom()-window.frameGeometry().height()+1)))

    def reset_layout(self):
        if self._modal_depth:
            return False
        self.viewport.finish_gesture()
        for index, role in enumerate(ROLES):
            self.settings.remove(role + "/geometry")
            self.settings.remove(role + '/splitter')
            self.settings.remove(role + '/panels')
            if role in self.windows:
                window = self.windows[role]
                if hasattr(window, 'workspace_splitter'):
                    for name in window.workspace_panels:
                        window.set_panel_visible(name, True)
                    window.workspace_splitter.setSizes([200] * window.workspace_splitter.count())
                window.resize(1000 if role == "Simulation" else 850, 700)
                screen = self.qt.primaryScreen().availableGeometry()
                window.move(screen.x()+index*24, screen.y()+index*24)
                self.ensure_reachable(window)
        return self.apply_workspace_preset('Build')

    def apply_workspace_preset(self, name):
        if self._modal_depth or self._closed:
            return False
        presets = {'Build': ('Simulation', 'Entities', 'World'),
                   'Inspect': ('Simulation', 'Entities', 'Components', 'World'),
                   'Code': ('Simulation', 'Components', 'Systems')}
        if name not in presets:
            raise ValidationError(f'Unknown workspace preset: {name}')
        self.viewport.finish_gesture()
        kept = []
        for role in ROLES:
            if role in presets[name]:
                self.open_window(role)
            elif role in self.windows:
                if self.role_drafts(role):
                    self.windows[role].show()
                    kept.append(role)
                else:
                    self.windows[role].hide()
            if role in self.windows:
                self.save_window(self.windows[role])
            else:
                self.settings.setValue(role + '/visible', False)
        self.active_workspace_preset = name
        self.settings.setValue('workspace/preset', name)
        self.settings.sync()
        self.main.statusBar().showMessage(name + ' workspace' + ('; kept draft windows visible: ' + ', '.join(kept) if kept else ''))
        return True

    def show_source(self, obj):
        from .source_ownership import SourceLocation, source_location
        location = obj if isinstance(obj, SourceLocation) else source_location(self.session, obj)
        try:
            path = location.path
            if path is None:
                raise ValueError(location.reason or 'Source location is unavailable.')
            text = path.read_text(encoding="utf-8")
            dialog = QDialog(self.main)
            dialog.setWindowTitle(f"Read-only source — {path}")
            dialog.resize(850, 650)
            layout = QVBoxLayout(dialog)
            description = QLabel(location.describe())
            description.setWordWrap(True)
            description.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(description)
            source = QPlainTextEdit(text)
            source.setReadOnly(True)
            dialog.source_text = source
            dialog.source_location = location
            layout.addWidget(source)
            if location.plugin:
                button = QPushButton('Open owning plugin in Systems')
                def open_owner():
                    window = self.open_window('Systems')
                    window.plugins.setCurrentText(location.plugin)
                    window.refresh_diagnostics()
                button.clicked.connect(open_owner)
                dialog.owner_button = button
                layout.addWidget(button)
            dialog.show()
            self._source_dialog = dialog
        except (OSError, TypeError, ValueError) as error:
            self.main.statusBar().showMessage(f"Source unavailable: {error}")

    def conflicting_drafts(self):
        return ([row for row in self.drafts.values() if row.pending and row.stale]
                + [dialog for dialog in self.schema_drafts if dialog.pending and dialog.conflict_reason()])

    def review_conflicts(self):
        conflicts = self.conflicting_drafts()
        if not conflicts:
            return
        dialog = QDialog(self.main)
        dialog.setWindowTitle('Conflicting drafts — retained text')
        dialog.resize(780, 480)
        layout = QVBoxLayout(dialog)
        note = QLabel('These drafts target replaced data. Their text is retained. Keep them for reference, '
                      'or discard the listed conflicts and reopen current fields/types. No draft is applied here.')
        note.setWordWrap(True)
        layout.addWidget(note)
        text = QPlainTextEdit()
        text.setReadOnly(True)
        text.setPlainText('\n\n'.join((item.key + '\n' + item.input.text()) if isinstance(item, ValueRow)
                                     else 'Type: ' + item.name.text() + '\n' + repr(item.raw_snapshot())
                                     for item in conflicts))
        layout.addWidget(text)
        buttons = QHBoxLayout()
        keep, discard = QPushButton('Keep drafts'), QPushButton('Discard listed conflicts')
        keep.clicked.connect(dialog.reject)
        def discard_listed():
            for item in conflicts:
                if item.pending:
                    item.discard()
            dialog.accept()
        discard.clicked.connect(discard_listed)
        buttons.addWidget(keep)
        buttons.addWidget(discard)
        layout.addLayout(buttons)
        dialog.text, dialog.keep_button, dialog.discard_button = text, keep, discard
        self._conflict_dialog = dialog
        dialog.show()

    def tick(self):
        now = monotonic()
        seconds, self._last_time = now - self._last_time, now
        if now - self._last_source_poll >= 1:
            self._last_source_poll = now
            self.source_drafts_changed()
        if not self._modal_depth and not self.controller._busy and not self.controller._publishing:
            self.controller.advance(seconds)
            self.autosave.poll()

    def open_source_draft(self, plugin):
        """Open only an explicitly selected owned file; no model/history action."""
        try:
            name = (plugin if plugin.startswith('plugin:') else 'plugin:' + plugin) if isinstance(plugin, str) else None
            draft = next((item for item in self.source_drafts.values()
                          if item.document_id == self.session.document_id and item.plugin == name), None)
            if draft is None or name in self.session.world.modules:
                draft = self.source_drafts.open(self.session, plugin)
            return self.show_source_buffer(draft)
        except ValidationError as error:
            self.last_error = str(error)
            self.main.statusBar().showMessage(str(error))
            return None

    def show_source_buffer(self, draft):
        """Show an explicitly opened, document-bound source buffer."""
        if draft.key not in self.source_dialogs:
            from .gui_source_editor import SourceDraftDialog
            self.source_dialogs[draft.key] = SourceDraftDialog(self, draft, self.main)
        dialog = self.source_dialogs[draft.key]
        dialog.refresh_state()
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self.source_drafts_changed()
        return dialog

    def activate_plugin(self, plugin, *, path=None, draft=None):
        """Review a saved version, then activate exactly those trusted bytes."""
        from hashlib import sha256
        from .source_activation import prepare_plugin_activation
        from .gui_source_activation import SourceActivationDialog
        self.activation_message = ''
        self.last_error = ''
        try:
            if self._modal_depth or self.controller._busy or self.controller._publishing:
                raise ValidationError('Finish the current dialog or operation before activating Python.')
            plan = prepare_plugin_activation(self.session, plugin, path=path)
            if draft is None:
                draft = next((item for item in self.source_drafts.values()
                              if item.document_id == plan.document_id and item.plugin == plan.plugin
                              and item.path == plan.path), None)
            if draft is not None and (draft.document_id != plan.document_id or draft.path != plan.path
                                      or draft.plugin != plan.plugin):
                raise ValidationError('This source buffer belongs to a different document or plugin file.')
            with self.modal_operation():
                self.activation_dialog = SourceActivationDialog(self, plan, draft, self.main)
                self.activation_dialog.exec()
            choice = self.activation_dialog.choice
            if choice == 'cancel':
                return False
            plan.validate_current(self.session)
            if choice == 'save':
                reviewed_text = self.activation_dialog.draft_text
                reviewed_world = self.session.world
                reviewed_module = reviewed_world.modules.get(plan.plugin)
                if draft is None or draft.text != reviewed_text:
                    raise ValidationError('The source buffer changed after review. Review the new text before activation.')
                editor = self.show_source_buffer(draft)
                if not editor.save():
                    return False
                if draft.pending or draft.text != reviewed_text:
                    raise ValidationError('New source text remains unsaved. Review it before activating Python.')
                # The explicit Save changes the reviewed disk baseline. Rebind
                # only after checking the original document/project and exact
                # text that the activation dialog displayed.
                if self.session.document_id != plan.document_id or (
                        (self.session.project.root if self.session.project else None) != plan.project_root
                        or self.session.world is not reviewed_world
                        or self.session.world.modules.get(plan.plugin) is not reviewed_module):
                    raise ValidationError('The document changed during source Save. Review activation again.')
                plan.validate_binding(self.session)
                saved = prepare_plugin_activation(self.session, plan.plugin, path=plan.path)
                if saved.disk_digest != sha256(reviewed_text.encode('utf-8')).hexdigest():
                    raise ValidationError('The saved file differs from the reviewed buffer. Review that version before activation.')
                plan = saved
            elif choice != 'disk':
                raise ValidationError('Choose an explicit source activation action.')
            before_classes = {name: info.cls for name, info in COMPONENTS.items()}
            before_systems = set(self.session.world._systems)
            result = self.call(self.session.activate_plugin, plan)
            if result is None:
                entries = self.session.log.entries(source=plan.plugin)
                message = entries[-1].message if entries else 'Plugin activation failed; inspect Systems diagnostics.'
                raise ValidationError(message)
            classes_changed = before_classes != {name: info.cls for name, info in COMPONENTS.items()}
            removed_systems = before_systems - self.session.world._systems.keys()
            self.activation_message = (f'Activated {plan.plugin} from reviewed disk SHA-256 {plan.disk_digest}. '
                                       + ('Component definitions changed; incompatible scene Undo history was cleared.'
                                          if classes_changed else
                                          'System registrations were removed; incompatible scene Undo history was cleared.'
                                          if removed_systems else 'Existing scene Undo history was retained.'))
            self.last_error = ''
            self.main.statusBar().showMessage(self.activation_message)
            self.source_drafts_changed()
            for source in self.source_dialogs.values():
                if source.draft.document_id == plan.document_id and source.draft.path == plan.path:
                    source.message_label.setText(self.activation_message)
                    source.message_label.show()
                    source.action_error.hide()
            return True
        except (OSError, ValueError, ValidationError) as error:
            self.last_error = str(error)
            self.activation_message = 'Activation failed. Saved source and retained text may differ from applied code. ' + str(error)
            self.main.statusBar().showMessage(self.activation_message)
            self.source_drafts_changed()
            return False

    def source_drafts_changed(self):
        drafts = tuple(self.source_drafts.values())
        pending = sum(draft.pending for draft in drafts)
        summary = f'{len(drafts)} Python buffers · {pending} unsaved. Scene Save does not save Python buffers.'
        self.source_summary.setText(summary)
        self.source_summary.setVisible(bool(drafts))
        for draft in drafts:
            dialog = self.source_dialogs.get(draft.key)
            if dialog is not None:
                dialog.refresh_state()
        for window in self.windows.values():
            window.source_drafts_button.setText(f'Python buffers ({len(drafts)}; {pending} unsaved)')
            window.source_drafts_button.setVisible(bool(drafts))
            window.source_drafts_button.setToolTip(summary)

    def show_source_drafts(self):
        for dialog in self.source_dialogs.values():
            dialog.refresh_state()
            dialog.show()
            dialog.raise_()
            dialog.activateWindow()

    def discard_source_draft(self, draft):
        self.source_drafts.discard(draft.key)
        dialog = self.source_dialogs.pop(draft.key, None)
        if dialog is not None:
            dialog.hide()
            dialog.deleteLater()
        self.source_drafts_changed()

    def ask_source_quit(self, drafts):
        box = QMessageBox(self.main)
        box.setWindowTitle('Unsaved Python buffers')
        box.setText('Python buffers are separate from scene data.\n\n' + '\n'.join(str(draft.path) for draft in drafts))
        save = box.addButton('Save source files', QMessageBox.ButtonRole.AcceptRole)
        keep = box.addButton('Keep open', QMessageBox.ButtonRole.ActionRole)
        discard = box.addButton('Discard buffers and quit', QMessageBox.ButtonRole.DestructiveRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        return ('save' if box.clickedButton() is save else 'keep' if box.clickedButton() is keep
                else 'discard' if box.clickedButton() is discard else 'cancel')

    def save_source_drafts(self, drafts):
        """Explicit file saves are independent; a failed member aborts Quit."""
        from .gui_source_editor import SourceDraftDialog
        for draft in drafts:
            if draft.key not in self.source_dialogs:
                self.source_dialogs[draft.key] = SourceDraftDialog(self, draft, self.main)
            dialog = self.source_dialogs[draft.key]
            dialog.show()
            dialog.raise_()
            if not dialog.save():
                return False
            if draft.pending:
                dialog.show_error('The buffer changed during Save. Review and save the remaining text before quitting.')
                return False
        return True

    def track_draft(self, row):
        if row.pending:
            self.drafts[row.key] = row
        elif self.drafts.get(row.key) is row:
            self.drafts.pop(row.key, None)
        row.discard_button.setVisible(row.pending)

    def pending_drafts(self):
        return [row for row in self.drafts.values() if row.pending] + [dialog for dialog in self.schema_drafts if dialog.pending]

    @contextmanager
    def modal_operation(self):
        running = self.timer.isActive()
        self.timer.stop()
        self.viewport.finish_gesture()
        self._modal_depth += 1
        try:
            yield
        finally:
            self._modal_depth -= 1
            self._last_time = monotonic()
            if not self._closed:
                self.refresh()
                if self.last_error:
                    self.main.statusBar().showMessage(self.last_error)
            if running and not self._closed:
                self.timer.start()

    def ask_drafts(self, drafts):
        names = [item.key if isinstance(item, ValueRow) else "Schema: " + (item.name.text() or "(unnamed)") for item in drafts]
        box = QMessageBox(self.main)
        box.setWindowTitle("Review pending desktop drafts")
        box.setText("Apply or discard these drafts before continuing?\n\n" + "\n".join(names))
        box.setStandardButtons(QMessageBox.StandardButton.Apply | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(QMessageBox.StandardButton.Cancel)
        return {QMessageBox.StandardButton.Apply: "apply", QMessageBox.StandardButton.Discard: "discard"}.get(box.exec(), "cancel")

    def apply_drafts(self, drafts):
        prepared = []
        def apply():
            if self.session.mode != "edit":
                raise ValidationError("Stop / Restore preview before applying drafts.")
            for item in drafts:
                prepared.append((item, item.prepared_value() if isinstance(item, ValueRow) else item.prepared_schema()))
            names = {value.name for item, value in prepared if isinstance(item, SchemaDraftDialog)}
            if any(isinstance(item, ValueRow) and item.key.startswith("entity.") and ".".join(item.key.split(".")[2:-1]) in names for item, value in prepared):
                raise ValidationError("Apply the type definition and its instance edits separately; their bindings may change.")
            with self.session.transaction("Apply desktop drafts"):
                for item, value in prepared:
                    if isinstance(item, ValueRow):
                        item.setter(value)
                    else:
                        item.review_plan.validate_current(self.session)
                        self.session.define_schema(value)
        self.call(apply)
        if self.last_error:
            return False
        for item, value in prepared:
            if isinstance(item, ValueRow):
                item.base = deepcopy(item.getter())
                item.identity = self.controller.binding_identity(item.key)
                item.input.setText(value_text(item.kind, item.base))
                self.track_draft(item)
            else:
                item._resolved = True
                self.schema_drafts.discard(item)
                item.accept()
        self.refresh()
        return True

    def resolve_drafts(self, drafts=None):
        if self._modal_depth:
            return False
        drafts = self.pending_drafts() if drafts is None else [item for item in drafts if item.pending]
        if not drafts:
            return True
        with self.modal_operation():
            choice = self.ask_drafts(drafts)
            if choice == "cancel":
                return False
            if choice == "apply":
                return self.apply_drafts(drafts)
            for item in drafts:
                item.discard()
            return True

    def role_drafts(self, role):
        prefix = {"Entities": ("entity.",), "Systems": ("system.", "module."),
                  "World": ("setting.", "resource.", "layer.", "terrain."), "Components": ()}[role]
        return [item for item in self.pending_drafts()
                  if (isinstance(item, SchemaDraftDialog) and role == "Components")
                  or (isinstance(item, ValueRow) and item.key.startswith(prefix))]

    def close_editor(self, role):
        if self._modal_depth:
            return False
        return self.resolve_drafts(self.role_drafts(role))

    def choose_scene(self, save=False):
        folder = (self.session.scene_path.parent if self.session.scene_path else
                  self.session.project.scenes_dir if self.session.project else Path.cwd())
        if save:
            path = QFileDialog.getSaveFileName(self.main, "Save authored scene as", str(self.session.scene_path or folder / 'untitled.scene.json'),
                                               "Scene (*.scene.json *.scene.json.gz);;JSON world (*.json *.json.gz)")[0]
            return self.scene_save_path(path)
        return QFileDialog.getOpenFileName(self.main, "Open scene or world", str(folder),
                                           "Scene/world (*.json *.json.gz);;All files (*)")[0]

    def choose_project(self):
        return QFileDialog.getExistingDirectory(self.main, 'Open project folder containing project.json',
                                                str(self.session.project.root if self.session.project else Path.cwd()))

    @staticmethod
    def scene_save_path(path):
        path = str(path).strip()
        path = str(Path(path).expanduser()) if path else ''
        return path + '.scene.json' if path and not path.endswith(('.json', '.json.gz')) else path

    def choose_scene_path(self, save=False):
        text, accepted = QInputDialog.getText(self.main, 'Save scene by path' if save else 'Open scene by path',
                                              'Scene file path:', text=str(self.session.scene_path or ''))
        if not accepted or not text.strip():
            return ''
        path = str(Path(text.strip()).expanduser())
        return self.scene_save_path(path) if save else path

    def choose_project_path(self):
        text, accepted = QInputDialog.getText(self.main, 'Open project by path', 'Project folder containing project.json:')
        return str(Path(text.strip()).expanduser()) if accepted and text.strip() else ''

    def choose_new_world(self):
        from .gui_workspace import NewWorldDialog
        dialog = NewWorldDialog(self.main, width=self.session.world.width, height=self.session.world.height,
                                seed=self.session.world.settings.seed)
        return dialog.specification() if dialog.exec() == QDialog.DialogCode.Accepted else None

    def ask_unsaved(self):
        choice = QMessageBox.question(self.main, "Unsaved authored scene", "Save the authored scene before continuing?",
                                      QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
                                      QMessageBox.StandardButton.Cancel)
        return {QMessageBox.StandardButton.Save: "save", QMessageBox.StandardButton.Discard: "discard"}.get(choice, "cancel")

    def choose_project_destination(self, *, new=False):
        from .gui_project_save import ProjectDestinationDialog
        self.project_destination_dialog = ProjectDestinationDialog(self, new=new)
        if self.project_destination_dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return self.project_destination_dialog.specification()

    def confirm_project_source_copy(self):
        pending = [draft for draft in self.source_drafts.values()
                   if draft.pending and draft.document_id == self.session.document_id]
        if not pending:
            return True
        answer = QMessageBox.question(self.main, 'Unsaved Python source',
            'The project copy uses saved Python files. These unsaved buffers stay retained for the original project:\n' +
            '\n'.join(str(draft.path) for draft in pending) +
            '\n\nContinue with saved files? Cancel to save source first.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        return answer == QMessageBox.StandardButton.Yes

    def project_action(self, operation, path=None, *, from_welcome=False):
        internal = (from_welcome and operation == 'new_project' and self._modal_depth == 1
                    and self.qt.activeModalWidget() is getattr(self, 'welcome_dialog', None))
        if self._closed or (self._modal_depth and not internal):
            return False
        self.last_error = ''
        if self.session.mode != 'edit':
            self.main.statusBar().showMessage('Stop / Restore to Edit before saving projects.')
            return False
        with self.modal_operation():
            if operation == 'project_settings':
                if self.session.project is None:
                    return False
                from .gui_project_save import ProjectSettingsDialog
                self.project_settings_dialog = ProjectSettingsDialog(self)
                return self.project_settings_dialog.exec() == QDialog.DialogCode.Accepted
            if operation == 'save_project' and self.session.project is None:
                operation = 'save_project_as'
            specification = None
            if operation in ('new_project', 'save_project_as'):
                specification = ({'folder': path, 'name': Path(path).name} if path is not None
                                 else self.choose_project_destination(new=operation == 'new_project'))
                if specification is None:
                    return False
                from .project_save import validate_destination
                self.call(validate_destination, specification['folder'],
                          self.session.project if operation == 'save_project_as' else None)
                if self.last_error:
                    return False
            world_specification = None
            if operation == 'new_project':
                world_specification = self.choose_new_world()
                if world_specification is None:
                    return False
            if operation == 'save_project_as' and not self.confirm_project_source_copy():
                return False
            drafts = self.pending_drafts()
            old_save_path = None
            if operation == 'new_project' and (self.session.dirty or drafts):
                choice = self.ask_unsaved()
                if choice == 'cancel':
                    return False
                if choice == 'save':
                    old_save_path = self.session.scene_path or self.choose_scene(save=True)
                    if not old_save_path:
                        return False
            choice = self.ask_drafts(drafts) if drafts else 'discard'
            if choice == 'cancel' or (choice == 'apply' and not self.apply_drafts(drafts)):
                return False
            # Keep discarded field text until the destination operation succeeds.
            if old_save_path:
                self.call(self.session.save_scene, old_save_path)
                if self.last_error:
                    return False
            if operation == 'new_project':
                self.call(self.session.create_project, **specification, **world_specification)
            elif operation == 'save_project_as':
                self.call(self.session.save_project_as, **specification)
            else:
                self.call(self.session.save_project, path)
            if self.last_error:
                return False
            if choice == 'discard':
                for draft in drafts:
                    draft.discard()
            self.recent_projects.add(self.session.project.root)
            self.refresh(('scene',))
            return True

    def document_action(self, operation, path=None, *, _from_recovery=False, _from_welcome=False):
        """One decision boundary for Save, replacement and application exit.

        Native main close and File Quit both use this path. Auxiliary windows
        resolve local drafts through close_editor and never replace the document.
        """
        if operation in ('new_project', 'save_project', 'save_project_as', 'project_settings'):
            return self.project_action(operation, path, from_welcome=_from_welcome)
        if operation not in ("save", "save_as", "save_all", "new", "open", "quit", "restore", 'new_world', 'example', 'open_project',
                              'open_path', 'open_project_path', 'save_as_path'):
            raise ValidationError(f"Unknown document action: {operation!r}")
        internal_restore = (_from_recovery and operation == 'restore' and self._modal_depth == 1
                            and self.qt.activeModalWidget() is getattr(self, 'recovery_dialog', None))
        internal_welcome = (_from_welcome and operation in ('new_world', 'example', 'open_project') and self._modal_depth == 1
                            and self.qt.activeModalWidget() is getattr(self, 'welcome_dialog', None))
        if self._modal_depth and not (internal_restore or internal_welcome):
            return False
        self.last_error = ''
        with self.modal_operation():
            source_discard = []
            if operation == 'quit':
                pending_source = [draft for draft in self.source_drafts.values() if draft.pending]
                reviewed_source = {draft.key: draft.text for draft in pending_source}
                source_choice = self.ask_source_quit(pending_source) if pending_source else None
                if source_choice in ('keep', 'cancel'):
                    if source_choice == 'keep':
                        self.show_source_drafts()
                    return False
                if source_choice == 'save' and not self.save_source_drafts(pending_source):
                    return False
                source_discard = [(draft, reviewed_source[draft.key]) for draft in pending_source] if source_choice == 'discard' else []
            if operation in ('open_path', 'open_project_path', 'save_as_path'):
                path = path or (self.choose_project_path() if operation == 'open_project_path'
                                else self.choose_scene_path(save=operation == 'save_as_path'))
                if not path:
                    return False
                operation = {'open_path': 'open', 'open_project_path': 'open_project', 'save_as_path': 'save_as'}[operation]
            drafts = self.pending_drafts()
            save_path = None
            if operation == "open":
                path = path or self.choose_scene()
                if not path:
                    return False
            if operation == 'open_project':
                path = path or self.choose_project()
                if not path:
                    return False
            if operation in ("save", "save_as", "save_all"):
                if self.session.mode != "edit":
                    self.main.statusBar().showMessage("Stop / Restore to Edit before saving the authored scene.")
                    return False
                save_path = path or (self.session.scene_path if operation != "save_as" else None) or self.choose_scene(save=True)
                if not save_path:
                    self.session.report_save("canceled", "Save canceled.")
                    return False
            elif self.session.dirty or drafts:
                choice = self.ask_unsaved()
                if choice == "cancel":
                    return False
                if choice == "save":
                    if self.session.mode != "edit":
                        self.main.statusBar().showMessage("Stop / Restore to Edit before saving.")
                        return False
                    save_path = self.session.scene_path or self.choose_scene(save=True)
                    if not save_path:
                        self.session.report_save("canceled", "Save canceled.")
                        return False
            draft_choice = self.ask_drafts(drafts) if drafts else "discard"
            if draft_choice == "cancel":
                if save_path:
                    self.session.report_save("canceled", "Save canceled; drafts retained.")
                return False
            prepared = None
            if operation == 'open':
                from .documents import prepare_scene
                prepared = self.call(prepare_scene, self.session, path)
                if self.last_error:
                    return False
            elif operation in ('open_project', 'new', 'new_world', 'example'):
                from .documents import prepare_project, prepare_new_world
                specification = self.choose_new_world() if operation in ('new', 'new_world') else {'example': True}
                if specification is None:
                    return False
                prepared = (self.call(prepare_project, self.session, path) if operation == 'open_project'
                            else self.call(prepare_new_world, self.session,
                                           project=self.session.project if operation == 'new' else None, **specification))
                if self.last_error:
                    return False
            if operation == 'restore':
                from .recovery import prepare_recovery
                identity, expected = path if isinstance(path, tuple) else (path, None)
                capture = self.call(self.autosave.store.current, identity)
                if self.last_error or capture is None:
                    return False
                if expected and capture.manifest['bundle_id'] != expected:
                    self.last_error = 'Recovery changed; refresh before restoring it.'
                    return False
                prerequisites = capture.manifest.get('plugin_prerequisites', [])
                if prerequisites:
                    choice = QMessageBox.question(self.recovery_dialog if internal_restore else self.main,
                        'Restore Python prerequisites', 'Restore will execute these trusted Python files:\n' +
                        '\n'.join(item['path'] for item in prerequisites),
                        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                        QMessageBox.StandardButton.Cancel)
                    if choice != QMessageBox.StandardButton.Yes:
                        return False
                prepared = self.call(prepare_recovery, capture, self.session, allow_plugins=bool(prerequisites))
                if self.last_error:
                    return False
            if draft_choice == "apply" and not self.apply_drafts(drafts):
                return False
            if draft_choice == "discard":
                for item in drafts:
                    item.discard()
            if save_path:
                self.session.report_save("saving", "Saving scene…", save_path)
                self.refresh()
                self.status.repaint()
                self.call(self.session.save_scene, save_path)
                if self.last_error:
                    return False
                opening_saved = (prepared is not None and operation in ('open', 'open_project')
                                 and prepared.path == self.session.scene_path)
                if (prepared is not None and operation in ('open', 'open_project')
                        and prepared.project is not None and self.session.project is not None
                        and prepared.project.root == self.session.project.root
                        and self.session.scene_path.is_relative_to(self.session.project.root)):
                    # Shared project schemas/main-scene metadata also changed.
                    opening_saved = True
                if opening_saved:
                    # Save changed the selected input. Read it again so Open
                    # restores the newly written data and normal runtime caches.
                    # Python setup may run again in this overlapping workflow;
                    # arbitrary external plugin side effects are not reversible.
                    from .documents import prepare_scene, prepare_project
                    prepared = (self.call(prepare_scene, self.session, path) if operation == 'open'
                                else self.call(prepare_project, self.session, path))
                    if self.last_error:
                        return False
                if (operation == 'new' and self.session.project is not None
                        and prepared.project is not None and prepared.project.root == self.session.project.root):
                    # New project scenes inherit the schemas just saved by this
                    # workflow. Keep the already accepted wizard specification.
                    from .documents import prepare_new_world
                    prepared = self.call(prepare_new_world, self.session, project=self.session.project, **specification)
                    if self.last_error:
                        return False
            if operation in ("save", "save_as", "save_all"):
                return True
            if operation == "new":
                self.call(prepared.adopt, self.session)
            elif operation == "open":
                self.call(prepared.adopt, self.session)
                if not self.last_error:
                    self.session.recent.add(prepared.path)
            elif operation == "quit":
                approved = {draft.key: (draft, text) for draft, text in source_discard}
                for draft in self.source_drafts.values():
                    if draft.pending and approved.get(draft.key) != (draft, draft.text):
                        self.last_error = 'Python buffers changed during Quit. Review them again before closing.'
                        self.show_source_drafts()
                        return False
                for draft, text in source_discard:
                    self.discard_source_draft(draft)
                self.shutdown()
                self.qt.quit()
                return True
            elif operation == 'restore':
                self.call(prepared.adopt, self.session, recovered=True)
            elif prepared is not None:
                self.call(prepared.adopt, self.session)
                if not self.last_error and self.session.project:
                    self.recent_projects.add(self.session.project.root)
                if not self.last_error and prepared.path is not None:
                    self.session.recent.add(prepared.path)
            return not self.last_error

    def request_quit(self):
        return self.document_action("quit")

    def open_project_browser(self):
        if self._modal_depth or self._closed:
            return False
        from .gui_project_browser import ProjectBrowser
        if getattr(self, 'project_browser', None) is None:
            self.project_browser = ProjectBrowser(self)
        self.project_browser.refresh()
        self.project_browser.show()
        self.project_browser.raise_()
        self.project_browser.activateWindow()
        return self.project_browser

    def show_recovery(self):
        if self._modal_depth or self._closed:
            return False
        from .gui_recovery import RecoveryDialog
        with self.modal_operation():
            self.recovery_dialog = RecoveryDialog(self)
            self.recovery_dialog.exec()
        return True

    def startup(self):
        try:
            recoveries = self.autosave.store.discover()
        except Exception as error:
            self.session.log.warning(f'Recovery catalog unavailable: {error}')
            recoveries = True
        if recoveries:
            self.show_recovery()
        if (not self.session.dirty and self.session.scene_path is None and self.session.project is None
                and self.session.scene_name == 'untitled' and not self.session.world.entities()):
            self.show_welcome()

    def show_welcome(self):
        if self._modal_depth or self._closed:
            return False
        from .gui_workspace import WelcomeDialog
        with self.modal_operation():
            self.welcome_dialog = WelcomeDialog(self)
            self.welcome_dialog.exec()
        return True

    def shutdown(self):
        if self._closed:
            return
        self._closed = True
        self.qt.removeEventFilter(self.shortcuts)
        self.timer.stop()
        self._unsubscribe()
        self.autosave.close()
        self.controller.close()
        if getattr(self, 'project_browser', None) is not None:
            self.project_browser.hide()
        for dialog in self.source_dialogs.values():
            dialog.hide()
        windows = tuple(self.windows.values())
        for window in windows:
            self.save_window(window)
            window.hide()
        self.appearance.close()
        self.settings.sync()
        # Auxiliary windows are parentless and intentionally survive an ordinary
        # close/reopen. Final shutdown must dispose their Qt trees as well as
        # stop callbacks: hiding alone retains every dialog, row and signal
        # closure across later DesktopApp instances in the same QApplication.
        # Defer destruction so a main-window closeEvent can finish safely.
        for window in windows:
            window.deleteLater()

    def run(self, *, restore_layout=True):
        if restore_layout:
            self.restore_window(self.main)
            self.main.show()
            for role in ROLES[1:]:
                if self.settings.value(role + "/visible", False, type=bool):
                    self.open_window(role)
        else:
            # Bypass saved placement for this launch; preserve preferences and
            # recovery captures. Ordinary shutdown records the new main size.
            self.main.resize(1000, 760)
            self.ensure_reachable(self.main)
            self.main.showNormal()
            self.main.raise_()
            self.main.activateWindow()
        self._last_time = monotonic()
        self.timer.start()
        QTimer.singleShot(0, self.startup)
        try:
            return self.qt.exec()
        finally:
            self.shutdown()
