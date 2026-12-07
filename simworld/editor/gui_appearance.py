"""Desktop-only appearance preferences with shared QApplication ownership."""
from __future__ import annotations

from dataclasses import dataclass
import weakref

from PySide6.QtCore import QObject, QSettings, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QFormLayout,
                               QHBoxLayout, QLabel, QPushButton, QSpinBox,
                               QVBoxLayout)

from .errors import ValidationError
from .gui_keyboard import focus_order


THEMES = (('light', 'Light'), ('high_contrast', 'High contrast'))
_REGISTRY_ATTRIBUTE = '_simworld_appearance_leases'


@dataclass(frozen=True)
class AppearanceSettings:
    theme: str = 'light'
    font_points: int = 10

    def __post_init__(self):
        if not isinstance(self.theme, str) or self.theme not in dict(THEMES):
            raise ValidationError('Choose Light or High contrast.')
        if type(self.font_points) is not int or not 8 <= self.font_points <= 22:
            raise ValidationError('Font size must be a whole number from 8 to 22 points.')


def _palette(theme, original):
    """Both themes use light bases so existing inline feedback stays readable."""
    palette = QPalette(original)
    high_contrast = theme == 'high_contrast'
    text = '#000000' if high_contrast else '#202020'
    colors = {
        'Window': '#ffffff', 'WindowText': text,
        'Base': '#ffffff', 'AlternateBase': '#ffffff' if high_contrast else '#f2f2f2',
        'ToolTipBase': '#ffffff', 'ToolTipText': text,
        'Text': text, 'Button': '#ffffff' if high_contrast else '#f2f2f2',
        'ButtonText': text, 'BrightText': '#000000' if high_contrast else '#b42a24',
        'Highlight': '#ffd800' if high_contrast else '#005a9c',
        'HighlightedText': '#000000' if high_contrast else '#ffffff',
        'Link': '#000000' if high_contrast else '#004b8c',
        'LinkVisited': '#000000' if high_contrast else '#603d8a',
        'PlaceholderText': '#505050' if high_contrast else '#606060',
        'Light': '#ffffff', 'Midlight': '#f2f2f2', 'Mid': '#808080',
        'Dark': '#606060', 'Shadow': '#202020',
    }
    if hasattr(QPalette.ColorRole, 'Accent'):
        colors['Accent'] = colors['Highlight']
    for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive,
                  QPalette.ColorGroup.Disabled):
        for name, color in colors.items():
            palette.setColor(group, getattr(QPalette.ColorRole, name), QColor(color))
    # Disabled controls retain readable text as well as Qt's disabled behavior.
    disabled = QPalette.ColorGroup.Disabled
    for name in ('WindowText', 'ToolTipText', 'Text', 'ButtonText', 'BrightText',
                 'Link', 'LinkVisited', 'PlaceholderText', 'HighlightedText'):
        palette.setColor(disabled, getattr(QPalette.ColorRole, name), QColor('#606060'))
    palette.setColor(disabled, QPalette.ColorRole.Highlight, QColor('#f2f2f2'))
    return palette


class _AppearanceLeases:
    """One original snapshot and ordered live owners for one QApplication."""

    def __init__(self, qt_app):
        self.qt_app = weakref.ref(qt_app)
        self.font = QFont(qt_app.font())
        self.palette = QPalette(qt_app.palette())
        self.stylesheet = qt_app.styleSheet()
        self.leases = []

    def activate(self, lease):
        if lease in self.leases:
            self.leases.remove(lease)
        self.leases.append(lease)
        self.present(lease.current)

    def present(self, preferences=None):
        qt_app = self.qt_app()
        if qt_app is None:
            return
        font = QFont(self.font)
        palette = QPalette(self.palette)
        if preferences is not None:
            font.setPointSize(preferences.font_points)
            palette = _palette(preferences.theme, self.palette)
        # No document, widget tree, focus or simulation callbacks are involved.
        font_changed = qt_app.font() != font
        palette_changed = qt_app.palette() != palette
        stylesheet_changed = qt_app.styleSheet() != self.stylesheet
        if font_changed:
            qt_app.setFont(font)
        if palette_changed:
            qt_app.setPalette(palette)
        if stylesheet_changed:
            qt_app.setStyleSheet(self.stylesheet)
        if font_changed or palette_changed or stylesheet_changed:
            # Qt's stylesheet style caches resolved fonts and palettes, even
            # for color-only rules. Refresh that cache after global changes,
            # including restoration, without making inherited fonts explicit
            # or touching input text/documents. Global styles can affect any
            # widget, including another live desktop's existing controls.
            for widget in qt_app.allWidgets():
                style = widget.style()
                style.unpolish(widget)
                style.polish(widget)
                widget.updateGeometry()
                widget.update()

    def release(self, lease):
        if lease not in self.leases:
            return
        was_owner = self.leases[-1] is lease
        self.leases.remove(lease)
        if was_owner:
            self.present(self.leases[-1].current if self.leases else None)
        if not self.leases:
            qt_app = self.qt_app()
            if qt_app is not None and getattr(qt_app, _REGISTRY_ATTRIBUTE, None) is self:
                delattr(qt_app, _REGISTRY_ATTRIBUTE)


