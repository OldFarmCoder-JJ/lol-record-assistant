from datetime import datetime
from pathlib import Path

from PyQt5.QtCore import Qt, QSignalBlocker, QSize, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPalette
from PyQt5.QtWidgets import (QDialog, QLabel, QVBoxLayout, QTableWidget, QTableWidgetItem,
                             QAbstractItemView, QHeaderView, QComboBox, QHBoxLayout, QStyledItemDelegate,
                             QGridLayout, QSizePolicy)
from app.common.qfluentwidgets import FluentIcon, PushButton, qconfig
from app.lol.connector import gameIconCachePath
from app.lol.draft_review import group_summary
from app.view.bp_assistant_widget import LANES
from app.view.draft_board import palette, font


class ReviewCells(QStyledItemDelegate):
    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        key = index.data(Qt.UserRole)
        if key:
            tone = QColor(palette()[key])
            option.palette.setColor(QPalette.Text, tone)
            option.palette.setColor(QPalette.HighlightedText, tone)


class DraftReviewDialog(QDialog):
    marked = pyqtSignal(object, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('BP 推荐复盘')
        self.resize(840, 530)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        self.summary = QLabel()
        self.summary.setObjectName('summary')
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.note = QLabel('按最终出场英雄匹配锁定前的推荐。重开、待结算、无推荐快照的场次不计胜率。')
        self.note.setObjectName('note')
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.table = QTableWidget(0, 7)
        self.table.setShowGrid(False)
        self.table.setIconSize(QSize(28, 28))
        self.table.setItemDelegate(ReviewCells(self.table))
        self.table.verticalHeader().setDefaultSectionSize(43)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setHorizontalHeaderLabels(['选人时间', '分路', '锁定', '出场', '推荐名次', '结果', '版本'])
        header = self.table.horizontalHeader()
        header.setFixedHeight(36)
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        for column in (2, 3):
            header.setSectionResizeMode(column, QHeaderView.Stretch)
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        layout.addWidget(self.table, 1)
        self.snapshot = QLabel()
        self.snapshot.setObjectName('snapshot')
        self.snapshot.setWordWrap(True)
        self.snapshot.setTextFormat(Qt.PlainText)
        layout.addWidget(self.snapshot)
        picks = QGridLayout()
        picks.setSpacing(4)
        self.candidates = []
        for i in range(12):
            card = QLabel()
            card.setTextFormat(Qt.PlainText)
            card.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            picks.addWidget(card, i//4, i%4)
            self.candidates.append(card)
        layout.addLayout(picks)
        controls = QHBoxLayout()
        controls.addWidget(QLabel('本人是否参考了建议'))
        self.followed = QComboBox()
        for label, value in (('未标记', None), ('参考了', 1), ('未参考', 0)):
            self.followed.addItem(label, value)
        controls.addWidget(self.followed)
        controls.addStretch()
        self.followed.activated.connect(self.mark_selected)
        self.refresh = PushButton('补查待结算对局')
        controls.addWidget(self.refresh)
        layout.addLayout(controls)
        self.rows = []
        self.table.itemSelectionChanged.connect(self.show_snapshot)
        qconfig.themeChangedFinished.connect(self.applyTheme)
        self.applyTheme()

    def applyTheme(self):
        c = palette()
        self.setStyleSheet(f"""
            QDialog {{ background: {c['bg']}; }}
            QLabel, QTableWidget, QComboBox, QComboBox QAbstractItemView {{
                font: 14px 'Microsoft YaHei UI'; color: {c['text']}; background: {c['bg']};
                selection-background-color: {c['hover']}; selection-color: {c['text']};
            }}
            QLabel#summary {{ font: bold 16px 'Microsoft YaHei UI'; color: {c['up']}; }}
            QLabel#note {{ color: {c['muted']}; }}
            QLabel#snapshot {{ font-weight: bold; }}
            QTableWidget {{ border: 1px solid {c['rule']}; border-radius: 6px; }}
            QTableWidget::item {{ border-bottom: 1px solid {c['rule']}; padding: 4px 7px; }}
            QTableWidget::item:selected {{ background: {c['hover']}; }}
            QHeaderView::section {{
                font: bold 14px 'Microsoft YaHei UI'; color: {c['muted']};
                background: {c['title']}; border: none; padding: 8px;
            }}
            QComboBox {{ border: 1px solid {c['track']}; border-radius: 5px; padding: 6px 12px; }}
            QComboBox:focus {{ border-color: {c['accent']}; }}
            QComboBox::drop-down {{ border: none; width: 20px; }}
            QComboBox::down-arrow {{ image: url({FluentIcon.ARROW_DOWN.path()}); width: 10px; height: 10px; }}
        """)
        self.show_snapshot()

    def render(self, rows, name):
        current = self.table.currentRow()
        game = self.rows[current]['game'] if 0 <= current < len(self.rows) else None
        self.rows = rows
        self.summary.setText(group_summary(rows) if rows else '从本版本开始记录。打完一局后，到这里看推荐命中和胜负。')
        self.table.setRowCount(len(rows))
        selected = 0
        icons = {}
        for i, r in enumerate(rows):
            if r['game'] == game:
                selected = i
            rank = r['rank']
            fields = (datetime.fromtimestamp(r['stamp']/1000).strftime('%m-%d %H:%M'),
                      dict(LANES).get(r['lane'], '未知'), name(r['locked']) if r['locked'] else '—',
                      name(r['played']) if r['played'] else '—',
                      '—' if rank is None else f'第{rank}名' if rank else '榜外',
                      r['result'] or '待匹配', r['version'])
            for col, field in enumerate(fields):
                item = QTableWidgetItem(str(field))
                item.setToolTip(str(field))
                if col in (2, 3):
                    hero = r['locked' if col == 2 else 'played']
                    if hero and hero not in icons:
                        path = Path(gameIconCachePath('champion', hero))
                        icons[hero] = QIcon(str(path)) if path.is_file() else QIcon()
                    if hero:
                        item.setIcon(icons[hero])
                else:
                    item.setTextAlignment(Qt.AlignCenter)
                if col in (4, 5):
                    item.setFont(font(14, True))
                    if col == 4:
                        key = 'gold' if rank and rank <= 3 else 'accent' if rank else 'muted'
                    else:
                        key = {'胜': 'up', '负': 'down'}.get(r['result'], 'muted')
                    item.setData(Qt.UserRole, key)
                self.table.setItem(i, col, item)
        if rows:
            self.table.setCurrentCell(selected, 0)
            self.table.selectRow(selected)
        self.show_snapshot()

    def mark_selected(self, index):
        i = self.table.currentRow()
        if 0 <= i < len(self.rows):
            self.marked.emit(self.rows[i]['game'], self.followed.itemData(index))

    def show_snapshot(self):
        i = self.table.currentRow()
        row = self.rows[i] if 0 <= i < len(self.rows) else {}
        self.followed.setEnabled(bool(row))
        with QSignalBlocker(self.followed):
            self.followed.setCurrentIndex({None:0, 1:1, 0:2}[row.get('followed')])
        picks = row.get('picks', [])
        locked_rank = next((n for n,p in enumerate(picks,1) if p[0] == row.get('locked')), None)
        lock_note = ''
        if row.get('locked') and row.get('played') and row['played'] != row['locked'] and picks:
            lock_note = ('最初锁定第%d名' % locked_rank if locked_rank else '最初锁定榜外英雄') + '，出场英雄已更换。\n'
        self.snapshot.setText(lock_note + '选前推荐' if picks else '暂无选前推荐快照')
        c = palette()
        for i, card in enumerate(self.candidates):
            card.setVisible(i < len(picks))
            if i >= len(picks):
                continue
            hero, name = picks[i]
            tag = '出场' if hero == row['played'] else '锁定' if hero == row['locked'] else ''
            card.setText(f'{i+1}   {name}   {tag}'.rstrip())
            card.setToolTip(card.text())
            bg, fg = ('first', 'up') if tag else ('title', 'muted')
            weight = 'bold' if tag else 'normal'
            card.setStyleSheet(f"background: {c[bg]}; color: {c[fg]}; font-weight: {weight};"
                               "border-radius: 5px; padding: 5px 8px;")

