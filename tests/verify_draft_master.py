"""Exercise the BP大师 panel via the normal champion-select event entry point."""
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

root = Path(__file__).resolve().parents[1]
os.environ['APPDATA'] = tempfile.mkdtemp(prefix='seraphine-draft-master-')
os.chdir(root / 'Seraphine')
sys.path.insert(0, os.getcwd())
from app.common.qt_runtime import configure_platform_plugins
configure_platform_plugins()
from PyQt5.QtWidgets import QApplication
from PyQt5.QtCore import QEvent, Qt
from app.lol.connector import connector
from app.lol.draft_availability import DraftAvailability
from app.view.opgg_window import OpggWindow
from app.view.draft_board import PICK_ROLE

app = QApplication([])
window = OpggWindow()
window.setAttribute(Qt.WA_DontShowOnScreen)
window.hextechLive.timer.stop()
window.followCheck.setChecked(False)
window.setAutoRefreshEnabled(False)
window.modeComboBox.setCurrentIndex(window.modeComboBox.findData('ranked'))
window.positionComboBox.setCurrentIndex(window.positionComboBox.findData('TOP'))
names = {54: '墨菲特', 24: '贾克斯', 17: '提莫', 114: '菲奥娜', 98: '慎', 14: '赛恩', 11: '剑圣', 121: '卡兹克'}
connector.manager = SimpleNamespace(getChampionNameById=lambda hero: names.get(hero, str(hero)))
flow = dict(phase='ChampSelect', gameData=dict(gameId=1, queue=dict(id=420, gameMode='CLASSIC')))
local = dict(cellId=0, assignedPosition='top', championId=0)
session = dict(gameId=1, localPlayerCellId=0, myTeam=[local], theirTeam=[], actions=[[]])

def panel_text():
    return '\n'.join([window.masterLabel.text(), *(
        window.masterList.item(i).text() for i in range(window.masterList.count()))])

def update(enemies, allies=(), hovered=(), banned=()):
    session['theirTeam'] = [dict(cellId=5+i, championId=h) for i, h in enumerate([*enemies, *hovered])]
    session['myTeam'] = [local] + [dict(cellId=i+1, championId=h) for i, h in enumerate(allies)]
    session['actions'] = [[dict(type='pick', actorCellId=p['cellId'], championId=p['championId'],
                                completed=p['championId'] not in hovered)
                           for p in session['theirTeam'] + session['myTeam'] if p['championId']]]
    session['bans'] = dict(myTeamBans=list(banned))
    window.onChampSelect(dict(data=session, eventType='Update'), flow=flow)
    return panel_text()

assert '等待' in update([], hovered=[11])
text = update([23, 11, 222], [101, 51])
assert '3名普攻手' in text and '墨菲特' in text and '补前排' in text, text
pick = next(window.masterList.item(i).data(PICK_ROLE) for i in range(window.masterList.count())
            if window.masterList.item(i).data(PICK_ROLE).hero == 54)
assert '补前排' in pick.summary and '3名普攻手' in pick.summary and pick.metrics.base is None
assert not window.masterList.jungle and window.masterLabel.locks.text().count('◆') == 3
assert '墨菲特' not in update([23, 11, 222], banned=[54])
tier = window.tierInterface.tierList
tier.setDraftAvailability(DraftAvailability.from_session(session, [24]))
window.refreshDraftMaster()
assert window.masterList.count() == 1 and '1. 贾克斯' in panel_text() and '3名普攻手' in panel_text()
text = update([14, 31, 223])
assert '菲奥娜' in text and '3名前排' in text, text
tier.preferences.favorites.add(114)
window.refreshDraftMaster()
assert '1. 菲奥娜' in panel_text() and '已收藏' in panel_text()
# Feed the same ranking shape used by the native regional ranking page.
window._displayedTierPayload = {'data': {'TOP': [
    dict(championId=14, name='赛恩', rank=1, counters=[dict(championId=114)]),
    dict(championId=114, name='菲奥娜', rank=2)]}}
