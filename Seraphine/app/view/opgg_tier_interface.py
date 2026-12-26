"""Compact rankings with reusable rows and portrait-safe preference controls."""
from collections import OrderedDict
from dataclasses import dataclass
from PyQt5.QtWidgets import (QHBoxLayout, QWidget, QFrame, QVBoxLayout,
                             QSizePolicy, QLabel, QToolButton, QMenu, QListView, QStyledItemDelegate)
from PyQt5.QtCore import Qt, pyqtSignal, QRectF, QAbstractListModel, QModelIndex, QSize
from PyQt5.QtGui import QPainter, QColor, QPen, QPixmapCache

from app.components.animation_frame import ColorAnimationFrame
from app.components.tactical_scroll import TacticalScroll
from app.components.transparent_button import TransparentButton
from app.components.champion_icon_widget import RoundIcon, RoundedLabel
from app.common.signals import signalBus
from app.common.style_sheet import StyleSheet
from app.common.qfluentwidgets import SmoothScrollDelegate, isDarkTheme, setCustomStyleSheet
from app.view.rift_analysis_widget import RiftAnalysisWidget, tier_pixmap
from app.lol.hextech_live import champion_order
from app.lol.champion_preferences import ChampionPreferences, preference_text
from app.lol.draft_availability import DraftAvailability, STATUS_TEXT
from app.common.config import LOCAL_PATH


