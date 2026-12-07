"""Compact runtime diagnostics for actual scheduler attempts and optional timing."""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import (QCheckBox, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)

from .system_observations import system_observation


class SystemObservationsWidget(QWidget):
    """Read observations without running systems or rebuilding scene forms."""

    def __init__(self, desktop, parent=None):
        super().__init__(parent)
        self.desktop, self.name = desktop, None
        self.setObjectName('system_observations')
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        controls = QHBoxLayout()
        self.profile_checkbox = QCheckBox('Profile system timing')
        self.profile_checkbox.setObjectName('system_profile_enabled')
        self.profile_checkbox.setToolTip('Optional runtime measurement adds overhead. It does not edit the scene or run a scheduler pass.')
        self.reset_button = QPushButton('Reset timing totals')
        self.reset_button.setObjectName('system_profile_reset')
        self.reset_button.setToolTip('Clear cumulative timing totals only. The last observed pass is retained.')
        controls.addWidget(self.profile_checkbox)
        controls.addWidget(self.reset_button)
        controls.addStretch(1)
        layout.addLayout(controls)
        self.status_label = QLabel()
        self.status_label.setObjectName('system_observed_status')
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setWordWrap(True)
        self.status_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.status_label)
        self.timing_label = QLabel()
        self.timing_label.setObjectName('system_observed_timing')
        self.timing_label.setTextFormat(Qt.TextFormat.PlainText)
        self.timing_label.setWordWrap(True)
        layout.addWidget(self.timing_label)
        self.scope_label = QLabel(
            'Profiling adds overhead. Times include the system function and its command flush, including failed attempts; '
            'stage events and stage command flushes are excluded. Totals accumulate by name and may include earlier '
            'implementations. Runtime diagnostics remain after Stop / Restore.')
        self.scope_label.setObjectName('system_observation_scope')
        self.scope_label.setTextFormat(Qt.TextFormat.PlainText)
        self.scope_label.setWordWrap(True)
        layout.addWidget(self.scope_label)
        self.profile_checkbox.toggled.connect(self.set_profiling)
        self.reset_button.clicked.connect(self.reset_timings)
        self.refresh(None)

    def refresh(self, name):
        self.name = name
        scheduler = self.desktop.session.world.scheduler
        view = system_observation(self.desktop.session.world, name)
        blocker = QSignalBlocker(self.profile_checkbox)
        self.profile_checkbox.setChecked(view.profiling_enabled)
        del blocker
        self.reset_button.setEnabled(bool(scheduler.timings))
        description = view.description
        summary = ' '.join(description.split())
        if len(summary) > 320:
            summary = summary[:319] + '…'
        self.status_label.setText(summary)
        self.status_label.setToolTip(description)
        self.status_label.setAccessibleDescription(description)
        if view.cumulative_seconds is None:
            timing = 'Cumulative profiled time: no sample for this name.'
        else:
            timing = f'Cumulative profiled time by name: {view.cumulative_seconds:.6f} s.'
        if view.current and view.record is not None:
            duration = view.record.duration_seconds
            timing += (f' Last observed duration: {duration:.6f} s.' if duration is not None else
                       ' Last observed duration: unavailable (that attempt was not timed).')
        self.timing_label.setText(timing)
        return view

    def set_profiling(self, enabled):
        # These are runtime diagnostics, outside scene commands and dirty state.
        self.desktop.session.world.scheduler.profile = bool(enabled)
        self.refresh(self.name)

    def reset_timings(self):
        self.desktop.session.world.scheduler.timings.clear()
        self.refresh(self.name)
