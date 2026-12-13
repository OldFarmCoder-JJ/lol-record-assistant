"""Exercise the installed Chinese catalog and the widgets that render game data."""
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
os.environ['APPDATA'] = tempfile.mkdtemp(prefix='Seraphine-zh-')
sys.path.insert(0, str(ROOT / 'Seraphine'))
os.chdir(ROOT / 'Seraphine')
from app.common.qt_runtime import configure_platform_plugins
configure_platform_plugins()
from PyQt5.QtCore import QLocale, QTranslator
from PyQt5.QtWidgets import QApplication
from app.common.config import cfg, Language, LanguageSerializer
from app.lol.connector import JsonManager
from app.lol.tools import parseDetailRankInfo, rankBadge
from app.lol.hextech_live import reroll_advice, grade_label
from app.view.career_interface import CareerInterface
from app.view.game_info_interface import GameTab as TeamMatch
from app.view.search_interface import GameTab as SearchMatch
from app.view.opgg_mayhem_widget import _TierItem

app = QApplication([])
assert cfg.language.value is Language.CHINESE_SIMPLIFIED
for language in Language:
    serializer = LanguageSerializer()
    assert serializer.deserialize(serializer.serialize(language)) is language
assert Language.AUTO.isChinese == (QLocale.system().language() == QLocale.Chinese)
if Language.AUTO.isChinese:
    cfg.set(cfg.language, Language.AUTO, save=False)

translator = QTranslator()
assert translator.load(cfg.language.value.locale, 'Seraphine', '.', 'app/resource/i18n')
app.installTranslator(translator)
queues = [dict(id=queue, name=name, mapId=map_id, gameMode='')
          for queue, name, map_id in [(2400, 'ARAM: Mayhem', 12),
                                      (2450, 'ARAM: Mayhem Classic-ish', 12),
                                      (420, 'Ranked Solo/Duo', 11)]]
manager = JsonManager([], [], [], queues, [], {}, {}, [])
assert manager.getNameMapByQueueId(2400) == {'map': '嚎哭深渊', 'name': '海克斯大乱斗'}
assert manager.getNameMapByQueueId(2450)['name'] == '经典海克斯大乱斗'
assert manager.getNameMapByQueueId(420)['name'] == '排位赛 单排/双排'

career = CareerInterface()
career.resize(980, 610)
career.setLoadingPageEnabled(False)
career.show()
assert career.filterComboBox.itemText(3) == '海克斯大乱斗'
assert career.filterComboBox.itemText(6) == '云顶之弈'
ranks = dict(tier='PLATINUM', division='III', highestTier='EMERALD', highestDivision='I',
             previousSeasonEndTier='GOLD', previousSeasonEndDivision='II',
             wins=362, losses=373, leaguePoints=79)
career.rankInfo = parseDetailRankInfo({'queueMap': {'RANKED_SOLO_5x5': ranks}})
career._CareerInterface__updateTable()
app.processEvents()
for column, label in [(5, '铂金三'), (7, '翡翠一'), (8, '黄金二')]:
    cell = career.rankTable.item(0, column)
    assert cell.text() == label and not cell.icon().pixmap(24, 24).isNull()
assert career.rankTable.item(2, 0).text() == '云顶排位'
assert rankBadge('', 'NA', current=True).text == '未定级'
assert rankBadge('FUTURE', 'NA').text == '--'
assert rankBadge('MASTER', 'NA').text == '大师'
if '--preview' in sys.argv:
    career.rankTable.grab().save(str(Path(os.environ['TEMP']) / 'Seraphine-178-ranks.png'))
career.rankInfo = [['单 / 双排'], ['灵活排位'], ['云顶排位']]
career._CareerInterface__updateTable()
assert career.rankTable.item(0, 5) is None

game = dict(gameId=1, championIcon='app/resource/images/champion-0.png',
            name='海克斯大乱斗', kills=5, deaths=2, assists=12, shortTime='12/03 12:51')
for widget in (SearchMatch, TeamMatch):
    for win, remake, expected in [(True, False, '胜利'), (False, False, '失败'), (False, True, '重开')]:
        row = widget(dict(game, win=win, remake=remake))
        row.show()
        app.processEvents()
        assert row.resultLabel.text() == expected and row.resultLabel.isVisibleTo(row)
        assert row.resultLabel.parentWidget() is row
        row.hide()

grades = ['特级', '甲级', '乙级', '丙级', '丁级']
for tier, label in enumerate(grades):
    assert grade_label(tier) == _TierItem(tier).text() == label
rows = [dict(name=name, tier=3, rank=idx) for idx, name in enumerate('甲乙丙')]
kind, hint = reroll_advice(rows, ['甲', '乙', '丙'])
assert kind == 'reroll' and '丙级' in hint and 'C / D' not in hint
cfg.set(cfg.language, Language.ENGLISH, save=False)
assert rankBadge('PLATINUM', 'III').text == 'Platinum III'
assert manager.getMapNameById(12) == 'Howling Abyss'
print('PASS Chinese catalogs, raw queues and ranks, visible outcomes, rank badges, and Hextech grades.')
