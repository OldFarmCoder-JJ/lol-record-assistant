import sys
import win32api
import traceback
import asyncio
import time
import copy
from datetime import datetime
from pathlib import Path

from qasync import asyncSlot, asyncClose
from PyQt5.QtGui import QColor, QPainter, QIcon, QShowEvent
from PyQt5.QtCore import Qt, pyqtSignal, QRect, QEvent, QSignalBlocker
from PyQt5.QtWidgets import (QHBoxLayout, QStackedWidget, QWidget, QLabel,
                             QFrame, QVBoxLayout, QSizePolicy,
                             QApplication, QListWidgetItem)


from app.common.icons import Icon
from app.lol.connector import connector, gameIconCachePath
from app.lol.game_session import PLAYING
from app.lol.opgg import opgg
from app.lol.champions import ChampionAlias
from app.lol.rift_analysis import bp_snapshot
from app.lol.draft_review import DraftReview
from app.lol.personal_history import normalize_game
from app.view.draft_review_dialog import DraftReviewDialog
from app.view.draft_board import DraftHeading, DraftList, PICK_ROLE
from app.lol.draft_follow import DraftFollow, draft_target, selection_flow
from app.lol.draft_master import locked_teams, recommend, identify_opponent, own_locked_pick
from app.lol.draftgap import jungle_picks, lane_shares, newer_patch, patch_key, team_fit
from app.lol.ranking_cache import RankingCache
from app.lol.draft_availability import DraftAvailability
from app.common.logger import logger
from app.common.config import qconfig, cfg, LOCAL_PATH, VERSION
from app.common.style_sheet import StyleSheet
from app.common.signals import signalBus
from app.common.util import getLolClientWindowPos
from app.common.qfluentwidgets import (FramelessWindow, isDarkTheme, BackgroundAnimationWidget,
                                       FluentTitleBar,  ComboBox, BodyLabel, Pivot,
                                       IndeterminateProgressRing, PushButton, SearchLineEdit,
                                       FlyoutViewBase, Flyout, FlyoutAnimationType, CheckBox, CaptionLabel)
from app.view.opgg_tier_interface import TierInterface
from app.view.opgg_build_interface import BuildInterface
from app.view.bp_assistant_widget import ALIASES
from app.view.personal_champions_widget import PersonalChampionsWidget
from app.view.hextech_draft_widget import HextechDraftAssistant

TAG = 'OpggWindow'


class OpggWindowBase(BackgroundAnimationWidget, FramelessWindow):
    def __init__(self, parent=None):
        self._isMicaEnabled = cfg.get(cfg.micaEnabled)
        self._lightBackgroundColor = QColor(243, 243, 243)
        self._darkBackgroundColor = QColor(32, 32, 32)

        super().__init__(parent=parent)

        self.setTitleBar(FluentTitleBar(self))
        self.setMicaEffectEnabled(self._isMicaEnabled)
        self.setContentsMargins(0, 36, 0, 0)

        self.titleBar.hBoxLayout.setContentsMargins(14, 0, 0, 0)
        self.titleBar.maxBtn.setVisible(False)

        qconfig.themeChangedFinished.connect(self._onThemeChangedFinished)

    def setCustomBackgroundColor(self, light, dark):
        self._lightBackgroundColor = QColor(light)
        self._darkBackgroundColor = QColor(dark)
        self._updateBackgroundColor()

    def _normalBackgroundColor(self):
        if not self.isMicaEffectEnabled():
            return self._darkBackgroundColor if isDarkTheme() else self._lightBackgroundColor

        return QColor(0, 0, 0, 0)

    def _onThemeChangedFinished(self):
        if self.isMicaEffectEnabled():
            self.windowEffect.setMicaEffect(self.winId(), isDarkTheme())

    def paintEvent(self, e):
        super().paintEvent(e)
        painter = QPainter(self)
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.backgroundColor)
        painter.drawRect(self.rect())

    def setMicaEffectEnabled(self, isEnabled: bool):
        """ set whether the mica effect is enabled, only available on Win11 """
        if sys.platform != 'win32' or sys.getwindowsversion().build < 22000:
            return

        self._isMicaEnabled = isEnabled

        if isEnabled:
            self.windowEffect.setMicaEffect(self.winId(), isDarkTheme())
        else:
            self.windowEffect.removeBackgroundEffect(self.winId())

        self.setBackgroundColor(self._normalBackgroundColor())

    def isMicaEffectEnabled(self):
        return self._isMicaEnabled

    def setStaysOnTopEnabled(self, enable: bool):
        if bool(self.windowFlags() & Qt.WindowStaysOnTopHint) == enable:
            return
        isMinimized = self.isMinimized()
        isVisiable = self.isVisible()

        if enable:
            flag = self.windowFlags() | Qt.WindowType.WindowStaysOnTopHint
        else:
            flag = self.windowFlags() & ~Qt.WindowType.WindowStaysOnTopHint

        self.setWindowFlags(flag)

        self.windowEffect.enableBlurBehindWindow(self.winId())
        self.windowEffect.addWindowAnimation(self.winId())

        if sys.platform == 'win32' and sys.getwindowsversion().build >= 22000:
            self.windowEffect.addShadowEffect(self.winId())

        if not isMinimized and isVisiable:
            # Restoring visibility after setWindowFlags must not activate us.
            previous = self.testAttribute(Qt.WA_ShowWithoutActivating)
            self.setAttribute(Qt.WA_ShowWithoutActivating, True)
            super().show()
            self.setAttribute(Qt.WA_ShowWithoutActivating, previous)
        elif isVisiable and isMinimized:
            self.showMinimized()
            self.setWindowState(self.windowState() | Qt.WindowMinimized)

    def show(self):
        self.activateWindow()
        self.setWindowState(self.windowState() & ~
                            Qt.WindowMinimized | Qt.WindowActive)
        self.showNormal()


