from PyQt5.QtCore import Qt, pyqtSignal, QEasingCurve, QVariantAnimation, QRectF
from PyQt5.QtGui import QPainter, QPainterPath, QColor
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import (QHBoxLayout, QLabel, QWidget, QVBoxLayout,
                             QFrame, QPushButton, QSizePolicy)

from app.common.qfluentwidgets import (InfoBar, InfoBarPosition, PushButton, PrimaryPushButton,
                                       LineEdit, ComboBox, TransparentPushButton)
from app.common.qt_runtime import animations_enabled
from app.components.seraphine_interface import SeraphineInterface

from app.common.config import cfg
from app.common.style_sheet import StyleSheet
from app.common.icons import Icon
from app.common.util import launchLolClient, lolProcesses
from app.common.signals import signalBus
from app.components.message_box import ChangeClientMessageBox


class RiftBanner(QFrame):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(196)
        self.scene = QSvgRenderer('app/resource/images/rift-horizon.svg', self)
        self.reveal = QVariantAnimation(self)
        self.reveal.setStartValue(0.0)
        self.reveal.setEndValue(1.0)
        self.reveal.setDuration(340)
        self.reveal.setEasingCurve(QEasingCurve.OutCubic)
        self.reveal.valueChanged.connect(lambda _: self.update())
        self.firstShow = True

    def showEvent(self, event):
        super().showEvent(event)
        if self.firstShow:
            self.firstShow = False
            self.animate()

    def animate(self):
        self.reveal.stop()
        if self.isVisible() and animations_enabled():
            self.reveal.start()

    def hideEvent(self, event):
        self.reveal.stop()
        super().hideEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(QRectF(self.rect()), 14, 14)
        painter.fillPath(shape, QColor('#102d42'))
        painter.setClipPath(shape)
        progress = self.reveal.currentValue() if self.reveal.state() == self.reveal.Running else 1
        painter.setOpacity(.55 + .45 * progress)
        offset = 14 * (1 - progress)
        self.scene.render(painter, QRectF(self.width() - 680 + offset, 0, 680, 196))


class StartInterface(SeraphineInterface):
    searchRequested = pyqtSignal(str)
    careerRequested = pyqtSignal()
    tacticsRequested = pyqtSignal()
    settingsRequested = pyqtSignal()

    def __init__(self, parent: QWidget = None):
        super().__init__(parent)
        self.loading = True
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
        self.tacticsButton = PushButton(Icon.TROPHY, "英雄排行与攻略")
        self.tacticsButton.clicked.connect(self.tacticsRequested)
        for button in (self.careerButton, self.tacticsButton):
            button.setMinimumHeight(48)
            shortcuts.addWidget(button)
        layout.addLayout(shortcuts)
        layout.addStretch()
        StyleSheet.START_INTERFACE.apply(self)
        self.showLoadingPage()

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
        if not paths:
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

    def showLoadingPage(self):
        self.setConnected(False)
        self.connectionTitle.setText("等待客户端连接")
        self.connectionHint.setText("登录英雄联盟后，助手会自动连接。")
        self.pushButton.setText("启动英雄联盟")

    def launchClient(self):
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
