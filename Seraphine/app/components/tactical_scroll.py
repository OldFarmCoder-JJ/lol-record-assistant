"""Vertical wheel handling for the tactical center's Fluent scroll areas."""
from math import exp
from time import monotonic

from PyQt5.QtCore import QEvent, QObject, Qt, QTimer
from app.common.qt_runtime import animations_enabled


class TacticalScroll(QObject):
    """Keep one frame timer running even when wheel events arrive faster than frames."""

    def __init__(self, area, delegate):
        super().__init__(area)
        self.bar = area.verticalScrollBar()
        self.handle = delegate.vScrollBar
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self._advance)
        self.bar.valueChanged.connect(self._positionChanged)
        self.bar.rangeChanged.connect(self.stop)
        self.handle.installEventFilter(self)
        # Run before Fluent's wheel queue. Leave horizontal events to Fluent.
        area.viewport().installEventFilter(self)

    def stop(self):
        self.timer.stop()
        self.handle.ani.stop()

    def _positionChanged(self, value):
        if self.timer.isActive() and value != self._position:
            self.timer.stop()  # Keyboard, drag or application navigation.

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Hide, QEvent.MouseButtonPress):
            self.stop()
        if obj is self.handle or event.type() != QEvent.Wheel:
            return False

        pixels = event.pixelDelta().y()
        delta = pixels or event.angleDelta().y()
        if not delta:
            return False
        if self.handle.isSliderDown():
            event.accept()
            return True
        self.handle.ani.stop()
        current = self.bar.value()
        base = current
        # Only accumulate wheel notches in the current direction. Touchpad
        # pixels already include inertia and should track the fingers directly.
        if not pixels and self.timer.isActive() and (self._target - current) * delta < 0:
            base = self._target
        target = max(self.bar.minimum(), min(self.bar.maximum(), base - delta))
        if target == current:
            self.timer.stop()
            # At the end of a nested table, let its parent take over.
            event.ignore()
            return True
        if pixels or not animations_enabled():
            self.timer.stop()
            self.bar.setValue(target)
        else:
            self._target = target
            if not self.timer.isActive():
                self._position = current
                self._last = monotonic()
                self.timer.start()
        event.accept()
        return True

    def _advance(self):
        now = monotonic()
        # Decay by elapsed time so a slow paint doesn't extend the animation.
        remaining = (self._target - self._position) * exp(-(now - self._last) / .042)
        self._last = now
        self._position = self._target - int(remaining)
        if self._position == self._target:
            self.timer.stop()
        self.bar.setValue(self._position)
