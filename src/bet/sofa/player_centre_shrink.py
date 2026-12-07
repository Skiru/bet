"""A footballer's centre shrunk toward the market's pool (epochs.
PLAYER_CENTRE_SHRINK).

A player market's centre was the raw mean of his ~8 starts with no prior
(run_sheet: NO_PRIOR - no league baseline exists for a player_ market). On
every row that mean is unbiased, but the print gate selects the players whose
mean is high by chance (winner's curse): the slope of the actual count on the
sample mean was 0.61 for player_tackles_for. Under the switch the centre of a
listed market is

    centre = (n x mean + K x pool) / (n + K)

with the market's K and pool from epochs.PLAYER_CENTRE_SHRINK_MARKETS (pool =
the market's mean actual count on the DEV window, one global number; K chosen
on DEV). SHEET (scripts/sofa/run_sheet.py) and the cache replay
(scripts/sofa/calibrate_from_cache.py --player-centre-shrink) call the same
function, so the curves fitted on the replay describe the centre SHEET prices.
"""

from __future__ import annotations

from collections.abc import Mapping

NOTE = "PLAYER_CENTRE_SHRINK"


def cell(market: str, markets: Mapping[str, tuple[float, float]]
         ) -> tuple[float, float] | None:
    """(K, pool) of a listed market, else None (the centre as before)."""
    return markets.get(market)


def shrunk_centre(n: float, mean: float, k: float, pool: float) -> float:
    """(n x mean + K x pool) / (n + K)."""
    if n < 0 or k < 0 or n + k <= 0:
        raise ValueError(f"shrunk_centre: n={n}, K={k}")
    return (n * mean + k * pool) / (n + k)


def describe(centre: float, n: float, mean: float, k: float, pool: float) -> str:
    """The row's note."""
    return (f"{NOTE}: centre {centre:.2f} = his {n:g}-match mean {mean:.2f} "
            f"shrunk toward the market's pool {pool:.4g} with K {k:g} "
            "(epochs.PLAYER_CENTRE_SHRINK)")
