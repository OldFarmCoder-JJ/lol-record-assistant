"""Compact champion-select board. Keep plain item text for screen readers and tooltips."""
from functools import lru_cache

from PyQt5.QtCore import Qt, QRect, QRectF, QSize
from PyQt5.QtGui import QColor, QFont, QPainter, QPainterPath, QPen
from PyQt5.QtSvg import QSvgWidget
from PyQt5.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget,
                             QSizePolicy, QStyle, QStyledItemDelegate, QVBoxLayout, QWidget)

from app.common.qfluentwidgets import isDarkTheme, qconfig
from app.lol.draft_master import JungleStats

PICK_ROLE = Qt.UserRole + 1
LIGHT = dict(bg='#FFFFFF', text='#152F47', muted='#4A6278', rule='#DFE8EF', track='#D5E2EB',
             up='#007563', down='#BE4253', accent='#1666A2', gold='#99600A',
             first='#E5F6F4', hover='#E4EFFC', title='#E6EDF4')
DARK = dict(bg='#1C2735', text='#F3F7FF', muted='#B7C9DC', rule='#314052', track='#415369',
            up='#50E1C1', down='#FF8992', accent='#80BBFF', gold='#FFD077',
            first='#153D43', hover='#294360', title='#263648')


def palette():
    return DARK if isDarkTheme() else LIGHT


@lru_cache(None)
def font(size, bold=False, numeric=False):
    face = QFont('Segoe UI' if numeric else 'Microsoft YaHei UI')
    face.setPixelSize(size)
    face.setWeight(QFont.DemiBold if numeric and bold else QFont.Bold if bold else QFont.Normal)
    face.setStyleStrategy(QFont.PreferAntialias)
    face.setHintingPreference(QFont.PreferNoHinting)
    return face


def label(p, rect, text, face, color, align=Qt.AlignCenter):
    p.setFont(face)
    p.setPen(QColor(color))
    p.drawText(rect, align | Qt.AlignVCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, rect.width()))


class DraftHeading(QWidget):
    """Keep live controls on the same line as the lane and five lock markers."""
    def __init__(self, enemy, order):
        super().__init__()
        self.title = QLabel()
        self.title.setFont(font(16, True))
        self.role = QSvgWidget()
        self.role.setFixedSize(24, 24)
        self.lane = None
        self.progress = QLabel()
        self.progress.setFont(font(14))
        self.locks = QLabel()
        self.locks.setFont(font(18, True))
        row = QHBoxLayout()
        row.setSpacing(7)
        for widget in (self.role, self.title, self.progress, self.locks):
            row.addWidget(widget)
        row.addStretch()
        row.addWidget(enemy)
        row.addWidget(order)
        self.status = QLabel()
        self.status.setFont(font(14))
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 1, 0, 3)
        layout.setSpacing(3)
        layout.addLayout(row)
        layout.addWidget(self.status)
        qconfig.themeChangedFinished.connect(self.applyTheme)
        self.applyTheme()

    def applyTheme(self):
        c = palette()
        for widget, key in ((self.title, 'text'), (self.progress, 'muted'),
                            (self.locks, 'down'), (self.status, 'muted')):
            widget.setStyleSheet(f'color: {c[key]};')

    def present(self, lane, name, count, assigned, status):
        if self.lane != lane:
            self.lane = lane
            suffix = dict(TOP='top', MID='mid', JUNGLE='jng', ADC='bot', SUPPORT='sup').get(lane, 'all')
            self.role.load(f'app/resource/images/icon-position-{suffix}.svg')
        self.title.setText(f'BP大师  {name}')
        self.progress.setText(f'  敌方已锁 {count}/5')
        self.locks.setText(' '.join(['◆'] * count + ['◇'] * (5-count)))
        self.status.setText(('手选分路  ·  ' if not assigned else '') + status)
        self.setAccessibleName(self.text())
        self.show()

    def text(self):
        return ' '.join([self.title.text(), self.progress.text(), self.status.text()])


# Each percentage uses the same midline. Saturate outside 40–60% without rounding the label to the limit.
def rate(p, cell, value, c):
    if value is None:
        label(p, cell, '暂无', font(13), c['muted'])
        return
    delta = round(value * 100, 1) - 50
    color = c['up' if delta > 0 else 'down' if delta < 0 else 'text']
    x, y = cell.center().x(), cell.center().y()
    label(p, cell.adjusted(0, -5, 0, -5), f'{value:.1%}', font(18, True, True), color)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(c['track']))
    p.drawRoundedRect(QRectF(x-30, y+12, 60, 4), 2, 2)
    if delta:
        size = max(2, min(30, abs(delta)*3))
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(x if delta > 0 else x-size, y+12, size, 4), 1, 1)
    p.fillRect(x, y+10, 1, 8, QColor(c['muted']))