class AppearancePreferences(QObject):
    """Apply presentation immediately; persist only these desktop settings."""

    changed = Signal(object)

    def __init__(self, qt_app, settings):
        super().__init__()
        if not isinstance(qt_app, QApplication):
            raise TypeError('Appearance preferences require a QApplication.')
        self.settings = settings
        self._closed = False
        registry = getattr(qt_app, _REGISTRY_ATTRIBUTE, None)
        if registry is None:
            registry = _AppearanceLeases(qt_app)
            setattr(qt_app, _REGISTRY_ATTRIBUTE, registry)
        self._registry = registry
        default_points = registry.font.pointSize()
        default_points = min(22, max(8, default_points)) if default_points > 0 else 10
        theme = settings.value('appearance/theme', 'light')
        if not isinstance(theme, str) or theme not in dict(THEMES):
            theme = 'light'
        points = settings.value('appearance/font_points', default_points)
        if isinstance(points, str):
            try:
                points = int(points)
            except ValueError:
                points = default_points
        if type(points) is not int or not 8 <= points <= 22:
            points = default_points
        self._current = AppearanceSettings(theme, points)
        registry.activate(self)

    @property
    def current(self):
        return self._current

    def apply(self, theme, font_points):
        if self._closed:
            raise ValidationError('This desktop appearance service is closed.')
        candidate = AppearanceSettings(theme, font_points)
        self.settings.setValue('appearance/theme', candidate.theme)
        self.settings.setValue('appearance/font_points', candidate.font_points)
        self.settings.sync()
        if self.settings.status() == QSettings.Status.AccessError:
            raise ValidationError('Could not save desktop appearance preferences.')
        self._current = candidate
        self._registry.activate(self)
        self.changed.emit(candidate)
        return candidate

    def close(self):
        if not self._closed:
            self._closed = True
            self._registry.release(self)


class AppearanceDialog(QDialog):
    """Stage a theme and text size without changing any authored scene data."""

    def __init__(self, desktop, parent=None):
        super().__init__(desktop.main if parent is None else parent)
        self.desktop = desktop
        self.setWindowTitle('Desktop appearance')
        self.resize(520, 250)
        layout = QVBoxLayout(self)
        note = QLabel('Choose readable text and colors for the desktop windows. '
                      'These preferences are saved separately from your scene. '
                      'Larger text may require scrolling or resizing a window.')
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self.theme = QComboBox()
        self.theme.setObjectName('appearance_theme')
        self.theme.setAccessibleName('Desktop color theme')
        for key, label in THEMES:
            self.theme.addItem(label, key)
        self.font_points = QSpinBox()
        self.font_points.setObjectName('appearance_font_points')
        self.font_points.setAccessibleName('Desktop font size in points')
        self.font_points.setRange(8, 22)
        self.font_points.setSuffix(' pt')
        self.font_points.setKeyboardTracking(False)
        current = desktop.appearance.current
        self.theme.setCurrentIndex(self.theme.findData(current.theme))
        self.font_points.setValue(current.font_points)
        form.addRow('Color theme', self.theme)
        form.addRow('Text size', self.font_points)
        layout.addLayout(form)
        self.message = QLabel()
        self.message.setTextFormat(Qt.TextFormat.PlainText)
        self.message.setWordWrap(True)
        layout.addWidget(self.message)
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.apply_button = QPushButton('Apply appearance')
        self.apply_button.setObjectName('appearance_apply')
        self.apply_button.setAutoDefault(False)
        self.close_button = QPushButton('Close')
        self.close_button.setObjectName('appearance_close')
        self.close_button.setAutoDefault(False)
        self.apply_button.clicked.connect(self.apply)
        self.close_button.clicked.connect(self.reject)
        buttons.addWidget(self.apply_button)
        buttons.addWidget(self.close_button)
        layout.addLayout(buttons)
        focus_order(self.theme, self.font_points, self.apply_button, self.close_button)

    def apply(self):
        try:
            current = self.desktop.appearance.apply(self.theme.currentData(), self.font_points.value())
        except ValidationError as error:
            self.message.setStyleSheet('color: #b42a24')
            self.message.setText(str(error))
            return False
        self.message.setStyleSheet('')
        self.message.setText(f'Applied {dict(THEMES)[current.theme]}, {current.font_points} pt. '
                             'Your scene is unchanged.')
        return True
