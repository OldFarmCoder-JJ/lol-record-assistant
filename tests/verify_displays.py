"""Offline display matrix. No physical monitor changes or foreground windows."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
os.environ['APPDATA'] = tempfile.mkdtemp(prefix='Seraphine-displays-')
sys.path.insert(0, str(ROOT / 'Seraphine'))
os.chdir(ROOT / 'Seraphine')
from app.common.qt_runtime import configure_platform_plugins
configure_platform_plugins()
from PyQt5.QtCore import Qt, QRect, QRectF, QPoint, QPointF
from PyQt5.QtGui import QWheelEvent
from PyQt5.QtWidgets import QApplication
from app.common.display import client_screen, tactical_rect
from app.common.util import getLolClientWindowPos
from app.components.tactical_scroll import frame_interval
from app.view.opgg_tier_interface import TierInterface


def display(x, y, w, h, scale=1):
    screen = Mock()
    screen.geometry.return_value = QRect(x, y, w, h)
    screen.devicePixelRatio.return_value = scale
    return screen


primary = display(0, 0, 1920, 1080)
for scale in (1, 1.25, 1.5, 1.75, 2):
    for x, y in [(-3840, -320), (1920, 75), (0, -2160)]:
        other = display(x, y, round(3840 / scale), round(2160 / scale), scale)
        native = QRectF(x + 80 * scale, y + 160 * scale, 960 * scale, 540 * scale)
        screen, rect = client_screen(native, [primary, other], primary)
        assert screen is other and rect == QRectF(x + 80, y + 160, 960, 540)
        area = screen.geometry().adjusted(0, 0, 0, -40)
        panel = tactical_rect(area, rect)
        assert area.contains(panel) and panel.x() == x + 1040
assert client_screen(None, [primary], primary) == (primary, None)
assert client_screen(QRectF(9000, 0, 10, 10), [primary], primary) == (primary, None)
for area in [QRect(0, 40, 1366, 728), QRect(-1280, 0, 1280, 680), QRect(0, 0, 600, 500)]:
    for rect in (None, QRectF(-1500, -200, 1280, 719), QRectF(800, 1500, 900, 505)):
        assert area.contains(tactical_rect(area, rect))
with patch('win32gui.FindWindow', return_value=2), patch('win32gui.IsIconic', return_value=False), \
        patch('win32gui.GetWindowRect', side_effect=[(0, 0, 0, 0), OSError(), (5, 5, 1285, 724)]):
    assert getLolClientWindowPos() is None and getLolClientWindowPos() is None
    assert getLolClientWindowPos().height() == 719

app = QApplication([])
tier = TierInterface()
tier.setAttribute(Qt.WA_DontShowOnScreen)
tier.resize(640, 530)
tier.show()
tier.tierList.updateList([dict(championId=i, name=str(i), rank=i, tier=i % 5,
                              winRate=.51, pickRate=.12, banRate=.1) for i in range(1, 51)])
app.processEvents()
view = tier.tierList.scrollArea
bar = view.verticalScrollBar()


def notch():
    event = QWheelEvent(QPointF(40, 30), QPointF(40, 30), QPoint(), QPoint(0, -120),
                        Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    app.sendEvent(view.viewport(), event)
    assert event.isAccepted()


assert frame_interval(None) == 17
with patch.object(view, 'screen', return_value=primary), \
        patch('app.components.tactical_scroll.animations_enabled', return_value=True), \
        patch('app.components.tactical_scroll.perf_counter') as clock:
    for rate, ms in [(0, 17), (float('nan'), 17), (30, 33), (59.94, 17), (60, 17), (75, 13),
                     (90, 11), (120, 8), (144, 7), (165, 6), (200, 5), (240, 4), (360, 3)]:
        primary.refreshRate.return_value = rate
        bar.setValue(0)
        clock.return_value = 0
        notch()
        assert view.wheel.timer.interval() == ms
        for ts in range(ms, 151, ms):
            clock.return_value = ts / 1000
            view.wheel._advance()
            assert abs(bar.value() - 120 * (ts/150)**2 * (3 - 2*ts/150)) <= .51
        clock.return_value = .2
        view.wheel._advance()
        assert bar.value() == 120 and not view.wheel.timer.isActive()
    primary.refreshRate.return_value = 60
    notch()
    clock.return_value = .25
    view.wheel._advance()
    primary.refreshRate.return_value = 144
    notch()
    assert view.wheel.timer.interval() == 7
    clock.return_value = .49
    view.wheel._advance()
    assert bar.value() == 360 and not view.wheel.timer.isActive()
    primary.refreshRate.side_effect = RuntimeError('display unplugged')
    assert frame_interval(primary) == 17
tier.hide()
print('PASS: mixed-DPI placement, missing client, 30-360 Hz, screen change and delayed frames')