class TierInterface(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.vBoxLayout = QVBoxLayout(self)
        self.tierList = TierListWidget()
        self.analysis = RiftAnalysisWidget()
        self.analysis.hide()

        self.__initLayout()

        StyleSheet.OPGG_TIER_INTERFACE.apply(self)

    def __initLayout(self):
        self.vBoxLayout.setContentsMargins(0, 0, 0, 0)
        self.vBoxLayout.addWidget(self.tierList)
        self.vBoxLayout.addWidget(self.analysis)

    def showAnalysis(self, data=None, context=None):
        if data is None:
            self.analysis.data = None
        national = data is not None and data['region'] == 'cn'
        self.analysis.setVisible(data is not None and not national)
        self.tierList.setVisible(data is None or national)
        self.tierList.titleBar.winRateLabel.setText('对位胜率' if national and data['enemyId'] else self.tierList.titleBar.tr('Win Rate'))
        if national:
            ids = {row['championId'] for row in data['data']}
            self.tierList.updateList([row for row in data['legacyRows'] if row['championId'] in ids], context=context)
            self.analysis.data = data
            self.tierList.setToolTip('腾讯 101 国服数据；梯队、胜率、登场率、禁用率和劣势对抗来自国服。'
                                    + ('胜率列为当前对手的我方对位胜率。' if data['enemyId'] else ''))
            return
        self.tierList.setToolTip('')
        if data is not None:
            self.analysis.updateData(data)

    def clearRecommendations(self, message, clear_native=True):
        self.analysis.data = None
        self.analysis.table.setRowCount(0)
        self.analysis.count.setText(message)
        if clear_native:
            self.tierList.updateList([])


@dataclass(eq=False)
class RankingRow:
    info: dict
    availableRank: int = 0
    ownPick: bool = False
    opponent: bool = False
    availabilityText: str = ''
    number: int = 0

    @property
    def championId(self):
        return self.info['championId']


ROW_HEIGHT = 45  # 42 px card plus 3 px between cards
GUTTER, SCROLL_GUTTER, ROW_PADDING = 6, 17, 8


class RankingModel(QAbstractListModel):
    def __init__(self, parent):
        super().__init__(parent)
        self.rows = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def data(self, index, role):
        if not index.isValid():
            return None
        if role in (Qt.DisplayRole, Qt.AccessibleTextRole):
            return self.rows[index.row()].info['name']
        if role == Qt.SizeHintRole:
            return QSize(589, ROW_HEIGHT)
        return None

    def replace(self, rows):
        if self.rows != rows:
            self.beginResetModel()
            self.rows = list(rows)
            self.endResetModel()


class RankingDelegate(QStyledItemDelegate):
    """Use real, keyboard-accessible controls only for rows in the viewport."""

    def __init__(self, view):
        super().__init__(view)
        self.recentEditors = OrderedDict()

    @staticmethod
    def layoutKey(info):
        # Only the national ranking uses a tier-specific styled text label.
        return (info['tier'] if info.get('source') == 'tencent-101' else None,
                bool(info.get('mayhem')), min(3, len(info.get('counters') or [])))

    def createEditor(self, parent, option, index):
        row = index.model().rows[index.row()]
        key = (bool(row.info.get('mayhem')), row.championId)
        editor = self.recentEditors.pop(key, None)
        layout = self.layoutKey(row.info)
        if editor is not None and self.layoutKey(editor.info) != layout:
            editor.deleteLater()
            editor = None
        if editor is None:
            # Recycle the oldest compatible offscreen row, including its buttons.
            spare = next((k for k, item in self.recentEditors.items()
                          if self.layoutKey(item.info) == layout), None)
            editor = self.recentEditors.pop(spare, None)
        if editor is not None:
            if editor.info != row.info:
                editor.bindChampion(row.info)
            return editor
        editor = ListItem(row.number, row.info, parent)
        editor.favoriteRequested.connect(self.parent().ranking.toggleFavorite)
        return editor

    def destroyEditor(self, editor, index):
        # Keep two recent viewports for quick scrolling back and switching modes.
        editor.hide()
        key = (bool(editor.info.get('mayhem')), editor.championId)
        older = self.recentEditors.pop(key, None)
        if older is not None and older is not editor:
            older.deleteLater()
        self.recentEditors[key] = editor
        capacity = 2 * (self.parent().viewport().height() // ROW_HEIGHT + 2)
        while len(self.recentEditors) > capacity:
            self.recentEditors.popitem(last=False)[1].deleteLater()

    def setEditorData(self, editor, index):
        row = index.model().rows[index.row()]
        editor.applyRow(row, self.parent().ranking)

    def updateEditorGeometry(self, editor, option, index):
        rect = option.rect
        editor.setGeometry(rect.x(), rect.y(), rect.width(), ROW_HEIGHT - 3)

    def setModelData(self, editor, model, index):
        pass  # Favorite and guide controls dispatch their own actions.

    def paint(self, painter, option, index):
        pass  # Visible indices are painted by their interactive editors.


class RankingView(QListView):
    def __init__(self, ranking):
        super().__init__(ranking)
        self.ranking = ranking
        self._openRows = set()
        model = RankingModel(self)
        self.setModel(model)
        model.modelAboutToBeReset.connect(lambda: self._openRows.clear())
        self.setItemDelegate(RankingDelegate(self))
        self.setEditTriggers(QListView.NoEditTriggers)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(QListView.ScrollPerPixel)
        # Let Qt move the backing-store pixels instead of repainting every
        # visible card (and four portraits per card) on every scroll tick.
        self.viewport().setAttribute(Qt.WA_OpaquePaintEvent)
        self.delegate = SmoothScrollDelegate(self)
        self.wheel = TacticalScroll(self, self.delegate)
        model.modelAboutToBeReset.connect(self.wheel.stop)
        self.setViewportMargins(GUTTER, 4, SCROLL_GUTTER, 4)

    def paintEvent(self, event):
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), QColor('#262b31' if isDarkTheme() else '#eff3f7'))
        painter.end()
        super().paintEvent(event)

    def syncRows(self):
        model = self.model()
        if not model or not self.isVisible():
            return
        top = self.verticalOffset()
        first = max(0, top // ROW_HEIGHT)
        end = min(model.rowCount(), (top + self.viewport().height() + ROW_HEIGHT - 1) // ROW_HEIGHT)
        visible = set(range(first, end))
        previous, self._openRows = self._openRows, visible
        for row in previous - visible:
            self.closePersistentEditor(model.index(row))
        for row in sorted(visible - previous):
            self.openPersistentEditor(model.index(row))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.syncRows()

    def showEvent(self, event):
        super().showEvent(event)
        self.syncRows()

    def scrollContentsBy(self, dx, dy):
        super().scrollContentsBy(dx, dy)
        self.syncRows()

    def refreshRows(self):
        self.syncRows()
        for row in self._openRows:
            index = self.model().index(row)
            editor = self.indexWidget(index)
            if editor is not None:
                self.itemDelegate().setEditorData(editor, index)


class TierListWidget(QFrame):
    favoriteChanged = pyqtSignal(int, bool)
    def __init__(self, parent=None):
        super().__init__(parent)

        self.vBoxLayout = QVBoxLayout(self)

        self.titleBar = ListTitleBar()

        self.scrollArea = RankingView(self)
        self.items = []
        self.available = {}
        self.ownPick = 0
        self.opponents = frozenset()
        self.sortKey = 'rank'
        self._rowsData = None
        self._rowContext = None
        self._filter = None
        self.preferences = ChampionPreferences(LOCAL_PATH + '/cache/champion-preferences')
        self.draftAvailability = DraftAvailability()

        self.__initWidget()
        self.__initLayout()

    def __initWidget(self):
        self.scrollArea.setObjectName("scrollArea")
        self.scrollArea.viewport().setObjectName("scrollWidget")

        self.titleBar.sortRequested.connect(self.sortBy)

    def __initLayout(self):
        self.vBoxLayout.setSpacing(0)
        self.vBoxLayout.setContentsMargins(0, 0, 0, 0)
        self.vBoxLayout.setAlignment(Qt.AlignTop)
        self.vBoxLayout.addWidget(self.titleBar)
        self.vBoxLayout.addWidget(self.scrollArea)

    def updateList(self, data: list, context=None):
        self.validateRows(data)
        if data == self._rowsData and context == self._rowContext:
            return
        self.items = [RankingRow(info) for info in data]
        self._rowsData = data
        self._rowContext = context
        self._filter = None
        self._configureColumns(data)
        self.sortKey = 'rank'
        self.titleBar.resetSelected()
        self.setAvailable(self.available, force=True)
        self.scrollArea.delegate.vScrollBar.resetValue(0)
        self.scrollArea.scrollToTop()

    @staticmethod
    def validateRows(data):
        if not isinstance(data, list) or len(data) > 300:
            raise ValueError('排行列表格式异常')
        seen = set()
        for row in data:
            for field in ('championId', 'name', 'rank', 'tier', 'winRate', 'pickRate', 'banRate'):
                if field not in row:
                    raise ValueError('排行缺少字段：' + field)
            hero = row['championId']
            if type(hero) is not int or hero <= 0 or hero in seen or not isinstance(row['name'], str):
                raise ValueError('排行英雄标识异常')
            seen.add(hero)
            if type(row['tier']) is not int or not 0 <= row['tier'] <= 5:
                raise ValueError('排行梯队异常')
            if type(row['rank']) is not int or row['rank'] < 1:
                raise ValueError('排行名次异常')
            for field in ('winRate', 'pickRate', 'banRate'):
                value = row[field]
                if value is not None and (type(value) not in (int, float) or not 0 <= value <= 1):
                    raise ValueError('排行数值异常：' + field)
            counters = row.get('counters') or []
            if not isinstance(counters, list) or any(type(c.get('championId')) is not int for c in counters):
                raise ValueError('克制英雄格式异常')

    def _configureColumns(self, data):
        mayhem = bool(data and data[0].get('mayhem'))
        self.titleBar.rankLabel.setFixedWidth(32)
        for widget, key in ((self.titleBar.winRateLabel, 'winRate'),
                            (self.titleBar.pickRateLabel, 'pickRate'),
                            (self.titleBar.banRateLabel, 'banRate')):
            widget.setFixedWidth(64 if mayhem else 62 if key == 'winRate' else 54)
            widget.setVisible(not mayhem or any(row.get(key) is not None for row in data))
        self.titleBar.countersLabel.setVisible(bool(data) and not mayhem)

    def setAccount(self, profile):
        if self.preferences.set_account(profile):
            self.refreshPreferences()

    def setRecent(self, records):
        if self.preferences.set_recent(records):
            self.refreshPreferences()

    def toggleFavorite(self, hero):
        if not self.preferences.account:
            return
        try:
            favorite = self.preferences.toggle(hero)
        except OSError:
            for row, entry in enumerate(self.scrollArea.model().rows):
                if entry.championId == hero:
                    editor = self.scrollArea.indexWidget(self.scrollArea.model().index(row))
                    if editor:
                        editor.favoriteButton.setToolTip('收藏保存失败，请稍后重试。')
                    break
            return
        self.refreshPreferences()
        self.favoriteChanged.emit(hero, favorite)

    def refreshPreferences(self):
        self.scrollArea.refreshRows()

    def setDraftAvailability(self, availability):
        if availability != self.draftAvailability:
            self.draftAvailability = availability
            self.scrollArea.refreshRows()

    def setAvailable(self, choices, force=False):
        if self.available == choices and not force:
            return
        self.available = dict(choices)
        mayhem = bool(self.items and self.items[0].info.get('mayhem'))
        active = self.available if mayhem else {}
        self.items.sort(key=(lambda x: champion_order(x.info, active)) if active
                        else self._rankOrder)
        available_rank = 0
        for item in self.items:
            hero = item.info['championId']
            selected = hero in active
            if selected:
                available_rank += 1
            # Missing rates never receive a high-win-rate badge.
            item.availableRank = available_rank if selected and item.info.get('winRate') is not None else 0
            item.ownPick = not mayhem and hero == self.ownPick
            item.opponent = not mayhem and hero in self.opponents
            suffix = active[hero] if selected else ''
            if 0 < item.availableRank <= 3:
                suffix += ' · TOP ' + str(item.availableRank)
            item.availabilityText = suffix
        self.__update()
        if active:
            self.titleBar.selectSort('winRate')

    def _rankOrder(self, item):
        value = item.info.get(self.sortKey)
        pinned = not item.info.get('mayhem') and item.championId in self.opponents
        own = not item.info.get('mayhem') and item.championId == self.ownPick
        return (not own, not pinned, value is None,
                (value if self.sortKey == 'rank' else -value) if value is not None else 0,
                item.info.get('rank', 9999))

    def setOpponents(self, champion_ids, own_pick=0):
        opponents = frozenset(champion_ids)
        if opponents == self.opponents and own_pick == self.ownPick:
            return
        self.ownPick = own_pick
        self.opponents = opponents
        if not self.items or self.items[0].info.get('mayhem'):
            return
        self.setAvailable(self.available, force=True)
        if any(item.opponent or item.ownPick for item in self.items):
            self.scrollArea.delegate.vScrollBar.resetValue(0)
            self.scrollArea.verticalScrollBar().setValue(0)

    def __update(self):
        for i, row in enumerate(self.items, start=1):
            row.number = i if row.info.get('mayhem') else row.info.get('rank', i)
        self._showFilteredRows()

    def _showFilteredRows(self):
        rows = self.items
        if self._filter is not None:
            field, value = self._filter
            if field == 'championId':
                rows = [row for row in rows if row.championId in value]
            else:
                rows = [row for row in rows if value in row.info['name']]
        self.scrollArea.model().replace(rows)
        self.scrollArea.refreshRows()

    def sortBy(self, key: str):
        if not self.items or not any(item.info.get(key) is not None for item in self.items):
            return

        if self.available and self.items[0].info.get('mayhem'):
            self.setAvailable(self.available, force=True)
            return

        self.sortKey = key
        self.items.sort(key=self._rankOrder)
        self.__update()

    def filterChampions(self, type: str, x):
        self._filter = (type, set(x) if type == 'championId' else x)
        self._showFilteredRows()

    def showAllChampions(self):
        if self._filter is not None:
            self._filter = None
            self._showFilteredRows()


class ListTitleBar(QFrame):
    sortRequested = pyqtSignal(str)

    def __init__(self, parent: QWidget = None):
        super().__init__(parent)
        self.hBoxLayout = QHBoxLayout(self)

        # self.setStyleSheet("border: 1px solid black;")

        self.counterLabel = QLabel("#")
        self.favoriteLabel = QLabel('☆')
        self.favoriteLabel.setFixedWidth(24)
        self.favoriteLabel.setAlignment(Qt.AlignCenter)
        self.favoriteLabel.setToolTip('收藏在独立一列；点击星标或右键英雄即可收藏。')
        self.championLabel = QLabel(self.tr("Champion"))
        self.rankLabel = TransparentButton(self.tr("Tier"))
        self.winRateLabel = TransparentButton(self.tr("Win Rate"))
        self.pickRateLabel = TransparentButton(self.tr("Pick Rate"))
        self.banRateLabel = TransparentButton(self.tr("Ban Rate"))
        self.countersLabel = QLabel('选谁打他')
        self.countersLabel.setToolTip('点击头像查看该英雄攻略；红色虚线环为已禁用，灰色虚线环为已选或暂不可选。\n'
            '悬停查看已确认状态、收藏和近期战绩；仍可打开不可选英雄的攻略。胜率列为该行英雄整体胜率。')

        compact = "TransparentButton {padding: 6px 0; font-size: 12px;}"
        for button in (self.rankLabel, self.winRateLabel, self.pickRateLabel, self.banRateLabel):
            setCustomStyleSheet(button, compact, compact)

        self.selected: TransparentButton = self.rankLabel

        self.__initWidget()
        self.__initLayout()

    def __initLayout(self):
        self.hBoxLayout.setContentsMargins(GUTTER + ROW_PADDING, 4, SCROLL_GUTTER + ROW_PADDING, 4)
        self.hBoxLayout.setSpacing(3)
        self.hBoxLayout.addWidget(self.favoriteLabel)
        self.hBoxLayout.addWidget(self.counterLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addSpacing(28 + 3)
        self.hBoxLayout.addWidget(self.championLabel, 1)
        self.hBoxLayout.addWidget(self.rankLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.winRateLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.pickRateLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.banRateLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.countersLabel, alignment=Qt.AlignCenter)

    def __initWidget(self):
        self.counterLabel.setFixedWidth(26)
        self.counterLabel.setObjectName("counterLabel")
        self.counterLabel.setAlignment(Qt.AlignCenter)
        self.countersLabel.setAlignment(Qt.AlignCenter)
        self.countersLabel.setObjectName("countersLabel")
        self.championLabel.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        self.championLabel.setObjectName("championLabel")

        self.rankLabel.setFixedWidth(32)
        self.winRateLabel.setFixedWidth(62)
        self.pickRateLabel.setFixedWidth(54)
        self.banRateLabel.setFixedWidth(54)
        self.countersLabel.setFixedWidth(74)

        self.rankLabel.clicked.connect(
            lambda: self.__onSortButtonClicked("rank"))
        self.winRateLabel.clicked.connect(
            lambda: self.__onSortButtonClicked("winRate"))
        self.pickRateLabel.clicked.connect(
            lambda: self.__onSortButtonClicked("pickRate"))
        self.banRateLabel.clicked.connect(
            lambda: self.__onSortButtonClicked("banRate"))

        self.resetSelected()

    def __onSortButtonClicked(self, type):
        widget: TransparentButton = getattr(self, f"{type}Label")
        self.__setSelected(widget)

        self.sortRequested.emit(type)

    def __setSelected(self, widget: TransparentButton):
        if self.selected is widget and widget.property('selected'):
            return
        self.selected.setProperty("selected", False)
        self.selected.style().polish(self.selected)

        widget.setProperty("selected", True)
        widget.style().polish(widget)

        self.selected = widget

    def resetSelected(self):
        self.__setSelected(self.rankLabel)

    def selectSort(self, key):
        self.__setSelected(getattr(self, key + 'Label'))


class PreferenceIcon(RoundIcon):
    favoriteRequested = pyqtSignal(int)
    activated = pyqtSignal(int)

    def __init__(self, diameter, parent=None, draw_favorite=True):
        super().__init__(None, diameter, 2, 2, parent=parent)
        self.favorite = False
        self.recent = False
        self.accountReady = False
        self.drawFavorite = draw_favorite
        self._preferenceState = None
        self.preferenceTooltip = ''
        self.draftStatus = ''
        self._pressed = False
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)

    def bindChampion(self, info, tooltip):
        path = info.get('icon')
        self.setIcon(path if isinstance(path, str) else 'app/resource/images/champion-0.png')
        if self.image.isNull():
            self.setIcon('app/resource/images/champion-0.png')
        self.hero = info['championId']
        self.baseTooltip = tooltip
        self._pressed = False
        self.refreshTooltip()

    def setPreferences(self, preferences, mayhem=False):
        summary = preferences.summary(self.hero, mayhem)
        state = (self.hero in preferences.favorites, bool(preferences.account), tuple(summary.items()), mayhem)
        if state == self._preferenceState:
            return
        self._preferenceState = state
        self.favorite = state[0]
        self.recent = bool(summary)
        self.accountReady = bool(preferences.account)
        self.preferenceTooltip = preference_text(self.favorite, summary, mayhem)
        self.refreshTooltip()
        self.update()

    def setDraftStatus(self, status):
        if status != self.draftStatus:
            self.draftStatus = status
            self.refreshTooltip()
            self.update()

    def refreshTooltip(self):
        parts = [self.baseTooltip, STATUS_TEXT[self.draftStatus], self.preferenceTooltip,
                 '点击查看攻略 · 右键收藏']
        self.setToolTip('\n'.join(part for part in parts if part))
        self.setAccessibleName(self.toolTip().replace('\n', '，'))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self.setFocus(Qt.MouseFocusReason)
            event.accept()
        else:
            event.accept()  # Right/middle presses belong to this portrait, not the enemy row.

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            pressed, self._pressed = self._pressed, False
            if pressed and self.rect().contains(event.pos()):
                self.activated.emit(self.hero)
            event.accept()  # Do not also activate the enemy's parent row.
        else:
            event.accept()  # Qt still dispatches the separate context-menu event.

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            if not event.isAutoRepeat():
                self.activated.emit(self.hero)
            event.accept()
        else:
            super().keyPressEvent(event)

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        blocked = self.draftStatus in ('banned', 'picked', 'unavailable')
        if not blocked and not self.hasFocus() and (not self.drawFavorite or not (self.recent or self.favorite)):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # Rings leave the entire portrait visible, including small Counter icons.
        painter.setBrush(Qt.NoBrush)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.drawFavorite and self.recent:
            painter.setPen(QPen(QColor('#16827b'), 1.5))
            painter.drawEllipse(rect)
        if self.drawFavorite and self.favorite:
            painter.setPen(QPen(QColor('#398fd1'), 1.5))
            painter.drawEllipse(rect.adjusted(2, 2, -2, -2) if self.recent else rect)
        if blocked:
            painter.setPen(QPen(QColor('#df6777') if self.draftStatus == 'banned' else QColor('#8c939d'),
                                2, Qt.DashLine))
            painter.drawEllipse(rect)
        if self.hasFocus():
            painter.setPen(QPen(self.palette().highlight().color(), 1, Qt.DotLine))
            painter.drawRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5))
        painter.end()

    def contextMenuEvent(self, event):
        hero = self.hero
        menu = QMenu(self)
        action = menu.addAction('取消收藏' if self.favorite else '收藏英雄')
        action.setEnabled(self.accountReady)
        if menu.exec_(event.globalPos()) is action:
            self.favoriteRequested.emit(hero)


