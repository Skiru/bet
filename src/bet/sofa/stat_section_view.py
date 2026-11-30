"""The "Rynki statystyczne" legs of KUPON_<d>.html: the section's legs
(bet.sofa.stat_section, stat_section.json) with their evidence, shown inside
their match's block under "sekcja statystyczna - nie na kuponie".

Per leg: the dossier matchup ("zestawienie": the side's own k/n beside what
the opponent conceded, `dossier.matchups_for_legs`, read-only DB), the
fixture's referee with his career cards per game (02_fixtures.json, cards
legs), the head-to-head values of the leg's own metric and both sides' style
means (the match's dossier, when `read_set.py --stat-section` wrote one), and
every analyst / verifier read of that exact leg (reads.json). **Display
only**: every figure is a field of those artifacts; nothing here is a gate,
a confidence or a price. A missing piece says it is missing - never a guess.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from bet.sofa import dossier
from bet.sofa import stat_section as ss
from bet.sofa.veto import load_reads, matching_reads

# a family's style metric (dossier.style_profile `means` keys)
_STYLE_METRIC = {"corners": "corners", "shots": "shots"}


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def referee_text(fixture: Mapping[str, Any] | None) -> str:
    """"sędzia <name>: <yellow>/<games> żółtych na mecz ..." or a note."""
    ref = (fixture or {}).get("referee")
    if not isinstance(ref, Mapping) or not ref.get("name"):
        return "sędzia: nieznany (Sofascore podaje ~48 h przed meczem)"
    games = ref.get("games")
    if not isinstance(games, int) or games <= 0:
        return f"sędzia {ref['name']}: brak statystyk kariery"
    y = int(ref.get("yellow_cards") or 0)
    r = int(ref.get("red_cards") or 0) + int(ref.get("yellow_red_cards") or 0)
    return (f"sędzia {ref['name']}: {y / games:.2f} żółtej i {r / games:.2f} "
            f"czerwonej na mecz (kariera, {games} meczów)")


def _hits(values: list[float], line: Any, direction: Any) -> str:
    try:
        x = float(line)
    except (TypeError, ValueError):
        return ""
    k = sum(1 for v in values if (v > x if direction == "OVER" else v < x))
    word = "powyżej" if direction == "OVER" else "poniżej"
    return f" ({k}/{len(values)} {word} {x:g})"


def h2h_text(doc: Mapping[str, Any] | None, leg: Mapping[str, Any]) -> str:
    """The leg metric's values in the dossier's head-to-head meetings."""
    if doc is None:
        return "h2h: brak dossier meczu"
    found = dossier.leg_metric(str(leg.get("market")))
    if found is None:
        return "h2h: rynek bez licznika meczowego"
    metric = found[0]
    values: list[float] = []
    for m in doc.get("head_to_head") or []:
        v = (m.get("metrics") or {}).get(metric)
        if isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v):
            # a "każda z drużyn" joint grades on min(own, rival) as SETTLE
            # does; a side list is [own, opponent]
            v = min(v) if found[1] else (
                v[0] if str(leg.get("subject") or "") else sum(v))
        if isinstance(v, (int, float)):
            values.append(float(v))
    if not values:
        src = (doc.get("head_to_head_source") or {}).get("sofascore_h2h")
        return f"h2h: brak spotkań ze statystyką ({src or 'nie pytano'})"
    shown = ", ".join(f"{v:g}" for v in values[:8])
    hits = _hits(values, leg.get("line"), leg.get("direction"))
    return f"h2h {metric}: {shown}{hits}"


def style_text(doc: Mapping[str, Any] | None, fam: str | None) -> str:
    """Both sides' style means of the family's metric (za / przeciw)."""
    metric = _STYLE_METRIC.get(str(fam))
    if doc is None or metric is None:
        return ""
    style = doc.get("style") or {}
    parts = []
    for side in ("home", "away"):
        m = ((style.get(side) or {}).get("means") or {}).get(metric)
        name = ((doc.get("sides") or {}).get(side) or {}).get("name") or side
        if isinstance(m, Mapping) and m.get("za") is not None:
            parts.append(f"{name} {m['za']} za / {m.get('przeciw')} przeciw "
                         f"(n={m.get('n')})")
    return f"styl ({metric}): " + " · ".join(parts) if parts else ""


def notes_of(reads: list[Any], leg: Mapping[str, Any]) -> list[dict[str, str]]:
    try:
        line = None if leg.get("line") is None else float(leg["line"])
        got = matching_reads(reads, sofascore_event_id=int(leg["sofascore_event_id"]),
                             market=str(leg["market"]),
                             subject=str(leg.get("subject") or ""), line=line,
                             direction=str(leg["direction"]))
    except (KeyError, TypeError, ValueError):
        return []
    out = []
    for r in got:
        note = {"verdict": str(r.verdict), "author": str(r.author),
                "reason": str(r.reason)}
        if r.stability:
            note["stability"] = str(r.stability)
        out.append(note)
    return out


def build(run: Path, doc: Mapping[str, Any] | None,
          db_path: str | Path | None = None) -> dict[str, Any] | None:
    """The section's payload, or None when the day has no section record."""
    if not doc:
        return None
    legs = [dict(r, sport="football") for r in ss.shown(doc)]
    fixtures = {int(f["sofascore_event_id"]): f
                for f in _load(run / "02_fixtures.json") or []
                if isinstance(f, Mapping)
                and isinstance(f.get("sofascore_event_id"), int)}
    try:
        reads = load_reads(run / "reads.json")
    except (OSError, ValueError):
        reads = []
    try:
        matchups = dossier.matchups_for_legs(
            run, legs, **({"db_path": db_path} if db_path else {}))
    except (sqlite3.Error, OSError, ValueError, KeyError, TypeError):
        matchups = {}
    dossiers: dict[int, Any] = {}
    rows = []
    for leg in legs:
        eid = leg.get("sofascore_event_id")
        if isinstance(eid, int) and eid not in dossiers:
            dossiers[eid] = _load(dossier.dossier_path(run, "football", eid))
        dos = dossiers.get(eid) if isinstance(eid, int) else None
        fam = leg.get("family")
        rows.append({
            "key": leg.get("key"), "event_id": str(eid or ""),
            "match": leg.get("match"), "competition": leg.get("competition"),
            "ko_utc": leg.get("kickoff_utc"), "family": fam,
            # the internal market (the coupon rows' `family` vocabulary for
            # football: the page's "rynek" filter), line and direction
            "market_key": str(leg.get("market") or ""),
            "line": leg.get("line"), "direction": str(leg.get("direction") or ""),
            "market": (f"{leg['superbet_market']}: {leg.get('superbet_selection')}"
                       if leg.get("superbet_market")
                       else f"{leg.get('market')} {leg.get('subject') or ''} "
                            f"{leg.get('direction')} {leg.get('line')}"),
            "odds": leg.get("odds"), "p": leg.get("p"), "gap": leg.get("gap"),
            "implied": round(1.0 / float(leg["odds"]), 4) if leg.get("odds") else None,
            "odds_now": leg.get("odds_now"), "still": bool(leg.get("still")),
            "first_seen_utc": leg.get("first_seen_utc"),
            "confidence": leg.get("confidence"), "reason": leg.get("reason"),
            "matchup": matchups.get(dossier.matchup_key(leg), ""),
            "referee": (referee_text(fixtures.get(eid) if isinstance(eid, int)
                                     else None) if fam == "cards" else ""),
            "h2h": h2h_text(dos, leg),
            "style": style_text(dos, fam),
            "notes": notes_of(reads, leg),
        })
    return {"caption": ss.caption(), "rule": doc.get("rule"),
            "frozen": doc.get("frozen"), "rows": rows}
