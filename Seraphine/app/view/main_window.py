import sys
import traceback
import time
from pathlib import Path

import pyperclip

import asyncio
from aiohttp.client_exceptions import ClientConnectorError
from qasync import asyncClose, asyncSlot
from PyQt5.QtCore import Qt, pyqtSignal, QSize, QEasingCurve, QEvent
from PyQt5.QtGui import QIcon, QImage, QCursor
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon

from app.common.qfluentwidgets import (NavigationItemPosition, InfoBar, InfoBarPosition, Action,
                                       FluentWindow, MessageBox, SmoothScrollArea,
                                       ToolTipFilter, FluentIcon, ToolTipPosition, FluentWindowBase)

from app.view.start_interface import StartInterface
from app.view.setting_interface import SettingInterface
from app.view.career_interface import CareerInterface
from app.view.search_interface import SearchInterface
from app.view.game_info_interface import GameInfoInterface
from app.view.auxiliary_interface import AuxiliaryInterface
from app.view.opgg_window import OpggWindow
from app.common.util import github, lolProcesses, getLoLPathByRegistry, hasLolClient
from app.components.avatar_widget import NavigationAvatarWidget
from app.components.temp_system_tray_menu import TmpSystemTrayMenu
from app.common.icons import Icon
from app.common.qt_runtime import animations_enabled
from app.common.config import cfg, VERSION, BETA
from app.common.logger import logger
from app.common.signals import signalBus
from app.components.message_box import (UpdateMessageBox, NoticeMessageBox,
                                        ExceptionMessageBox)
from app.lol.exceptions import (SummonerGamesNotFound, RetryMaximumAttempts,
                                SummonerNotFound, SummonerNotInGame, SummonerRankInfoNotFound)
from app.lol.listener import (LolProcessExistenceListener, StoppableThread)
from app.lol.connector import connector
from app.lol.game_session import GameFocusLog, PLAYING, IDLE, maintenanceAllowed
from app.lol.tools import (parseAllyGameInfo, parseGameInfoByGameflowSession,
                           getAllyOrderByGameRole, getTeamColor, autoBan, autoPick,
                           autoComplete, autoSwap, autoTrade, ChampionSelection,
                           SERVERS_NAME, SERVERS_SUBSET, showOpggBuild, autoShow,
                           autoSetSummonerSpell, isStatsEnabledForQueue)
from app.lol.aram import AramBuff
from app.lol.champions import ChampionAlias
from app.lol.opgg import opgg

import threading

TAG = "MainWindow"