class ElidedLabel(QLabel):
    """Keep full text for tooltips/accessibility without widening the columns."""
    def __init__(self, text='', parent=None):
        super().__init__(parent=parent)
        self.setText(text)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.setFont(self.font())
        painter.drawText(self.contentsRect(), Qt.AlignVCenter | Qt.AlignLeft,
                         self.fontMetrics().elidedText(self.text(), Qt.ElideRight, self.contentsRect().width()))


class ListItem(ColorAnimationFrame):
    favoriteRequested = pyqtSignal(int)
    availableRank = 0
    ownPick = False
    opponent = False

    def paintEvent(self, event):
        super().paintEvent(event)
        if 0 < self.availableRank <= 3 or self.opponent or self.ownPick:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.Antialiasing)
            color = '#17876d' if self.ownPick else '#d04a50' if self.opponent else '#d39a28'
            painter.setPen(QPen(QColor(color), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 4, 4)
            painter.end()

    def __init__(self, number, info, parent: QWidget = None):
        super().__init__(type=f"tier{info['tier']}", parent=parent)

        self.hBoxLayout = QHBoxLayout(self)

        self.numberLabel = QLabel(str(number))
        self.nameLabel = ElidedLabel()
        self.nameWidget = QWidget(self)
        self.nameLayout = QVBoxLayout(self.nameWidget)
        self.nameLayout.setContentsMargins(0, 0, 0, 0)
        self.nameLayout.setSpacing(0)
        self.nameLayout.addWidget(self.nameLabel)
        self.detailLabel = ElidedLabel()
        self.detailLabel.setObjectName('rankingDetail')
        self.nameLayout.addWidget(self.detailLabel)
        self.detailLabel.hide()
        self.availabilityText = self.recentText = ''
        self.ownLabel = QLabel('我选')
        self.ownLabel.setStyleSheet('color: #17876d; font-size: 11px; font-weight: 600;')
        self.ownLabel.setToolTip('本人已锁定')
        self.ownLabel.hide()
        self.opponentLabel = QLabel('对面')
        self.opponentLabel.setStyleSheet('color: #d04a50; font-size: 11px; font-weight: 600;')
        self.opponentLabel.setToolTip('对面已锁定 · 当前分路榜中存在该英雄，不代表已确认对方分路')
        self.opponentLabel.hide()
        self.championIcon = PreferenceIcon(28, draw_favorite=False)
        self.championIcon.favoriteRequested.connect(self.favoriteRequested)
        self.championIcon.activated.connect(self.openChampion)
        self.favorite = False
        self._preferenceState = None
        self.favoriteButton = QToolButton(self)
        self.favoriteButton.setObjectName('favoriteButton')
        self.favoriteButton.setFixedSize(24, 28)
        self.favoriteButton.setText('☆')
        self.favoriteButton.setFocusPolicy(Qt.StrongFocus)
        self.favoriteButton.clicked.connect(lambda _: self.favoriteRequested.emit(self.championId))
        if info.get('source') == 'tencent-101':
            self.tierLabel = QLabel({0: '零档', 1: '一档', 2: '二档', 3: '三档', 4: '四档'}.get(info['tier'], '—'))
            self.tierLabel.setFixedWidth(28)
            self.tierLabel.setAlignment(Qt.AlignCenter)
            self.tierLabel.setObjectName("grade" + str(info['tier']))
        else:
            self.tierLabel = RoundedLabel(self._tierBadge(info['tier']), borderWidth=0, radius=0)

        # Parent these before changing visibility. A parentless visible QLabel
        # creates a separate native window for every row on first Mayhem load.
        self.winRateLabel = QLabel(self)
        self.winRateLabel.setObjectName("rankingWinRate")
        self.pickRateLabel = QLabel(self)
        self.banRateLabel = QLabel(self)

        self.countersLabel = QWidget(self)
        self.countersLayout = QHBoxLayout(self.countersLabel)

        self.countersLayout.setAlignment(Qt.AlignCenter)

        counters = info.get("counters")
        self.counterIcons = []
        if counters:
            for _ in counters[:3]:
                icon = PreferenceIcon(22)
                icon.favoriteRequested.connect(self.favoriteRequested)
                icon.activated.connect(self.openChampion)
                self.counterIcons.append(icon)
                self.countersLayout.addWidget(icon)
        else:
            icon = QLabel("--")
            self.countersLayout.addWidget(icon)

        self.bindChampion(info)
        self.__initWidget()
        self.__initLayout()

    @staticmethod
    def _tierBadge(tier):
        key = f'seraphine-ranking-tier-{tier}'
        badge = QPixmapCache.find(key)
        if badge is None:
            badge = tier_pixmap(tier)
            QPixmapCache.insert(key, badge)
        return badge

    def bindChampion(self, info):
        if self.type != f"tier{info['tier']}":
            self.setType(f"tier{info['tier']}")
            self.backgroundColorAni.stop()
            self.setBackgroundColor(self._normalBackgroundColor())
            self.tierLabel.setPixmap(self._tierBadge(info['tier']))
        self.info = info
        self.championId = info['championId']
        self.name = info['name']
        self.nameLabel.setText(self.name)
        self.championIcon.bindChampion(info, self.name)
        self._preferenceState = None
        for field, label in (('winRate', self.winRateLabel), ('pickRate', self.pickRateLabel),
                             ('banRate', self.banRateLabel)):
            rate = info[field]
            label.setText('--' if rate is None else f'{rate:.2%}')
        counters = (info.get('counters') or [])[:3]
        for icon, counter in zip(self.counterIcons, counters):
            name = counter.get('name', str(counter['championId']))
            icon.bindChampion(counter, f'{name} · 可用于对抗{self.name}')
        self.countersLabel.setToolTip('选谁打' + self.name + '：' +
            '、'.join(c.get('name', str(c['championId'])) for c in counters)
            if counters else '暂无克制数据')

    def __initWidget(self):
        self.setFixedHeight(42)
        self.numberLabel.setFixedWidth(26)
        self.numberLabel.setAlignment(Qt.AlignCenter)
        self.winRateLabel.setAlignment(Qt.AlignCenter)
        self.pickRateLabel.setAlignment(Qt.AlignCenter)
        self.banRateLabel.setAlignment(Qt.AlignCenter)

        mayhem = bool(self.info.get('mayhem'))
        self.tierLabel.setFixedWidth(32)
        self.winRateLabel.setFixedWidth(64 if mayhem else 62)
        self.pickRateLabel.setFixedWidth(64 if mayhem else 54)
        self.banRateLabel.setFixedWidth(64 if mayhem else 54)
        self.countersLabel.setFixedWidth(74)

        self.clicked.connect(self.__onClicked)

    def __initLayout(self):
        self.hBoxLayout.setContentsMargins(ROW_PADDING, 4, ROW_PADDING, 4)
        self.hBoxLayout.setSpacing(3)
        self.countersLayout.setContentsMargins(0, 0, 0, 0)
        self.countersLayout.setSpacing(2)

        self.hBoxLayout.addWidget(self.favoriteButton, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.numberLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.championIcon, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.nameWidget, 1)
        self.hBoxLayout.addWidget(self.ownLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.opponentLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.tierLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.winRateLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.pickRateLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.banRateLabel, alignment=Qt.AlignCenter)
        self.hBoxLayout.addWidget(self.countersLabel, alignment=Qt.AlignCenter)

    def applyRow(self, row, ranking):
        # A missing statistic shows "--" in its column, never shifts one row.
        for key in ('winRateLabel', 'pickRateLabel', 'banRateLabel', 'countersLabel'):
            getattr(self, key).setVisible(not getattr(ranking.titleBar, key).isHidden())
        self.numberLabel.setText(str(row.number))
        self.ownPick, self.opponent = row.ownPick, row.opponent
        self.ownLabel.setVisible(self.ownPick)
        self.opponentLabel.setVisible(self.opponent)
        self.availableRank = row.availableRank
        self.availabilityText = row.availabilityText
        self.nameLabel.setToolTip(' · '.join(filter(None, (
            self.name, self.availabilityText, '对面已锁定' if self.opponent else ''))))
        self.setPreferences(ranking.preferences)
        self.refreshDetail()
        for icon in self.counterIcons:
            icon.setDraftStatus('' if self.info.get('mayhem') else ranking.draftAvailability.status(icon.hero))
        self.update()

    def setPreferences(self, preferences):
        mayhem = bool(self.info.get('mayhem'))
        summary = preferences.summary(self.championId, mayhem)
        state = (self.championId in preferences.favorites, bool(preferences.account), tuple(summary.items()))
        if state != self._preferenceState:
            self._preferenceState = state
            self.favorite = state[0]
            self.favoriteButton.setEnabled(state[1])
            self.favoriteButton.setText('★' if self.favorite else '☆')
            if self.favoriteButton.property('favorite') != self.favorite:
                self.favoriteButton.setProperty('favorite', self.favorite)
                self.favoriteButton.style().polish(self.favoriteButton)
            self.favoriteButton.setAccessibleName(('取消收藏' if self.favorite else '收藏') + self.name)
            self.favoriteButton.setToolTip(('取消收藏 ' if self.favorite else '收藏 ') + self.name
                if preferences.account else '连接客户端后可收藏；收藏按账号分别保存。')
            self.recentText = (f"近 {summary['games']} 场 · {summary['wins']}胜 {summary['losses']}负"
                               if summary else '')
            self.refreshDetail()
        self.championIcon.setPreferences(preferences, mayhem)
        for icon in self.counterIcons:
            icon.setPreferences(preferences, mayhem)

    def refreshDetail(self):
        text = ' · '.join(part for part in (self.availabilityText, self.recentText) if part)
        self.detailLabel.setText(text)
        self.detailLabel.setToolTip(text)
        self.detailLabel.setVisible(bool(text))

    def contextMenuEvent(self, event):
        hero = self.championId
        menu = QMenu(self)
        action = menu.addAction('取消收藏' if self.favorite else '收藏英雄')
        action.setEnabled(self.favoriteButton.isEnabled())
        if menu.exec_(event.globalPos()) is action:
            self.favoriteRequested.emit(hero)

    def __onClicked(self):
        signalBus.toOpggBuildInterface.emit(self.championId, "", "")

    def openChampion(self, champion_id):
        signalBus.toOpggBuildInterface.emit(champion_id, '', '')
