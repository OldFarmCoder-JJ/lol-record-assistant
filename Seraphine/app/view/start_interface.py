import os

from PyQt5.QtCore import Qt, pyqtSignal, QEasingCurve, QVariantAnimation, QRectF, QFileInfo, QSize
from PyQt5.QtGui import QPainter, QPainterPath, QColor, QIcon, QPixmap
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import (QHBoxLayout, QLabel, QWidget, QVBoxLayout,
                             QFrame, QPushButton, QSizePolicy, QFileIconProvider)

from app.common.qfluentwidgets import (InfoBar, InfoBarPosition, PushButton, PrimaryPushButton,
                                       LineEdit, ComboBox, TransparentPushButton)
from app.common.qt_runtime import animations_enabled
from app.components.seraphine_interface import SeraphineInterface

from app.common.config import cfg, VERSION
from app.common.style_sheet import StyleSheet
from app.common.icons import Icon
from app.common.util import launchLolClient, lolProcesses
from app.common.wegame import findWeGame
from app.common.signals import signalBus
from app.components.message_box import ChangeClientMessageBox


class RiftBanner(QFrame):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(196)
        self.scene = QSvgRenderer('app/resource/images/rift-horizon.svg', self)
        self._art = None
        self.reveal = QVariantAnimation(self)
        self.reveal.setStartValue(0.0)
        self.reveal.setEndValue(1.0)
        self.reveal.setDuration(240)
        self.reveal.setEasingCurve(QEasingCurve.OutCubic)
        self.reveal.valueChanged.connect(lambda _: self.update())
        self.firstShow = True

    def showEvent(self, event):
        super().showEvent(event)
        if self.firstShow:
            self.firstShow = False
            self.animate()

    def animate(self):
        if self.isVisible() and animations_enabled() and not self.reveal.state():
            self.reveal.start()

    def hideEvent(self, event):
        self.reveal.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        # The scene never changes during the slide. Rasterize once per DPI.
        scale = self.devicePixelRatioF()
        if self._art is None or self._art.devicePixelRatioF() != scale:
            self._art = QPixmap(QSize(680, 196) * scale)
            self._art.setDevicePixelRatio(scale)
            self._art.fill(Qt.transparent)
            scenePainter = QPainter(self._art)
            self.scene.render(scenePainter, QRectF(0, 0, 680, 196))
            scenePainter.end()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), 14, 14)
        painter.fillPath(shape, QColor('#102d42'))
        painter.setClipPath(shape)
        progress = self.reveal.currentValue() if self.reveal.state() == self.reveal.Running else 1
        painter.setOpacity(.78 + .22 * progress)
        offset = round(8 * (1 - progress))
        painter.drawPixmap(self.width() - 680 + offset, (self.height() - 196) // 2, self._art)


class StartInterface(SeraphineInterface):
    searchRequested = pyqtSignal(str)
    careerRequested = pyqtSignal()
    historyRequested = pyqtSignal()
    tacticsRequested = pyqtSignal()
    settingsRequested = pyqtSignal()

    def __init__(self, parent: QWidget = None):
        super().__init__(parent)
        self.loading = True
        self.weGamePath = findWeGame(cfg.get(cfg.weGamePath))
        self.setWidgetResizable(True)
        page = QWidget()
        page.setObjectName("homePage")
        self.setWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(36, 28, 36, 28)
        layout.setSpacing(16)

        header = QHBoxLayout()
        title = QLabel("对局大厅")
        title.setObjectName("pageTitle")
        header.addWidget(title)
        version = QLabel(f'v{VERSION}')
        version.setObjectName('appVersion')
        header.addSpacing(6)
        header.addWidget(version, alignment=Qt.AlignVCenter)
        header.addStretch()
        self.directoryButton = TransparentPushButton(Icon.FOLDER, "游戏目录")
        self.directoryButton.setCheckable(True)
        header.addWidget(self.directoryButton)
        layout.addLayout(header)

        self.banner = RiftBanner()
        connection = QVBoxLayout(self.banner)
        connection.setContentsMargins(30, 24, 24, 24)
        connection.setSpacing(8)
        connection.addStretch()
        self.connectionTitle = QLabel()
        self.connectionTitle.setObjectName("connectionTitle")
        self.connectionHint = QLabel()
        self.connectionHint.setObjectName("connectionHint")
        self.connectionHint.setTextFormat(Qt.PlainText)
        self.pushButton = QPushButton()
        self.pushButton.setIconSize(QSize(20, 20))
        self.pushButton.setObjectName("launchButton")
        self.pushButton.setCursor(Qt.PointingHandCursor)
        self.pushButton.clicked.connect(self.__onPushButtonClicked)
        connection.addWidget(self.connectionTitle)
        connection.addWidget(self.connectionHint)
        connection.addSpacing(10)
        connection.addWidget(self.pushButton, alignment=Qt.AlignLeft)
        connection.addStretch()
        layout.addWidget(self.banner)

        self.directory = QWidget(page)
        directory = QHBoxLayout(self.directory)
        directory.setContentsMargins(0, 0, 0, 0)
        self.directoryButton.toggled.connect(self.setDirectoryExpanded)
        self.pathComboBox = ComboBox()
        self.pathComboBox.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.pathComboBox.setAccessibleName("游戏目录")
        self.updateDirectories(cfg.get(cfg.lolFolder))
        cfg.lolFolder.valueChanged.connect(self.updateDirectories)
        self.settingsButton = PushButton("设置目录")
        self.settingsButton.clicked.connect(self.settingsRequested)
        directory.addWidget(self.pathComboBox, 1)
        directory.addWidget(self.settingsButton)
        self.directButton = PushButton("直接启动英雄联盟")
        self.directButton.clicked.connect(self.launchLolDirectly)
        directory.addWidget(self.directButton)
        self.directButton.setVisible(bool(self.weGamePath))
        layout.addWidget(self.directory)

        layout.addSpacing(10)
        heading = QLabel("战绩查询")
        heading.setObjectName("sectionTitle")
        layout.addWidget(heading)
        search = QHBoxLayout()
        self.searchEdit = LineEdit()
        self.searchEdit.setAccessibleName("召唤师名称")
        self.searchEdit.setClearButtonEnabled(True)
        self.searchButton = PrimaryPushButton(Icon.SEARCH, "查战绩")
        self.searchEdit.setFixedHeight(40)
        self.searchButton.setMinimumSize(108, 40)
        search.setSpacing(10)
        self.searchEdit.returnPressed.connect(self.submitSearch)
        self.searchEdit.textChanged.connect(self.updateSearchButton)
        self.searchButton.clicked.connect(self.submitSearch)
        search.addWidget(self.searchEdit, 1)
        search.addWidget(self.searchButton)
        layout.addLayout(search)

        shortcuts = QHBoxLayout()
        shortcuts.setSpacing(10)
        self.careerButton = PushButton(Icon.PERSON, "我的生涯")
        self.careerButton.clicked.connect(self.careerRequested)
        self.historyButton = PushButton(Icon.PAGE, "我的战绩")
        self.historyButton.setToolTip("查看最近对局、英雄使用统计和 BP 推荐复盘")
        self.historyButton.clicked.connect(self.historyRequested)
        self.tacticsButton = PushButton(Icon.TROPHY, "英雄排行与攻略")
        self.tacticsButton.clicked.connect(self.tacticsRequested)
        for button in (self.careerButton, self.historyButton, self.tacticsButton):
            button.setMinimumHeight(48)
            shortcuts.addWidget(button, 1)
        layout.addLayout(shortcuts)
        layout.addStretch()
        StyleSheet.START_INTERFACE.apply(self)
        self.showLoadingPage()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        compact = self.viewport().height() < 490
        if not hasattr(self, 'banner') or getattr(self, '_compact', None) == compact:
            return
        self._compact = compact
        layout = self.widget().layout()
        if compact:
            layout.setContentsMargins(24, 14, 24, 12)
            layout.setSpacing(10)
            self.banner.layout().setContentsMargins(24, 10, 20, 10)
            self.banner.setFixedHeight(156)
        else:
            layout.setContentsMargins(36, 28, 36, 28)
            layout.setSpacing(16)
            self.banner.layout().setContentsMargins(30, 24, 24, 24)
            self.banner.setFixedHeight(196)

    def setDirectoryExpanded(self, expanded):
        self.directoryButton.setText("收起目录" if expanded else "游戏目录")
        self.directory.setVisible(expanded and self.loading)

    def updateDirectories(self, paths):
        selected = self.pathComboBox.currentText()
        self.pathComboBox.clear()
        self.pathComboBox.setPlaceholderText("请选择游戏目录")
        self.pathComboBox.addItems(paths or [])
        if paths and selected in paths:
            self.pathComboBox.setCurrentText(selected)
        if not paths and not self.weGamePath:
            self.directoryButton.setChecked(True)

    def updateSearchButton(self):
        self.searchButton.setEnabled(not self.loading and bool(self.searchEdit.text().strip()))

    def submitSearch(self):
        if self.searchButton.isEnabled():
            self.searchRequested.emit(self.searchEdit.text().strip())

    def setConnected(self, connected):
        self.loading = not connected
        self.searchEdit.setPlaceholderText("输入召唤师名称" if connected else "可以先输入召唤师名称，登录后查询")
        self.careerButton.setEnabled(connected)
        self.historyButton.setEnabled(connected)
        self.tacticsButton.setEnabled(connected)
        self.updateSearchButton()
        self.directoryButton.setVisible(not connected)
        self.setDirectoryExpanded(self.directoryButton.isChecked())

    def hideLoadingPage(self, name=""):
        if self.loading:
            self.banner.animate()
        self.setConnected(True)
        self.connectionTitle.setText("客户端已连接")
        self.connectionHint.setText(name or "可以查询战绩和查看英雄排行")
        self.pushButton.setText("切换客户端")
        self.pushButton.setIcon(QIcon())
        self.pushButton.setToolTip("")

    @property
    def launchLabel(self):
        return "打开 WeGame" if self.weGamePath else "启动英雄联盟"

    def setWeGamePath(self, path):
        if self.weGamePath == path:
            return
        self.weGamePath = path
        self.directButton.setVisible(bool(path))
        if self.loading:
            self.showLoadingPage()

    def showLoadingPage(self):
        self.setConnected(False)
        self.connectionTitle.setText("等待客户端连接")
        self.pushButton.setText(self.launchLabel)
        if self.weGamePath:
            self.connectionHint.setText("在 WeGame 中启动英雄联盟，登录后助手会自动连接。")
            self.pushButton.setIcon(QFileIconProvider().icon(QFileInfo(str(self.weGamePath))))
            self.pushButton.setToolTip(str(self.weGamePath))
        else:
            self.connectionHint.setText("登录英雄联盟后自动连接。打开一次 WeGame，助手会记住路径。")
            self.pushButton.setIcon(QIcon())
            self.pushButton.setToolTip("")

    def launchClient(self):
        if not self.weGamePath:
            self.launchLolDirectly()
            return
        try:
            os.startfile(str(self.weGamePath), cwd=str(self.weGamePath.parent))
        except OSError:
            self.directoryButton.setChecked(True)
            InfoBar.error("无法打开 WeGame", "请检查 WeGame 安装路径，或从游戏目录直接启动英雄联盟。",
                          position=InfoBarPosition.BOTTOM_RIGHT, parent=self)

    def launchLolDirectly(self):
        if self.pathComboBox.currentIndex() >= 0 and launchLolClient(self.pathComboBox.currentText()):
            self.__showStartLolSuccessInfo()
        else:
            self.directoryButton.setChecked(True)
            self.__showLolClientPathErrorInfo()

    def __onPushButtonClicked(self):
        if self.loading:
            self.launchClient()
        else:
            try:
                pids, _ = lolProcesses()
            except OSError:
                InfoBar.warning("无法读取客户端列表", "请稍后重试。", parent=self)
                return
            if not pids:
                signalBus.lolClientEnded.emit()
            elif len(pids) == 1:
                self.__showCantChangeLolClientInfo()
            else:
                box = ChangeClientMessageBox(pids=pids, parent=self.window())
                box.exec()

    def __showCantChangeLolClientInfo(self):
        InfoBar.error(
            title=self.tr("Can't change LOL Client"),
            content=self.tr('Only one client is running'),
            orient=Qt.Vertical,
            isClosable=True,
            position=InfoBarPosition.BOTTOM_RIGHT,
            duration=5000,
            parent=self)

    def __showStartLolSuccessInfo(self):
        InfoBar.success(title=self.tr('Start LOL successfully'),
                        orient=Qt.Vertical,
                        content="",
                        isClosable=True,
                        position=InfoBarPosition.BOTTOM_RIGHT,
                        duration=5000,
                        parent=self)

    def __showLolClientPathErrorInfo(self):
        InfoBar.error(
            title=self.tr('Invalid path'),
            content=self.
            tr('Please set the correct directory of the LOL client in the setting page'
               ),
            orient=Qt.Vertical,
            isClosable=True,
            position=InfoBarPosition.BOTTOM_RIGHT,
            duration=5000,
            parent=self)