window.displayedRankingKey = window._OpggWindow__rankingKey()
text = update([14])
assert '结合分路榜' in text and '同路克制榜可打赛恩' in text and '已收藏' in text, text
local['championId'] = 114
update([14])
assert window.masterLabel.isHidden()
local['championId'] = 0
update([14])
assert not window.masterLabel.isHidden()
window.onChampSelect({'eventType': 'Delete'})
assert window.masterLabel.isHidden()
# A second draft uses both regional jungle boards, even with no ranking panel loaded.
session['gameId'] = flow['gameData']['gameId'] = 2
local['assignedPosition'] = 'jungle'
from app.lol.opgg import opgg
import time
# Deterministic regional boards and an original-model prior for the live panel.
patch = {'version': '16.23.1', 'championData': {str(h): {'statsByRole': {
    str(i): {'games': 10000 if i == 1 else 100, 'wins': 5000 if i == 1 else 50}
    for i in range(5)}} for h in (11, 23, 222, 33, 254)}}
board = {(h, '1'): {'winRate': rate} for h, rate in ((11,.50),(33,.49),(254,.53))}
names.update({254: '蔚', 33: '龙龟'})
from app.lol.draftgap import estimates
from math import isclose
history = {str(h): {'statsByRole': {role: {'games': 10000, 'wins': 5000}}}
           for h, role in ((254, '1'), (22, '3'), (11, '1'))}
vi = history['254']['statsByRole']['1']
vi['synergy'] = {'3': {'22': {'games': 1000, 'wins': 600}}}
history['22']['statsByRole']['3']['synergy'] = {'1': {'254': {'games': 1000, 'wins': 600}}}
vi['matchup'] = {'1': {'11': {'games': 1000, 'wins': 400}}}
history['11']['statsByRole']['1']['matchup'] = {'1': {'254': {'games': 1000, 'wins': 600}}}
rates, _ = estimates(history, history, [(254,'1'), (22,'3')], [], {})
assert isclose(rates['original'], .55)  # Neutral 1000-game prior.
rates, _ = estimates(history, history, [(254,'1'), (22,'3')], [(11,'1')], {})
assert isclose(rates['original'], .5)  # Equal and opposite interaction ratings.
opgg.session = SimpleNamespace(closed=False)
window._gapInputs = (patch, patch, {'cn': board, 'kr': board})
window._gapTier = window.tierComboBox.currentData()
window._gapRefreshAt = time.monotonic() + 900
text = update([11, 23, 222])
assert '1. 蔚' in text and '国服' in text and '原版' in text and '补前排' not in text, text
metrics = window.masterList.item(0).data(PICK_ROLE).metrics
assert window.masterList.jungle and metrics.lane_cn == metrics.lane_kr == .53
assert metrics.original == .5 and metrics.missing_cn == metrics.missing_kr
assert metrics.missing_cn == (2 if '（模型分路）剑圣' in window.masterLabel.text() else 3)
assert window.masterList.header.height() == window.masterList.viewportMargins().top()
window.jungleOrder.setCurrentIndex(window.jungleOrder.findData('original'))
assert '1. 龙龟' in panel_text()  # Equal original rates break ties by champion ID.
window.jungleOrder.setCurrentIndex(0)
window.enemyJungle.setCurrentIndex(window.enemyJungle.findData(11))
assert '（手动）剑圣' in panel_text()
manual = window.masterList.item(0).data(PICK_ROLE).metrics
assert manual.missing_cn == manual.missing_kr == 2
assert '龙龟' not in update([11], banned=[33])
window.enemyJungle.setCurrentIndex(0)
opgg.session = None
window.hide()
window.onGameStatus('InProgress')
assert '对局中' in window.reviewEntry.text() and window.masterList.isHidden()
from app.common.config import cfg
cfg.set(cfg.autoShowOpgg, True)
window.onGameStatus('EndOfGame')
assert window.reviewEntry.isVisible() and '对局已结束' in window.reviewEntry.text()
window.reviewEntry.click()
assert window.reviewDialog.isVisible()
window.reviewDialog.close()
window.onGameStatus('Lobby')
assert '等待峡谷选人' in window.reviewEntry.text()
assert window.enemyJungle.isHidden()
flow['gameData']['queue']['id'] = 2400
update([14])
assert window.masterLabel.isHidden()
# Role and matchup evidence are independent of composition heuristics.
from app.lol.draft_master import recommend
from app.lol.champion_preferences import ChampionPreferences
prefs = ChampionPreferences(root)
rows = [dict(championId=h, rank=i, name=names.get(h,str(h)), winRate=wr)
        for i, (h, wr) in enumerate([(14,.526), (33,.502), (121,.510), (54,.508),
                                    (102,.503), (107,.477), (254,.508), (11,.516)], 1)]
