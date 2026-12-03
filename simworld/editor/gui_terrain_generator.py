"""A detached, explicitly seeded terrain preview for the native editor."""
import re
import numpy as np

from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
                              QComboBox, QLineEdit, QDoubleSpinBox, QSpinBox,
                              QWidget, QLabel, QPushButton)

from .errors import ValidationError
from .terrain_tools import terrain_preview, terrain_signature


class TerrainGeneratorDialog(QDialog):
    """Preview detached terrain, then apply it through one explicit command."""

    def __init__(self, desktop, parent=None):
        super().__init__(desktop.main if parent is None else parent)
        self.desktop = desktop
        self.candidate = None
        self._capture = None
        self._image = None
        self._source_candidate = None
        self._applied = False
        self._world = desktop.session.world
        self._document = desktop.session.document_id
        self.setWindowTitle('Generate terrain')
        self.resize(780, 690)
        layout = QVBoxLayout(self)
        explanation = QLabel(
            'Generate a detached terrain candidate with an explicit seed. '
            'Preview shows terrain colors without editing the world. Apply replaces the terrain grid '
            'as one undoable edit, preserving entities and unrelated layers.')
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        form = QFormLayout()
        self.recipe = QComboBox()
        self.recipe.addItem('Noise bands', 'noise')
        self.recipe.addItem('Feature blobs', 'blobs')
        form.addRow('Recipe', self.recipe)
        self.seed = QLineEdit('0')
        self.seed.setToolTip('A nonnegative decimal integer, with no sign, spaces or decimal point.')
        form.addRow('Seed', self.seed)
        self.base, self.feature = QComboBox(), QComboBox()
        names = sorted(self._world.terrains.by_name)
        self.base.addItems(names)
        self.feature.addItems(names)
        if len(names) > 1:
            self.feature.setCurrentIndex(1)
        form.addRow('Base terrain', self.base)
        form.addRow('Feature terrain', self.feature)
        layout.addLayout(form)
        self.noise_controls = QWidget()
        noise = QFormLayout(self.noise_controls)
        noise.setContentsMargins(0, 0, 0, 0)
        self.scale = QDoubleSpinBox()
        self.scale.setDecimals(6)
        self.scale.setRange(.000001, 4096)
        self.scale.setValue(40)
        self.octaves = QSpinBox()
        self.octaves.setRange(1, 8)
        self.octaves.setValue(4)
        noise.addRow('Noise scale', self.scale)
        noise.addRow('Octaves', self.octaves)
        layout.addWidget(self.noise_controls)
        self.blob_controls = QWidget()
        blobs = QFormLayout(self.blob_controls)
        blobs.setContentsMargins(0, 0, 0, 0)
        self.count = QSpinBox()
        self.count.setRange(0, 1000)
        self.count.setValue(8)
        blobs.addRow('Blob count', self.count)
        self.radius_min, self.radius_max = QDoubleSpinBox(), QDoubleSpinBox()
        for control, value in ((self.radius_min, 2), (self.radius_max, 5)):
            control.setDecimals(6)
            control.setRange(.000001, 1e9)
            control.setValue(value)
        blobs.addRow('Minimum radius', self.radius_min)
        blobs.addRow('Maximum radius', self.radius_max)
        layout.addWidget(self.blob_controls)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.summary)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(320, 180)
        self.preview.setStyleSheet('background: #24242a; color: #dddddd')
        layout.addWidget(self.preview, 1)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setStyleSheet('color: #b42a24')
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        self.preview_button = QPushButton('Preview terrain')
        self.preview_button.clicked.connect(self.preview_terrain)
        buttons.addWidget(self.preview_button)
        self.apply_button = QPushButton('Apply generated terrain')
        self.apply_button.clicked.connect(self.apply_terrain)
        self.apply_button.setEnabled(False)
        buttons.addWidget(self.apply_button)
        buttons.addStretch(1)
        self.close_button = QPushButton('Close')
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)
        for control in (self.recipe, self.base, self.feature):
            control.currentIndexChanged.connect(self.invalidate)
        self.seed.textChanged.connect(self.invalidate)
        for control in (self.scale, self.octaves, self.count, self.radius_min, self.radius_max):
            control.valueChanged.connect(self.invalidate)
        self._unsubscribe = desktop.controller.subscribe(self._on_change)
        self.finished.connect(lambda result: self._unsubscribe())
        self.invalidate()

    def _on_change(self, topics):
        if topics & {'world', 'scene', 'mode'}:
            self.invalidate()

    def _availability(self):
        session = self.desktop.session
        if session.world is not self._world or session.document_id != self._document:
            return 'The world changed. Close this window and reopen terrain generation.'
        if session.mode != 'edit':
            return 'Return to Edit mode before previewing generated terrain.'
        if not self._world.terrains.by_name:
            return 'Define base and feature terrains in World first.'
        return ''

    def invalidate(self, *args):
        self.candidate = self._capture = self._image = self._source_candidate = None
        self.preview.clear()
        self.preview.setText('Choose controls, then Preview terrain.')
        self.summary.setText(f'World {self._world.width} × {self._world.height}; no candidate generated.')
        recipe = self.recipe.currentData()
        self.noise_controls.setVisible(recipe == 'noise')
        self.blob_controls.setVisible(recipe == 'blobs')
        reason = self._availability()
        self.message.setText(reason)
        self.preview_button.setEnabled(not reason)
        self.update_apply_state()

    def _apply_reason(self):
        reason = self._availability()
        if reason:
            return reason
        if self.candidate is None or self._capture is None:
            return 'Preview the current controls before applying generated terrain.'
        if self.candidate is not self._source_candidate:
            return 'The candidate changed. Generate a new preview before applying.'
        world, document, width, height, signature = self._capture
        if world is not self.desktop.session.world or document != self.desktop.session.document_id:
            return 'The world changed. Close this window and reopen terrain generation.'
        if (world.width, world.height) != (width, height):
            return 'World dimensions changed. Generate a new preview before applying.'
        if (self.candidate.width, self.candidate.height) != (width, height):
            return 'Candidate dimensions changed. Generate a new preview before applying.'
        if terrain_signature(world) != signature or self.candidate.terrain_signature != signature:
            return 'Terrain definitions changed. Generate a new preview before applying.'
        return ''

    def update_apply_state(self):
        try:
            reason = self._apply_reason()
        except Exception as error:
            reason = str(error)
        self.apply_button.setEnabled(not reason)
        self.apply_button.setToolTip(reason or 'Replace only terrain data using this preview; one Undo restores it.')
        return reason

    def preview_terrain(self):
        self.invalidate()
        try:
            reason = self._availability()
            if reason:
                raise ValidationError(reason)
            text = self.seed.text()
            if re.fullmatch(r'[0-9]+', text) is None:
                raise ValidationError('Seed must be a nonnegative decimal integer, without signs or spaces.')
            candidate = terrain_preview(
                self._world, recipe=self.recipe.currentData(), seed=int(text),
                base=self.base.currentText(), feature=self.feature.currentText(),
                scale=self.scale.value(), octaves=self.octaves.value(), count=self.count.value(),
                radius=(self.radius_min.value(), self.radius_max.value()))
            rgb = np.full((candidate.height, candidate.width, 3), (180, 0, 180), dtype=np.uint8)
            for terrain in self._world.terrains.by_name.values():
                rgb[candidate.data == terrain.id] = terrain.color
            # Both Qt objects own their pixels; neither aliases the candidate
            # array or an ephemeral NumPy allocation.
            image = QImage(rgb.tobytes(), candidate.width, candidate.height,
                           candidate.width * 3, QImage.Format.Format_RGB888).copy()
            pixmap = QPixmap.fromImage(image).scaled(
                QSize(640, 300), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.FastTransformation)
            self._image = image
            self.preview.setPixmap(pixmap)
            self.candidate = candidate
            self._source_candidate = candidate
            self._capture = (self._world, self._document, candidate.width, candidate.height,
                             candidate.terrain_signature)
            self.summary.setText(f'{candidate.width} × {candidate.height} terrain candidate; '
                                 f'seed {candidate.seed}; recipe {candidate.recipe}. Live world unchanged.')
            self.message.clear()
            self.update_apply_state()
            return True
        except Exception as error:
            self.message.setText(str(error))
            return False

    def apply_terrain(self):
        if self._applied:
            return True
        try:
            reason = self.update_apply_state()
            if reason:
                raise ValidationError(reason)
            # Publishing the command invalidates the displayed candidate. Keep
            # the selected object locally; applying never regenerates terrain.
            candidate = self.candidate
            from .commands_authoring import ApplyGeneratedTerrain
            self.desktop.call(self.desktop.session.execute, ApplyGeneratedTerrain(candidate))
            if self.desktop.last_error:
                self.message.setText(self.desktop.last_error)
                return False
            self._applied = True
            self.accept()
            return True
        except Exception as error:
            self.message.setText(str(error))
            return False
