"""Optional Qt Widgets frontend. All native windows share one controller."""
from __future__ import annotations

from time import monotonic
import numpy as np
from copy import deepcopy
import json
import dataclasses as dc
import inspect
from pathlib import Path
from contextlib import contextmanager

from PySide6.QtCore import Qt, QTimer, Signal, QSettings, QObject, QEvent, QRectF, QPointF
from PySide6.QtGui import QAction, QImage, QPainter, QColor, QPen
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                              QLabel, QToolBar, QMessageBox, QLineEdit, QTreeWidget,
                              QTreeWidgetItem, QAbstractItemView, QSplitter)
from PySide6.QtWidgets import QPushButton, QHBoxLayout, QInputDialog
from PySide6.QtWidgets import QScrollArea, QComboBox
from PySide6.QtWidgets import QPlainTextEdit, QDialog
from PySide6.QtWidgets import QTableWidget, QTableWidgetItem, QFormLayout
from PySide6.QtWidgets import QTabWidget, QCheckBox
from PySide6.QtWidgets import QFileDialog, QSizePolicy

from .desktop import DesktopController
from .desktop_model import action_availability, value_text, parse_value, schema_preflight, value_kind, document_identity, mode_description
from .gui_model import hierarchy_rows
from .inspector import inspect_entity, world_panel
from ..registry import COMPONENTS
from ..errors import SimWorldError
from .schema import ComponentSchema, FieldSchema, FIELD_TYPES
from .commands_world import DefineLayer, Brush
from .viewport import Overlay
from .errors import ValidationError
from .editor_actions import ACTION_CATALOG, action_state

ROLES = ("Simulation", "Entities", "Components", "Systems", "World")


class DesktopShortcuts(QObject):
    def __init__(self, desktop):
        super().__init__(desktop.main)
        self.desktop = desktop

    def eventFilter(self, watched, event):
        app = self.desktop
        if event.type() != QEvent.Type.KeyPress or app._modal_depth or app._closed:
            return False
        focus = app.qt.focusWidget()
        if focus is None or focus.window() not in app.windows.values():
            return False
        key, modifiers = event.key(), event.modifiers()
        control = bool(modifiers & Qt.KeyboardModifier.ControlModifier)
        shift = bool(modifiers & Qt.KeyboardModifier.ShiftModifier)
        text = isinstance(focus, (QLineEdit, QPlainTextEdit)) or (isinstance(focus, QComboBox) and focus.isEditable())
        if control and shift and key == Qt.Key.Key_P:
            app.invoke_action('search')
        elif control and key in (Qt.Key.Key_S, Qt.Key.Key_N, Qt.Key.Key_O):
            app.invoke_action({Qt.Key.Key_S: "save_as" if shift else "save", Qt.Key.Key_N: "new", Qt.Key.Key_O: "open"}[key])
        elif not text and control and key in (Qt.Key.Key_Z, Qt.Key.Key_Y, Qt.Key.Key_D):
            app.invoke_action({Qt.Key.Key_Z: 'redo' if shift else 'undo', Qt.Key.Key_Y: 'redo', Qt.Key.Key_D: 'duplicate'}[key])
        elif not text and key == Qt.Key.Key_Delete:
            app.invoke_action('delete')
        elif not text and key in (Qt.Key.Key_F5, Qt.Key.Key_F10):
            app.invoke_action('step' if key == Qt.Key.Key_F10 else 'stop' if shift else 'pause' if app.session.mode == 'play' else 'play')
        else:
            return False
        event.accept()
        return True


