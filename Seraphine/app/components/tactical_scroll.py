"""Vertical wheel handling for the tactical center's Fluent scroll areas."""
from collections import deque
from time import perf_counter

from PyQt5.QtCore import QEvent, QObject, Qt, QTimer
from app.common.qt_runtime import animations_enabled


class TacticalScroll(QObject):
    """Keep one frame timer running even when wheel events arrive faster than frames."""

    DURATION = .150

    def __init__(self, area, delegate):
        super().__init__(area)
        self.bar = area.verticalScrollBar()
        self.handle = delegate.vScrollBar
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self._steps = deque()
        self.timer.timeout.connect(self._advance)
        self.bar.valueChanged.connect(self._positionChanged)
        self.bar.rangeChanged.connect(self.stop)
        self.handle.installEventFilter(self)
        # Run before Fluent's wheel queue. Leave horizontal events to Fluent.
        area.viewport().installEventFilter(self)

    def stop(self):
        self.timer.stop()
        self._steps.clear()
        self.handle.ani.stop()

    def _positionChanged(self, value):
        if self.timer.isActive() and value != self._position:
            self.stop()  # Keyboard, drag or application navigation.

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
        if self.timer.isActive():
            if not pixels and (self._target - current) * delta < 0:
                base = self._target
            else:
                self.stop()
        target = max(self.bar.minimum(), min(self.bar.maximum(), base - delta))
        if target == current:
            self.stop()
            # At the end of a nested table, let its parent take over.
            event.ignore()
            return True
        if pixels or not animations_enabled():
            self.stop()
            self.bar.setValue(target)
        elif target != base:
            # Each notch has its own start time. New input adds velocity
            # gradually, without restarting the motion of earlier notches.
            self._steps.append((perf_counter(), target - base))
            self._target = target
            if not self.timer.isActive():
                self._position = current
                screen = self.parent().screen()
                hz = screen.refreshRate() if screen else 60
                self.timer.start(round(1000 / max(60, min(200, hz))))
        event.accept()
        return True

    def _advance(self):
        # Python 3.11 monotonic() on Windows advances in 15.6 ms jumps.
        # Use the high-resolution clock and round only the combined position.
        now = perf_counter()
        remaining = 0.0
        while self._steps and now - self._steps[0][0] >= self.DURATION:
            self._steps.popleft()
        for start, distance in self._steps:
            t = (now - start) / self.DURATION
            remaining += distance * (1 - t) ** 2 * (1 + 2 * t)
        self._position = self._target - round(remaining)
        if self._position == self._target:
            self.stop()
        self.bar.setValue(self._position)
