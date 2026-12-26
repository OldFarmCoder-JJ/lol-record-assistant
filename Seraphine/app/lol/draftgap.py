"""DraftGap's medium-risk draft model and region-specific base-rate estimates."""
import asyncio
import json
import math
import tempfile
import time
from itertools import combinations, permutations, product
from pathlib import Path

from app.lol.draft_follow import LANES
from app.lol.draft_master import JungleStats, Pick
from app.lol.draft_scoring import PairFit, Score, bounded, lane_points, personal_fit

ROLES = {lane: str(i) for i, lane in enumerate(('TOP', 'JUNGLE', 'MID', 'ADC', 'SUPPORT'))}
PRIOR = 1000


def patch_key(version):
    return '.'.join(str(version).split('.')[:2])


def newer_patch(candidate, previous):
    """Compare ranked patches only. Mode labels and dates are not patch numbers."""
    left, right = (patch_key(v).split('.') for v in (candidate, previous))
    if len(left) != 2 or len(right) != 2 or not all(s.isdecimal() for s in left + right):
        return False
    return tuple(map(int, left)) > tuple(map(int, right))


async def dataset(session, folder, name, expected=None):
    path = Path(folder) / (name + '.json')

    def read():
        try:
            if 0 <= time.time() - path.stat().st_mtime < 4 * 3600:
                with path.open(encoding='utf8') as f:
                    data = json.load(f)
                if (data.get('championData') and data.get('version')
                        and (not expected or patch_key(data['version']) == patch_key(expected))):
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
        if expected and patch_key(data['version']) != patch_key(expected):
            raise ValueError('DraftGap 与排行版本不同，等待同版数据')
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


def lane_shares(current, heroes, lane):
    shares = {}
    for hero in heroes:
        games = {role: role_stats(current, (hero, role)).get('games') or 0 for role in ROLES.values()}
        total = sum(games.values())
        if total >= 200:
            shares[hero] = games[ROLES[lane]] / total
    return shares


def assign_roles(session, side, heroes, current, manual=0, lane='JUNGLE'):
    # Maximize the joint role likelihood subject to locked positions.
    heroes = sorted(heroes)
    assigned = {}
    for p in session.get(side, []):
        hero = p.get('championId')
        if hero not in heroes:
            continue
        position = LANES.get(str(p.get('assignedPosition') or '').lower())
        if not position and 11 in (p.get('spell1Id'), p.get('spell2Id')):
            position = 'JUNGLE'
        if position:
            assigned[hero] = ROLES[position]
    own_role = ROLES[lane]
    if manual in heroes:
        assigned = {h: r for h, r in assigned.items() if r != own_role}
        assigned[manual] = own_role
    roles = [r for r in ROLES.values() if r != own_role or side == 'theirTeam']
    def likelihood(layout):
        return (sum(assigned.get(h) == r for h, r in zip(heroes, layout)),
                sum(math.log(max(.01, role_stats(current, (h, r)).get('games') or 0))
                    for h, r in zip(heroes, layout)))
    layout = max(permutations(roles, len(heroes)), key=likelihood)
    return list(zip(heroes, layout))


def pair_effect(full, a, b, kind):
    left, right = role_stats(full, a), role_stats(full, b)
    ab = left.get(kind, {}).get(b[1], {}).get(str(b[0]), {})
    ba = right.get(kind, {}).get(a[1], {}).get(str(a[0]), {})
    games = ((ab.get('games') or 0) + (ba.get('games') or 0)) / 2
    if not games:
        return 0., 0
    expected = odds_rating(base_rate(left))
    reverse_wins = ba.get('wins') or 0
    if kind == 'matchup':
        expected -= odds_rating(base_rate(right))
        reverse_wins = (ba.get('games') or 0) - reverse_wins
    else:
        expected += odds_rating(base_rate(right))
    wins = ((ab.get('wins') or 0) + reverse_wins) / 2
    return odds_rating((wins + PRIOR * probability(expected)) / (games + PRIOR)) - expected, games


def synergy_or_matchup(full, a, b, kind):
    return pair_effect(full, a, b, kind)[0]