class OpggWindow(OpggWindowBase):
    def __init__(self, parent=None):
        super().__init__()

        self.vBoxLayout = QVBoxLayout(self)

        self.filterLayout = QHBoxLayout()
        self.searchButton = PushButton(Icon.SEARCH, '找英雄')
        self.pageNav = Pivot()
        self.rankButton = self.pageNav.addItem('ranking', '英雄排行', lambda: self.__onToggleButtonClicked(0))
        self.guideButton = self.pageNav.addItem('guide', '英雄攻略', lambda: self.__onToggleButtonClicked(1))
        self.guideButton.setToolTip('在排行中点选英雄，查看该英雄的攻略')
        self.modeComboBox = ComboBox()
        self.regionComboBox = ComboBox()
        self.tierComboBox = ComboBox()
        self.positionComboBox = ComboBox()
        self.bpRevision = 0
        self.draftEpoch = 0
        self._jungleOptions = None
        self.bpLoading = False
        self._draftWindowOpened = False
        self.clientLane = None
        self.loadRevision = 0
        self._loadTasks = set()
        self._stopping = False
        self.requestedInterface = None
        self.requestedMode = 'ranked'
        self.draftFollow = DraftFollow(cfg.get(cfg.autoFollowDraft))
        self.currentDraftFlow = None
        self.currentDraftSession = None
        self._draftAvailabilityKey = None
        self._draftAvailabilityRevision = 0
        self._pickableTask = None
        self.rankingCache = RankingCache(LOCAL_PATH + '/cache/rankings')
        self.personalStats = PersonalChampionsWidget(
            lambda id: connector.manager.getChampionNameById(id) if connector.manager else str(id),
            opgg.getBPChampionIcon)
        self.review = DraftReview(Path(LOCAL_PATH) / 'bp-review')
        self.reviewTask = None
        self.reviewDialog = DraftReviewDialog(self)
        self.riftDraftSeen = False
        self.reviewEntry = PushButton('BP大师 · 等待峡谷选人  |  查看复盘')
        self.reviewEntry.clicked.connect(self.openDraftReview)
        self.personalStats.reviewButton.clicked.connect(self.openDraftReview)
        self.reviewDialog.marked.connect(self.markDraftReview)
        self.reviewDialog.refresh.clicked.connect(self.syncDraftResults)
        self.personalButton = self.pageNav.addItem('personal', '我的战绩', self.__openPersonalStats)
        self.pageNav.setItemFontSize(16)
        self.pageNav.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.personalContext = CaptionLabel('双击英雄查看攻略')
        self.personalContext.hide()

        self.debugButton = PushButton()
        self.debugButton.setFixedSize(33, 33)
        self.debugButton.clicked.connect(self.__onDebugButtonClicked)

        self.versionLabel = BodyLabel()

        self.stackedWidget = QStackedWidget()
        self.tierInterface = TierInterface()
        self.buildInterface = BuildInterface()
        self.waitingInterface = WaitingInterface()
        self.errorInterface = ErrorInterface()
        self.homeInterface = HomeInterface()
        self.enemyJungle = ComboBox()
        self.enemyJungle.setAccessibleName('指定敌方对位英雄')
        self.enemyJungle.setToolTip('对面有摇摆英雄时，可从已锁英雄中指定对位')
        self.enemyJungle.hide()
        self.jungleOrder = ComboBox()
        self.jungleOrder.addItem('动态推荐', userData='dynamic')
        self.jungleOrder.addItem('按双服估算', userData='regional')
        self.jungleOrder.addItem('按原版估算', userData='original')
        self.jungleOrder.setAccessibleName('打野推荐排序')
        self.jungleOrder.hide()
        self.masterList = DraftList()
        self.masterList.hide()
        self._shownPicks = ()
        self._duelKey = self._duelTask = None
        self._gapTier = self._gapTask = self._gapInputs = None
        self._gapRefreshAt = 0
        self._gapStatus = ''
        self._pairVersion = self._pairTask = self._pairData = None
        self._pairRefreshAt = 0
        self._duelRows = {}
        self._duelSource = ''
        self._iconTasks = {}
        self.ownGuide = PushButton()
        self.ownGuide.hide()
        self.ownGuide.clicked.connect(self.openOwnGuide)
        self.masterLabel = DraftHeading(self.enemyJungle, self.jungleOrder)
        self.masterLabel.hide()
        self.statusBar = QWidget()
        status_layout = QHBoxLayout(self.statusBar)
        status_layout.setContentsMargins(4, 0, 4, 0)
        status_layout.setSpacing(8)
        self.rankStatus = CaptionLabel('选人时同步模式和分路')
        self.rankStatus.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.followCheck = CheckBox('自动跟随')
        self.followCheck.setChecked(self.draftFollow.enabled)
        self.followCheck.toggled.connect(self.__onFollowToggled)
        self.retryRankingButton = PushButton('刷新')
        self.retryRankingButton.setFixedWidth(55)
        self.retryRankingButton.clicked.connect(self.__retryRanking)
        status_layout.addWidget(self.rankStatus, 1)
        status_layout.addWidget(self.followCheck)
        status_layout.addWidget(self.retryRankingButton)
        self.statusBar.setFixedHeight(30)

        self.displayedBuildKey = None
        self._buildVersionData = None
        self.displayedRankingKey = None
        self.rankingLoadedAt = 0
        self._displayedTierPayload = None
        self._rankingStatus = None

        self.filterLock = False
        self._pendingFilterToken = None

        self.__initWindow()
        self.__initLayout()
        self.hextechLive = HextechDraftAssistant(self)
        self.draftLayout.insertWidget(0, self.hextechLive.bar)
        QApplication.instance().aboutToQuit.connect(self.stop)
        self.personalStats.setLane(self.positionComboBox.currentData())
        self.personalStats.laneChanged.connect(self.__onPersonalLaneChanged)
        self.positionComboBox.currentIndexChanged.connect(
            lambda _: self.personalStats.setLane(self.positionComboBox.currentData()))
        self.personalStats.championChosen.connect(lambda hero, lane: self.__toChampionBuildInterface(
            hero, 'aram_mayhem' if self.personalStats.queueCombo.currentData() == 'mayhem' else 'ranked',
            'none' if self.personalStats.queueCombo.currentData() == 'mayhem' else lane))
        self.personalStats.historyChanged.connect(self.__onPersonalHistory)
        signalBus.currentSummonerProfileChanged.connect(self.onAccount)

        # self.debugButton.click()
        self.debugButton.setVisible(False)
        self.setHomeInterfaceEnabled(True)
        self.tierInterface.analysis.ruleChanged.connect(self.__analysisRuleChanged)
        self.tierInterface.analysis.championChosen.connect(
            lambda id: self.__toChampionBuildInterface(id, 'ranked', self.positionComboBox.currentData()))
        signalBus.champSelectChanged.connect(self.onChampSelect)
        signalBus.gameStatusChanged.connect(self.onGameStatus)
        signalBus.lolClientEnded.connect(self.clearOpponents)
        signalBus.lolClientChanged.connect(self.clearOpponents)
        self.enemyJungle.currentIndexChanged.connect(self.refreshDraftMaster)
        self.jungleOrder.currentIndexChanged.connect(self.refreshDraftMaster)
        self.tierInterface.tierList.favoriteChanged.connect(self.refreshDraftMaster)
        for combo in (self.modeComboBox, self.regionComboBox, self.positionComboBox, self.tierComboBox):
            combo.currentIndexChanged.connect(self.refreshDraftMaster)
        self.__updateFollowStatus()

    def openOwnGuide(self):
        session = self.currentDraftSession or {}
        hero = own_locked_pick(session)
        if hero:
            self.__toChampionBuildInterface(hero, 'ranked', self.clientLane or self.positionComboBox.currentData())

    def refreshDraftMaster(self, *args):
        session = self.currentDraftSession or {}
        target = draft_target(self.currentDraftFlow, session)
        if target and target['mode'] == 'ranked' and not self.riftDraftSeen:
            self.riftDraftSeen = True
            logger.critical(f"BP draft received: queue={target['queueId']}, lane={target['lane']}, "
                            f"view={self.modeComboBox.currentData()}, visible={self.isVisible()}", TAG)
        if session:
            if not target:
                state = '等待读取选人模式' if not self.currentDraftFlow else '当前模式无峡谷推荐'
            elif target['mode'] != 'ranked':
                state = '当前模式无峡谷推荐'
            elif self.modeComboBox.currentData() != 'ranked':
                state = '切换至峡谷可看推荐'
            elif own_locked_pick(session):
                state = '本人已锁定'
            else:
                state = '选人中'
            self.reviewEntry.setText(f'BP大师 · {state}  |  查看复盘')
        if (not target or target['mode'] != 'ranked' or self.modeComboBox.currentData() != 'ranked'
                or self._stopping or not session):
            self.ownGuide.hide()
            self.masterList.hide()
            self.masterLabel.hide()
            self.enemyJungle.hide()
            self.jungleOrder.hide()
            return
        enemies, allies, assigned, locked = locked_teams(session)
        self.ownGuide.setVisible(locked)
        if locked:
            hero = own_locked_pick(session)
            self.recordDraft(target, assigned or self.positionComboBox.currentData(), [], hero)
            name = connector.manager.getChampionNameById(hero) if connector.manager else str(hero)
            self.ownGuide.setText(f'我选 · {name}   查看符文和出装')
            icon = Path(gameIconCachePath('champion', hero))
            self.ownGuide.setIcon(QIcon(str(icon)) if icon.is_file() else QIcon())
            self.masterList.hide()
            self.masterLabel.hide()
            self.enemyJungle.hide()
            self.jungleOrder.hide()
            return
        lane = assigned or self.positionComboBox.currentData()
        self.jungleOrder.setVisible(lane == 'JUNGLE')
        self.enemyJungle.setVisible(bool(enemies))
        lane_text = self.positionComboBox.itemText(self.positionComboBox.findData(lane))
        tier_list = self.tierInterface.tierList
        rows = []
        payload = self._displayedTierPayload or {}
        if payload and self.displayedRankingKey == self.__rankingKey():
            if payload.get('source') == 'rift-analysis':
                if payload.get('position') == lane:
                    rows = payload.get('legacyRows') or [
                        dict(championId=r['championId'], name=r['name'],
                             rank=i, winRate=r['evidence'].get('cn', {}).get('winRate'),
                             play=r['evidence'].get('cn', {}).get('play'),
                             pickRate=r['evidence'].get('cn', {}).get('pickRate'),
                             icon=r.get('icon'), counters=[{'championId': h} for h in
                                 r['evidence'].get('cn', {}).get('counterIds', [])])
                        for i, r in enumerate(payload['data'], 1)]
            elif isinstance(payload.get('data'), dict):
                rows = payload['data'].get(lane, [])
        lines = []
        picks = []
        if enemies or allies or lane == 'JUNGLE':
            def name(hero):
                return (connector.manager and connector.manager.getChampionNameById(hero)) or str(hero)
            options = (lane, tuple((h, name(h)) for h in sorted(enemies)))
            role = '打野' if lane == 'JUNGLE' else '对位'
            if options != self._jungleOptions:
                previous = self.enemyJungle.currentData() if self._jungleOptions and self._jungleOptions[0] == lane else 0
                with QSignalBlocker(self.enemyJungle):
                    self.enemyJungle.clear()
                    self.enemyJungle.addItem('敌方' + role + ' · 自动识别', userData=0)
                    for hero, label in options[1]:
                        self.enemyJungle.addItem('指定' + role + ' · ' + label, userData=hero)
                    self.enemyJungle.setCurrentIndex(max(0, self.enemyJungle.findData(previous)))
                self._jungleOptions = options
            if lane == 'JUNGLE':
                picks, status = self.jungleSuggestions(session, allies, enemies, tier_list.draftAvailability, name)
                fallback = (self.jungleOrder.currentData() == 'dynamic' and not self._gapInputs
                            and rows and payload.get('version') and opgg.session and not opgg.session.closed)
                if not fallback:
                    self.showMasterPicks(picks)
                    # Only locked players can need fallback data.
                    if picks and picks[0].metrics.fallback:
                        m = picks[0].metrics
                        status += f' · 缺失用原版（国{m.missing_cn}位 / 韩{m.missing_kr}位）'
                    self.masterLabel.present(lane, lane_text, len(enemies), assigned, status)
                    if picks and self.masterLabel.isVisible() and not self.isMinimized():
                        self.recordDraft(target, lane, [[p.hero, p.name] for p in picks])
                    return
                lines.append('双服读取中，暂用打野榜' if self._gapTask else '双服暂缺，暂用打野榜')
            datasets, status = None, ''
            if lane != 'JUNGLE' and rows and payload.get('version'):
                datasets, status = self.pairDatasets(patch_key(payload['version']))
            shares = lane_shares(datasets[0]['championData'], enemies, lane) if datasets else None
            opponent, basis = identify_opponent(session, enemies, self.enemyJungle.currentData(), rows, lane, shares)
            lines.append(f'对位 {name(opponent)}（{basis}）' if opponent else '对位待确认')
            key = (self.regionComboBox.currentData(), self.tierComboBox.currentData(), lane,
                   opponent, payload.get('version')) if opponent and rows and payload.get('version') else None
            if key != self._duelKey:
                if self._duelTask:
                    self._duelTask.cancel()
                self._duelKey, self._duelRows, self._duelSource = key, {}, ''
                if key and opgg.session and not opgg.session.closed:
                    self._duelSource = '查询对位中'
                    self._duelTask = asyncio.create_task(self.loadDuel(key))
            pairs = None
            if datasets:
                pairs = team_fit(datasets, lane, session, allies, enemies, opponent, name)
            if status:
                lines.append(status)
            picks = recommend(lane, enemies, allies, tier_list.draftAvailability,
                              tier_list.preferences, rows, name, opponent, self._duelRows if key else {},
                              pairs=pairs, inferred=basis.startswith('分路推测'))
            if rows:
                source_name = {'global':'全球', 'kr':'韩服', 'cn':'国服', 'consensus':'国服'}.get(
                    self.regionComboBox.currentData(), '')
                lines.append(f'结合分路榜（{source_name}）')
            if key and self._duelSource:
                lines.append(self._duelSource)
            if tier_list.draftAvailability.pickable is None:
                lines.append('可选待确认')
            if not picks:
                lines.append('当前候选里暂无合适推荐')
        else:
            lines.append('等待对面锁定英雄')
        self.showMasterPicks(picks)
        self.masterLabel.present(lane, lane_text, len(enemies), assigned, ' · '.join(lines))
        if self.masterLabel.isVisible() and not self.isMinimized():
            self.recordDraft(target, lane, [[p.hero, p.name] for p in picks])

    def recordDraft(self, target, lane, picks, locked=0):
        owner = self.personalStats.puuid
        if not owner or not target.get('gameId'):
            return
        session = self.currentDraftSession or {}
        local = next((p for p in session.get('myTeam', [])
                      if p.get('cellId') == session.get('localPlayerCellId')), {})
        if local.get('puuid') and local['puuid'] != owner:
            return
        self.review.observe(target['gameId'], target['queueId'], lane, VERSION, picks, locked)

    def renderDraftReview(self):
        self.reviewDialog.render(self.review.rows(), self.personalStats.name_lookup)

    def markDraftReview(self, game, followed):
        self.review.mark(game, followed)
        self.renderDraftReview()

    def openDraftReview(self):
        self.renderDraftReview()
        self.reviewDialog.show()
        self.reviewDialog.raise_()
        self.syncDraftResults()

    def syncDraftResults(self, *args, after_game=False):
        if (not self.personalStats.puuid or connector.lcuSess is None or self._stopping
                or (self.reviewTask and not self.reviewTask.done()) or not self.review.pending()):
            return
        self.reviewTask = asyncio.create_task(self.readDraftResults(self.personalStats.puuid, after_game))

    async def readDraftResults(self, owner, after_game):
        self.reviewDialog.refresh.setEnabled(False)
        try:
            for delay in ((0, 5, 15) if after_game else (0,)):
                await asyncio.sleep(delay)
                if owner != self.personalStats.puuid or self._stopping:
                    return
                pending = self.review.pending()
                if not pending:
                    return
                for game in pending:
                    if owner != self.personalStats.puuid:
                        return
                    try:
                        raw = await asyncio.wait_for(connector.getGameDetailByGameId(game), 4)
                        row = normalize_game(raw, owner)
                    except Exception:
                        continue  # Some clients publish the game only after the results screen.
                    if owner != self.personalStats.puuid:
                        return
                    if row and str(row['gameId']) == str(game):
                        self.review.reconcile([row])
                if self.reviewDialog.isVisible():
                    self.renderDraftReview()
                if not self.review.pending():
                    return
        finally:
            self.reviewDialog.refresh.setEnabled(True)

    def pairDatasets(self, version):
        """Do not delay lane suggestions while the 30-day file loads."""
        if not opgg.assetSession or opgg.assetSession.closed:
            return None, ''
        if version != self._pairVersion or (not self._pairTask and time.monotonic() >= self._pairRefreshAt):
            if self._pairTask:
                self._pairTask.cancel()
            self._pairVersion, self._pairData = version, None
            self._pairTask = asyncio.create_task(self.loadPairs(version))
        if self._pairTask:
            return None, '搭配读取中'
        return self._pairData, '近30天搭配' if self._pairData else '搭配暂缺'

    async def loadPairs(self, version):
        try:
            data = await opgg.draftGapDatasets(version)
            if patch_key(data[0]['version']) != version:
                raise ValueError('版本不一致')
        except asyncio.CancelledError:
            return
        except Exception:
            data = None
        if self._pairTask is asyncio.current_task() and not self._stopping:
            self._pairData = data
            self._pairRefreshAt = time.monotonic() + (900 if data else 60)
            self._pairTask = None
            self.refreshDraftMaster()

    def jungleSuggestions(self, session, allies, enemies, availability, name):
        tier = self.tierComboBox.currentData()
        if not opgg.session or opgg.session.closed:
            return [], '等待统计服务连接'
        if tier != self._gapTier or (not self._gapTask and time.monotonic() >= self._gapRefreshAt):
            if self._gapTask:
                self._gapTask.cancel()
            self._gapTier, self._gapInputs = tier, None
            self._gapStatus = '正在读取 DraftGap、腾讯101和 OP.GG'
            self._gapTask = asyncio.create_task(self.loadJungleInputs(tier))
        if not self._gapInputs:
            return [], self._gapStatus
        manual = self.enemyJungle.currentData()
        order = self.jungleOrder.currentData()
        preferences = self.tierInterface.tierList.preferences if order == 'dynamic' else None
        picks, opponents = jungle_picks(self._gapInputs, session, allies, enemies, manual, availability, name,
                                       order == 'original', preferences=preferences)
        enemy = next((h for h, role in opponents if role == '1'), None)
        status = 'DraftGap ' + self._gapInputs[0]['version']
        if order == 'regional':
            status += ' · 国韩等权'
        if enemy:
            status += ' · 敌方打野' + ('（手动）' if enemy == manual else '（模型分路）') + name(enemy)
        if not picks:
            status += ' · 暂无符合双服数据和可选条件的英雄'
        return picks, status

    async def loadJungleInputs(self, tier):
        try:
            inputs = await opgg.jungleDraftInputs(tier)
            if (self.displayedRankingKey == self.__rankingKey() and self.modeComboBox.currentData() == 'ranked'
                    and newer_patch((self._displayedTierPayload or {}).get('version'), inputs[0]['version'])):
                raise ValueError('双服尚未同步到当前排行版本')
            status, ttl = '', 900
        except asyncio.CancelledError:
            return
        except Exception as error:
            inputs, ttl = None, 30
            status = '双服估算暂缺 · ' + (str(error) or '读取超时')
        if not self._stopping and self._gapTask is asyncio.current_task():
            self._gapInputs, self._gapStatus = inputs, status
            self._gapRefreshAt = time.monotonic() + ttl
            self._gapTask = None
            self.refreshDraftMaster()

    async def loadDuel(self, key):
        try:
            rows, source = await asyncio.wait_for(opgg.draftLaneMatchups(*key), 12)
            status = source + '同路对局' if rows else '无对位样本'
        except asyncio.CancelledError:
            return
        except Exception:
            rows, status = {}, '对位统计暂缺'
        if self._duelKey == key and not self._stopping:
            self._duelRows, self._duelSource = rows, status
            self.refreshDraftMaster()

    def showMasterPicks(self, picks):
        self.masterList.setVisible(bool(picks))
        if tuple(picks) == self._shownPicks:
            return
        self._shownPicks = tuple(picks)
        scroll = self.masterList.verticalScrollBar().value()
        self.masterList.clear()
        for index, pick in enumerate(picks, 1):
            path = Path(pick.icon) if pick.icon else Path(gameIconCachePath('champion', pick.hero))
            if not path.is_file():
                path = Path(gameIconCachePath('champion', pick.hero))
            details = '\n'.join(filter(None, (pick.reason, pick.explanation or pick.familiarity)))
            item = QListWidgetItem(f'{index}. {pick.name}　{pick.stats}\n{details}')
            item.setData(Qt.UserRole, pick.hero)
            item.setData(PICK_ROLE, pick)
            item.setToolTip(item.text())
            item.setIcon(QIcon(str(path) if path.is_file() else 'app/resource/images/champion-0.png'))
            self.masterList.addItem(item)
            if not path.is_file() and pick.hero not in self._iconTasks and connector.lcuSess and opgg.assetSession:
                self._iconTasks[pick.hero] = asyncio.create_task(self.loadMasterIcon(pick.hero))
        self.masterList.fitRows(picks)
        self.masterList.verticalScrollBar().setValue(scroll)

    async def loadMasterIcon(self, hero):
        try:
            icon = QIcon(await opgg.getBPChampionIcon(hero))
            for i in range(self.masterList.count()):
                item = self.masterList.item(i)
                if item.data(Qt.UserRole) == hero:
                    item.setIcon(icon)
        except Exception:
            pass
        finally:
            self._iconTasks.pop(hero, None)

    def onAccount(self, profile):
        previous = self.personalStats.puuid
        if previous and isinstance(profile, dict) and profile.get('puuid') not in (None, '', previous):
            self.clearOpponents()
        self.tierInterface.tierList.setAccount(profile)
        self.personalStats.setAccount(profile)
        if previous != self.personalStats.puuid:
            self.syncDraftResults()
        self.refreshDraftMaster()
        if (self.personalStats.puuid and self.personalStats.puuid != previous
                and connector.lcuSess is not None
                and time.time() - self.personalStats.data.get('updated', 0) > 300):
            self.personalStats.requestRefresh()

    def __onPersonalHistory(self, records):
        self.review.set_account(self.personalStats.puuid)
        self.review.reconcile(records)
        if self.reviewDialog.isVisible():
            self.renderDraftReview()
        self.tierInterface.tierList.setAccount(self.personalStats.puuid)
        self.tierInterface.tierList.setRecent(records)
        self.refreshDraftMaster()

    def __updateFollowStatus(self):
        paused = self.draftFollow.enabled and self.draftFollow.suspended
        self.followCheck.setText('跟随已暂停' if paused else '自动跟随')
        self.followCheck.setToolTip('本局已手动改选，自动跟随暂停；取消后重新勾选可恢复，下次选人也会恢复。' if paused else
            '选人时跟随已识别的游戏模式和本人分路；手动改选后本局暂停，不改变游戏里的选择。')

    def __manualDraftSelection(self):
        self.draftFollow.user_override()
        self.__updateFollowStatus()

    def __onModeChanged(self, index):
        if not self.filterLock:
            self.__manualDraftSelection()
            self.__onFilterTextChanged(index)

    def __onPositionChanged(self, index):
        if not self.filterLock:
            self.__manualDraftSelection()
            self.__onFilterTextChanged(index)

    def __onOtherFilterChanged(self, index):
        if not self.filterLock:
            self.__onFilterTextChanged(index)

    def __onFollowToggled(self, enabled):
        cfg.set(cfg.autoFollowDraft, enabled)
        self.draftFollow.set_enabled(enabled)
        self.__updateFollowStatus()
        if enabled:
            if self.currentDraftFlow and self.currentDraftSession:
                self.__applyDraftFollow(self.currentDraftFlow, self.currentDraftSession)
            else:
                self.__loadCurrentBP()

    def __applyDraftFollow(self, flow, session, revision=None):
        target = self.draftFollow.observe(flow, session, revision=revision)
        self.__updateFollowStatus()
        if target is None:
            return
        blockers = [QSignalBlocker(self.modeComboBox), QSignalBlocker(self.positionComboBox),
                    QSignalBlocker(self.personalStats)]
        self.__setComboBoxCurrentData(self.modeComboBox, target['mode'])
        if target['lane']:
            self.__setComboBoxCurrentData(self.positionComboBox, target['lane'])
            self.personalStats.setLane(target['lane'])
        del blockers
        self.requestedMode = target['mode']
        self.__configureMode(target['mode'], self.regionComboBox.currentData())
        self.hextechLive.refreshBar()
        if self.stackedWidget.currentWidget() is not self.personalStats:
            self.__refreshRanking()

    def clearOpponents(self, *args):
        self._draftWindowOpened = False
        self.setStaysOnTopEnabled(False)
        self.riftDraftSeen = False
        self.reviewEntry.setText('BP大师 · 等待峡谷选人  |  查看复盘')
        self.bpRevision += 1
        self.loadRevision += 1
        self.clientLane = None
        self.currentDraftFlow = self.currentDraftSession = None
        self.draftEpoch += 1
        self._jungleOptions = self._duelKey = None
        self.draftFollow.reset()
        if self.reviewTask:
            self.reviewTask.cancel()
            self.reviewTask = None
        self.personalStats.disconnect()
        self.tierInterface.tierList.setAccount('')
        self.__updateFollowStatus()
        self.tierInterface.tierList.setOpponents(())
        self.clearDraftAvailability()

    def clearDraftAvailability(self):
        self._draftAvailabilityRevision += 1
        self._draftAvailabilityKey = None
        if self._pickableTask:
            self._pickableTask.cancel()
            self._pickableTask = None
        self.tierInterface.tierList.setDraftAvailability(DraftAvailability())
        self.ownGuide.hide()
        self.masterLabel.hide()
        self.masterList.hide()
        self.enemyJungle.hide()
        self.jungleOrder.hide()

    def updateDraftAvailability(self, session):
        state = DraftAvailability.from_session(session)
        key = (session.get('gameId'), session.get('localPlayerCellId'), state.banned, state.picked)
        if key == self._draftAvailabilityKey:
            return  # Ignore timer/hover chatter instead of polling the client repeatedly.
        self.clearDraftAvailability()
        self._draftAvailabilityKey = key
        self.tierInterface.tierList.setDraftAvailability(state)
        if connector.lcuSess is not None and not session.get('benchEnabled') and not self._stopping:
            revision = self._draftAvailabilityRevision
            self._pickableTask = asyncio.create_task(self.loadDraftAvailability(session, revision))

    async def loadDraftAvailability(self, session, revision):
        try:
            await asyncio.sleep(.15)  # Coalesce closely spaced ban/pick events.
            pickable = await asyncio.wait_for(connector.getPickableChampionIds(), 3)
            if revision == self._draftAvailabilityRevision and not self._stopping:
                self.tierInterface.tierList.setDraftAvailability(
                    DraftAvailability.from_session(session, pickable))
                self.refreshDraftMaster()
        except (Exception, asyncio.CancelledError):
            pass  # Optional endpoint: bans/picks stay visible, ownership stays unknown.

    def __initWindow(self):
        desktop = QApplication.desktop().availableGeometry()
        # Don't let the fixed size exceed the actual screen (e.g. 1366x768
        # laptops have ~728px of usable height) -- same issue fixed for the
        # main window.
        self.setFixedSize(min(640, desktop.width()),
                          min(826, desktop.height()))
        self.setWindowIcon(QIcon("app/resource/images/tactics.png"))
        self.setWindowTitle("英雄排行与攻略")

        self.modeComboBox.addItem(
            self.tr("Ranked"), icon="app/resource/images/sr-victory.png", userData='ranked')
        # 海克斯大乱斗（ARAM: Mayhem，queue 2400）
        # 官网海克斯数据由独立适配器读取，不替代成普通大乱斗数据。
        self.modeComboBox.addItem(
            self.tr("ARAM: Mayhem"), icon="app/resource/images/ha-victory.png", userData='aram_mayhem')

        self.regionComboBox.addItem(
            self.tr("All regions"), icon="app/resource/images/global.svg", userData="global")
        self.regionComboBox.addItem(
            self.tr("Korea"), icon="app/resource/images/kr.svg", userData="kr")
        self.regionComboBox.addItem('国服', userData='cn')
        self.regionComboBox.addItem('三服共强', userData='consensus')
        self.regionComboBox.setToolTip('国服：腾讯 101；全球/韩服：OP.GG；三服共强：同版本同分路比较')

        self.tierComboBox.addItem(
            self.tr("All"), icon="app/resource/images/UNRANKED.svg", userData="all")
        self.tierComboBox.addItem(
            self.tr("Gold -"), icon="app/resource/images/GOLD.svg", userData="ibsg")
        self.tierComboBox.addItem(
            self.tr("Gold +"), icon="app/resource/images/GOLD.svg", userData="gold_plus")
        self.tierComboBox.addItem(
            self.tr("Platinum +"), icon="app/resource/images/PLATINUM.svg", userData="platinum_plus")
        self.tierComboBox.addItem(
            self.tr("Emerald +"), icon="app/resource/images/EMERALD.svg", userData="emerald_plus")
        self.tierComboBox.addItem(
            self.tr("Diamond +"), icon="app/resource/images/DIAMOND.svg", userData="diamond_plus")
        self.tierComboBox.addItem(
            self.tr("Master"), icon="app/resource/images/MASTER.svg", userData="master")
        self.tierComboBox.addItem(self.tr(
            "Master +"), icon="app/resource/images/MASTER.svg", userData="master_plus")
        self.tierComboBox.addItem(
            self.tr("Grandmaster"), icon="app/resource/images/GRANDMASTER.svg", userData="grandmaster")
        self.tierComboBox.addItem(self.tr(
            "Challenger"), icon="app/resource/images/CHALLENGER.svg", userData="challenger")

        self.positionComboBox.addItem(
            self.tr("Top"), "app/resource/images/icon-position-top.svg", "TOP")
        self.positionComboBox.addItem(
            self.tr("Jungle"), "app/resource/images/icon-position-jng.svg", "JUNGLE")
        self.positionComboBox.addItem(
            self.tr("Mid"), "app/resource/images/icon-position-mid.svg", "MID")
        self.positionComboBox.addItem(
            self.tr("Bottom"), "app/resource/images/icon-position-bot.svg", "ADC")
        self.positionComboBox.addItem(
            self.tr("Support"), "app/resource/images/icon-position-sup.svg", "SUPPORT")

        self.__setComboBoxCurrentData(
            self.tierComboBox, cfg.get(cfg.opggTier))
        self.__setComboBoxCurrentData(
            self.regionComboBox, cfg.get(cfg.opggRegion))
        self.__setComboBoxCurrentData(
            self.positionComboBox, cfg.get(cfg.opggPosition))

        self.modeComboBox.currentIndexChanged.connect(
            self.__onModeChanged)
        self.regionComboBox.currentIndexChanged.connect(
            self.__onOtherFilterChanged)
        self.tierComboBox.currentIndexChanged.connect(
            self.__onOtherFilterChanged)
        self.positionComboBox.currentIndexChanged.connect(
            self.__onPositionChanged)

        self.searchButton.clicked.connect(self.__onSearchButtonClicked)

        signalBus.toOpggBuildInterface.connect(
            self.__toChampionBuildInterface)

    def __setComboBoxCurrentData(self, comboBox: ComboBox, data) -> int:
        """
        这 `ComboBox` 居然没提供通过 `userData` 设置当前项的函数，我帮它实现一个

        虽然这函数是 $O(n)$ 的，但 `ComboBox` 提供的 `setCurrentText()` 也是 $O(n)$ 的 ^^
        """

        index = comboBox.findData(data)
        if index >= 0:
            comboBox.setCurrentIndex(index)
        return index

    def __initLayout(self):
        navigation = QHBoxLayout()
        navigation.addWidget(self.pageNav)
        navigation.addStretch()
        navigation.addWidget(self.reviewEntry)
        navigation.addWidget(self.personalContext)
        self.filterLayout.setSpacing(6)
        for box, name in ((self.modeComboBox, '游戏模式'), (self.positionComboBox, '分路'),
                          (self.regionComboBox, '统计地区'), (self.tierComboBox, '段位')):
            box.setAccessibleName(name)
            self.filterLayout.addWidget(box)
        self.filterLayout.addStretch()
        self.filterLayout.addWidget(self.searchButton)
        self.filterLayout.addWidget(self.debugButton)

        self.draftPanel = QWidget()
        self.draftLayout = QVBoxLayout(self.draftPanel)
        self.draftLayout.setContentsMargins(0, 0, 0, 0)
        self.draftLayout.setSpacing(3)
        self.statusBar.layout().insertWidget(1, self.versionLabel)

        self.stackedWidget.addWidget(self.tierInterface)
        self.stackedWidget.addWidget(self.buildInterface)
        self.stackedWidget.addWidget(self.waitingInterface)
        self.stackedWidget.addWidget(self.errorInterface)
        self.stackedWidget.addWidget(self.homeInterface)
        self.stackedWidget.addWidget(self.personalStats)

        self.vBoxLayout.setAlignment(Qt.AlignTop)
        self.vBoxLayout.setContentsMargins(8, 2, 8, 6)
        self.vBoxLayout.setSpacing(4)
        self.vBoxLayout.addLayout(navigation)
        self.vBoxLayout.addLayout(self.filterLayout)
        self.vBoxLayout.addWidget(self.statusBar)
        self.vBoxLayout.addWidget(self.draftPanel)
        self.draftLayout.addWidget(self.ownGuide, 0, Qt.AlignLeft)
        self.draftLayout.addWidget(self.masterLabel)
        self.draftLayout.addWidget(self.masterList)
        self.vBoxLayout.addWidget(self.stackedWidget, 1)

        # addWidget emits currentChanged for the first page. Until the layouts
        # above own the controls, setVisible(True) would open top-level windows.
        self.stackedWidget.currentChanged.connect(self.__onStackedWidgetCurrentChanged)
        self.__onStackedWidgetCurrentChanged()

    @asyncSlot()
    async def __openPersonalStats(self):
        if self.stackedWidget.currentWidget() is self.personalStats:
            return
        self._pendingFilterToken = None
        self.loadRevision += 1
        self.personalStats.setMode(self.modeComboBox.currentData())
        self.setCurrentInterface(self.personalStats)
        if (connector.lcuSess is not None and self.personalStats.needsRefresh()
                and (self.personalStats.task is None or self.personalStats.task.done())):
            self.personalStats.requestRefresh()

    def __onPersonalLaneChanged(self,lane):
        if lane == 'ALL' or self.positionComboBox.currentData()==lane:
            return
        self.__manualDraftSelection()
        blocker=QSignalBlocker(self.positionComboBox)
        self.positionComboBox.setCurrentIndex(self.positionComboBox.findData(lane))
        del blocker

    @asyncSlot(int)
    async def __onToggleButtonClicked(self, index):
        target = self.tierInterface if index == 0 else self.buildInterface
        if target is self.tierInterface:
            await self.showRanking()
        elif not self.buildInterface.getCurrentChampionId():
            await self.showRanking()
            if self.stackedWidget.currentWidget() is self.tierInterface:
                self.pageNav.setCurrentItem('ranking')
                self.__onSearchButtonClicked()
        else:
            await self.__toChampionBuildInterface(
                self.buildInterface.getCurrentChampionId(), self.modeComboBox.currentData(),
                self.positionComboBox.currentData())

    def __onStackedWidgetCurrentChanged(self):
        widget = self.stackedWidget.currentWidget()
        personal = widget is self.personalStats
        home = widget is self.homeInterface
        self.pageNav.setVisible(not home)
        self.reviewEntry.setVisible(not personal)
        self.draftPanel.setVisible(not personal)
        self.statusBar.setVisible(not personal and not home)
        self.retryRankingButton.setVisible(not home and not personal)
        self.__configureFilterVisibility()
        self.setComboBoxesEnabled(not home)
        self.searchButton.setVisible(widget is self.tierInterface)
        target = self.requestedInterface if widget in (self.waitingInterface, self.errorInterface) else widget
        route = 'personal' if personal else 'guide' if target is self.buildInterface else 'ranking'
        self.pageNav.setCurrentItem(route)

    def __configureFilterVisibility(self):
        widget = self.stackedWidget.currentWidget()
        personal = widget is self.personalStats
        browsing = widget not in (self.personalStats, self.homeInterface)
        ranked = self.modeComboBox.currentData() == 'ranked'
        self.modeComboBox.setVisible(browsing)
        for box in (self.regionComboBox, self.tierComboBox, self.positionComboBox):
            box.setVisible(ranked and browsing)
        self.personalContext.setVisible(personal)
        self.setWindowTitle('战术中心')

    def __onSearchButtonClicked(self):
        # 点击之后弹出的搜索框是空白的，让下方的所有英雄重新显示出来比较符合直觉
        self.tierInterface.tierList.showAllChampions()
        self.tierInterface.analysis.search.clear()

        view = SearchLineEditFlyout()
        Flyout.make(view, self.searchButton, self, isDeleteOnClose=True)
        view.textChanged.connect(self.__onSearchLineTextChanged)

        # 点一下搜索按钮之后，自动让弹出的搜索框获得焦点，可以少点一次鼠标
        view.searchLineEdit.setFocus()

    def __onSearchLineTextChanged(self, text):
        if not self.tierInterface.analysis.isHidden():
            self.tierInterface.analysis.search.setText(text)
            return
        if text == '':
            self.tierInterface.tierList.showAllChampions()
            return

        if ChampionAlias.isAvailable():
            ids = ChampionAlias.getChampionIdsByAliasFuzzily(text)
            self.tierInterface.tierList.filterChampions('championId', ids)
        else:
            self.tierInterface.tierList.filterChampions('name', text)

    def setComboBoxesEnabled(self, enabled):
        self.rankButton.setEnabled(enabled)
        self.guideButton.setEnabled(enabled)
        self.searchButton.setEnabled(enabled)
        self.modeComboBox.setEnabled(enabled)
        self.regionComboBox.setEnabled(enabled)
        self.tierComboBox.setEnabled(enabled)
        self.positionComboBox.setEnabled(enabled)
        self.personalButton.setEnabled(enabled)

    def onChampSelect(self, session, flow=None, follow_revision=None):
        if self.draftFollow.phase in PLAYING and (flow or {}).get('phase') != 'ChampSelect':
            return
        # Connector emits the LCU WebSocket event envelope, not just its data.
        if isinstance(session, dict) and session.get('eventType') == 'Delete':
            self.onGameStatus('None')
            return
        if isinstance(session, dict) and isinstance(session.get('data'), dict):
            session = session['data']
        if not isinstance(session, dict) or 'myTeam' not in session:
            return
        if self.draftFollow.is_retired(session.get('gameId')):
            return
        if self.draftFollow.phase == 'ChampSelect':
            live = selection_flow(session)
            detail = flow or self.currentDraftFlow or {}
            detail_game = (detail.get('gameData') or {}).get('gameId')
            if live and (detail.get('phase') != 'ChampSelect' or
                         str(detail_game) != str(live['gameData']['gameId'])):
                flow = live
        self.bpRevision += 1
        opponents, _ = bp_snapshot(session)
        self.tierInterface.tierList.setOpponents(opponents, own_locked_pick(session))
        local = next((p for p in session.get('myTeam') or [] if p.get('cellId')==session.get('localPlayerCellId')), {})
        lane = ALIASES.get((local.get('assignedPosition') or '').lower())
        self.clientLane = lane
        old_game = (self.currentDraftSession or {}).get('gameId')
        if old_game and session.get('gameId') and old_game != session['gameId']:
            self.currentDraftFlow = None
            self._jungleOptions = None
            self.draftEpoch += 1
        self.currentDraftSession = session
        self.updateDraftAvailability(session)
        if flow is not None:
            self.currentDraftFlow = flow
            # A fresh GET also recovers a missed WebSocket phase transition.
            # Reads started before a phase/manual change cannot reset that state.
            if (follow_revision is not None and follow_revision == self.draftFollow.revision
                    and flow.get('phase') == 'ChampSelect'
                    and self.draftFollow.phase not in (None, 'ChampSelect')):
                follow_revision = self.draftFollow.on_phase('ChampSelect')
        if self.currentDraftFlow:
            self.__applyDraftFollow(self.currentDraftFlow, session, follow_revision)
            if (self.draftFollow.phase == 'ChampSelect'
                    and draft_target(self.currentDraftFlow, session)):
                self.showDraftWindowOnce()
        elif connector.lcuSess is not None:
            self.__loadCurrentBP()
        self.refreshDraftMaster()

    @asyncSlot()
    async def __refreshRanking(self):
        await self.showRanking()

    def showDraftWindowOnce(self):
        if not self._draftWindowOpened and cfg.get(cfg.autoShowOpgg):
            self._draftWindowOpened = True
            self.setStaysOnTopEnabled(cfg.get(cfg.enableOpggOnTop))
            self.show()
            self.raise_()
            logger.critical(f"BP draft window opened: visible={self.isVisible()}, minimized={self.isMinimized()}", TAG)

    def onGameStatus(self, phase):
        if phase == 'ChampSelect':
            self.showDraftWindowOnce()
        elif phase in PLAYING:
            # setWindowFlags hides and re-shows a visible window. Hide first,
            # before clearing the flag, so full-screen League keeps focus.
            if self.draftFollow.phase not in PLAYING:
                self.reviewDialog.hide()
                self.hide()
                self._draftWindowOpened = False
                self.setStaysOnTopEnabled(False)
                self.loadRevision += 1
                self._pendingFilterToken = None
                for task in (self._pairTask, self._gapTask, self._duelTask, *self._iconTasks.values()):
                    if task:
                        task.cancel()
                self._pairTask = self._gapTask = self._duelTask = None
                for task in tuple(self._loadTasks):
                    task.cancel()
                self._loadTasks.clear()
                if self.stackedWidget.currentWidget() is self.waitingInterface:
                    self.setCurrentInterface(self.tierInterface)
                    self.setAutoRefreshEnabled(True)
        elif self._draftWindowOpened:
            self._draftWindowOpened = False
            self.setStaysOnTopEnabled(False)
        if phase == 'EndOfGame':
            self.syncDraftResults(after_game=True)
            if self.riftDraftSeen and cfg.get(cfg.autoShowOpgg):
                self.show()
                self.raise_()
            self.riftDraftSeen = False
        if (phase == 'EndOfGame' and self.stackedWidget.currentWidget() is self.personalStats
                and connector.lcuSess is not None):
            self.personalStats.requestRefresh()
        self.bpRevision += 1
        if phase != self.draftFollow.phase:
            self.draftEpoch += 1
            self._jungleOptions = self._duelKey = None
        self.draftFollow.on_phase(phase)
        self.__updateFollowStatus()
        if phase == 'ChampSelect':
            if not self.currentDraftSession:
                self.riftDraftSeen = False
                self.reviewEntry.setText('BP大师 · 等待读取选人信息  |  查看复盘')
            self.__loadCurrentBP()
        else:
            if phase in ('Lobby', 'Matchmaking', 'ReadyCheck'):
                self.riftDraftSeen = False
            state = {
                'InProgress': '对局中', 'GameStart': '对局中',
                'WaitingForStats': '等待结算', 'PreEndOfGame': '等待结算',
                'EndOfGame': '对局已结束',
            }.get(phase, '等待峡谷选人')
            self.reviewEntry.setText(f'BP大师 · {state}  |  查看复盘')
            self.clientLane = None
            self.currentDraftFlow = self.currentDraftSession = None
            self.tierInterface.tierList.setOpponents(())
            self.clearDraftAvailability()

    @asyncSlot()
    async def __loadCurrentBP(self):
        if self.bpLoading or connector.lcuSess is None:
            return
        self.bpLoading = True
        revision = self.bpRevision
        epoch = self.draftEpoch
        follow_revision = self.draftFollow.revision
        try:
            flow = await asyncio.wait_for(connector.getGameflowSession(), 3)
            if flow.get('phase') != 'ChampSelect':
                return
            session = await asyncio.wait_for(connector.getChampSelectSession(), 3)
            if epoch != self.draftEpoch:
                return
            if revision != self.bpRevision:
                # Picks/timer updates can arrive during both GETs. Keep the newer
                # WebSocket session and attach the gameflow of this same draft.
                session = self.currentDraftSession
                if not draft_target(flow, session) and not (
                        session and self.draftFollow.phase == 'ChampSelect' and selection_flow(session)):
                    return
            self.onChampSelect(session, flow=flow, follow_revision=follow_revision)
        except (Exception, asyncio.CancelledError):
            pass  # WebSocket updates still provide the next snapshot.
        finally:
            self.bpLoading = False

    @asyncSlot()
    async def __analysisRuleChanged(self):
        if not self.filterLock and self.stackedWidget.currentWidget() is self.tierInterface:
            await self.updateAndSwitchTo(self.tierInterface, self.tierInterface)

    def setCurrentInterface(self, widget: QWidget):
        self.stackedWidget.setCurrentWidget(widget)

    def setAutoRefreshEnabled(self, enabled):
        """
        设置界面是否随着 Combo Box 的改变而自动刷新

        用于想要一次性设置多个 Combo Box 的值之后再刷新的场景
        """

        self.filterLock = not enabled
        if not enabled:
            self._pendingFilterToken = None

    def __onFilterTextChanged(self, _):
        token = object()
        self._pendingFilterToken = token
        self.__loadFilters(token)

    @asyncSlot(object)
    async def __loadFilters(self, token):
        # Coalesce selector callbacks queued in the same event-loop turn. An
        # explicit awaited load consumes them instead of being superseded by one.
        if self.filterLock or token is not self._pendingFilterToken:
            return
        self._pendingFilterToken = None

        mode = self.modeComboBox.currentData()
        mode_changed = mode != self.requestedMode
        self.requestedMode = mode

        current = self.stackedWidget.currentWidget()
        if mode_changed:
            current = self.tierInterface
        elif current is self.personalStats:
            if mode == 'ranked':
                return
            current = self.tierInterface
        elif current not in (self.tierInterface, self.buildInterface):
            current = self.requestedInterface or self.tierInterface

        await self.updateAndSwitchTo(current, current)

    @asyncSlot(int, str, str)
    async def __toChampionBuildInterface(self, championId, mode, pos):
        self.setAutoRefreshEnabled(False)
        self.buildInterface.setCurrentChampionId(championId)
        if mode:
            self.__setComboBoxCurrentData(self.modeComboBox, mode)
        if pos:
            self.__setComboBoxCurrentData(self.positionComboBox, pos)
        target_mode = self.modeComboBox.currentData()
        key = (target_mode, self.regionComboBox.currentData(),
               'all' if target_mode == 'aram_mayhem' else self.tierComboBox.currentData(), championId,
               'none' if target_mode == 'aram_mayhem' else self.positionComboBox.currentData())
        if key == self.displayedBuildKey:
            self._pendingFilterToken = None
            self.loadRevision += 1
            self.requestedInterface = self.buildInterface
            self.requestedMode = self.modeComboBox.currentData()
            self.setAutoRefreshEnabled(True)
            self.setCurrentInterface(self.buildInterface)
            if self._buildVersionData:
                self.__setVersionLabel(self._buildVersionData)
            return

        current = self.stackedWidget.currentWidget()
        await self.updateAndSwitchTo(current, self.buildInterface)

    async def showRanking(self):
        """Navigation reuses an exact, recently loaded view, including its scroll position."""
        if self._stopping:
            return
        if (self.displayedRankingKey == self.__rankingKey()
                and time.time() - self.rankingLoadedAt < self.rankingCache.fresh_for):
            self._pendingFilterToken = None
            self.loadRevision += 1
            self.requestedInterface = self.tierInterface
            self.requestedMode = self.modeComboBox.currentData()
            self.setAutoRefreshEnabled(True)
            self.setCurrentInterface(self.tierInterface)
            if self._rankingStatus:
                self.rankStatus.setText(self._rankingStatus[0])
                self.rankStatus.setToolTip(self._rankingStatus[1])
                if '正在更新' in self.rankStatus.text():
                    self.__setRankingStatus(self.rankStatus.text().replace('正在更新', '点击刷新可更新'),
                                            '已返回当前筛选条件的缓存；点击刷新可重新请求。')
            # The build page may have replaced the shared version label.
            self.__setVersionLabel(self._displayedTierPayload)
            return
        await self.updateAndSwitchTo(self.tierInterface, self.tierInterface)

    def __setRankingStatus(self, text, tooltip):
        self.rankStatus.setText(text)
        self.rankStatus.setToolTip(tooltip)
        self._rankingStatus = (text, tooltip)

    async def updateAndSwitchTo(self, current, to):
        if self._stopping:
            return
        task = asyncio.current_task()
        self._loadTasks.add(task)
        try:
            return await self.__loadAndSwitchTo(current, to)
        except asyncio.CancelledError:
            # qasync's older slot wrapper reports CancelledError as an unhandled
            # callback exception. Handle cancellations on game start and exit.
            if not self._stopping and task in self._loadTasks:
                raise
        finally:
            self._loadTasks.discard(task)

    def stop(self):
        self._stopping = True
        if self._pairTask:
            self._pairTask.cancel()
        if self._gapTask:
            self._gapTask.cancel()
        if self.reviewTask:
            self.reviewTask.cancel()
        if self._duelTask:
            self._duelTask.cancel()
        for task in tuple(self._iconTasks.values()):
            task.cancel()
        self.clearDraftAvailability()
        self.loadRevision += 1
        self._pendingFilterToken = None
        self.hextechLive.stop()
        self.personalStats.stop()
        for task in tuple(self._loadTasks):
            task.cancel()

    async def __loadAndSwitchTo(self, current, to):
        """加载最新选择；等待期间允许改选，较早请求的结果和错误均丢弃。"""
        self._pendingFilterToken = None

        # 如果是在出错的界面请求的更新，则需要知道是因为刷新了啥才进入到的出错界面
        if to is self.errorInterface:
            # 将目标界面置为进入错误界面之前的界面
            to = self.errorInterface.getFromInterface()
        if to not in (self.tierInterface, self.buildInterface):
            to = self.tierInterface
        self.loadRevision += 1
        revision = self.loadRevision
        selection = self.__filterKey()
        self.requestedInterface = to
        self.requestedMode = self.modeComboBox.currentData()
        # filterLock only batches synchronous selector changes, never network waits.
        self.setAutoRefreshEnabled(True)
        cache_key = self.__rankingKey() if to is self.tierInterface else None
        if to is not self.tierInterface:
            self.setCurrentInterface(self.waitingInterface)
            self.rankStatus.setText('正在读取攻略…')
        cached = None
        if cache_key:
            # Keep the table in place for fast local hits. Only show the
            # full loading page on a miss or if disk I/O is noticeably slow.
            self.rankStatus.setText('正在读取排行…')
            def show_waiting():
                if self.__requestCurrent(revision, selection) and self.displayedRankingKey != cache_key:
                    self.setCurrentInterface(self.waitingInterface)
            delay = asyncio.get_running_loop().call_later(.08, show_waiting)
            try:
                cached = await asyncio.to_thread(self.rankingCache.get, cache_key)
            finally:
                delay.cancel()
        if not self.__requestCurrent(revision, selection):
            return
        if cached:
            try:
                if not self.__applyTierPayload(cached['payload'], revision, selection):
                    return
            except (KeyError, TypeError, ValueError, AttributeError):
                cached = None
        if cached:
            self.setCurrentInterface(self.tierInterface)
            stamp = datetime.fromtimestamp(cached['storedAt']).strftime('%m-%d %H:%M')
            self.rankingLoadedAt = cached['storedAt']
            self.__setRankingStatus('缓存 ' + stamp + ' · 正在更新',
                '当前筛选条件的本地缓存；统计日期和数据版本见右上角。')
        elif cache_key:
            self.setCurrentInterface(self.waitingInterface)
            self.rankStatus.setText('正在读取排行…')

        try:
            # 尝试刷新当前的界面
            loaded_selection = await self.__updateInterface(to, revision)

            # 让转圈消失，显示界面
            if to is self.buildInterface and self.__requestCurrent(revision, loaded_selection or selection):
                self.setCurrentInterface(to)
                self.rankStatus.setText('已读取 · ' + datetime.now().strftime('%H:%M'))
                self.rankStatus.setToolTip('统计日期和数据版本见右上角；刷新可重新请求数据。')
        except Exception as e:
            if not self.__requestCurrent(revision, selection):
                return
            if cached:
                if not self.__applyTierPayload(cached['payload'], revision, selection, force=True):
                    return
                self.setCurrentInterface(self.tierInterface)
                stamp = datetime.fromtimestamp(cached['storedAt']).strftime('%m-%d %H:%M')
                self.rankingLoadedAt = cached['storedAt']
                self.__setRankingStatus('暂用缓存 ' + stamp + ' · 更新失败，可重试',
                    '仅保留当前筛选条件的缓存。' + str(e)[:160])
                return
            stack = traceback.format_exc()
            logger.error(f"Get OPGG data failed, {stack}\n{e}", TAG)

            # 记录一下是想要进入到哪个界面时加载出错了
            self.errorInterface.setFromInterface(to)
            if self.modeComboBox.currentData() == 'aram_mayhem':
                self.errorInterface.content.setText(
                    '海克斯大乱斗数据加载失败，请检查网络或稍后重试。\n'
                    '未使用普通大乱斗数据替代。\n' + str(e)[:180])
            elif self.regionComboBox.currentData() in ('cn', 'consensus'):
                self.errorInterface.content.setText(
                    '峡谷数据加载失败，请检查网络、段位或版本是否可用。\n' + str(e)[:180])
            else:
                self.errorInterface.content.setText(self.tr('Please check your network connection'))

            # 显示出错的界面
            self.setCurrentInterface(self.errorInterface)
            self.rankStatus.setText('读取失败 · 点击刷新重试')
        finally:
            if revision == self.loadRevision:
                self.setAutoRefreshEnabled(True)

    def __filterKey(self):
        return tuple(box.currentData() for box in (self.modeComboBox, self.regionComboBox,
                                                   self.tierComboBox, self.positionComboBox))

    def __rankingKey(self):
        mode = self.modeComboBox.currentData()
        analysis = self.tierInterface.analysis
        if mode == 'aram_mayhem':
            return self.rankingCache.make_key(mode, 'cn', 'all', 'none')
        return self.rankingCache.make_key(mode, self.regionComboBox.currentData(),
            self.tierComboBox.currentData(), self.positionComboBox.currentData(),
            fraction=analysis.fraction.currentData(), only_strong=analysis.strongOnly.isChecked(),
            strict=analysis.strict.isChecked() and self.regionComboBox.currentData() == 'consensus')

    def __applyTierPayload(self, payload, revision, selection, *, force=False, from_service=False):
        if not self.__requestCurrent(revision, selection):
            return False
        key = self.__rankingKey()
        if not force and self.displayedRankingKey == key and self._displayedTierPayload == payload:
            self.__setVersionLabel(payload)
            return True
        # Disk snapshots are decoded into private objects. Network payloads
        # are shared by the service's LRU and need their own copy.
        data = copy.deepcopy(payload) if from_service else payload
        mode = self.modeComboBox.currentData()
        self.__configureMode(mode, self.regionComboBox.currentData())
        if data.get('source') == 'rift-analysis':
            self.tierInterface.showAnalysis(data, context=key)
        else:
            self.tierInterface.showAnalysis(None)
            rows = data['data'][self.positionComboBox.currentData()] if mode == 'ranked' else data['data']
            self.tierInterface.tierList.updateList(rows, context=key)
        self.__setVersionLabel(data)
        previous = (self._gapInputs[0].get('version') if self._gapInputs
                    else (self._displayedTierPayload or {}).get('version'))
        if mode == 'ranked' and newer_patch(data.get('version'), previous):
            # A ranking rollover should not wait out the previous jungle TTL.
            opgg.invalidateRanking('kr', 'ranked', self.tierComboBox.currentData())
            self._gapRefreshAt = 0
            if self._gapTask:
                self._gapTask.cancel()
                self._gapTask = None
        self.displayedRankingKey = key
        self._displayedTierPayload = data
        self.refreshDraftMaster()
        return True

    @asyncSlot()
    async def __retryRanking(self):
        if self.requestedInterface is self.buildInterface:
            await self.updateAndSwitchTo(self.buildInterface, self.buildInterface)
            return
        mode = self.modeComboBox.currentData()
        region = self.regionComboBox.currentData()
        tier = 'all' if mode == 'aram_mayhem' else self.tierComboBox.currentData()
        invalidate = getattr(opgg, 'invalidateRanking', None)
        if invalidate:
            invalidate(region, mode, tier)
        if mode == 'ranked':
            self._gapRefreshAt = self._pairRefreshAt = 0
            self._duelKey = None
        await self.updateAndSwitchTo(self.tierInterface, self.tierInterface)
        if mode == 'ranked':
            self.refreshDraftMaster()

    def __requestCurrent(self, revision, selection):
        return (revision is None or revision == self.loadRevision) and selection == self.__filterKey()

    async def __updateInterface(self, interface: QWidget, revision=None):
        map = {
            self.tierInterface: self.__updateTierInterface,
            self.buildInterface: self.__updateBuildInterface
        }

        return await map[interface](revision)

    def __setVersionLabel(self, data):
        text = self.tr("Version: ") + data['version']

        if data.get('source') == 'rift-analysis':
            text = data['version'] + (' · 三服' if data['region']=='consensus' else ' · 国服' if data['region']=='cn' else '')
            self.versionLabel.setToolTip(' / '.join(source+': '+date for source,date in data['dates'].items()))
        elif data.get('source') == 'tencent-rift':
            text = data['version'] + ' · 国服'
            self.versionLabel.setToolTip('腾讯 101 统计日期 '+data['statDate'])
        elif data.get('source') == 'tencent-101':
            date = data['statDate']
            text = '国服 · ' + date[4:6] + '-' + date[6:8]
            self.versionLabel.setToolTip('腾讯 101 国服海克斯数据 · 统计日期 ' + date[:4] + '-' + date[4:6] + '-' + date[6:8])
        else:
            self.versionLabel.setToolTip('OP.GG 召唤师峡谷数据')

        self.versionLabel.setText(text)

    def __configureMode(self, mode, region):
        desktop = QApplication.desktop().availableGeometry()
        width = 640
        self.setFixedSize(min(width, desktop.width()), min(826, desktop.height()))
        self.positionComboBox.setToolTip('选择分路查看英雄排行与攻略')
        self.__configureFilterVisibility()

    async def __updateTierInterface(self, revision=None):
        selection = self.__filterKey()
        cache_key = self.__rankingKey()
        mode = self.modeComboBox.currentData()
        region = self.regionComboBox.currentData()
        tier = self.tierComboBox.currentData()
        position = self.positionComboBox.currentData()
        self.__configureMode(mode, region)

        cfg.set(cfg.opggRegion, region)
        cfg.set(cfg.opggTier, tier)
        cfg.set(cfg.opggPosition, position)

        logger.info(
            f"Get tier list: {mode}, {region}, {tier}, {position}", TAG)

        if mode == 'ranked' and region in ('cn', 'consensus'):
            analysis = self.tierInterface.analysis
            data = await opgg.getRiftAnalysis(region, tier, position,
                fraction=analysis.fraction.currentData(), only_strong=analysis.strongOnly.isChecked(),
                strict=analysis.strict.isChecked() and region == 'consensus')
        else:
            data = await opgg.getTierList(region, mode, 'all' if mode == 'aram_mayhem' else tier)

        fetched_at = time.time()
        if not self.__requestCurrent(revision, selection):
            return
        if not self.__applyTierPayload(data, revision, selection, from_service=True):
            return
        # Display a cold result immediately, before persisting/pruning on disk.
        self.setCurrentInterface(self.tierInterface)
        self.rankingLoadedAt = fetched_at
        self.__setRankingStatus('已读取 · ' + datetime.now().strftime('%H:%M'),
                                '统计日期和数据版本见右上角；刷新可重新请求数据。')
        await asyncio.to_thread(self.rankingCache.put, cache_key, data, fetched_at=fetched_at)

    async def __updateBuildInterface(self, revision=None):
        selection = self.__filterKey()
        mode = self.modeComboBox.currentData()
        region = self.regionComboBox.currentData()
        tier = self.tierComboBox.currentData()
        position = self.positionComboBox.currentData()
        championId = self.buildInterface.getCurrentChampionId()
        self.__configureMode(mode, region)

        if mode == 'aram_mayhem':
            position = 'none'
            tier = 'all'

        logger.info(
            f"Get champion build, {mode}, {region}, {tier}, {position}, {championId}", TAG)

        data = await opgg.getChampionBuild(region, mode, championId, position, tier)

        # A slower response for the previous selection must not overwrite a newer hero.
        if (not self.__requestCurrent(revision, selection)
                or championId != self.buildInterface.getCurrentChampionId() or mode != self.modeComboBox.currentData()
                or region != self.regionComboBox.currentData()
                or (mode == 'ranked' and position != self.positionComboBox.currentData())):
            return
        if mode == 'aram_mayhem' and data['data'].get('championId') != championId:
            raise ValueError('强化推荐所属英雄与当前选择不一致。')

        self.buildInterface.updateInterface(data['data'])

        # 若英雄没有在特定位置下的数据，则根据得到的数据重新设置一下位置的 combo box
        if (pos := data['data'].get('summary', {}).get('position', 'none')) != position \
                and mode == 'ranked':

            # 在设置之前需要锁住 combo box changed 的槽函数，防止它自动刷新
            self.setAutoRefreshEnabled(False)
            self.__setComboBoxCurrentData(self.positionComboBox, pos)
            self.setAutoRefreshEnabled(True)

        self.__setVersionLabel(data)
        self._buildVersionData = {key: data[key] for key in ('version', 'source', 'region', 'dates', 'statDate') if key in data}
        self.displayedBuildKey = (mode, region, tier, championId,
                                 self.positionComboBox.currentData() if mode == 'ranked' else 'none')

        return self.__filterKey()

    @asyncSlot(bool)
    async def __onDebugButtonClicked(self, _):
        await opgg.start()
        await connector.autoStart()
        await ChampionAlias.checkAndUpdate()

        await self.initWindow()

    async def initWindow(self):
        await self.updateAndSwitchTo(self.tierInterface, self.tierInterface)

    def showEvent(self, a0: QShowEvent) -> None:
        """在显示的时候，自动显示在客户端正右侧"""
        self.__loadCurrentBP()

        size: QSize = self.size()
        pos = getLolClientWindowPos()

        if not pos:
            self.__moveRightCenter()
            return super().showEvent(a0)

        # 别问为什么要这么算，我也不知道，反正它能跑
        dpi = self.devicePixelRatioF()
        x = pos.right()
        y = pos.center().y() - size.height() * dpi / 2
        rect = QRect(int(x / dpi), int(y / dpi), size.width(), size.height())

        # 如果超出右边界，则直接 return 了
        screenWidth = win32api.GetSystemMetrics(0)
        if (rect.left() + size.width()) * dpi > screenWidth:
            self.__moveRightCenter()
            return super().showEvent(a0)

        self.setGeometry(rect)
        return super().showEvent(a0)

    def __moveRightCenter(self):
        """
        将窗口移动到屏幕最右侧的中心
        """
        desktop = QApplication.desktop().availableGeometry()
        w, h = desktop.width(), desktop.height()
        self.move(w - self.width(), h // 2 - self.height() // 2)

    def setHomeInterfaceEnabled(self, enabeld):
        interface = self.homeInterface if enabeld else self.tierInterface
        self.stackedWidget.setCurrentWidget(interface)

    def eventFilter(self, obj, e: QEvent):
        # Fix #553
        if e.type() == QEvent.Type.MouseButtonRelease:
            self.adjustSize()

        return super().eventFilter(obj, e)

    def closeEvent(self, e):
        # Fix #555
        e.ignore()
        self.hide()


class WaitingInterface(QFrame):
    def __init__(self, parent: QWidget = None):
        super().__init__(parent)

        self.vBoxLayout = QVBoxLayout(self)
        self.processRing = IndeterminateProgressRing()

        self.__initWidget()
        self.__initLayout()

        StyleSheet.OPGG_WAITING_INTERFACE.apply(self)

    def __initWidget(self):
        pass

    def __initLayout(self):
        self.vBoxLayout.setAlignment(Qt.AlignCenter)
        self.vBoxLayout.addWidget(self.processRing, alignment=Qt.AlignCenter)


class ErrorInterface(QFrame):
    def __init__(self, parent: QWidget = None):
        super().__init__(parent)

        self.vBoxLayout = QVBoxLayout(self)
        self.title = QLabel(self.tr("Fetch data failed 😭"))
        self.content = QLabel(self.tr("Please wait and try again"))

        self.fromInterface: QWidget = None

        self.__initWidget()
        self.__initLayout()

        StyleSheet.OPGG_ERROR_INTERFACE.apply(self)

    def setFromInterface(self, interface: QWidget):
        self.fromInterface = interface

    def getFromInterface(self):
        return self.fromInterface

    def __initWidget(self):
        self.title.setObjectName("titleLabel")
        self.content.setObjectName("contentLabel")

    def __initLayout(self):
        self.vBoxLayout.setAlignment(Qt.AlignCenter)
        self.vBoxLayout.addWidget(self.title, alignment=Qt.AlignCenter)
        self.vBoxLayout.addWidget(self.content, alignment=Qt.AlignCenter)


class HomeInterface(QFrame):
    def __init__(self, parent: QWidget = None):
        super().__init__(parent)

        self.vBoxLayout = QVBoxLayout(self)
        self.title = QLabel('登录英雄联盟后，自动载入英雄排行')

        self.__initWidget()
        self.__initLayout()

        StyleSheet.OPGG_HOME_INTERFACE.apply(self)

    def setFromInterface(self, interface: QWidget):
        self.fromInterface = interface

    def getFromInterface(self):
        return self.fromInterface

    def __initWidget(self):
        self.title.setObjectName("titleLabel")

    def __initLayout(self):
        self.vBoxLayout.setAlignment(Qt.AlignCenter)
        self.vBoxLayout.addWidget(self.title, alignment=Qt.AlignCenter)


class SearchLineEditFlyout(FlyoutViewBase):
    textChanged = pyqtSignal(str)

    def __init__(self, parent: QWidget = None):
        super().__init__(parent)

        self.vBoxLayout = QVBoxLayout(self)
        self.searchLineEdit = SearchLineEdit()
        self.vBoxLayout.addWidget(self.searchLineEdit)

        self.searchLineEdit.textChanged.connect(self.textChanged)
        self.searchLineEdit.setPlaceholderText(self.tr("Search champions"))
        self.searchLineEdit.setMinimumWidth(200)
