"""Offline Qt regression for rapid wheels, dragging and recycled ranking rows."""
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ['APPDATA'] = tempfile.mkdtemp(prefix='Seraphine-scroll-')
sys.path.insert(0, str(ROOT / 'Seraphine'))
os.chdir(ROOT / 'Seraphine')
from app.common.qt_runtime import configure_platform_plugins
configure_platform_plugins()
from PyQt5.QtCore import Qt, QEvent, QPoint, QPointF, QObject
from PyQt5.QtGui import QMouseEvent, QWheelEvent
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QLabel
from app.view.opgg_build_interface import BuildInterface
from app.view.opgg_tier_interface import TierInterface


def wheel(view, angle=0, pixels=0):
    event = QWheelEvent(QPointF(15, 15), QPointF(15, 15), QPoint(0, pixels),
                        QPoint(0, angle), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
    app.sendEvent(view.viewport(), event)
    return event.isAccepted()


def exercise(view, motion):
    bar = view.verticalScrollBar()
    assert bar.maximum() >= 1200
    # Replay two overlapping notches without relying on the OS timer cadence.
    with patch('app.components.tactical_scroll.animations_enabled', return_value=True), \
            patch('app.components.tactical_scroll.perf_counter') as clock:
        bar.setValue(0)
        clock.return_value = 0.
        assert wheel(view, -120)
        positions = []
        for ms in range(5, 76, 5):
            clock.return_value = ms / 1000
            motion._advance()
            positions.append(bar.value())
        assert positions[-1] == 60 and positions[0] <= 1
        assert all(0 < y - x <= 7 for x, y in zip(positions, positions[1:]))
        assert wheel(view, -120)
        for ms, expected in [(80, 66), (150, 180), (260, 240)]:
            clock.return_value = ms / 1000
            motion._advance()
            assert bar.value() == expected, (ms, bar.value())
        assert not motion.timer.isActive()
    with patch('app.components.tactical_scroll.animations_enabled', return_value=False):
        bar.setValue(0)
        assert wheel(view, -120) and bar.value() == 120
    bar.setValue(0)
    for _ in range(10):
        wheel(view, -120)
        QTest.qWait(6)
    assert 0 < bar.value() < 1200, 'A continuous wheel burst must move before it ends'
    before = bar.value()
    wheel(view, 120)
    QTest.qWait(400)
    assert bar.value() == max(0, before - 120), 'Reverse must drop pending forward motion'

    bar.setValue(300)
    wheel(view, -120)
    wheel(view, pixels=17)
    QTest.qWait(100)
    assert bar.value() == 283
    wheel(view, -120)
    handle = view.delegate.vScrollBar
    start = handle.handle.geometry().center()
    end = start + QPoint(0, 35)
    QTest.mousePress(handle, Qt.LeftButton, pos=start)
    wheel(view, -120)
    app.sendEvent(handle, QMouseEvent(QEvent.MouseMove, QPointF(end), Qt.NoButton,
                                      Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(handle, Qt.LeftButton, pos=end)
    dragged = bar.value()
    QTest.qWait(300)
    assert dragged > 283 and bar.value() == dragged

    wheel(view, -120)
    bar.setValue(0)
    QTest.qWait(80)
    assert bar.value() == 0
    assert not wheel(view, 120)
    bar.setValue(bar.maximum())
    wheel(view, 120)
    view.hide()
    QTest.qWait(60)
    assert bar.value() == bar.maximum()
    view.show()
    app.processEvents()


app = QApplication([])
tier = TierInterface()
tier.setAttribute(Qt.WA_DontShowOnScreen)
tier.resize(640, 530)
tier.show()
ranking = tier.tierList
ranking.setAccount('scroll-fixture')
ranking.toggleFavorite(1)
rows = [dict(championId=i, name=f'英雄{i}', rank=i, tier=2, source='tencent-101',
             winRate=i / 200, pickRate=.1, banRate=None,
             counters=[dict(championId=i + 1, name=f'克制{i + 1}')]) for i in range(1, 171)]
ranking.updateList(rows)
app.processEvents()
view = ranking.scrollArea
initial = [view.indexWidget(view.model().index(i)) for i in sorted(view._openRows)]
assert initial[0].favorite
exercise(view, view.wheel)
visible = [view.indexWidget(view.model().index(i)) for i in sorted(view._openRows)]
assert set(initial) & set(visible), 'Same-layout scrollbar jumps should reuse the row widgets'
for item in visible:
    hero = item.championId
    assert hero > 150 and item.championIcon.hero == hero
    assert item.counterIcons[0].hero == hero + 1
    assert item.nameLabel.text() == f'英雄{hero}'
    assert item.winRateLabel.text() == f'{hero / 200:.2%}'
    assert not item.favorite and f'英雄{hero}' in item.favoriteButton.toolTip()
visible[0].favoriteButton.click()
assert visible[0].championId in ranking.preferences.favorites
wheel(view, 120)
ranking.filterChampions('championId', [1])
QTest.qWait(100)
assert view.verticalScrollBar().value() == 0 and view.indexWidget(view.model().index(0)).favorite


class WatchLabels(QObject):
    def eventFilter(self, widget, event):
        if event.type() == QEvent.Show and isinstance(widget, QLabel) and widget.isWindow():
            stray.append(widget.text())
        return False


stray, watcher = [], WatchLabels()
app.installEventFilter(watcher)
ranking.updateList([dict(row, mayhem=True, counters=[], pickRate=.1 if i % 2 else None)
                    for i, row in enumerate(rows)])
app.processEvents()
app.removeEventFilter(watcher)
assert not stray, 'Mayhem cells must never appear as temporary top-level windows'
assert view.viewport().testAttribute(Qt.WA_OpaquePaintEvent)
for i in (0, 1):
    editor = view.indexWidget(view.model().index(i))
    assert editor.pickRateLabel.isVisible()
    assert editor.pickRateLabel.text() == ('10.00%' if i else '--')
    for key in ('tierLabel', 'winRateLabel', 'pickRateLabel'):
        label = getattr(editor, key)
        title = getattr(ranking.titleBar, 'rankLabel' if key == 'tierLabel' else key)
        assert abs(label.mapTo(ranking, label.rect().center()).x()
                   - title.mapTo(ranking, title.rect().center()).x()) <= 2
ranking.updateList([dict(row, source='kr', tier=(i // 10) % 5) for i, row in enumerate(rows)])
app.processEvents()
for offset in (335, 550, 903, 2100, 0):
    view.verticalScrollBar().setValue(offset)
    app.processEvents()
    for i in view._openRows:
        editor = view.indexWidget(view.model().index(i))
        level = (i // 10) % 5
        assert editor.type == f'tier{level}' and editor.championId == i + 1
        assert editor.tierLabel.pixmap().toImage() == editor._tierBadge(level).toImage()
        assert editor.y() == 45 * i - offset
ranking.hide()
tier.analysis.show()
table = tier.analysis.table
table.setRowCount(80)
app.processEvents()
wheel(table, -120)
QTest.qWait(350)
assert table.verticalScrollBar().value() == 120
tier.hide()

build = BuildInterface()
build.setAttribute(Qt.WA_DontShowOnScreen)
build.resize(640, 530)
build.scrollWidget.setMinimumHeight(2600)
build.show()
app.processEvents()
exercise(build.scrollArea, build.wheel)
build.mayhemBuild.show()
table = build.mayhemBuild.table
table.setRowCount(100)
app.processEvents()
wheel(table, -120)
QTest.qWait(350)
assert table.verticalScrollBar().value() == 120
build.hide()
print('PASS: rapid wheel, reversal, pixel input, drag, reset, hiding and recycled champion controls')