def team_fit(datasets, lane, session, allies, enemies, opponent, name):
    """Assign the other nine slots once per draft, then score candidate-dependent pairs only."""
    current, full = (data['championData'] for data in datasets)
    team = assign_roles(session, 'myTeam', allies, current, lane=lane)
    rivals = assign_roles(session, 'theirTeam', enemies, current, opponent, lane)
    return pair_evaluator(full, lane, session, team, rivals, opponent, name)


def pair_evaluator(full, lane, session, team, rivals, opponent, name):
    confirmed = {p.get('championId') for side in ('myTeam', 'theirTeam') for p in session.get(side, [])
                 if LANES.get(str(p.get('assignedPosition') or '').lower())
                 or 11 in (p.get('spell1Id'), p.get('spell2Id'))}

    def evaluate(hero, skip_duel):
        pick = hero, ROLES[lane]
        contributions = []
        for kind, others in (('synergy', team), ('matchup', rivals)):
            for other in others:
                if skip_duel and other[0] == opponent:
                    continue
                residual, games = pair_effect(full, pick, other, kind)
                if not games:
                    continue
                # DraftGap shrinks with a 1000-game prior. Also cap outliers before
                # aggregating so one very rare pair cannot drive the whole ranking.
                effect = bounded(25 * residual, 6 * games / (games + PRIOR))
                if other[0] not in confirmed:
                    effect *= .7
                contributions.append((effect, kind, other[0], games))
        if not contributions:
            return PairFit()
        points = bounded(sum(c[0] for c in contributions), 3.)
        effect, kind, other, games = max(contributions, key=lambda c: abs(c[0]))
        if kind == 'synergy':
            text = '搭配' + name(other) if effect > 0 else '与' + name(other) + '配合弱'
        else:
            text = '对' + name(other) + ('偏优' if effect > 0 else '偏弱')
        summary = text if games >= 200 and abs(effect) >= .45 and effect * points > 0 else ''
        detail = f'近30天 {len(contributions)} 组搭配与对抗（含分路推断）'
        if summary:
            detail += f'，{text}，约 {games:,.0f} 场'
        return PairFit(points, summary, detail)
    return evaluate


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


def jungle_picks(inputs, session, allies, enemies, manual, availability, name, original_order=False,
                 *, preferences=None):
    patch, history, regions = inputs
    current, full = patch['championData'], history['championData']
    team = assign_roles(session, 'myTeam', allies, current)
    opponents = assign_roles(session, 'theirTeam', enemies, current, manual)
    dynamic = preferences is not None and not original_order
    if dynamic:
        pairs = pair_evaluator(full, 'JUNGLE', session, team, opponents, manual, name)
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
        stats = JungleStats(rates['cn'], rates['kr'], rates['original'],
                            regions['cn'][pick]['winRate'], regions['kr'][pick]['winRate'],
                            missing['cn'], missing['kr'])
        reason = f'打野分路胜率　国服 {stats.lane_cn:.1%} · 韩服 {stats.lane_kr:.1%}'
        if stats.fallback:
            reason += ' · ' + stats.fallback
        score = rates['original'] if original_order else (rates['cn'] + rates['kr']) / 2
        hint = explanation = ''
        if dynamic:
            # The visible projections already include synergy. Use only lane
            # baselines here, adding the 30-day residual exactly once.
            cn, kr = (lane_points(regions[k][pick]['winRate'], regions[k][pick].get('play'),
                                  regions[k][pick].get('pickRate'))
                      for k in ('cn', 'kr'))
            local = role_stats(current, pick)
            patch_strength = lane_points(base_rate(local), local.get('games'))
            strength = .4 * (cn + kr) + .2 * patch_strength
            personal = personal_fit(preferences, hero, 'JUNGLE')
            pair = pairs(hero, False)
            factors = Score(strength, 0., pair.points, 0., personal.points)
            score = factors.total
            hint = personal.label or pair.summary or ('分路强势' if strength >= 1. else '综合推荐')
            explanation = '\n'.join(filter(None, (personal.detail, pair.detail, factors.breakdown())))
        ranked.append((-score, hero, Pick(hero, name(hero), '', reason, stats,
                                          summary=hint, explanation=explanation)))
    return [row[2] for row in sorted(ranked)[:12]], opponents