def ranked(enemies, allies, pair=None):
    return recommend('JUNGLE', set(enemies), set(allies), DraftAvailability(),
                     prefs, rows, str, 11 if pair else 0, pair)
sion = next(p for p in ranked([99,142,202], [22,101,103]) if p.hero == 14)
assert '补前排' in sion.reason and '打坦' in sion.reason and '52.6%' in sion.stats, sion
assassin = next(p for p in ranked([99,101,22], []) if p.hero == 121)
assert '脆皮' in assassin.reason
malphite = next(p for p in ranked([51,222,119], []) if p.hero == 54)
assert '物理长手' in malphite.reason
with_duel = ranked([11,99,142], [22,101], {254:dict(winRate=.55,play=1200),102:dict(winRate=.99,play=1)})
assert with_duel[0].hero == 254 and '55.0%' in with_duel[0].stats and len(with_duel)>3
assert with_duel[0].metrics.duel == .55 and with_duel[0].metrics.games == 1200
local['assignedPosition']='jungle'
flow['gameData']['queue']['id'] = 420
window._displayedTierPayload={'data':{'JUNGLE':rows}}
text = update([99,142,202], [22,101,103])
assert window.masterList.count() == 0 and '等待统计服务连接' in text
# A fresh regional board can stand in for unavailable paired datasets, only in dynamic mode.
window._gapInputs = None
window._gapStatus = '双服估算暂缺'
window._displayedTierPayload['version'] = '16.24'
window.displayedRankingKey = window._OpggWindow__rankingKey()
opgg.session = SimpleNamespace(closed=False)
window.refreshDraftMaster()
assert window.masterList.count() and '暂用打野榜' in panel_text() and '动态排序分' in panel_text()
assert all(not window.masterList.item(i).icon().isNull() for i in range(window.masterList.count()))
window.jungleOrder.setCurrentIndex(window.jungleOrder.findData('regional'))
assert not window.masterList.count() and '双服估算暂缺' in panel_text()
opgg.session = None
window.jungleOrder.setCurrentIndex(0)
# The user's Poppy support game: actual interruptible abilities, not generic mobility.
enemies = {36, 104, 7, 67, 136}
poppy = next(p for p in recommend('SUPPORT', enemies, {233, 11, 127, 51},
                                  DraftAvailability(), prefs, [], str) if p.hero == 78)
assert all(t in poppy.reason for t in ('男枪E', '妖姬W去程', '薇恩Q', '龙王W')), poppy
assert '蒙多' not in poppy.reason
# No W-specific bonus for an enemy team of blinks/walkers.
assert all('W圈内' not in p.reason for p in recommend('SUPPORT', {38,81,36}, {22,11},
                                                       DraftAvailability(), prefs, [], str))
local['championId'] = 78
local['assignedPosition'] = 'utility'
update(list(enemies))
assert not window.ownGuide.isHidden() and '我选' in window.ownGuide.text()
opened = []
window._OpggWindow__toChampionBuildInterface = lambda *args: opened.append(args)
window.ownGuide.click()
assert opened == [(78, 'ranked', 'SUPPORT')]
# A post-lock trade changes the local portrait while the completed pick stays old.
local['championId'] = 89
window.onChampSelect(session, flow=flow)
window.ownGuide.click()
assert opened[-1] == (89, 'ranked', 'SUPPORT')
window.onGameStatus('Lobby')
assert window.ownGuide.isHidden()
window.stop()
window.hide()
window.deleteLater()
app.sendPostedEvents(None, QEvent.DeferredDelete)
print('PASS draft master: locked teams, rankings, bans, pickable, familiarity, lifecycle and mode')
