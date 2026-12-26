"""Offline regression tests for BP points, locked pairs, accounts and patch rollover."""
import asyncio
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'Seraphine'))
from app.lol.champion_preferences import ChampionPreferences
from app.lol.draft_availability import DraftAvailability
from app.lol.draft_master import identify_opponent, recommend
from app.lol.draft_scoring import duel_points, lane_points, personal_fit
from app.lol.draftgap import assign_roles, dataset, jungle_picks, newer_patch, team_fit


def check_order(folder):
    prefs = ChampionPreferences(folder)
    prefs.set_account('test')
    available = DraftAvailability(active=True, pickable={501, 502})
    def picks(first, second, pair=None, fit=None):
        rows = [dict(championId=h, name=str(h), winRate=r, play=10000)
                for h, r in [(501, first), (502, second), (503, .50)]]
        return recommend('TOP', {503}, {504}, available, prefs, rows, str, 503, pair, pairs=fit)

    assert picks(.52, .48)[0].hero == 501 and picks(.48, .52)[0].hero == 502
    assert lane_points(1., 1) < lane_points(.51, 5000)
    assert lane_points(.55, None, .005) < lane_points(.55, None, .04)
    flex = [dict(championId=h) for h in (14, 11)]
    def opponent(shares, manual=0):
        return identify_opponent({}, set(shares), manual, flex, 'TOP', shares)[0]
    assert opponent({14:.39, 11:.07}) == 14
    assert opponent({14:.39, 11:.35}) == 0
    assert opponent({14:.39, 11:.07}, 11) == 11
    assert opponent({11:.07}) == 0
    assert picks(.51, .5, {502:dict(winRate=1., play=1)})[0].hero == 501
    assert picks(.51, .5, {502:dict(winRate=.55, play=2000)})[0].hero == 502
    def effect(n, inferred=False):
        return duel_points(.55, n, .5, .5, inferred)
    assert 0 == effect(0) < effect(1) < effect(None) < effect(2000, True) < effect(2000)
    assert duel_points(.51, 5000, .55, .49, False) < 0

    records = [dict(gameId=i+1, date=i, champion=502, queue=420, win=i<6, lane='TOP') for i in range(8)]
    prefs.set_recent(records + records + [dict(records[0], gameId=100, remake=True),
                                          dict(records[0], gameId=101, queue=2400)])
    fit = personal_fit(prefs, 502, 'TOP')
    assert 0 < personal_fit(prefs, 502, 'MID').points < fit.points <= 1.6
    assert '同路 8 场' in fit.label and '6胜 2负' in fit.detail
    assert picks(.505, .5)[0].hero == 502
    assert picks(.505, .5, {502:dict(winRate=.43, play=3000)})[0].hero == 501
    prefs.set_account('second')
    assert not prefs.ranked_lanes and personal_fit(prefs, 502, 'TOP').points == 0
    assert picks(.505, .5)[0].hero == 501

    # Assigning a support must reserve support for the local player, even for a flex ally.
    data = {str(h): {'statsByRole':{str(i):dict(games=10000 if i==0 else 100,
                                                 wins=5000 if i==0 else 50) for i in range(5)}}
            for h in range(501,505)}
    assert assign_roles({'myTeam':[dict(championId=504)]}, 'myTeam', {504}, data, lane='TOP')[0][1] != '0'
    ss = dict(myTeam=[dict(championId=504, assignedPosition='utility')],
              theirTeam=[dict(championId=503, assignedPosition='top')])
    def fit_for():
        return team_fit([dict(championData=data)]*2, 'TOP', ss, {504}, {503}, 503, str)
    def role(h, i='0'):
        return data[str(h)]['statsByRole'][i]
    role(502)['matchup'] = {'0':{'503':dict(games=2000, wins=1200)}}
    role(503)['matchup'] = {'0':{'502':dict(games=2000, wins=800)}}
    assert fit_for()(502, False).points > 0 and fit_for()(502, True).points == 0
    assert picks(.51, .50, fit=fit_for())[0].hero == 502
    assert picks(.51, .50, {502:dict(winRate=.50, play=500)}, fit_for())[0].hero == 501
    role(502)['synergy'] = {'4':{'504':dict(games=1, wins=1)}}
    assert 0 < fit_for()(502, True).points < .01 and not fit_for()(502, True).summary
    role(502)['synergy']['4']['504'] = dict(games=2000, wins=1200)
    assert fit_for()(502, True).points > 1 and '搭配504' in fit_for()(502, True).summary

    for h in (501,502):
        role(h,'1').update(games=10000, wins=5000)
    boards = {k:{(h,'1'):dict(winRate=.5) for h in (501,502)} for k in ('cn','kr')}
    args = ((dict(championData=data),dict(championData=data),boards),{},set(),set(),0,available,str)
    prefs.set_recent([dict(r, lane='JUNGLE') for r in records])
    dynamic = jungle_picks(*args, preferences=prefs)[0]
    regional = jungle_picks(*args)[0]
    assert [p.hero for p in dynamic] == [502,501] and regional[0].hero == 501
    assert jungle_picks(*args, original_order=True)[0][0].hero == 501
    assert dynamic[0].metrics == regional[1].metrics and '个人' in dynamic[0].explanation


async def check_patch(folder):
    assert newer_patch('16.10', '16.9.1')
    assert not newer_patch('16.10', '16.10.1') and not newer_patch('20261213', '16.10')
    class Response:
        patch = '16.24.1'
        calls = 0
        def get(self, *args, **kwargs):
            self.calls += 1
            return self
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        def raise_for_status(self): pass
        async def read(self): return json.dumps(dict(version=self.patch,championData={'1':{}})).encode()
    session = Response()
    async def read(version):
        return await dataset(session, folder, 'current-patch', version)
    await read('16.24')
    await read('16.24')
    assert session.calls == 1
    try:
        await read('16.25')
    except ValueError:
        pass
    else:
        raise AssertionError('Incompatible patch accepted')
    assert json.loads((folder/'current-patch.json').read_text())['version']=='16.24.1'
    session.patch = '16.25.1'
    assert (await read('16.25'))['version'] == '16.25.1' and session.calls == 3


if __name__ == '__main__':
    with TemporaryDirectory() as temp:
        check_order(Path(temp))
        asyncio.run(check_patch(Path(temp)))
    print('PASS dynamic ranking, sample weighting, pair deduplication, account isolation and patch rollover')
