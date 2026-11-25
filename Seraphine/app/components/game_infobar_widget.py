from PyQt5.QtCore import Qt, QRect
from PyQt5.QtWidgets import (
    QWidget, QHBoxLayout, QVBoxLayout, QLabel, QFrame, QToolButton, QSizePolicy)
from PyQt5.QtGui import QPen, QPainter, QColor

from app.common.qfluentwidgets import isDarkTheme, PushButton
from app.common.signals import signalBus

from app.components.champion_icon_widget import RoundIcon, RoundedLabel
from app.components.color_label import ColorLabel
from app.components.animation_frame import ColorAnimationFrame


class RoundLevel(QFrame):
    def __init__(self, level, diameter, parent=None):
        super().__init__(parent)
        self.level = str(level)
        self.setFixedSize(diameter, diameter)
        self.setStyleSheet("RoundLevel{border: 1px solid black}")
        self.setStyleSheet("RoundLevel {font: bold 11px 'Segoe UI'}")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHints(
            QPainter.TextAntialiasing | QPainter.Antialiasing)
        if isDarkTheme():
            painter.setPen(QPen(QColor(120, 90, 40), 1, Qt.SolidLine))
            painter.setBrush(QColor(1, 10, 19))
            painter.drawEllipse(0, 0, self.width(), self.height())

            painter.setPen(QColor(153, 148, 135))
            painter.drawText(QRect(0, -1, 22, 22), Qt.AlignCenter, self.level)
        else:
            painter.setPen(QPen(QColor(120, 90, 40), 1, Qt.SolidLine))
            painter.setBrush(QColor(249, 249, 249))
            painter.drawEllipse(0, 0, self.width(), self.height())

            painter.setPen(QColor(1, 10, 19))
            painter.drawText(QRect(0, -1, 22, 22), Qt.AlignCenter, self.level)


class RoundIconWithLevel(QWidget):
    def __init__(self, icon, level, parent=None):
        super().__init__(parent)
        self.icon = RoundIcon(icon, 58, 6, 4, parent=self)
        self.level = RoundLevel(level, 22, self)
        self.level.move(42, 36)

        self.setFixedSize(64, 58)


class GameInfoBar(ColorAnimationFrame):
    def __init__(self, game, champion_name, parent=None):
        result = 'remake' if game['remake'] else ('win' if game['win'] else 'lose')
        super().__init__(type=result, parent=parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 7, 12, 7)
        summary = QHBoxLayout()
        outer.addLayout(summary)
        summary.addWidget(RoundIconWithLevel(game['championIcon'], game['champLevel']))

        def column(top, bottom, stretch):
            labels = QVBoxLayout()
            labels.setSpacing(2)
            labels.addWidget(top)
            caption = QLabel(bottom)
            caption.setObjectName('matchCaption')
            labels.addWidget(caption)
            summary.addLayout(labels, stretch)

        column(QLabel(champion_name), game['position'] or game['map'], 3)
        result_text = {'remake': '重开', 'win': '胜利', 'lose': '失败'}[result]
        column(ColorLabel(result_text, result), game['name'], 3)
        score = QLabel(f"{game['kills']} / {game['deaths']} / {game['assists']}")
        score.setObjectName('matchScore')
        column(score, '击杀 / 死亡 / 助攻', 3)
        column(QLabel(game['duration']), game['time'].split()[-1], 2)

        self.toggle = QToolButton()
        self.toggle.setCheckable(True)
        self.toggle.setAutoRaise(True)
        self.toggle.setArrowType(Qt.DownArrow)
        self.toggle.setAccessibleName(f'{champion_name} 对局摘要')
        summary.addWidget(self.toggle)

        self.details = QWidget()
        detail_layout = QVBoxLayout(self.details)
        detail_layout.setContentsMargins(0, 4, 0, 0)
        build = QHBoxLayout()
        detail_layout.addLayout(build)
        for image in game['itemIcons']:
            item = RoundedLabel(image, 1)
            item.setFixedSize(25, 25)
            build.addWidget(item)
        build.addSpacing(8)
        for field in ('spell1Icon', 'spell2Icon', 'runeIcon'):
            icon = RoundedLabel(game[field], 0, 2)
            icon.setFixedSize(22, 22)
            build.addWidget(icon)
        build.addStretch()
        footer = QHBoxLayout()
        detail_layout.addLayout(footer)
        footer.addWidget(QLabel(f"{game['map']}　·　{game['cs']} 补刀　·　{game['gold']:,} 金币"))
        footer.addStretch()
        open_game = PushButton('完整对局详情')
        game_id = str(game['gameId'])
        open_game.clicked.connect(lambda: signalBus.careerGameBarClicked.emit(game_id))
        footer.addWidget(open_game)
        outer.addWidget(self.details)
        self.details.hide()
        self.toggle.toggled.connect(self.setExpanded)
        self.clicked.connect(self.toggle.toggle)

    def setExpanded(self, expanded):
        self.details.setVisible(expanded)
        self.toggle.setArrowType(Qt.UpArrow if expanded else Qt.DownArrow)