class ValueRow(QWidget):
    """An explicit Enter/Apply commit; refresh never overwrites typed text."""
    def __init__(self, desktop, key, label, kind, getter, setter, readonly=False, choices=()):
        super().__init__()
        self.desktop, self.key, self.kind = desktop, key, kind
        self.getter, self.setter, self.readonly = getter, setter, readonly
        self.choices = deepcopy(choices)
        self.base = deepcopy(getter())
        self.identity = desktop.controller.binding_identity(key)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        layout = QHBoxLayout()
        outer.addLayout(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(label)
        layout.addWidget(self.label)
        self.input = QLineEdit()
        self.input.setObjectName(key)
        self.input.setText(value_text(kind, self.base))
        self.input.returnPressed.connect(self.commit)
        self.input.setReadOnly(readonly)
        if choices:
            self.input.setToolTip("Choices: " + str(choices))
        layout.addWidget(self.input, 1)
        self.apply = QPushButton("Apply")
        self.apply.clicked.connect(self.commit)
        self.apply.setVisible(not readonly)
        layout.addWidget(self.apply)
        self.discard_button = QPushButton("Discard")
        self.discard_button.clicked.connect(self.discard)
        layout.addWidget(self.discard_button)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet("color: #b42a24")
        self.error.hide()
        outer.addWidget(self.error)
        self.input.textChanged.connect(lambda text: desktop.track_draft(self))
        self.refresh()

    @property
    def pending(self):
        return not self.readonly and self.input.text() != value_text(self.kind, self.base)

    def refresh(self):
        if not self.pending:
            try:
                self.base = deepcopy(self.getter())
                self.identity = self.desktop.controller.binding_identity(self.key)
                self.input.setText(value_text(self.kind, self.base))
            except Exception:
                self.apply.setEnabled(False)
                self.input.setReadOnly(True)
                return
        conflict = self.stale
        self.apply.setText("Conflict" if conflict else "Apply")
        self.apply.setToolTip("Target or base value changed. Discard this draft and reload current data." if conflict else "Commit this value")
        self.apply.setEnabled(not self.readonly and not conflict and self.desktop.session.mode == "edit")
        self.input.setReadOnly(self.readonly or self.desktop.session.mode != "edit")
        self.discard_button.setVisible(self.pending)
        if conflict and self.pending:
            self.error.setText("Target or base value changed. Discard this draft and reload current data.")
            self.error.show()
        elif not self.pending:
            self.error.clear()
            self.error.hide()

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
        self.label.setText(label)
        self.base = deepcopy(getter())
        self.identity = self.desktop.controller.binding_identity(key)
        self.input.setText(value_text(kind, self.base))
        self.input.setToolTip("Choices: " + str(choices) if choices else "")
        self.refresh()

    def prepared_value(self):
        if self.stale:
            raise ValidationError("Draft target/base changed. Discard and reload this field before applying.")
        if self.kind == "choice":
            matching = [value for value in self.choices if str(value) == self.input.text()]
            if len(matching) != 1:
                raise ValidationError(f"Choose one of {self.choices!r}.")
            return deepcopy(matching[0])
        return parse_value(self.kind, self.input.text())

    @property
    def stale(self):
        try:
            return (self.identity != self.desktop.controller.binding_identity(self.key)
                    or (self.pending and value_text(self.kind, self.getter()) != value_text(self.kind, self.base)))
        except Exception:
            return True

    def commit(self):
        if self.readonly or not self.pending:
            return
        def commit():
            self.setter(self.prepared_value())
        self.desktop.call(commit)
        if self.desktop.last_error:
            self.error.setText(self.desktop.last_error)
            self.error.show()
            self.window().statusBar().showMessage(self.desktop.last_error)
        else:
            self.base = deepcopy(self.getter())
            self.input.setText(value_text(self.kind, self.base))
            self.desktop.track_draft(self)


class ValueForm(QScrollArea):
    def __init__(self, desktop):
        super().__init__()
        self.desktop = desktop
        self.rows = {}
        self.signature = None
        self.setWidgetResizable(True)

    def bind(self, specs):
        signature = tuple((spec[0], spec[3], spec[6]) for spec in specs)
        if signature != self.signature:
            for row in self.rows.values():
                if row.pending:
                    row.setParent(self.desktop.draft_store)
                    row.hide()
            old = self.takeWidget()
            if old:
                old.deleteLater()
            body = QWidget()
            layout = QVBoxLayout(body)
            self.rows = {}
            for key, label, unused, kind, getter, setter, readonly, choices in specs:
                row = self.desktop.drafts.get(key)
                if row is None:
                    row = ValueRow(self.desktop, key, label, kind, getter, setter, readonly, choices)
                layout.addWidget(row)
                row.show()
                self.rows[key] = row
            layout.addStretch()
            self.setWidget(body)
            self.signature = signature
        else:
            for spec in specs:
                self.rows[spec[0]].rebind(spec)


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
        session = self.desktop.session
        key = event.key()
        if key == Qt.Key.Key_Space:
            self._space = True
        elif key == Qt.Key.Key_Escape:
            self.finish_gesture()
        elif key == Qt.Key.Key_F:
            self.desktop.invoke_action('fit_world')
        elif key in (Qt.Key.Key_Q, Qt.Key.Key_B, Qt.Key.Key_P, Qt.Key.Key_I, Qt.Key.Key_R, Qt.Key.Key_L, Qt.Key.Key_G, Qt.Key.Key_M):
            self.desktop.invoke_action({Qt.Key.Key_Q: 'tool.select', Qt.Key.Key_B: 'tool.paint', Qt.Key.Key_P: 'tool.spawn',
                                       Qt.Key.Key_I: 'tool.eyedropper', Qt.Key.Key_R: 'tool.rectangle', Qt.Key.Key_L: 'tool.line', Qt.Key.Key_G: 'tool.region', Qt.Key.Key_M: 'tool.box'}[key])
        elif key == Qt.Key.Key_Delete:
            self.desktop.call(session.delete_entities)
        elif event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            undo = session.redo if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else session.undo
            method = {Qt.Key.Key_Z: undo, Qt.Key.Key_Y: session.redo, Qt.Key.Key_D: session.duplicate_entities}.get(key)
            if method:
                self.desktop.call(method)
            else:
                super().keyPressEvent(event)
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self._space = False
        super().keyReleaseEvent(event)

    def resizeEvent(self, event):
        self._hover = None
        self.finish_gesture()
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
            action.toggled.connect(lambda visible, key=name: self.set_panel_visible(key, visible))
            self.workspace_actions[name] = action
        layout.insertWidget(first, self.workspace_splitter, 1)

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


class EntitiesWindow(NativeWindow):
    def __init__(self, desktop):
        super().__init__(desktop, "Entities")
        body = QWidget()
        layout = QVBoxLayout(body)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search name or complete entity ID")
        self.search.setObjectName("entity_search")
        layout.addWidget(self.search)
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
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Entity", "Full ID"])
        self.tree.setObjectName("entity_tree")
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        layout.addWidget(self.tree, 1)
        self.identity = QLabel()
        layout.addWidget(self.identity)
        component_bar = QHBoxLayout()
        self.components = QComboBox()
        self.components.setObjectName("component_name")
        self.components.currentTextChanged.connect(lambda text: self.update_component_buttons())
        component_bar.addWidget(self.components, 1)
        self.add_button = QPushButton("Add component")
        self.add_button.clicked.connect(self.add_component)
        component_bar.addWidget(self.add_button)
        self.remove_button = QPushButton("Remove component")
        self.remove_button.clicked.connect(self.remove_component)
        component_bar.addWidget(self.remove_button)
        layout.addLayout(component_bar)
        self.form = ValueForm(desktop)
        layout.addWidget(self.form, 2)
        self.setCentralWidget(body)
        self.configure_workspace([('Entities', self.tree), ('Instance properties', self.form)])
        self.search.textChanged.connect(lambda text: self.refresh())
        self.tree.itemSelectionChanged.connect(self.select_rows)
        self._rows = None
        self.refresh()

    def select_rows(self):
        entities = [int(item.data(0, Qt.ItemDataRole.UserRole)) for item in self.tree.selectedItems()]
        current = self.tree.currentItem()
        if current is not None:
            primary = int(current.data(0, Qt.ItemDataRole.UserRole))
            if primary in entities:
                entities.remove(primary)
                entities.append(primary)
        self.desktop.call(self.desktop.session.select, entities)

    def update_component_buttons(self):
        session = self.desktop.session
        name = self.components.currentText()
        present = session.world.components_of(session.primary) if session.primary is not None else {}
        self.add_button.setEnabled(session.mode == "edit" and session.primary is not None and bool(name) and name not in present)
        self.remove_button.setEnabled(session.mode == "edit" and name in present)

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
        rows, omitted = hierarchy_rows(session.world, self.search.text())
        signature = [(row.entity, row.label, row.depth) for row in rows]
        self.tree.blockSignals(True)
        if signature != self._rows:
            self.tree.clear()
            for row in rows:
                item = QTreeWidgetItem(["  " * row.depth + row.label, str(row.entity)])
                item.setData(0, Qt.ItemDataRole.UserRole, str(row.entity))
                self.tree.addTopLevelItem(item)
            self._rows = signature
        for i in range(self.tree.topLevelItemCount()):
            item = self.tree.topLevelItem(i)
            item.setSelected(int(item.data(0, Qt.ItemDataRole.UserRole)) in session.selection)
        self.tree.blockSignals(False)
        self.identity.setText(f"Selected full IDs: {', '.join(map(str, session.selection)) or '(none)'}"
                              + (f"  | {omitted} hidden; narrow search" if omitted else ""))
        for method, button in self.edit_buttons.items():
            button.setEnabled(session.mode == "edit" and (method == "create" or bool(session.selection)))
        present, addable, specs = [], [], []
        if session.primary is not None:
            entity = session.primary
            model = inspect_entity(session.world, entity)
            present = [component.name for component in model.components]
            addable = model.addable
            for component in model.components:
                for field in component.fields:
                    name, attr = component.name, field.name
                    key = f"entity.{entity}.{name}.{attr}"
                    getter = lambda e=entity, n=name, a=attr: getattr(session.world.get(e, n), a)
                    if name == "Parent" and attr == "entity":
                        setter = lambda value, e=entity: session.reparent_entity(e, value or None)
                    else:
                        setter = lambda value, e=entity, n=name, a=attr: session.set_field(e, n, a, value)
                    specs.append((key, f"{name}.{attr}", None, field.kind, getter, setter, field.readonly, field.choices))
        current = self.components.currentText()
        self.components.blockSignals(True)
        self.components.clear()
        self.components.addItems(present + addable)
        self.components.setCurrentText(current)
        self.components.blockSignals(False)
        self.update_component_buttons()
        self.form.bind(specs)


class SchemaDraftDialog(QDialog):
    schemaReady = Signal(object)

    def __init__(self, desktop, schema=None, parent=None):
        super().__init__(parent)
        self.desktop = desktop
        self.original = ComponentSchema.from_dict(schema.to_dict()) if schema else None
        self.epoch = desktop.controller.epoch
        self.class_identity = id(COMPONENTS.get(schema.name).cls) if schema else None
        self._resolved = False
        self.setWindowTitle("User component definition — detached draft")
        self.resize(1000, 560)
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
        layout.addWidget(self.fields, 1)
        buttons = QHBoxLayout()
        for label, method in (("Add field", self.add_field), ("Remove field", self.remove_field),
                              ("Apply", self.apply), ("Cancel", self.reject)):
            button = QPushButton(label)
            button.clicked.connect(method)
            buttons.addWidget(button)
            if label == "Apply":
                self.apply_button = button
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

    def prepared_schema(self):
        session = self.desktop.session
        candidate = self.read_schema()
        if self.epoch != self.desktop.controller.epoch:
            raise ValidationError("This schema draft belongs to a replaced/restored document.")
        if self.original:
            current = session.schemas.schemas.get(self.original.name)
            if (current is None or current.to_dict() != self.original.to_dict()
                    or id(COMPONENTS.get(self.original.name).cls) != self.class_identity):
                raise ValidationError("Schema definition changed; discard and reopen this draft.")
        elif candidate.name in COMPONENTS.names():
            raise ValidationError("That type already exists; open its user-type editor instead.")
        schema_preflight(session, candidate)
        return candidate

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
            self.fields.setItem(row, col, QTableWidgetItem(value))
        types = QComboBox()
        types.addItems(FIELD_TYPES)
        types.setCurrentText(field.type)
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
            dialog.prepared_schema()
            schema_preflight(self.desktop.session, schema)
            self.desktop.session.define_schema(schema)
        self.desktop.call(apply)
        if self.desktop.last_error:
            dialog.message.setText(self.desktop.last_error)
        else:
            dialog._resolved = True
            self.desktop.schema_drafts.discard(dialog)
            dialog.accept()

    def delete_schema(self):
        name = self.chosen
        def delete():
            count = schema_preflight(self.desktop.session, delete=name)
            answer = QMessageBox.question(self, "Delete user type", f"Delete {name} and its {count} live component instances? Undo can restore them.",
                                           QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
                                           QMessageBox.StandardButton.Cancel)
            if answer == QMessageBox.StandardButton.Yes:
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
        try:
            path = inspect.getsourcefile(info.cls)
        except TypeError:
            path = None
        lines += ["", f"Owner: {info.cls.__module__}", f"Source: {path or '(generated/unavailable)'}"]
        self.details.setPlainText("\n".join(lines))
        self.source.setEnabled(bool(path and Path(path).is_file() and name not in self.desktop.session.schemas.schemas))

    def view_source(self):
        if self.chosen:
            self.desktop.show_source(COMPONENTS.get(self.chosen).cls)


class SystemsWindow(NativeWindow):
    def __init__(self, desktop):
        super().__init__(desktop, "Systems")
        body = QWidget()
        self.layout = QVBoxLayout(body)
        self.tree = QTreeWidget()
        self.tree.setObjectName("system_tree")
        self.tree.setHeaderLabels(["Sequence", "System", "Stage", "Order", "Module", "Every", "Gate"])
        self.layout.addWidget(self.tree, 1)
        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.layout.addWidget(self.details, 1)
        self.form = ValueForm(desktop)
        self.layout.addWidget(self.form, 1)
        source_bar = QHBoxLayout()
        self.source_button = QPushButton("View system Python source")
        self.source_button.clicked.connect(self.view_source)
        source_bar.addWidget(self.source_button)
        self.plugins = QComboBox()
        source_bar.addWidget(self.plugins, 1)
        self.reload_button = QPushButton("Reload plugin")
        self.reload_button.clicked.connect(self.reload_plugin)
        source_bar.addWidget(self.reload_button)
        self.layout.addLayout(source_bar)
        notice = QLabel("Viewing source is read-only. Reload executes Python. Component-class changes clear incompatible Undo history. "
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
        for row in world_panel(world, session.viewport.settings).systems:
            gate = "enabled" if row.enabled else "system disabled"
            if row.module and not world.module_enabled(row.module):
                gate = "module disabled"
            item = QTreeWidgetItem([str(row.position+1), row.name, row.stage, str(row.order), row.module or "—", str(row.every), gate])
            self.tree.addTopLevelItem(item)
            if row.name == name:
                self.tree.setCurrentItem(item)
        self.tree.blockSignals(False)
        if self.tree.currentItem() is None and self.tree.topLevelItemCount():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.refresh_details()
        selected_plugin = self.plugins.currentText()
        self.plugins.clear()
        self.plugins.addItems(world.plugin_names())
        self.plugins.setCurrentText(selected_plugin)
        self.reload_button.setEnabled(session.mode == "edit" and bool(world.plugin_names()))
        self.diagnostics.setPlainText("\n".join(entry.format() for entry in session.log.entries()[-30:]))

    def view_source(self):
        if self.chosen in self.desktop.session.world._systems:
            self.desktop.show_source(self.desktop.session.world._systems[self.chosen].fn)

    def reload_plugin(self):
        self.desktop.call(self.desktop.session.reload_plugin, self.plugins.currentText())
        self.desktop.controller._on_topic("code")
        self.desktop.refresh()

    def refresh_details(self):
        world = self.desktop.session.world
        if self.chosen not in world._systems:
            self.details.clear()
            self.form.bind([])
            return
        definition = world._systems[self.chosen]
        try:
            source = inspect.getsourcefile(definition.fn)
        except TypeError:
            source = None
        self.details.setPlainText(f"{definition.name}\n{definition.doc}\n\nStage: {definition.stage} (read-only)\n"
                                 f"Frequency: every {definition.every} ticks (read-only)\n"
                                 f"Registration sequence: {list(world._systems).index(definition.name)+1}\n"
                                 f"Module: {definition.module}\nSource: {source or '(unavailable)'}\n\n"
                                 f"Reads (declarations): {definition.reads}\nWrites (declarations): {definition.writes}\n"
                                 "These declarations do not infer dependency scheduling.\n"
                                 "Execution uses stage/order/registration sequence, enabled gates and tick frequency.")
        session, name = self.desktop.session, definition.name
        specs = [(f"system.{name}.enabled", "System enabled", None, "bool",
                  lambda n=name: session.world._systems[n].enabled,
                  lambda value, n=name: session.set_system_enabled(n, value), False, ()),
                 (f"system.{name}.order", "Numeric order", None, "float",
                  lambda n=name: session.world._systems[n].order,
                  lambda value, n=name: session.set_system_order(n, value), False, ())]
        for module in world.modules:
            specs.append((f"module.{module}.enabled", f"Module {module} enabled", None, "bool",
                          lambda n=module: session.world.modules[n].enabled,
                          lambda value, n=module: session.set_module_enabled(n, value), False, ()))
        self.form.bind(specs)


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
        self.layers.activated.connect(lambda index: self.desktop.call(self.desktop.session.set_active_layer, self.layers.currentText()))
        self.terrains.activated.connect(lambda index: self.choose_terrain())
        palette.addWidget(QLabel("Paint layer"))
        palette.addWidget(self.layers)
        palette.addWidget(QLabel("Terrain"))
        palette.addWidget(self.terrains)
        self.overlay = QCheckBox("Layer overlay")
        self.overlay.clicked.connect(self.set_overlay)
        palette.addWidget(self.overlay)
        painting_layout.addLayout(palette)
        brush_bar = QHBoxLayout()
        self.brush_value = QLineEdit("1")
        self.brush_radius = QLineEdit("1.5")
        self.brush_mode = QComboBox()
        self.brush_mode.addItems(["set", "add", "erase"])
        self.brush_shape = QComboBox()
        self.brush_shape.addItems(["circle", "square"])
        self._brush_base = {}
        for text, widget in (("Value (JSON)", self.brush_value), ("Radius", self.brush_radius)):
            brush_bar.addWidget(QLabel(text))
            brush_bar.addWidget(widget)
        brush_bar.addWidget(self.brush_mode)
        brush_bar.addWidget(self.brush_shape)
        self.apply_brush = QPushButton("Use brush")
        self.apply_brush.clicked.connect(self.set_brush)
        brush_bar.addWidget(self.apply_brush)
        painting_layout.addLayout(brush_bar)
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
        self.layers.setCurrentText(session.active_layer or "")
        self.layers.blockSignals(False)
        self.terrains.clear()
        self.terrains.addItems([row.name for row in panel.terrains])
        self.terrains.setCurrentText(selected_terrain)
        overlay = session.viewport.settings.overlays.get(self.layers.currentText())
        self.overlay.setChecked(bool(overlay and overlay.visible))
        self.apply_brush.setEnabled(session.mode == "edit")
        self.generate_terrain.setEnabled(session.mode == 'edit')
        for button in self.definition_buttons:
            button.setEnabled(session.mode == "edit")
        self.refresh_brush()

    def refresh_brush(self, force=()):
        brush = self.desktop.session.brush
        fields = {"value": (self.brush_value, value_text("json", brush.value)),
                  "radius": (self.brush_radius, str(brush.radius)),
                  "mode": (self.brush_mode, brush.mode), "shape": (self.brush_shape, brush.shape)}
        for name, (widget, text) in fields.items():
            current = widget.text() if isinstance(widget, QLineEdit) else widget.currentText()
            if name in force or name not in self._brush_base or current == self._brush_base[name]:
                widget.setText(text) if isinstance(widget, QLineEdit) else widget.setCurrentText(text)
                self._brush_base[name] = text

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
            brush = Brush(self.brush_shape.currentText(), parse_value("float", self.brush_radius.text()),
                          self.brush_mode.currentText(), parse_value("json", self.brush_value.text()))
            session.pointer_up()
            session.brush = brush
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
        self._modal_depth = 0
        self.settings = settings if settings is not None else QSettings("simworld", "desktop-v2")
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
        self.viewport = ViewportWidget(self)
        from .gui_tools import ContextTools
        self.context_tools = ContextTools(self)
        self.layout.addWidget(self.context_tools)
        self.layout.addWidget(self.viewport, 1)
        self.main.setCentralWidget(self.body)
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
        self._closed = False
        from .recovery import AutosaveScheduler, RecoveryStore
        recovery_root = Path(self.settings.fileName()).parent / 'recovery' if recovery_root is None else recovery_root
        self.autosave = AutosaveScheduler(self.controller, RecoveryStore(recovery_root),
                                          blocked=lambda: bool(self._modal_depth or self.viewport._gesture))
        self.shortcuts = DesktopShortcuts(self)
        self.qt.installEventFilter(self.shortcuts)
        self.refresh()

    def get_action(self, identity, parent=None):
        if identity not in self.qt_actions:
            spec = next(s for s in self.action_catalog if s.id == identity)
            action = QAction(spec.label + ('\t' + spec.shortcut if spec.shortcut else ''), parent or self.main)
            action.setIconText(spec.label)
            action.setObjectName(identity)
            action.setToolTip(spec.help + (' (' + spec.shortcut + ')' if spec.shortcut else ''))
            action.triggered.connect(lambda checked=False, key=identity: self.invoke_action(key))
            self.qt_actions[identity] = action
        return self.qt_actions[identity]

    @property
    def current_tool(self):
        native = self.viewport.native_tool
        expected = 'select' if native == 'box' else 'paint'
        return native if native and self.session.tool == expected else self.session.tool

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
        self.viewport.update_preview()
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
        for dialog in self.schema_drafts:
            for widget in (dialog.name, dialog.category, dialog.doc, dialog.fields):
                widget.setEnabled(self.session.mode == "edit")
            dialog.apply_button.setEnabled(self.session.mode == "edit")
        if getattr(self, 'project_browser', None) is not None:
            self.project_browser.sync_project(topics)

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
        try:
            path = Path(inspect.getsourcefile(obj))
            text = path.read_text(encoding="utf-8")
            dialog = QDialog(self.main)
            dialog.setWindowTitle(f"Read-only source — {path}")
            dialog.resize(850, 650)
            layout = QVBoxLayout(dialog)
            layout.addWidget(QLabel(str(path)))
            source = QPlainTextEdit(text)
            source.setReadOnly(True)
            layout.addWidget(source)
            dialog.show()
            self._source_dialog = dialog
        except (OSError, TypeError) as error:
            self.main.statusBar().showMessage(f"Source unavailable: {error}")

    def tick(self):
        now = monotonic()
        seconds, self._last_time = now - self._last_time, now
        if not self._modal_depth and not self.controller._busy and not self.controller._publishing:
            self.controller.advance(seconds)
            self.autosave.poll()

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

    def document_action(self, operation, path=None, *, _from_recovery=False, _from_welcome=False):
        """One decision boundary for Save, replacement and application exit.

        Native main close and File Quit both use this path. Auxiliary windows
        resolve local drafts through close_editor and never replace the document.
        """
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
        for role, window in self.windows.items():
            self.save_window(window)
            window.hide()
        self.settings.sync()

    def run(self):
        self.restore_window(self.main)
        self.main.show()
        for role in ROLES[1:]:
            if self.settings.value(role + "/visible", False, type=bool):
                self.open_window(role)
        self._last_time = monotonic()
        self.timer.start()
        QTimer.singleShot(0, self.startup)
        try:
            return self.qt.exec()
        finally:
            self.shutdown()
