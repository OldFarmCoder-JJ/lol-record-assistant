"""Bounded ranking points for BP. These are not calibrated win probabilities."""
from math import log
from typing import NamedTuple


def bounded(value, limit):
    return max(-limit, min(limit, value))


def reliability(games, prior, unknown):
    if games is None:
        return unknown
    return games / (games + prior) if games > 0 else 0.


def lane_points(rate, games, pick_rate=None):
    if rate is None:
        return 0.
    # Bound the raw effect BEFORE shrinking: even 1/1 cannot dominate a lane.
    confidence = reliability(games, 1000, .65)
    # When volume is unavailable, be conservative with niche picks without
    # treating pick rate as an actual game count.
    if games is None and pick_rate is not None:
        confidence *= .45 + .55 * min(1., max(0., pick_rate) / .02)
    return bounded((rate - .5) * 100, 5) * confidence


def log_odds(rate):
    rate = min(.99, max(.01, rate if rate is not None else .5))
    return log(rate / (1 - rate))


def duel_points(observed, games, base, opponent_base, inferred):
    """Residual over the two standalone lane strengths, discounted for role ambiguity."""
    if observed is None:
        return 0.
    delta = log_odds(observed) - log_odds(base) + log_odds(opponent_base)
    support = reliability(games, 300, .35)
    return bounded(delta * 25, 6) * support * (.65 if inferred else 1.)


class Personal(NamedTuple):
    points: float
    label: str
    detail: str


def personal_fit(preferences, hero, lane):
    favorite = hero in preferences.favorites
    recent = preferences.summary(hero)
    same = preferences.ranked_lanes.get((hero, lane), {})
    games = recent.get('games', 0)
    played = same.get('games', 0)
    wins, losses = same.get('wins', 0), same.get('losses', 0)
    # Count off-role games lightly. Unknown results convey use, never a win/loss.
    volume = played + .25 * (games - played)
    points = .2 * favorite + 1.2 * volume / (volume + 4)
    if wins + losses >= 3:
        points += 2.5 * (wins - losses) / (wins + losses + 16)
    label = '已收藏' if favorite else ''
    detail = label
    if games:
        if played:
            label = f'同路 {played} 场'
        elif not favorite:
            label = f'排位 {games} 场'
        detail = ('已收藏 · ' if favorite else '') + f'已读取的近20场排位中使用 {games} 场，同路 {played} 场'
        if played:
            detail += f'（{wins}胜 {losses}负）'
    return Personal(bounded(points, 1.6), label, detail)


class PairFit(NamedTuple):
    points: float = 0.
    summary: str = ''
    detail: str = ''


class Score(NamedTuple):
    strength: float
    duel: float
    pairs: float
    traits: float
    personal: float

    @property
    def total(self):
        return sum(self)

    def breakdown(self):
        parts = [f'{name} {value:+.2f}' for name, value in zip(
            ('分路', '对位', '阵容', '特性', '个人'), self) if abs(value) >= .005]
        return f'动态排序分 {self.total:+.2f}（非胜率）' + ('\n' + '  '.join(parts) if parts else '')