class MainWindow(FluentWindow):
    mainWindowHide = pyqtSignal(bool)
    showUpdateMessageBox = pyqtSignal(dict)
    showNoticeMessageBox = pyqtSignal(str)
    checkUpdateFailed = pyqtSignal()
    noNewVersion = pyqtSignal()
    fetchNoticeFailed = pyqtSignal()

    def __init__(self):
        super().__init__()

        logger.critical(f"Seraphine started, version: {BETA or VERSION}", TAG)

        self.__initConfig()
        self.__initWindow()
        self.__initSystemTray()

        # create sub interface
        self.startInterface = StartInterface(self)
        self.careerInterface = CareerInterface(self)
        self.searchInterface = SearchInterface(self)
        self.gameInfoInterface = GameInfoInterface(self)
        self.auxiliaryFuncInterface = AuxiliaryInterface(self)
        self.settingInterface = SettingInterface(self)

        logger.critical("Seraphine interfaces initialized", TAG)

        # create listener
        self.isClientProcessRunning = False
        self.processListener = LolProcessExistenceListener(self)
        self.checkUpdateThread = StoppableThread(
            target=self.checkUpdate, parent=self)
        self.checkNoticeThread = StoppableThread(
            target=lambda: self.checkNotice(False), parent=self)

        self.currentSummoner = None

        self._phase = None
        self._gameLoad = None
        self._reconnectTask = None
        self.focusLog = GameFocusLog(self)
        cfg.logGameFocus.valueChanged.connect(
            lambda enabled: self.focusLog.setEnabled(enabled and self._phase in PLAYING))
        self.isTrayExit = False
        self.championSelection = ChampionSelection()

        self.lastTipsTime = time.time()
        self.lastTipsType = None

        self.__initInterface()
        self.__initNavigation()
        self.__conncetSignalToSlot()
        self.opggWindow = OpggWindow()
        self.__autoStartLolClient()
        self.__initListener()
        logger.critical("Seraphine initialized", TAG)

        try:
            _, playing = lolProcesses()
        except OSError:
            playing = False
        if not QSystemTrayIcon.isSystemTrayAvailable() or (
                not cfg.get(cfg.enableSilent) and not (playing and cfg.get(cfg.enableGameStartMinimize))):
            self.show()

    def __initConfig(self):
        folders = cfg.get(cfg.lolFolder)
        if isinstance(folders, str):
            folders = [folders] if folders and Path(folders) != Path.cwd() else []
            cfg.set(cfg.lolFolder, folders)
        if not folders or not hasLolClient(folders[0]):
            folder = next((path for path in folders[1:] if hasLolClient(path)), None)
            self.__setLolInstallFolder(folder or getLoLPathByRegistry())

    def __initInterface(self):
        self.__lockInterface()

        self.startInterface.setObjectName("startInterface")
        self.careerInterface.setObjectName("careerInterface")
        self.searchInterface.setObjectName("searchInterface")
        self.gameInfoInterface.setObjectName("gameInfoInterface")
        self.auxiliaryFuncInterface.setObjectName("auxiliaryFuncInterface")
        self.settingInterface.setObjectName("settingInterface")

    def __initNavigation(self):
        pos = NavigationItemPosition.SCROLL

        self.navigationInterface.addSeparator(NavigationItemPosition.TOP)

        self.addSubInterface(
            self.startInterface, Icon.HOME, "对局大厅", pos)
        self.addSubInterface(
            self.careerInterface, Icon.PERSON, self.tr("Career"), pos)
        self.addSubInterface(
            self.searchInterface, Icon.SEARCH, "查玩家战绩", pos)
        self.addSubInterface(
            self.gameInfoInterface, Icon.GAME, self.tr("Game Information"), pos)
        self.addSubInterface(
            self.auxiliaryFuncInterface, Icon.WRENCH,
            self.tr("Auxiliary Functions"), pos)

        self.navigationInterface.addItem(
            routeKey='Opgg',
            icon=QIcon("app/resource/images/tactics.png"),
            text="战术中心",
            onClick=self.showOpggWindow,
            selectable=False,
            position=pos,
            tooltip="英雄排行、出装攻略、选人推荐与战绩复盘"
        )

        pos = NavigationItemPosition.BOTTOM
        self.navigationInterface.addItem(
            routeKey='Fix',
            icon=Icon.ARROWCIRCLE,
            text=self.tr("Back to Lobby"),
            onClick=self.__onFixLCUButtonClicked,
            selectable=False,
            position=pos,
            tooltip=self.tr("Back to Lobby"),
        )

        self.navigationInterface.addItem(
            routeKey='Notice',
            icon=Icon.ALERT,
            text=self.tr("Notice"),
            onClick=lambda: threading.Thread(
                target=lambda: self.checkNotice(True)).start(),
            selectable=False,
            position=pos,
            tooltip=self.tr("Notice"),
        )

        self.navigationInterface.insertSeparator(
            3, NavigationItemPosition.BOTTOM)

        self.avatarWidget = NavigationAvatarWidget(
            avatar="app/resource/images/logo.png", name=self.startInterface.launchLabel)
        self.navigationInterface.addWidget(
            routeKey="avatar",
            widget=self.avatarWidget,
            onClick=self.__onAvatarWidgetClicked,
            position=pos,
        )

        self.addSubInterface(
            self.settingInterface, FluentIcon.SETTING,
            self.tr("Settings"), pos,
        )

        # set the maximum width
        self.navigationInterface.setExpandWidth(180)
        self.navigationInterface.setMinimumExpandWidth(1134)

    def __conncetSignalToSlot(self):
        self.startInterface.searchRequested.connect(self.__switchToSearchInterface)
        self.startInterface.careerRequested.connect(
            lambda: self.currentSummoner and self.__switchToCareerInterface(self.currentSummoner['puuid']))
        self.startInterface.tacticsRequested.connect(lambda: self.openTacticalPage(self.opggWindow.rankButton))
        self.startInterface.historyRequested.connect(lambda: self.openTacticalPage(self.opggWindow.personalButton))
        self.startInterface.settingsRequested.connect(self.settingInterface.lolFolderCard.button.click)
        self.processListener.weGameFound.connect(self.__onWeGameFound)
        # From listener:
        signalBus.lolClientStarted.connect(self.__onLolClientStarted)
        signalBus.lolClientEnded.connect(self.__onLolClientEnded)
        signalBus.lolClientChanged.connect(self.__onLolClientChanged)
        signalBus.terminateListeners.connect(self.__terminateListeners)

        # From connector
        signalBus.currentSummonerProfileChanged.connect(
            self.__onCurrentSummonerProfileChanged)
        signalBus.gameStatusChanged.connect(
            self.__onGameStatusChanged)
        signalBus.champSelectChanged.connect(
            self.__onChampSelectChanged)
        signalBus.lcuApiExceptionRaised.connect(
            self.__onShowLcuConnectError)
        signalBus.getCmdlineError.connect(
            self.__showNeedAdminMessageBox)

        # From career_interface
        signalBus.careerGameBarClicked.connect(self.__onCareerGameClicked)

        # From search_interface and gameinfo_interface
        signalBus.toSearchInterface.connect(self.__switchToSearchInterface)
        signalBus.toCareerInterface.connect(self.__switchToCareerInterface)

        # From setting_interface
        self.settingInterface.careerGamesCount.pushButton.clicked.connect(
            self.__refreshCareerInterface)
        self.settingInterface.micaCard.checkedChanged.connect(
            self.__cascadeSetMicaEffect)

        # From main_window
        self.showUpdateMessageBox.connect(self.__onShowUpdateMessageBox)
        self.showNoticeMessageBox.connect(self.__onShowNoticeMessageBox)
        self.settingInterface.checkNowCard.clicked.connect(self.__startUpdateCheck)
        self.checkUpdateThread.finished.connect(self.__finishUpdateCheck)
        self.noNewVersion.connect(lambda: InfoBar.info('检查更新', '当前没有可安装的新版本。',
                                                       duration=3500, parent=self))
        self.checkUpdateFailed.connect(self.__onCheckUpdateFailed)
        self.fetchNoticeFailed.connect(self.__onFetchNoticeFailed)
        self.stackedWidget.currentChanged.connect(
            self.__onCurrentStackedChanged)
        self.mainWindowHide.connect(self.__onWindowHide)

    def __initWindow(self):
        screen = QApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        limit = QSize(max(1, area.width() * 94 // 100),
                      max(1, area.height() * 92 // 100))
        minimum = QSize(760, 480).boundedTo(limit)
        preferred = QSize(1080, 720).boundedTo(limit)
        saved = cfg.get(cfg.windowSize)
        if (saved.isEmpty() or (saved.width() >= limit.width()
                                and saved.height() >= limit.height())):
            saved = preferred
        self.setMinimumSize(minimum)
        self.windowSize = saved.boundedTo(limit).expandedTo(minimum)
        self.resize(self.windowSize)

        self.setWindowIcon(QIcon("app/resource/images/logo.png"))
        self.setWindowTitle("Seraphine")

        self.titleBar.titleLabel.setStyleSheet(
            "QLabel {font: 13px 'Segoe UI', 'Microsoft YaHei';}")
        self.titleBar.hBoxLayout.insertSpacing(0, 10)

        self.setMicaEffectEnabled(cfg.get(cfg.micaEnabled))

        self.move(area.x() + (area.width() - self.width()) // 2,
                  area.y() + (area.height() - self.height()) // 2)

        self.oldHook = sys.excepthook
        sys.excepthook = self.exceptHook

    @asyncSlot(str, BaseException)
    async def __onShowLcuConnectError(self, api, obj):
        # 同类错误限制弹出频率(1.5秒每次)
        if time.time() - self.lastTipsTime < 1.5 and self.lastTipsType is type(obj):
            return
        else:
            self.lastTipsTime = time.time()
            self.lastTipsType = type(obj)

        if type(obj) in [SummonerGamesNotFound, SummonerRankInfoNotFound]:
            msg = self.tr(
                "The server returned abnormal content, which may be under maintenance.")
        elif type(obj) is RetryMaximumAttempts:
            msg = self.tr("Exceeded maximum retry attempts.")
        elif type(obj) in [SummonerNotFound, SummonerNotInGame]:
            return
        else:
            msg = repr(obj)

        InfoBar.error(
            self.tr("LCU request error"),
            self.tr(f"Connect API") + f" {api}: {msg}",
            duration=5000,
            orient=Qt.Vertical,
            parent=self,
            position=InfoBarPosition.BOTTOM_RIGHT
        )

    def __onWindowHide(self, hide):
        """

        @param hide: True -> 隐藏, False -> 显示
        @return:
        """
        if hide:
            self.hide()
        else:
            self.showNormal()
            self.activateWindow()

    def __startUpdateCheck(self, manual=True):
        if self.checkUpdateThread.isRunning() or (not manual and not cfg.get(cfg.enableCheckUpdate)):
            return
        if not self.canUpdate():
            if manual:
                InfoBar.info('检查更新', '请在对局结束后回到大厅再检查更新。', parent=self)
            return
        self._manualUpdateCheck = manual
        self.settingInterface.checkNowCard.button.setEnabled(False)
        self.settingInterface.checkNowCard.button.setText("检查中…")
        self.checkUpdateThread.start()

    def __finishUpdateCheck(self):
        self.settingInterface.checkNowCard.button.setEnabled(True)
        self.settingInterface.checkNowCard.button.setText("立即检查")

    def checkUpdate(self):
        if not self._manualUpdateCheck and not cfg.get(cfg.enableCheckUpdate):
            return

        try:
            releasesInfo = github.checkUpdate()
        except Exception as error:
            logger.warning(f'Update check failed: {error}', TAG)
            if self._manualUpdateCheck:
                self.checkUpdateFailed.emit()
            return

        if releasesInfo:
            self.showUpdateMessageBox.emit(releasesInfo)
        elif self._manualUpdateCheck:
            self.noNewVersion.emit()

    def checkNotice(self, triggerByUser):
        try:
            noticeInfo = github.getNotice()
            sha = noticeInfo['sha']
            content = noticeInfo['content']
        except Exception as error:
            logger.warning(f'Notice check failed: {error}', TAG)
            if triggerByUser:
                self.fetchNoticeFailed.emit()
            return

        # 如果是开启软件时，并且该公告曾经已经展示过，就直接 return 了
        if not triggerByUser and sha == cfg.get(cfg.lastNoticeSha):
            return

        cfg.set(cfg.lastNoticeSha, sha)
        self.showNoticeMessageBox.emit(content)

    def __onCheckUpdateFailed(self):
        InfoBar.warning(
            self.tr("Check Update Failed"),
            self.tr(
                "Failed to check for updates, possibly unable to connect to Github."),
            duration=5000,
            orient=Qt.Vertical,
            parent=self,
            position=InfoBarPosition.BOTTOM_RIGHT
        )

    def __onFetchNoticeFailed(self):
        InfoBar.warning(
            self.tr("Fetch notice Failed"),
            self.tr(
                "Failed to fetch notice, possibly unable to connect to Github."),
            duration=5000,
            orient=Qt.Vertical,
            parent=self,
            position=InfoBarPosition.BOTTOM_RIGHT
        )

    def __onShowUpdateMessageBox(self, info):
        if not self.canUpdate():
            return
        msgBox = UpdateMessageBox(info, self.window(), canUpdate=self.canUpdate)
        msgBox.exec()

    def __onShowNoticeMessageBox(self, msg):
        if not self.canUpdate():
            return
        msgBox = NoticeMessageBox(msg, self.window())
        msgBox.exec()

    def __showNeedAdminMessageBox(self):
        msgBox = MessageBox(self.tr("Get cmdline error"), self.tr(
            "Try running Seraphine as an administrator"), self.window())
        msgBox.cancelButton.setVisible(False)
        msgBox.exec()

        signalBus.terminateListeners.emit()
        sys.exit()

    def __initSystemTray(self):
        self.trayIcon = QSystemTrayIcon(self)
        self.trayIcon.setToolTip("Seraphine")
        self.trayIcon.installEventFilter(ToolTipFilter(self.trayIcon))

        self.trayIcon.setIcon(QIcon("app/resource/images/logo.png"))

        careerAction = Action(Icon.PERSON, self.tr("Career"), self)
        searchAction = Action(Icon.SEARCH, self.tr("Search 👀"), self)
        gameInfoAction = Action(Icon.GAME, self.tr("Game Information"), self)
        auxiliaryAction = Action(
            Icon.WRENCH, self.tr("Auxiliary Functions"), self)
        settingsAction = Action(Icon.SETTING, self.tr("Settings"), self)
        quitAction = Action(Icon.EXIT, self.tr('Quit'), self)

        def showAndSwitch(interface):
            self.show()
            self.checkAndSwitchTo(interface)

        def quit():
            self.isTrayExit = True
            self.close()

        careerAction.triggered.connect(
            lambda: showAndSwitch(self.careerInterface))
        searchAction.triggered.connect(
            lambda: showAndSwitch(self.searchInterface))
        gameInfoAction.triggered.connect(
            lambda: showAndSwitch(self.gameInfoInterface))
        auxiliaryAction.triggered.connect(
            lambda: showAndSwitch(self.auxiliaryFuncInterface))
        settingsAction.triggered.connect(
            lambda: showAndSwitch(self.settingInterface))
        quitAction.triggered.connect(quit)

        self.trayMenu = TmpSystemTrayMenu(self)

        self.trayMenu.addAction(careerAction)
        self.trayMenu.addAction(searchAction)
        self.trayMenu.addAction(gameInfoAction)
        self.trayMenu.addAction(auxiliaryAction)
        self.trayMenu.addSeparator()
        self.trayMenu.addAction(settingsAction)
        self.trayMenu.addAction(quitAction)

        self.trayIcon.setContextMenu(self.trayMenu)
        # 双击事件
        self.trayIcon.activated.connect(lambda reason: self.show(
        ) if reason == QSystemTrayIcon.DoubleClick else None)
        self.trayIcon.show()

    def show(self):
        self.activateWindow()
        self.setWindowState(self.windowState() & ~
                            Qt.WindowMinimized | Qt.WindowActive)
        self.showNormal()

    def __initListener(self):
        self.processListener.start()
        self._pendingChecks = True

    def showEvent(self, event):
        super().showEvent(event)
        self.__runPendingChecks()
        self.__requestGameDetails()

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange and not self.isMinimized():
            self.__requestGameDetails()

    def __requestGameDetails(self):
        # Don't fetch and build ten players' cards behind a fullscreen game.
        # A tray restore, or opting into saved game details, still loads them.
        if (getattr(self, '_phase', None) not in ('GameStart', 'InProgress')
                or self._gameLoad is not None or not self.currentSummoner):
            return
        if (self.isMinimized() or not self.isVisible()) and not cfg.get(cfg.enableReserveGameinfo):
            return
        self._gameLoad = asyncio.create_task(self.__loadGameOnce())

    def canUpdate(self):
        return maintenanceAllowed(self._phase)

    def __runPendingChecks(self):
        if (getattr(self, '_pendingChecks', False) and self.isVisible()
                and not self.isMinimized() and self.canUpdate()):
            self._pendingChecks = False
            self.__startUpdateCheck(manual=False)
            self.checkNoticeThread.start()

    async def __changeCareerToCurrentSummoner(self):
        summoner = await connector.getCurrentSummoner()
        self.currentSummoner = summoner
        self.opggWindow.onAccount(summoner)
        name = summoner.get("gameName") or summoner['displayName']
        self.careerInterface.setLoginSummonerPuuid(summoner['puuid'])

        asyncio.create_task(self.careerInterface.updateInterface(
            summoner=summoner))

    @asyncSlot(int)
    async def __onLolClientStarted(self, pid):
        logger.info(f"League of Legends client started: {pid}", TAG)
        res = await self.__startConnector(pid)
        if not res:
            return

        await opgg.start()
        self.isClientProcessRunning = True

        await self.__changeCareerToCurrentSummoner()
        await self.__updateAvatarIconName()

        folder = await connector.getInstallFolder()

        if self.__setLolInstallFolder(folder):
            self.startInterface.pathComboBox.setCurrentIndex(0)

        asyncio.create_task(self.auxiliaryFuncInterface.initChampionList())

        self.auxiliaryFuncInterface.lockConfigCard.loadNowMode()

        # 加载大乱斗buff -- By Hpero4
        aramInitT = asyncio.create_task(AramBuff.checkAndUpdate())
        championsInit = asyncio.create_task(ChampionAlias.checkAndUpdate())

        status = await connector.getGameStatus()
        if status not in PLAYING:
            asyncio.create_task(self.opggWindow.initWindow())
        self.opggWindow.setHomeInterfaceEnabled(False)

        # ---- 240413 ---- By Hpero4
        # 如果你希望 self.__onGameStatusChanged(status) 和 self.__unlockInterface() 并行执行, 可以这样使用:
        #     t = self.__onGameStatusChanged(status)
        #     self.__unlockInterface()
        #     await t
        #
        # 如果你希望等待 self.__onGameStatusChanged(status) 返回之后再执行 self.__unlockInterface() 可以这样使用:
        #     await self.__onGameStatusChanged(status)
        #     self.__unlockInterface()
        #
        # 而不是直接调用:
        #     self.__onGameStatusChanged(status)
        #     self.__unlockInterface()
        #
        # 此外 self.__onGameStatusChanged(status) 本身不是一个常规的异步函数, 它是使用 asyncSlot 装饰的槽函数,
        #   内部封装了task的新建过程, 并且会被立即加入到 QEventLoop 等待执行, 并返回一个Task实例;
        #
        # 如果 func a 是一个常规异步函数, func b 是一个常规的同步函数, 你应该这样使用它:
        #     t = asyncio.create_task(a())
        #     b()
        #     await t
        #
        # 项目中还有其他异步函数使用了await进行了额外的等待, 亦或是直接调用异步函数而没有使用await保证竞态的情况,
        # 这可能导致性能或是其他不可预期的问题, 这是只是一个例子;
        # ---- 240413 ---- By Hpero4

        self.__unlockInterface()
        if self.currentSummoner:
            name = self.currentSummoner.get("gameName") or self.currentSummoner.get("displayName")
            self.startInterface.hideLoadingPage(name)
        if status != self._phase or (status in PLAYING and not self._gameLoad):
            signalBus.gameStatusChanged.emit(status)
        await asyncio.gather(championsInit, aramInitT)

        # Note 如果你希望测试大乱斗的数据弹框, 参考这个 -- By Hpero4
        # self.careerInterface.icon.aramInfo = AramBuff.getInfoByChampionId(75)

    async def __startConnector(self, pid):
        try:
            await connector.start(pid)
            return True
        except RetryMaximumAttempts:
            # 若超出最大尝试次数, 则认为 lcu 未就绪 (如大区排队中),
            # 捕获到该异常时不抛出, 等待下一个 emit
            await connector.close()

            self.processListener.runningPid = 0
            return False

    @asyncSlot(int)
    async def __onLolClientChanged(self, pid):
        logger.critical(f"League of Legends client changed: {pid}", TAG)
        await self.__onLolClientEnded()
        self.processListener.runningPid = pid
        await self.__onLolClientStarted(pid)

    @asyncSlot()
    async def __onLolClientEnded(self):
        logger.critical("League of Legends client ended", TAG)
        self.__setPhase(None)

        if self.searchInterface.gameLoadingTask:
            self.searchInterface.puuid = 0
            self.searchInterface.gameLoadingTask = None

        await connector.close()
        await opgg.close()

        self.isClientProcessRunning = False
        self.currentSummoner = None
        self.careerInterface.setLoginSummonerPuuid(None)

        await self.__updateAvatarIconName()

        self.startInterface.showLoadingPage()
        self.careerInterface.setLoadingPageEnabled(True)
        self.opggWindow.setHomeInterfaceEnabled(True)

        self.setWindowTitle("Seraphine")

        self.checkAndSwitchTo(self.startInterface)
        self.__lockInterface()
        self.__runPendingChecks()

    async def __updateAvatarIconName(self):
        if self.currentSummoner:
            try:
                iconId = self.currentSummoner['profileIconId']
                icon = await connector.getProfileIcon(iconId)
                name = (self.currentSummoner.get("gameName")
                        or self.currentSummoner['displayName'])

                server = SERVERS_NAME.get(connector.server) or connector.server
                name += self.tr(" (") + server + self.tr(")")

                subset = SERVERS_SUBSET.get(connector.server)

                if subset and not self.avatarWidget.toolTip():
                    tooltip = self.tr(", ").join(subset)
                    self.avatarWidget.setToolTip(tooltip)
                    self.avatarWidget.installEventFilter(
                        ToolTipFilter(self.avatarWidget, 0,
                                      ToolTipPosition.TOP)
                    )

            except:
                icon = "app/resource/images/logo.png"
                name = self.startInterface.launchLabel
                self.avatarWidget.setToolTip("")
        else:
            icon = "app/resource/images/logo.png"
            name = self.startInterface.launchLabel
            self.avatarWidget.setToolTip("")

        self.avatarWidget.avatar = QImage(icon).scaled(
            24, 24, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.avatarWidget.name = name

        self.avatarWidget.repaint()

    def __onWeGameFound(self, path):
        cfg.set(cfg.weGamePath, path)
        self.startInterface.setWeGamePath(Path(path))
        if not self.isClientProcessRunning:
            self.avatarWidget.name = self.startInterface.launchLabel
            self.avatarWidget.update()

    def __setLolInstallFolder(self, folder: str) -> bool:
        if not folder:
            return False
        path = Path(folder)
        if path.name.casefold() == 'leagueclient' and hasLolClient(path.parent / 'TCLS'):
            path = path.parent / 'TCLS'
        elif hasLolClient(path / 'TCLS'):
            path = path / 'TCLS'
        if not hasLolClient(path):
            return False
        # Other features also use the first folder to locate the current game's resources.
        current = cfg.get(cfg.lolFolder)
        cfg.set(cfg.lolFolder, [path.as_posix()] + [item for item in current if Path(item) != path])
        return True

    @asyncSlot(dict)
    async def __onCurrentSummonerProfileChanged(self, data: dict):
        self.currentSummoner = data

        await asyncio.gather(self.__updateAvatarIconName(),
                             self.careerInterface.updateNameIconExp(data))

        logger.debug(f"Update Summoner Info : {data}", TAG)

    def __autoStartLolClient(self):
        if self.isClientProcessRunning:
            return

        if not cfg.get(cfg.enableStartLolWithApp):
            return

        try:
            clients, _ = lolProcesses()
        except OSError as error:
            logger.warning(f'Could not check for an existing client: {error}', TAG)
            return
        if not clients:
            # Keep the opt-in automatic game launch independent of the manual WeGame button.
            self.startInterface.launchLolDirectly()

    def __onAvatarWidgetClicked(self):
        if not self.isClientProcessRunning:
            self.startInterface.launchClient()
        else:
            self.careerInterface.backToMeButton.clicked.emit()
            self.checkAndSwitchTo(self.careerInterface)

    def switchTo(self, interface):
        # Keep Fluent navigation history, with a shorter, shallower transition.
        view = self.stackedWidget.view
        index = view.indexOf(interface)
        if index < 0 or index == view.currentIndex():
            return
        motion = animations_enabled() and self.isVisible()
        # A fast second click can interrupt Fluent's previous slide mid-frame.
        # Finish it before reusing a page, so offsets never accumulate.
        for info in view.aniInfos:
            if info.ani.state() == info.ani.Running:
                info.ani.setCurrentTime(info.ani.duration())
                break
        view.aniInfos[index].deltaY = 6 if motion else 0
        view.setCurrentIndex(index, duration=130 if motion else 0, easingCurve=QEasingCurve.OutCubic)

    def checkAndSwitchTo(self, interface):
        index = self.stackedWidget.indexOf(interface)

        if not self.stackedWidget.currentIndex() == index:
            self.navigationInterface.widget(interface.objectName()).click()

    def __unlockInterface(self):
        self.searchInterface.setEnabled(True)
        self.auxiliaryFuncInterface.setEnabled(True)
        # pass

    def __lockInterface(self):
        self.searchInterface.setEnabled(False)
        self.auxiliaryFuncInterface.setEnabled(False)

    def __terminateListeners(self):
        self.processListener.stop()
        self.checkUpdateThread.terminate()
        self.checkNoticeThread.terminate()

    @asyncClose
    async def closeEvent(self, a0) -> None:
        # 首次点击 关闭 按钮
        if cfg.get(cfg.enableCloseToTray) is None:
            msgBox = MessageBox(
                self.tr("Do you wish to exit?"),
                self.tr(
                    "Choose action for close button (you can modify it at any time in the settings page)"),
                self
            )

            msgBox.yesButton.setText(self.tr('Minimize'))
            msgBox.cancelButton.setText(self.tr('Exit'))
            self.update()

            cfg.set(cfg.enableCloseToTray,
                    (True if 1 == msgBox.exec() else False))

        if not cfg.get(cfg.enableCloseToTray) or self.isTrayExit:
            self.__terminateListeners()
            self.opggWindow.close()

            cfg.set(cfg.windowSize, self.windowSize)

            return super().closeEvent(a0)
        else:
            a0.ignore()
            self.hide()

    @asyncSlot(str)
    async def __switchToSearchInterface(self, name):
        self.searchInterface.searchLineEdit.setText(name)
        self.checkAndSwitchTo(self.searchInterface)

        await self.searchInterface.onSearchButtonClicked()

    @asyncSlot(str)
    async def __switchToCareerInterface(self, puuid):
        if puuid == '00000000-0000-0000-0000-000000000000':
            return

        try:
            self.careerInterface.w.close()
        except:
            pass

        self.checkAndSwitchTo(self.careerInterface)
        await self.careerInterface.updateInterface(puuid=puuid)

    def __setPhase(self, status):
        entering = status in PLAYING and self._phase not in PLAYING
        self._phase = status
        self.focusLog.setEnabled(status in PLAYING and cfg.get(cfg.logGameFocus))
        if entering and cfg.get(cfg.enableGameStartMinimize) and self.isVisible() and not self.isMinimized():
            self.showMinimized()
        if status != 'Reconnect' and self._reconnectTask:
            self._reconnectTask.cancel()
            self._reconnectTask = None
        if status not in PLAYING and self._gameLoad:
            self._gameLoad.cancel()
            self._gameLoad = None

    @asyncSlot(str)
    async def __onGameStatusChanged(self, status):
        self.__setPhase(status)
        title = None
        if status in IDLE:
            self.__runPendingChecks()

        logger.critical(f"Client gameflow phase changed: {status}", TAG)

        if status == 'None':
            title = self.tr("Home")
            await self.__onGameEnd()
        elif status == 'ChampSelect':
            title = self.tr("Selecting Champions")

            # 在标题添加所处队伍
            side = await connector.getMapSide()
            if side:
                if side == 'blue':
                    mapSide = self.tr("Blue Team")
                else:
                    mapSide = self.tr("Red Team")

                title = title + " - " + mapSide

            await self.__onChampionSelectBegin()
        elif status in ('GameStart', 'InProgress'):
            title = self.tr("Gaming")
            self.__requestGameDetails()
        elif status in ('WaitingForStats', 'WaitingForStatus'):
            title = self.tr("Waiting for status")
        elif status == 'EndOfGame':
            title = self.tr("End of game")
        elif status == 'Lobby':
            title = self.tr("Lobby")
            await self.__onGameEnd()
            await self.careerInterface.refresh()

            if self.stackedWidget.currentWidget() is self.gameInfoInterface:
                self.switchTo(self.careerInterface)

        elif status == 'ReadyCheck':
            title = self.tr("Ready check")
            await self.__onMatchMade()
        elif status == 'Matchmaking':
            title = self.tr("Match making")
            await self.__onGameEnd()
        elif status == "Reconnect":  # 等待重连
            title = self.tr("Waiting reconnect")
            await self.__onReconnect()

        if title is not None and self._phase == status:
            self.setWindowTitle("Seraphine - " + title)

    async def __loadGameOnce(self):
        try:
            await self.__onGameStart()
        except Exception as error:
            if self._gameLoad is asyncio.current_task():
                self._gameLoad = None
            logger.exception('Could not load game details', error, TAG)

    async def __onMatchMade(self):
        if not cfg.get(cfg.enableAutoAcceptMatching):
            return

        async def accept():
            timeDelay = cfg.get(cfg.autoAcceptMatchingDelay)
            await asyncio.sleep(timeDelay)
            status = await connector.getReadyCheckStatus()

            if status.get("errorCode"):
                return

            if not status['playerResponse'] == 'Declined':
                await connector.acceptMatchMaking()

        asyncio.create_task(accept())

    async def __onReconnect(self):
        if not cfg.get(cfg.enableAutoReconnect) or (
                self._reconnectTask and not self._reconnectTask.done()):
            return

        async def reconnect():
            delay = .3
            while self._phase == 'Reconnect':
                await asyncio.sleep(delay)
                if await connector.getGameStatus() != 'Reconnect':
                    return
                await connector.reconnect()
                delay = min(delay * 2, 5)

        self._reconnectTask = asyncio.create_task(reconnect())

    # 进入英雄选择界面时触发
    async def __onChampionSelectBegin(self):
        self.championSelection.reset()
        self.checkAndSwitchTo(self.gameInfoInterface)

        cSession, gSession = await asyncio.gather(connector.getChampSelectSession(),
                                                  connector.getGameflowSession())
        if self._phase != 'ChampSelect':
            return

        try:
            queueId = gSession['gameData']['queue']['id']
        except:
            queueId = None

        self.championSelection.queueId = queueId


        currentSummonerId = self.currentSummoner['summonerId']
        info = await parseAllyGameInfo(cSession, currentSummonerId, queueId, useSGP=True)
        if self._phase == 'ChampSelect':
            self.gameInfoInterface.updateAllySummoners(info)

    # 英雄选择时，英雄改变 / 楼层改变时触发
    @asyncSlot(dict)
    async def __onChampSelectChanged(self, data):
        if self._phase in PLAYING:
            return
        data = data['data']

        phase = {
            'PLANNING': [autoSetSummonerSpell, autoShow],
            'BAN_PICK': [autoSetSummonerSpell, autoBan, autoPick, autoComplete, autoSwap, showOpggBuild],
            'FINALIZATION': [autoSetSummonerSpell, autoTrade, showOpggBuild],
        }

        for func in phase.get(data['timer']['phase'], []):
            if self._phase in PLAYING:
                return
            if await func(data, self.championSelection):
                break

        # 更新头像
        if self._phase in PLAYING:
            return
        await self.gameInfoInterface.updateAllyIcon(data['myTeam'])

        # 更新楼层顺序
        self.gameInfoInterface.updateAllySummonersOrder(data['myTeam'])

    # 进入游戏后触发
    async def __onGameStart(self):
        session = await connector.getGameflowSession()
        currentSummonerId = self.currentSummoner['summonerId']

        queueId = session['gameData']['queue']['id']
        if not isStatsEnabledForQueue(queueId):  # 斗魂 云顶 (Arena / TFT / Swarm)
            return

        # 如果是进游戏后开的软件，需要先把友方信息更新上去
        async def paintAllySummonersInfo():
            # TODO 自定义时, 若队伍成员<5, 会触发重新加载导致性能浪费
            if self.gameInfoInterface.allyChampions and len(self.gameInfoInterface.allyChampions) >= 5:
                return

            info = await parseGameInfoByGameflowSession(
                session, currentSummonerId, "ally", useSGP=True)

            self.gameInfoInterface.allyChampions = {}
            self.gameInfoInterface.allyOrder = []

            self.gameInfoInterface.summonersView.ally.clear()
            self.gameInfoInterface.allyGamesView.clear()

            self.gameInfoInterface.updateAllySummoners(info)

        # 将敌方的召唤师基本信息绘制上去
        async def paintEnemySummonersInfo():
            info = await parseGameInfoByGameflowSession(
                session, currentSummonerId, 'enemy', useSGP=True)

            # 这个 info 是已经按照游戏位置排序过的了（若排位）
            self.gameInfoInterface.updateEnemySummoners(info)

        # 更新己方召唤师楼层顺序至角色顺序
        async def sortAllySummonersByGameRole():
            order = getAllyOrderByGameRole(session, currentSummonerId)
            if order == None:
                return

            interface = self.gameInfoInterface

            if order == interface.allyOrder or len(order) != len(interface.allyOrder):
                return

            interface.summonersView.ally.updateSummonersOrder(order)
            interface.allyGamesView.updateOrder(order)
            interface.allyOrder = order

        # 绘制提示组队的颜色
        async def paintTeamColor():
            ally, enemy = getTeamColor(session, currentSummonerId)
            self.gameInfoInterface.updateTeamColor(ally, enemy)

        await paintAllySummonersInfo()
        await asyncio.gather(paintEnemySummonersInfo(),
                             sortAllySummonersByGameRole())
        await paintTeamColor()

        self.checkAndSwitchTo(self.gameInfoInterface)

    async def __onGameEnd(self):
        if not cfg.get(cfg.enableReserveGameinfo):
            self.gameInfoInterface.clear()

    @asyncSlot(str)
    async def __onCareerGameClicked(self, gameId):
        name = self.careerInterface.getSummonerName()
        self.searchInterface.searchLineEdit.setText(name)

        # 从生涯页跳过来默认将筛选条件设置为全部 -- By Hpero4
        self.searchInterface.filterComboBox.setCurrentIndex(0)

        # 先加载完再切换, 避免加载过程中换搜索目标导致puuid出错 -- By Hpero4
        await self.searchInterface.searchAndShowFirstPage(self.careerInterface.puuid)
        self.checkAndSwitchTo(self.searchInterface)
        self.searchInterface.loadingGameId = gameId

        # 先画框再加载对局 否则快速切换(如筛选或换人)会导致找不到widget -- By Hpero4
        self.searchInterface.waitingForDrawSelect(gameId)
        await self.searchInterface.updateGameDetailView(gameId, self.careerInterface.puuid)

    def openTacticalPage(self, button):
        button.click()
        self.showOpggWindow()

    def showOpggWindow(self):
        self.opggWindow.show()
        self.opggWindow.showNormal()

        self.opggWindow.raise_()

    @asyncSlot()
    async def __refreshCareerInterface(self):
        if self.isClientProcessRunning:
            self.careerInterface.refreshButton.click()

    @asyncSlot()
    async def __cascadeSetMicaEffect(self):
        isMicaEnabled = cfg.get(cfg.micaEnabled)
        self.setMicaEffectEnabled(isMicaEnabled)
        self.opggWindow.setMicaEffectEnabled(isMicaEnabled)

    @asyncSlot()
    async def __onFixLCUButtonClicked(self):
        if self.isClientProcessRunning:
            await connector.playAgain()

    def exceptHook(self, ty, value, tb):
        tracebackFormat = traceback.format_exception(ty, value, tb)
        title = self.tr('Exception occurred 😥')
        content = "".join(tracebackFormat)

        if ty in [ConnectionRefusedError, ClientConnectorError]:
            return

        logger.error(f"Exception occurred:\n{content}", "Crash")

        # A modal crash reporter starts a nested event loop and can take
        # focus from the fullscreen game. Keep the traceback and exit quietly.
        if getattr(self, '_phase', None) in PLAYING:
            self.focusLog.setEnabled(False)
            signalBus.terminateListeners.emit()
            logger.error("Abnormal exit during play (dialog suppressed)", "Crash")
            sys.exit(1)

        for call in connector.callStack:
            logger.error(call, "Crash")

        # interfaces may not exist yet if the crash happened during __init__
        for name in ('searchInterface', 'gameInfoInterface', 'careerInterface',
                     'auxiliaryFuncInterface', 'settingInterface'):
            interface = getattr(self, name, None)
            if interface is not None:
                logger.error(str(interface), "Crash")

        content = f"Seraphine ver.{BETA or VERSION}\n{'-'*5}\n{content}"

        w = ExceptionMessageBox(title, content, self.window())

        if w.exec():
            pyperclip.copy(content)

        self.oldHook(ty, value, tb)
        signalBus.terminateListeners.emit()
        logger.error("Abnormal exit", "Crash")
        sys.exit()

    def __onCurrentStackedChanged(self, index):
        widget: SmoothScrollArea = self.stackedWidget.view.currentWidget()
        widget.delegate.vScrollBar.resetValue(0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        transient = Qt.WindowMaximized | Qt.WindowFullScreen | Qt.WindowMinimized
        if not self.windowState() & transient:
            self.windowSize = event.size()