class DraftDelegate(QStyledItemDelegate):
    def sizeHint(self, option, index):
        return QSize(0, self.parent().rowHeight)

    def paint(self, p, option, index):
        board = self.parent()
        pick = index.data(PICK_ROLE)
        if not pick:
            return
        c = palette()
        r = option.rect
        p.save()
        p.translate(r.topLeft())
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        active = option.state & (QStyle.State_Selected | QStyle.State_MouseOver)
        key = 'hover' if active else 'first' if index.row() == 0 else 'bg'
        p.fillRect(0, 0, r.width(), r.height(), QColor(c[key]))
        p.fillRect(0, r.height()-1, r.width(), 1, QColor(c['rule']))
        if option.state & QStyle.State_HasFocus:
            p.setPen(QPen(QColor(c['accent']), 2))
            p.drawRect(1, 1, r.width()-2, r.height()-2)
        rank = index.row()+1
        mid = r.height()//2
        if rank <= 3:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(('#E8B44F', '#B6CBDC', '#E3A27E')[rank-1]))
            path = QPainterPath()
            path.moveTo(7, mid-11)
            for point in [(29, mid-11), (29, mid+6), (18, mid+12), (7, mid+6)]:
                path.lineTo(*point)
            p.drawPath(path)
        label(p, QRect(3, mid-15, 30, 27), str(rank), font(16, True, True),
              '#172B40' if rank <= 3 else c['muted'])
        portrait = QRect(37, mid-21, 42, 42)
        path = QPainterPath()
        path.addRoundedRect(QRectF(portrait), 10, 10)
        p.save()
        p.setClipPath(path)
        index.data(Qt.DecorationRole).paint(p, portrait)
        p.restore()

        cells = board.columns(r.width(), r.height())
        width = cells[0].left()-94
        metrics = pick.metrics
        if isinstance(metrics, JungleStats):
            title = QRect(89, 3, width, 25) if pick.summary else QRect(89, 0, width, r.height())
            label(p, title, pick.name, font(16, True), c['text'], Qt.AlignLeft)
            if pick.summary:
                label(p, QRect(89, 27, width, 25), pick.summary, font(13), c['muted'], Qt.AlignLeft)
            for cell, value in zip(cells, (metrics.cn, metrics.kr, metrics.original, metrics.lane_cn, metrics.lane_kr)):
                rate(p, cell, value, c)
            p.fillRect(cells[3].left(), 10, 1, r.height()-20, QColor(c['track']))
        else:
            label(p, QRect(89, 3, width, 25), pick.name, font(16, True), c['text'], Qt.AlignLeft)
            x = 98 + p.fontMetrics().horizontalAdvance(pick.name)
            if pick.familiarity:
                label(p, QRect(x, 4, max(0, cells[0].left()-x), 24), pick.familiarity,
                      font(13, True), c['gold'], Qt.AlignLeft)
            label(p, QRect(89, 27, width, 25), pick.summary or pick.reason, font(14), c['muted'], Qt.AlignLeft)
            rate(p, cells[0], metrics.base, c)
            if metrics.counter:
                label(p, cells[1].united(cells[2]), '克制榜推荐', font(14, True), c['accent'])
            else:
                rate(p, cells[1], metrics.duel, c)
                games = f'{metrics.games:,}' if metrics.games and metrics.duel is not None else '—'
                label(p, cells[2], games, font(16, True, True), c['muted'])
        p.restore()


class ColumnTitles(QWidget):
    def paintEvent(self, event):
        board = self.parent()
        c = palette()
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(c['title']))
        cells = board.columns(board.viewport().width(), self.height())
        title = '动态推荐' if board.dynamic else '推荐英雄'
        label(p, QRect(12, 0, cells[0].left()-14, self.height()), f'{title}  ({board.count()})',
              font(13, True), c['text'], Qt.AlignLeft)
        titles = ('分路胜率', '对位胜率', '对位场次')
        if board.jungle:
            titles = ('国服', '韩服', '原版', '国服', '韩服')
            for i, j, text, key in [(0, 2, '阵容估算', 'accent'), (3, 4, '打野分路胜率', 'muted')]:
                label(p, cells[i].united(cells[j]).adjusted(0, 1, 0, -21), text, font(14, True), c[key])
            p.fillRect(cells[3].left(), 5, 1, self.height()-10, QColor(c['track']))
            cells = [cell.adjusted(0, 20, 0, 0) for cell in cells]
        for i, (cell, title) in enumerate(zip(cells, titles)):
            key = 'accent' if board.jungle and i < 3 else 'muted'
            label(p, cell, title, font(13, True), c[key])


class DraftList(QListWidget):
    def __init__(self):
        super().__init__()
        self.jungle = False
        self.dynamic = False
        self.rowHeight = 56
        self.setFrameShape(QFrame.NoFrame)
        self.setMouseTracking(True)
        self.setAccessibleName('BP大师英雄推荐')
        self.setItemDelegate(DraftDelegate(self))
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollMode(self.ScrollPerPixel)
        self.header = ColumnTitles(self)
        self.header.setToolTip('短条中心为 50%，向左低于 50%，向右高于 50%。两端为 40% 和 60%。')
        self.setViewportMargins(0, 28, 0, 0)
        qconfig.themeChangedFinished.connect(self.applyTheme)
        self.applyTheme()

    def applyTheme(self):
        c = palette()
        self.setStyleSheet(f"""
            QListWidget {{ background: {c['bg']}; border: none; outline: none; }}
            QScrollBar:vertical {{ width: 8px; background: {c['bg']}; margin: 0; }}
            QScrollBar::handle:vertical {{ background: {c['muted']}; border-radius: 3px; min-height: 24px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
        """)
        self.header.update()
        self.viewport().update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.header.setGeometry(0, 0, self.width(), self.viewportMargins().top())

    def columns(self, width, height):
        widths = (78,) * 5 if self.jungle else (91, 91, 80)
        x = width - sum(widths)
        cells = []
        for size in widths:
            cells.append(QRect(x, 0, size, height))
            x += size
        return cells

    def fitRows(self, picks, screen_height=None):
        self.dynamic = bool(picks and picks[0].explanation)
        self.jungle = bool(picks and isinstance(picks[0].metrics, JungleStats))
        height = screen_height or self.screen().availableGeometry().height()
        limit = 4 if height >= 800 else 3 if height >= 680 else 2
        head = 43 if self.jungle else 28
        self.setViewportMargins(0, head, 0, 0)
        self.setFixedHeight(head + min(limit, len(picks)) * self.rowHeight)
        self.header.update()
        self.doItemsLayout()
