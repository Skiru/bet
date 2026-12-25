"""Tennis "who leads a set after its first N games" - behind
``epochs.TENNIS_AFTER_GAMES_FROM_UTC`` (``epochs.tennis_after_games``); off,
nothing here is reached.

Superbet: "1. set - 1X2 po 2 gemach" (until 2026-12-03 "1. set - będzie
prowadzić po 2 gemach"), sets 1 and 2, after 2 / 4 / 6 games; selections
"po 2 - <name>" and "po 2 - Remis", ``specialBetValue`` "<games>-<set>".
Read as one market per (set, N), subject the leading player's listing name or
``DRAW``, line 0.5, OVER only (three-way: no single price is a complement).
A 3rd-set market (void unless the set is played) is not read.

Price (``p``): the point model's two serve-point probabilities
(bet.sofa.tennis_point_model: the forecast's own uncertainty and match-day
form drawn as SHEET's simulator draws them) -> each player's hold probability
-> games won after N. N is even and the server alternates, so each player
serves exactly N / 2 of them whoever opens the set, and the first server need
not be known.

Settlement (``after_games_value``): Sofascore's /point-by-point
(bet.sofa.point_by_point). Its games must be a legal, gapless record of the
set that agrees with the set's final score; anything else is no grade.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np

from bet.sofa import point_by_point as pbp
from bet.sofa.epochs import TENNIS_AFTER_GAMES_MARKETS
from bet.sofa.market_mapper import fold
from bet.sofa.tennis_point_model import (
    FloatArray,
    MatchForecast,
    draw_serve_probabilities,
)

DRAW = "__draw__"
LINE = 0.5
SIMS = 4000
NOTE = "TENNIS_AFTER_GAMES"
SETS = (1, 2)
AFTER = (2, 4, 6)
MARKETS = TENNIS_AFTER_GAMES_MARKETS


def market_of(set_no: int, games: int) -> str:
    return f"lead_set{set_no}_after{games}"


_KEYS = {market_of(s, n): (s, n) for s in SETS for n in AFTER}
assert frozenset(_KEYS) == MARKETS

_NAME = re.compile(r"^([12])\. set - (?:1x2|bedzie prowadzic) po ([246]) gemach$")
_SELECTION = re.compile(r"^po ([246]) - (.+)$")


def _text(name: str | None) -> str:
    return " ".join(fold(name).split())


def key_of(market: str) -> tuple[int, int] | None:
    """(set, games) of a market, or None."""
    return _KEYS.get(market)


def classify(
    market_name: str | None,
    selection_name: str | None,
    listing_names: Sequence[str],
) -> tuple[str, str, float, str] | None:
    """(market, subject, line, "OVER") of one odd, or None (another market,
    a selection that is neither player nor the draw)."""
    m, sel = _NAME.match(_text(market_name)), _SELECTION.match(_text(selection_name))
    if m is None or sel is None or m[2] != sel[1]:
        return None
    names = [n for n in listing_names if n]
    if len(names) != 2 or _text(names[0]) == _text(names[1]):
        return None
    who = sel[2].strip()
    subject = (DRAW if who == "remis"
               else next((n for n in names if _text(n) == who), None))
    if subject is None:
        return None
    return market_of(int(m[1]), int(m[2])), subject, LINE, "OVER"


def hold_probabilities(p: FloatArray) -> FloatArray:
    """P(the server wins his game) from his serve-point probability."""
    q = 1.0 - p
    out: FloatArray = p**4 * (1 + 4 * q + 10 * q**2) + (
        20 * p**3 * q**3 * p**2 / (p**2 + q**2))
    return out


def _binomial(k: int, p: FloatArray) -> list[FloatArray]:
    """P(X = 0 .. k) of a binomial with k trials, per draw."""
    rows = [np.ones_like(p)]
    for _ in range(k):
        nxt = [np.zeros_like(p) for _ in range(len(rows) + 1)]
        for i, r in enumerate(rows):
            nxt[i] = nxt[i] + r * (1.0 - p)
            nxt[i + 1] = nxt[i + 1] + r * p
        rows = nxt
    return rows


def lead_probabilities(f: MatchForecast, games: int, seed: int,
                       sims: int = SIMS) -> tuple[float, float, float]:
    """P(home leads), P(level), P(away leads) after ``games`` games."""
    pa, pb = draw_serve_probabilities(f, sims, np.random.default_rng(seed))
    each = games // 2
    own = _binomial(each, hold_probabilities(pa))  # home's service games won
    ret = _binomial(each, 1.0 - hold_probabilities(pb))  # and return games
    home = np.zeros(sims)
    level = np.zeros(sims)
    for i, a in enumerate(own):
        for j, b in enumerate(ret):
            if 2 * (i + j) > games:
                home += a * b
            elif 2 * (i + j) == games:
                level += a * b
    h, d = float(home.mean()), float(level.mean())
    return h, d, max(0.0, 1.0 - h - d)


# What set_lead says of a /point-by-point a later answer may repair.
POINT_BY_POINT_GAPS = frozenset({
    "NO_POINT_BY_POINT", "SET_NOT_COVERED", "GAMES_NOT_GAPLESS",
    "SERVE_NOT_ALTERNATING", "DISAGREES_WITH_SET_SCORE"})


def set_lead(payload: Mapping[str, Any] | None, set_no: int, games: int,
             final: tuple[int, int]) -> int | str:
    """1 home / 0 level / -1 away after ``games`` games of the set, or why
    the point-by-point does not say. ``final`` = the set's own score."""
    every = pbp.games(payload)
    if every is None:
        return "NO_POINT_BY_POINT"
    played = pbp.in_set(every, set_no)
    if len(played) < games:
        return "SET_NOT_COVERED"
    score = [0, 0]
    for i, g in enumerate(played):
        score[g.winner - 1] += 1
        if g.game_no != i + 1 or (g.home_games, g.away_games) != tuple(score):
            return "GAMES_NOT_GAPLESS"
        if i and g.server == played[i - 1].server and i < games:
            return "SERVE_NOT_ALTERNATING"
    if tuple(score) != final:
        return "DISAGREES_WITH_SET_SCORE"
    at = played[games - 1]
    return int(np.sign(at.home_games - at.away_games))


def after_games_value(market: str, subject_home: bool | None,
                      event: Mapping[str, Any],
                      payload: Mapping[str, Any] | None) -> float | str:
    """1.0 / 0.0 of the row (line 0.5): ``subject_home`` True / False = that
    player leads, None = level."""
    key = key_of(market)
    if key is None:
        return "NOT_AN_AFTER_GAMES_MARKET"
    set_no, games = key
    home = (event.get("homeScore") or {}).get(f"period{set_no}")
    away = (event.get("awayScore") or {}).get(f"period{set_no}")
    if not isinstance(home, int) or not isinstance(away, int):
        return "NO_SET_SCORE"
    lead = set_lead(payload, set_no, games, (home, away))
    if isinstance(lead, str):
        return lead
    want = 0 if subject_home is None else 1 if subject_home else -1
    return 1.0 if lead == want else 0.0


def describe(market: str, subject: str) -> str:
    set_no, games = _KEYS[market]
    who = "level" if subject == DRAW else f"{subject} leads"
    return f"set {set_no}: {who} after {games} games"


def superbet_words(market: str, subject: str) -> tuple[str, str] | None:
    """(market name, selection) as Superbet writes the row today."""
    key = key_of(market)
    if key is None:
        return None
    set_no, games = key
    who = "Remis" if subject == DRAW else subject
    return f"{set_no}. set - 1X2 po {games} gemach", f"po {games} - {who}"

