"""DraftGap's medium-risk draft model and region-specific base-rate estimates."""
import asyncio
import json
import math
import tempfile
import time
from itertools import combinations, permutations, product
from pathlib import Path

from app.lol.draft_follow import LANES
from app.lol.draft_master import Pick

ROLES = {lane: str(i) for i, lane in enumerate(('TOP', 'JUNGLE', 'MID', 'ADC', 'SUPPORT'))}
PRIOR = 1000


async def dataset(session, folder, name):
    path = Path(folder) / (name + '.json')

    def read():
        try:
            if 0 <= time.time() - path.stat().st_mtime < 4 * 3600:
                with path.open(encoding='utf8') as f:
                    data = json.load(f)
                if data.get('championData') and data.get('version'):
                    return data
        except (OSError, ValueError, AttributeError):
            pass

    loop = asyncio.get_running_loop()
    cached = await loop.run_in_executor(None, read)
    if cached:
        return cached
    url = 'https://bucket.draftgap.com/datasets/v5/' + name + '.json'
    async with session.get(url, timeout=120) as response:
        response.raise_for_status()
        content = await response.read()

    def save():
        data = json.loads(content)
        if not data.get('championData') or not data.get('version'):
            raise ValueError('DraftGap 数据格式异常')
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
            temporary = Path(f.name)
        try:
            temporary.write_bytes(content)
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
        return data

    return await loop.run_in_executor(None, save)


def odds_rating(rate):
    rate = max(1e-10, min(1 - 1e-10, rate))
    return math.log(rate / (1 - rate))


def probability(score):
    return 1 / (1 + math.exp(-score))


def role_stats(data, pick):
    hero, role = pick
    return data.get(str(hero), {}).get('statsByRole', {}).get(role, {})


def base_rate(stats):
    return (stats.get('wins') or 0) / stats['games'] if stats.get('games') else .5


def assign_roles(session, side, heroes, current, manual=0):
    # Maximize the joint role likelihood subject to locked positions.
    heroes = sorted(heroes)
    assigned = {}
    for p in session.get(side, []):
        hero = p.get('championId')
        if hero not in heroes:
            continue
        lane = LANES.get(str(p.get('assignedPosition') or '').lower())
        if not lane and 11 in (p.get('spell1Id'), p.get('spell2Id')):
            lane = 'JUNGLE'
        if lane:
            assigned[hero] = ROLES[lane]
    if manual in heroes:
        assigned = {h: r for h, r in assigned.items() if r != '1'}
        assigned[manual] = '1'
    roles = [r for r in ROLES.values() if r != '1' or side == 'theirTeam']
    def likelihood(layout):
        return (sum(assigned.get(h) == r for h, r in zip(heroes, layout)),
                sum(math.log(max(.01, role_stats(current, (h, r)).get('games') or 0))
                    for h, r in zip(heroes, layout)))
    layout = max(permutations(roles, len(heroes)), key=likelihood)
    return list(zip(heroes, layout))


def synergy_or_matchup(full, a, b, kind):
    left, right = role_stats(full, a), role_stats(full, b)
    ab = left.get(kind, {}).get(b[1], {}).get(str(b[0]), {})
    ba = right.get(kind, {}).get(a[1], {}).get(str(a[0]), {})
    games = ((ab.get('games') or 0) + (ba.get('games') or 0)) / 2
    if not games:
        return 0.
    expected = odds_rating(base_rate(left))
    reverse_wins = ba.get('wins') or 0
    if kind == 'matchup':
        expected -= odds_rating(base_rate(right))
        reverse_wins = (ba.get('games') or 0) - reverse_wins
    else:
        expected += odds_rating(base_rate(right))
    wins = ((ab.get('wins') or 0) + reverse_wins) / 2
    return odds_rating((wins + PRIOR * probability(expected)) / (games + PRIOR)) - expected


def estimates(current, full, allies, enemies, regions):
    relative = sum(synergy_or_matchup(full, a, b, 'matchup') for a, b in product(allies, enemies))
    for team, sign in ((allies, 1), (enemies, -1)):
        relative += sign * sum(synergy_or_matchup(full, a, b, 'synergy') for a, b in combinations(team, 2))
    scores = dict.fromkeys(('original', *regions), relative)
    missing = dict.fromkeys(regions, 0)
    for team, sign in ((allies, 1), (enemies, -1)):
        for pick in team:
            patch = role_stats(current, pick)
            baseline = ((patch.get('wins') or 0) + PRIOR * base_rate(role_stats(full, pick))) / (
                (patch.get('games') or 0) + PRIOR)
            scores['original'] += sign * odds_rating(baseline)
            for region, board in regions.items():
                rate = board.get(pick, {}).get('winRate')
                missing[region] += rate is None
                scores[region] += sign * odds_rating(baseline if rate is None else rate)
    return {source: probability(score) for source, score in scores.items()}, missing


def jungle_picks(inputs, session, allies, enemies, manual, availability, name, original_order=False):
    patch, history, regions = inputs
    current, full = patch['championData'], history['championData']
    team = assign_roles(session, 'myTeam', allies, current)
    opponents = assign_roles(session, 'theirTeam', enemies, current, manual)
    ranked = []
    for pick in regions['cn'].keys() & regions['kr'].keys():
        hero, role = pick
        if role != '1' or hero in allies or hero in enemies or str(hero) not in current:
            continue
        if availability.status(hero) in ('picked', 'banned', 'unavailable'):
            continue
        if (role_stats(full, pick).get('games') or 0) * 7 / 30 < 1000:
            continue
        rates, missing = estimates(current, full, team + [pick], opponents, regions)
        stats = f"阵容估算　国服 {rates['cn']:.1%} · 韩服 {rates['kr']:.1%} · 原版 {rates['original']:.1%}"
        reason = '打野分路胜率　' + ' · '.join(
            f"{label} {regions[key][pick]['winRate']:.1%}" for key, label in (('cn', '国服'), ('kr', '韩服')))
        if any(missing.values()):
            reason += f" · 缺分路数据沿用原版（国服 {missing['cn']} 位、韩服 {missing['kr']} 位）"
        score = rates['original'] if original_order else (rates['cn'] + rates['kr']) / 2
        ranked.append((-score, hero, Pick(hero, name(hero), '', reason, stats)))
    return [row[2] for row in sorted(ranked)[:12]], opponents
