"""Draft-only bench highlighting. Does not create any in-game window."""
import asyncio

from PyQt5.QtCore import QObject, QTimer
from PyQt5.QtWidgets import QWidget, QHBoxLayout
from qasync import asyncSlot

from app.common.qfluentwidgets import BodyLabel, PushButton
from app.common.signals import signalBus
from app.lol.connector import connector
from app.lol.game_session import PLAYING
from app.lol.draft_follow import selection_flow
from app.lol.hextech_live import is_hextech, draft_choices


class HextechDraftAssistant(QObject):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.bar = QWidget()
        layout = QHBoxLayout(self.bar)
        layout.setContentsMargins(4, 0, 4, 0)
        self.label = BodyLabel('选人时标记备选席 · 按胜率置顶 · 前三名金框')
        layout.addWidget(self.label, 1)
        self.rankButton = PushButton('返回排行')
        self.rankButton.clicked.connect(self.showRanking)
        layout.addWidget(self.rankButton)
        self.active = False
        self.phase = ''
        self.choices = {}
        self.revision = 0
        self.pollTask = None
        self.timer = QTimer(self)
        self.timer.setInterval(2000)
        self.timer.timeout.connect(self.schedulePoll)
        self.timer.start()
        signalBus.champSelectChanged.connect(self.onDraft)
        signalBus.gameStatusChanged.connect(self.onPhase)
        signalBus.lolClientEnded.connect(self.reset)
        signalBus.lolClientChanged.connect(lambda _: self.reset())
        window.modeComboBox.currentIndexChanged.connect(self.refreshBar)
        window.stackedWidget.currentChanged.connect(self.refreshBar)
        self.refreshBar()

    def refreshBar(self, *args):
        visible = self.window.modeComboBox.currentData() == 'aram_mayhem'
        self.bar.setVisible(visible and self.window.stackedWidget.currentWidget() is not self.window.personalStats)
        self.rankButton.setVisible(self.window.stackedWidget.currentWidget() is not self.window.tierInterface)
        self.window.tierInterface.tierList.setAvailable(self.choices if self.active and visible else {})

    def reset(self):
        self.revision += 1
        self.timer.setInterval(2000)
        self.active = False
        self.phase = ''
        self.choices = {}
        self.label.setText('选人时标记备选席 · 按胜率置顶 · 前三名金框')
        self.refreshBar()

    def onPhase(self, phase):
        self.revision += 1
        if phase != 'ChampSelect':
            self.reset()
        else:
            self.timer.setInterval(2000)
        self.phase = phase
        if phase in PLAYING:
            # Keep a slow recovery path if the websocket misses the end.
            self.timer.setInterval(20000)
            if self.pollTask and not self.pollTask.done() and self.pollTask is not asyncio.current_task():
                self.pollTask.cancel()
            return
        self.schedulePoll()

    def onDraft(self, event):
        if self.phase in PLAYING:
            return
        self.revision += 1
        if event.get('eventType') == 'Delete':
            self.onPhase('None')
            return
        session = event.get('data', event)
        if not isinstance(session, dict) or 'myTeam' not in session:
            return
        entering = self.phase != 'ChampSelect'
        self.phase = 'ChampSelect'
        if self.active:
            self.applyDraft(session)
        elif entering:
            self.schedulePoll()

    def applyDraft(self, session):
        _, self.choices = draft_choices(session)
        self.label.setText(f'备选席 + 当前英雄 {len(self.choices)} 位 · 胜率置顶 · 前三名金框')
        self.label.setToolTip('队友英雄不计入直接可选；换人以客户端实际可操作状态为准。')
        self.refreshBar()

    @asyncSlot()
    async def showRanking(self):
        if self.window.stackedWidget.currentWidget() is self.window.waitingInterface:
            return
        self.rankButton.setEnabled(False)
        try:
            await self.window.showRanking()
        finally:
            self.rankButton.setEnabled(True)

    def schedulePoll(self):
        if (connector.lcuSess is not None
                and (self.pollTask is None or self.pollTask.done())):
            self.pollTask = asyncio.create_task(self.poll())

    async def poll(self):
        revision = self.revision
        epoch = self.window.draftEpoch
        try:
            # The phase endpoint is small and stays available between games.
            phase = await asyncio.wait_for(connector.getGameStatus(), 3)
            if not phase.isalpha() or epoch != self.window.draftEpoch:
                return
            if revision != self.revision and (phase != 'ChampSelect' or self.phase in PLAYING):
                return
            if phase != self.window.draftFollow.phase:
                if phase in PLAYING or self.window.draftFollow.phase in PLAYING:
                    # Also restore the main window's match state on missed events.
                    signalBus.gameStatusChanged.emit(phase)
                    return
                self.window.onGameStatus(phase)
            if phase != self.phase:
                self.timer.setInterval(20000 if phase in PLAYING else 2000)
            self.phase = phase
            if phase != 'ChampSelect':
                if self.active:
                    self.reset()
                return
            epoch = self.window.draftEpoch
            follow_revision = self.window.draftFollow.revision
            session = await asyncio.wait_for(connector.getChampSelectSession(), 3)
            if epoch != self.window.draftEpoch or 'myTeam' not in session:
                return
            if revision != self.revision:
                newer = self.window.currentDraftSession
                if not newer or newer.get('gameId') != session.get('gameId'):
                    return
                session = newer
            flow = selection_flow(session)
            if flow is None:
                flow = await asyncio.wait_for(connector.getGameflowSession(), 3)
                if epoch != self.window.draftEpoch or revision != self.revision or flow.get('phase') != phase:
                    return
            if self.window.draftFollow.is_retired(session.get('gameId')):
                return
            self.phase = phase
            self.window.onChampSelect(session, flow=flow, follow_revision=follow_revision)
            self.active = is_hextech(flow)
            if self.active:
                self.applyDraft(session)
            else:
                self.choices = {}
                self.refreshBar()
        except asyncio.CancelledError:
            return
        except Exception:
            if revision == self.revision:
                self.choices = {}
                self.refreshBar()
                self.label.setText('暂未读到备选席，等待客户端更新')

    def stop(self):
        self.timer.stop()
        if self.pollTask and not self.pollTask.done():
            self.pollTask.cancel()
