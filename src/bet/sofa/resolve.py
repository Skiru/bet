import functools
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from rapidfuzz import fuzz

from bet.sofa.cache import SofaCache
from bet.sofa.client import SofascoreClient
from bet.sofa.config import SofaConfig, config_path
from bet.sofa.contracts import Fixture, RefereeRecord, Sport
from bet.sofa.names import levels_compatible, normalize_name, team_levels
from bet.sofa.timeutil import now

logger = logging.getLogger(__name__)

# Fuzzy threshold for the opponent's name (E4 step 6).
#
# 82 with `name_score` below, not 85 with a bare `fuzz.ratio`. The pair was
# measured together, on the 982 (board side -> Sofascore side) pairs of the
# 2026-09-18 slate, against every other team name of the same sport that day
# as the negative set — 496,058 comparisons:
#
#     fuzz.ratio            @85   recall 87.3%   11 false pairs (0.22 / 10k)
#     name_score + level    @82   recall 97.1%   11 false pairs (0.22 / 10k)
#     name_score + level    @85   recall 96.2%    6 false pairs (0.12 / 10k)
#
# (Both rows are measured through the shipped `normalize_name`, so the alias
# table's contribution is in the baseline too; the 9.8 pp is the scorer and the
# threshold alone.) So this is +9.8 pp of recall at exactly the false-positive
# rate production already ran at. What the old threshold was actually
# rejecting was club
# affixes, because `fuzz.ratio` is whole-string: "lens" against "rc lens"
# scores 72.7, "monaco" against "as monaco" 80.0. Two Ligue 1 and Bundesliga
# fixtures — Monaco·Lens and Bayern Monachium·Union Berlin — were dropped from
# the 2026-09-18 slate for exactly that, with the right event found, in
# window, and refused on the name (F50).
NAME_MATCH_THRESHOLD = 82.0
# At or above this, the two names are the same string after folding, so the
# identity is CONFIRMED rather than FUZZY. Compared on `fuzz.ratio` alone, and
# deliberately: a token-set score of 100 means "one name's words are a subset
# of the other's", which is a good reason to accept a match and no reason at
# all to call the two strings equal. "Lens" is not the string "RC Lens".
NAME_EXACT_THRESHOLD = 99.0


def name_score(a: str, b: str) -> float:
    """How alike two team names are, ignoring club affixes.

    `fuzz.ratio` measures the whole string, so every "FC", "AS", "RC", "1." and
    "SC" that one source prints and the other does not is charged as a
    difference — and on a short name that is most of the string. `token_set`
    compares the word sets instead, which is exactly the right question for
    "RC Lens" vs "Lens" and the wrong one for "Real Madrid" vs "Real Sociedad"
    (58.3 either way). Taking the larger keeps both readings.
    """
    return max(fuzz.ratio(a, b), fuzz.token_set_ratio(a, b))


# How far the two sources' kickoffs may differ and still be the same match.
#
# Per sport, and that is not tidiness. In football the median disagreement is
# 0 minutes, so ±24 h buys nothing and costs the F25 defect directly: 23 h was
# exactly the gap that let "the same two clubs, tomorrow, in the women's
# league" look like today's men's fixture. In tennis eight-hour disagreements
# are legal and routine — Sofascore publishes ITF kickoffs in the tournament's
# local time as though it were UTC (F26) — so the wide window has to stay
# there. Cutting it globally would have closed F25 and opened a bigger hole.
MATCH_WINDOW_S: dict[str, float] = {
    "football": 6 * 3600,
    "tennis": 24 * 3600,
    # The shadow sports (src/bet/sofa/shadow.py). A hockey or volleyball side
    # plays the same opponent on consecutive days (back-to-back series), so a
    # 24 h window would match yesterday's game; kickoffs agree like football's.
    "ice-hockey": 6 * 3600,
    "basketball": 6 * 3600,
    "volleyball": 6 * 3600,
}
DEFAULT_MATCH_WINDOW_S = 24 * 3600

# A reversal this clear is not a near-miss. Measured over the whole 2026-09-18
# artifact: 483 of 484 fixtures agreed on orientation, zero were ambiguous, and
# the single reversal scored 54.5 direct against 200.0 crossed.
ORIENTATION_MARGIN = 20.0

# Which listing routes exist, per sport.
#
# team/{id}/events/next/ does not exist for tennis entities. Not "no upcoming
# matches" — the route itself: 179 requests, 179 404s, a clean 100% (F17).
# Nothing is lost by not asking, because events/last for tennis carries
# notstarted matches too (179 of them in the cache), so the fallback already
# covered it. For football next works and is kept: 48 of 53 came back 200.
ListingKind = Literal["last", "next"]
LISTING_KINDS_BY_SPORT: dict[str, tuple[ListingKind, ...]] = {
    "football": ("next", "last"),
    "tennis": ("last",),
    # The shadow sports are only ever resolved by SHADOW_SETTLE, for a game
    # that is over, and a finished game is on the first page of events/last.
    # With next and three pages each a hockey side cost six listings a
    # lookup (measured 2026-09-29, ~1 req/s through the bridge). A postponed
    # game is then not found and ends GAVE_UP rather than VOID - either way
    # it is not graded.
    "ice-hockey": ("last",),
    "basketball": ("last",),
    "volleyball": ("last",),
}
DEFAULT_LISTING_KINDS: tuple[ListingKind, ...] = ("next", "last")
LISTING_PAGES_BY_SPORT: dict[str, int] = {
    "ice-hockey": 1,
    "basketball": 1,
    "volleyball": 1,
}
DEFAULT_LISTING_PAGES = 3

# Sports whose search is asked with &sport=<slug>. Sofascore's unscoped search
# returns 20 results ranked across every sport, and a volleyball or
# basketball side shares its name with a football club far more often than
# not: on 2026-09-29 only 7 of 22 volleyball games resolved, and "afturelding"
# / "hamar" / "estudiantes de la plata" returned no volleyball team at all
# unscoped while the scoped search put one first. Football and tennis keep the
# unscoped search they were measured with.
SPORT_SCOPED_SEARCH = frozenset({"ice-hockey", "basketball", "volleyball"})

# Markers Superbet uses for a women's team, in the side name.
_WOMEN_SUPERBET_MARKERS = (
    "(k)",
    "(w)",
    "(f)",
    " kobiety",
    " women",
)
# Markers Sofascore uses for a women's competition, in the competition name.
# The competition is the reliable carrier: entity 296052 is called plainly
# "IF Gnistan" and plays exclusively in women's competitions, so the team name
# says nothing (F25).
_WOMEN_COMPETITION_MARKERS = (
    "women",
    "kobiet",
    "feminin",
    "femenin",
    "femminil",
    "frauen",
    "damen",
    "girls",
)


# Sports whose sides are teams, which Superbet marks "(K)" when they are
# women's. The gender gate is right for every one of them and wrong only for
# tennis, where a side is a person (see match_quality).
TEAM_SPORTS = frozenset({"football", "ice-hockey", "basketball", "volleyball"})


def superbet_gender(name: str) -> str:
    """ "W" if Superbet marks this side as a women's team, else "M"."""
    lowered = f" {(name or '').lower().strip()}"
    return "W" if any(m in lowered for m in _WOMEN_SUPERBET_MARKERS) else "M"


def entity_gender(team: dict[str, Any]) -> str | None:
    """Sofascore's own gender field on a team: "W", "M", or None if absent."""
    raw = (team or {}).get("gender")
    if raw == "F":
        return "W"
    if raw == "M":
        return "M"
    return None


def sofascore_gender(event: dict[str, Any]) -> str:
    """ "W" if this is a women's match, else "M".

    The teams carry Sofascore's own `gender` field, and it is read first. The
    competition-name markers are only the fallback: they have no word for
    "NWSL", "WE-League", "Liga F" or "Damallsvenskan", and so called 4,919
    cached women's events (9.4% of them) men's - every one then failed the
    gender gate below (2026-09-28).
    """
    for side in ("homeTeam", "awayTeam"):
        gender = entity_gender(event.get(side) or {})
        if gender is not None:
            return gender
    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    category = tournament.get("category") or {}
    text = " ".join(
        str(part or "").lower()
        for part in (
            tournament.get("name"),
            tournament.get("slug"),
            unique.get("name"),
            unique.get("slug"),
            category.get("name"),
        )
    )
    return "W" if any(m in text for m in _WOMEN_COMPETITION_MARKERS) else "M"


def orientation_is_reversed(
    event: dict[str, Any], superbet_side_a: str, superbet_side_b: str
) -> bool:
    """True when Superbet's (side_a, side_b) maps to Sofascore's (away, home).

    This has value of its own, beyond identity: per-team markets — a side's
    corners, a side's cards, every `*_for` — are attributed by position, so a
    reversal prices the wrong team's sample even when the match is right.
    """
    home = normalize_name((event.get("homeTeam") or {}).get("name", ""))
    away = normalize_name((event.get("awayTeam") or {}).get("name", ""))
    if not home or not away or not superbet_side_a or not superbet_side_b:
        return False

    a = normalize_name(superbet_side_a)
    b = normalize_name(superbet_side_b)
    direct = fuzz.ratio(a, home) + fuzz.ratio(b, away)
    crossed = fuzz.ratio(a, away) + fuzz.ratio(b, home)
    return crossed - direct > ORIENTATION_MARGIN


_SQUAD_MARKER_SUFFIX = re.compile(r"(?:\s*\((?:w|r)\))+\s*$")


# The shadow sports' opponent check (see `shadow_opponent_agrees`).
SHADOW_EXACT_KICKOFF_S = 15 * 60
# Words that name what a club is, not which one: two different clubs share them.
_GENERIC_NAME_TOKENS = frozenset(
    {
        "club", "clube", "klub", "basket", "basketball", "volley", "volleyball",
        "voley", "hockey", "team", "sport", "sports", "sporting", "city",
        "united", "women", "ladies", "feminin", "femenino", "feminino",
        "university", "universidad", "state", "academy", "reserves", "athletic",
        "atletico", "deportivo", "racing", "union", "olympic", "olimpia",
        "dynamo", "dinamo", "spartak", "lokomotiv", "real", "royal", "tenis",
        "hapoel", "maccabi", "beitar", "metallurg", "torpedo", "volei",
        "voleibol", "basquet", "pallavolo", "pallacanestro", "esporte",
    }
)  # fmt: skip


_LETTER_DOT = re.compile(r"(?<=[a-z])\.(?=[a-z])")


def _name_parts(norm: str) -> list[str]:
    """A name without its squad marker, whole and split at "/" - Sofascore
    names a volleyball or basketball side "sponsor/club" ("Itambé/Minas Tênis
    Clube", "Dentil/Praia Clube") where Superbet prints the club alone."""
    bare = _SQUAD_MARKER_SUFFIX.sub("", norm).strip()
    # An abbreviating dot between two letters is a word break: Superbet's
    # "Mac.Ashdod" scored 75.0 against "Maccabi Ashdod", "mac ashdod" 83.3
    # (2026-10-05, a basketball game lost to NOT_IDENTIFIED).
    bare = _LETTER_DOT.sub(" ", bare)
    parts = [p.strip() for p in bare.split("/") if p.strip()]
    return [bare, *parts] if len(parts) > 1 else [bare]


NAME_STOPWORDS_FILE = "sofa_name_stopwords.json"
# The one-word rule's minimum word length (plan 2026-10-05, B2): at 4 letters
# "aviv" confirmed Hapoel Tel Aviv as Maccabi Tel Aviv's opponent.
SHARED_WORD_MIN_LEN = 5


@functools.cache
def name_stopwords() -> frozenset[str]:
    """config/sofa_name_stopwords.json's words, beside _GENERIC_NAME_TOKENS.
    A missing or unreadable file leaves the built-in list alone - it can only
    ever add refusals, never remove one."""
    try:
        doc = json.loads(config_path(NAME_STOPWORDS_FILE).read_text(encoding="utf-8"))
        words = doc.get("words") if isinstance(doc, dict) else None
    except (OSError, ValueError):
        words = None
    extra = {str(w).casefold() for w in words or [] if isinstance(w, str)}
    return frozenset(_GENERIC_NAME_TOKENS | extra)


def _distinctive_tokens(norm: str) -> set[str]:
    stop = name_stopwords()
    return {
        t
        for part in _name_parts(norm)
        for t in re.split(r"[\s/\-]+", part)
        if len(t) >= SHARED_WORD_MIN_LEN and t not in stop and not t.isdigit()
    }


def shadow_opponent_agrees(
    expected_opponent: str,
    side: str,
    kickoff_gap_s: float,
    searched: str = "",
    searched_side: str = "",
) -> bool:
    """The opponent check for the shadow sports, which RESOLVE's 82-point
    name score is too strict for.

    Measured 2026-09-29 on the day's board: the game was on Sofascore and the
    gate refused it for "Minas TC" / "Itambé/Minas Tênis Clube" (50),
    "Wisconsin Green Bay (K)" / "Green Bay Phoenix" (69) and "Helios VS (K)" /
    "Helios VS Basket" (81.8 - the "(w)" marker alone cost the point). The
    event comes from the searched side's OWN listing, already gender-, level-
    and window-gated, so the opponent only has to confirm it: the full score
    on the marker-free name and on each "/" part, or - when both clocks agree
    within 15 minutes - one shared distinctive word. Football and tennis never
    reach this: a wrong football pair prices the wrong sample.

    `side` is the event's OTHER side, never the one that is the searched team
    (`searched_side`), and a word the searched team's names carry does not
    count: "Dynamo Moscow - Spartak Moscow" must not confirm "Dynamo Moscow -
    Lokomotiv Yaroslavl" through "moscow" (review 2026-09-29).
    """
    for a in _name_parts(expected_opponent):
        for b in _name_parts(side):
            if name_score(a, b) > NAME_MATCH_THRESHOLD:
                return True
    if kickoff_gap_s > SHADOW_EXACT_KICKOFF_S:
        return False
    own = _distinctive_tokens(searched) | _distinctive_tokens(searched_side)
    return bool(
        (_distinctive_tokens(expected_opponent) - own) & _distinctive_tokens(side)
    )


def part_score(a: str, b: str) -> float:
    """`name_score` of two normalised names, marker-free and per "/" part -
    the full score the shadow opponent check applies first."""
    return max(name_score(x, y) for x in _name_parts(a) for y in _name_parts(b))


# Words that say what kind of competition it is, not which one. Superbet's
# tournament is Polish with a country prefix ("Francja - Ligue Magnus"),
# Sofascore's English ("Ligue Magnus"); only a word naming the competition
# itself may tie the two.
_GENERIC_TOURNAMENT_TOKENS = frozenset(
    {
        "liga", "league", "ligue", "lega", "division", "divisao", "women",
        "woman", "men", "kobiety", "group", "grupa", "kwalifikacje",
        "qualification", "qualifying", "qualifiers", "regular", "season",
        "super", "superliga", "superleague", "premier", "first", "second",
        "national", "nationale", "nacional", "cup", "puchar", "playoffs",
        "playoff", "play", "off", "round", "stage", "championship",
        "mecze", "towarzyskie", "klubowe", "club", "friendlies", "friendly",
        "games", "pool", "knockout", "final", "finals", "placement",
        "matches", "pro", "top", "elite", "the", "and", "serie", "series",
        "hockey", "ice", "basketball", "basket", "volleyball", "volley",
        "u17", "u18", "u19", "u20", "u21", "u23", "youth", "junior",
        "juniors", "university", "college", "amateur", "regional", "region",
        "conference", "east", "west", "north", "south", "central", "a1", "a2",
    }
)  # fmt: skip


def tournament_tokens(text: str) -> set[str]:
    """The words of a competition's name that name it (3+ letters)."""
    norm = normalize_name(text or "", split_elisions=True)
    return {
        t
        for t in re.split(r"[^a-z0-9]+", norm)
        if len(t) >= 3 and not t.isdigit() and t not in _GENERIC_TOURNAMENT_TOKENS
    }


def event_tournament_tokens(event: dict[str, Any]) -> set[str]:
    """Sofascore's competition words, less its country's: "Germany Pro A"
    shares "germany" with Superbet's "Niemcy - Pro B" (the country alias),
    and a country is not a competition."""
    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    category = tournament.get("category") or {}
    words = tournament_tokens(str(tournament.get("name") or "")) | tournament_tokens(
        str(unique.get("name") or "")
    )
    return words - tournament_tokens(str(category.get("name") or ""))


def _team_id(event: dict[str, Any], side: str) -> int | None:
    raw = (event.get(side) or {}).get("id")
    return int(raw) if isinstance(raw, int) else None


def mutual_listing_event(
    side_a_events: list[tuple[int, dict[str, Any]]],
    side_b_events: list[tuple[int, dict[str, Any]]],
) -> dict[str, Any] | None:
    """The one game both board sides' OWN listings hold at the board's time.

    Each list is (candidate team id, event) for the events of that side's
    search candidates (and verified entity) that start within
    SHADOW_EXACT_KICKOFF_S of the board's kickoff, gender-gated. An event is
    confirmed when one side's candidate is one of its teams and the other
    side's candidate - a different team - is the other: two independent
    searches landing on the two teams of one game at one time. That needs no
    name agreement at all, which is the point: "HC Mediolan" / "HC Milano
    Rossoblu" and "DAB Docler" / "Dunaujvarosi Acelbikak" share no word,
    and both were found by their own search (2026-09-30, 10-02). More than
    one such game is no answer.
    """
    found: dict[int, dict[str, Any]] = {}
    for cand_a, event in side_a_events:
        teams = {_team_id(event, "homeTeam"), _team_id(event, "awayTeam")}
        if None in teams or cand_a not in teams:
            continue
        for cand_b, other in side_b_events:
            same_game = other.get("id") == event.get("id")
            if same_game and cand_b != cand_a and cand_b in teams:
                found[int(event["id"])] = event
    return next(iter(found.values())) if len(found) == 1 else None


# How alike two single words must be to count as one name spelled two ways
# ("goverla" / "hoverla" 85.7, "budapeszt" / "budapest" 94.1), and how long
# both must be: on short words a ratio this high is chance.
OPPONENT_WORD_RATIO = 80.0
OPPONENT_WORD_MIN_LEN = 5


def opponent_resembles(board_opponent: str, sofascore_side: str) -> bool:
    """A weak, positive sign that two names denote one club - never enough
    alone, only beside `tournament_confirmed_event`'s other conditions.

    - one word spelled two ways: a pair of words of 5+ letters, neither a
      generic club word, with `fuzz.ratio` >= 80 (a transliteration or an
      exonym: Goverla / Hoverla, Budapeszt / Budapest);
    - an acronym: a 3-5 letter board word equal to the initials of the other
      name's words ("ASA" / "Alliance Sport Alsace"), or to the first two
      letters of consecutive words ("ToPo" / "Torpan Pojat").

    Without it the competition reading matched the same team's game two days
    later in the same league at the same hour - 15 of 17 hits in a negative
    control with every kickoff moved 48 h (Allsvenskan plays at 17:00).
    """
    a = normalize_name(board_opponent, split_elisions=True)
    b = normalize_name(sofascore_side, split_elisions=True)
    a_words = [w for p in _name_parts(a) for w in re.split(r"[\s/\-]+", p) if w]
    b_words = [w for p in _name_parts(b) for w in re.split(r"[\s/\-]+", p) if w]
    for x in a_words:
        if len(x) < OPPONENT_WORD_MIN_LEN or x in _GENERIC_NAME_TOKENS:
            continue
        for y in b_words:
            if len(y) < OPPONENT_WORD_MIN_LEN or y in _GENERIC_NAME_TOKENS:
                continue
            if fuzz.ratio(x, y) >= OPPONENT_WORD_RATIO:
                return True
    if not b_words:
        return False
    acronyms = {"".join(w[0] for w in b_words)}
    for n in (2, 3):
        for i in range(len(b_words) - n + 1):
            chunk = b_words[i : i + n]
            if all(len(w) >= 2 for w in chunk):
                acronyms.add("".join(w[:2] for w in chunk))
    return any(
        3 <= len(x) <= 5 and x.isalpha() and x in acronyms for x in a_words
    )


def tournament_confirmed_event(
    side: str,
    other_board_side: str,
    superbet_tournament: str,
    side_events: list[tuple[int, dict[str, Any]]],
    other_side_events: list[tuple[int, dict[str, Any]]],
) -> dict[str, Any] | None:
    """One side found by name, the opponent by the competition.

    For an opponent Superbet and Sofascore name apart - an exonym ("MAC
    Budapeszt" / "Budapest Jegkorong Akademia HC"), a short form ("ToPo" /
    "Torpan Pojat"), a transliteration ("Goverla" / "Hoverla") - the game is
    accepted when every one of these holds:

    - the searched side's candidate has exactly one game within
      SHADOW_EXACT_KICKOFF_S of the board's time (lists as for
      `mutual_listing_event`, so gender is already gated);
    - the searched side's own name passes the full score against its team in
      that game (`part_score` > NAME_MATCH_THRESHOLD);
    - the other team's squad level agrees with the other board side's;
    - a word naming the competition is in both Superbet's tournament and
      Sofascore's ("Ligue Magnus", "Erste Liga", "Korisliiga");
    - the other team's name resembles the other board side's
      (`opponent_resembles`: one word spelled two ways, or an acronym);
    - the other board side's own listings hold no different game at that
      time.

    Sofascore's "San Jose St. Spartans" is not Superbet's Costa Rican "San
    Jose", though the name passes: the competitions share no word.
    """
    norm_side = normalize_name(side)
    norm_other = normalize_name(other_board_side)
    wanted = tournament_tokens(superbet_tournament)
    if not wanted:
        return None
    per_candidate: dict[int, list[dict[str, Any]]] = {}
    for cand, event in side_events:
        per_candidate.setdefault(cand, []).append(event)
    found: dict[int, dict[str, Any]] = {}
    for cand, events in per_candidate.items():
        if len({e.get("id") for e in events}) != 1:
            continue
        event = events[0]
        if _team_id(event, "homeTeam") == cand:
            own_key, other_key = "homeTeam", "awayTeam"
        elif _team_id(event, "awayTeam") == cand:
            own_key, other_key = "awayTeam", "homeTeam"
        else:
            continue
        own_name = normalize_name(str((event.get(own_key) or {}).get("name") or ""))
        other_name = normalize_name(
            str((event.get(other_key) or {}).get("name") or "")
        )
        if part_score(norm_side, own_name) <= NAME_MATCH_THRESHOLD:
            continue
        if not levels_compatible(norm_other, other_name):
            continue
        if not wanted & event_tournament_tokens(event):
            continue
        if not opponent_resembles(
            other_board_side, str((event.get(other_key) or {}).get("name") or "")
        ):
            continue
        found[int(event["id"])] = event
    if len(found) != 1:
        return None
    event = next(iter(found.values()))
    if any(other.get("id") != event.get("id") for _, other in other_side_events):
        return None
    return event


def search_query(norm_side: str) -> str:
    """The name to send to Sofascore's search: our squad markers removed.

    "(w)" and "(r)" are this module's own notation, kept in the cache key so a
    women's or reserve side never shares an entity with the senior men's one.
    Sofascore's search does not know them and returns nothing: measured live
    2026-09-28, "chicago red stars (w)", "pogon szczecin (w)", "rio ave (w)",
    "club america (w)", "uks sms lodz (w)" and "ca penarol (r)" all came back
    empty, and every one found its team without the marker. That was most of
    the 481 women's names and 336 reserve names in sofa_entity_miss.
    """
    return _SQUAD_MARKER_SUFFIX.sub("", norm_side).strip()


# Superbet's own bracketed markers: "(R)" reserves, "(K)" / "(W)" / "(F)"
# women. Sofascore's search knows none of them.
_BOARD_BRACKET_MARKER = re.compile(r"\s*\((?:r|k|w|f)\)\s*", re.IGNORECASE)


def squad_retry_queries(side: str, norm_side: str) -> list[str]:
    """The searches to send again for a side below the senior squad when the
    marker-free `search_query` found no candidate of its level.

    The marker is what the stripped query loses: "Atlas U21" searched as
    "atlas" ranks the senior Atlas FC first and Atlas FC U21 (1111909) is not
    among the results at all (2026-10-21). So the board's own name goes
    back, with only Superbet's bracketed markers removed; a name whose only
    marker is "(R)" ("Sport Huancayo (R)") carries no word Sofascore knows,
    so it is searched with the word Sofascore spells reserves with
    ("River Plate Reserve", names.normalize_name). Empty for a senior side.
    """
    if team_levels(norm_side) == frozenset({"S"}):
        return []
    base = re.sub(r"\s+", " ", _BOARD_BRACKET_MARKER.sub(" ", side)).strip()
    if not base:
        return []
    if team_levels(normalize_name(base)) == frozenset({"S"}) and "(r)" in norm_side:
        base = f"{base} Reserve"
    return [] if base.lower() == search_query(norm_side) else [base]


def squad_level_candidate(norm_side: str, entity: dict[str, Any]) -> bool:
    """Is this search result a squad of the side's own non-senior level?

    "atlas (r)" against Sofascore's "Atlas FC U21" (normalised "atlas fc (r)")
    yes; against the senior "Atlas FC" no - the senior side may still fit
    (`candidate_fits` lets a level-less name through), but it is never what
    the retry is for."""
    wanted = team_levels(norm_side) - {"S"}
    have = team_levels(normalize_name(entity.get("name", ""))) - {"S"}
    return bool(wanted & have)


_VIRTUAL_NAME = re.compile(r"\((?:cyber|e-?sports?|virtual)\)", re.IGNORECASE)


def is_virtual_event(event: dict[str, Any]) -> bool:
    """A simulated game - Sofascore lists them beside the real sport.

    Measured 2026-09-29: the basketball search for "u bt cluj" returned
    "Cluj (Cyber)", "U-BT Cluj-Napoca (eSport)" and "U-BT Cluj-Napoca (Nerijus
    Jakubauskas)" after the real club, and their games (tournament category
    "virtual-basketball") run every hour - two of them in a real game's window
    made Maxima Roma - U BT Cluj AMBIGUOUS, and one alone could have been
    graded in the real game's place. Superbet's own e-sports twins (157, 70)
    are never read; this keeps Sofascore's out of the result side.
    """
    category = ((event.get("tournament") or {}).get("category")) or {}
    label = f"{category.get('slug') or ''} {category.get('name') or ''}".lower()
    if any(w in label for w in ("virtual", "esport", "cyber", "ebasketball")):
        return True
    names = [
        str((event.get(side) or {}).get("name") or "")
        for side in ("homeTeam", "awayTeam")
    ]
    return any(_VIRTUAL_NAME.search(n) for n in names)


def candidate_fits(norm_side: str, entity: dict[str, Any], sport: str) -> bool:
    """Can this search result be the side we are looking for at all?

    Only three candidates get their listings fetched, and without the marker
    the search ranks the senior men's club first: "rio ave" returns Rio Ave,
    Rio Ave U23 and Rio Ave FC U19 before the women's Rio Ave FC. So a
    candidate of the wrong gender or the wrong squad level is skipped before
    it takes one of the three places. Gender is team sports only, for the reason
    `match_quality` gives: a tennis side is a person and carries no marker.
    """
    if sport in TEAM_SPORTS:
        gender = entity_gender(entity)
        if gender is not None and gender != superbet_gender(norm_side):
            return False
    if sport in SPORT_SCOPED_SEARCH and _VIRTUAL_NAME.search(entity.get("name") or ""):
        # A simulated side takes none of the three places (is_virtual_event).
        return False
    return levels_compatible(
        search_query(norm_side), normalize_name(entity.get("name", ""))
    ) or levels_compatible(norm_side, normalize_name(entity.get("name", "")))


# K8 (identity plan, epochs.FOOTBALL_DAY_ANCHOR_FROM_UTC): the window of the
# football day anchor - far tighter than MATCH_WINDOW_S, since the opponent's
# name no longer has to agree.
FOOTBALL_ANCHOR_WINDOW_S = 3600


def football_day_anchor_event(
    events: list[dict[str, Any]],
    anchor_id: int,
    other_id: int | None,
    kickoff_utc: datetime,
    anchor_is_side_a: bool,
    board_side_a: str,
    board_side_b: str,
) -> dict[str, Any] | None:
    """The anchor team's ONLY football game within FOOTBALL_ANCHOR_WINDOW_S of
    Superbet's start, whatever the opponent's name - when it reads the way
    Superbet orders the sides (the F25 gate: the anchor at home if it is
    Superbet's side_a), its gender is the board's, it is not postponed or
    cancelled, and the opponent's own verified id, if it has one, is in it.

    Measured 2026-10-14 on RESOLVE's football fixtures of 10-05..10-14
    (docs/sofa/history/RAPORT_K7_K8_POMIAR_2026-10-14.md): 3,458 of 3,459
    bridged fixtures picked right with the opponent's name hidden; the one
    left (Hapoel / Maccabi Petah Tikva U19, 10-11) cannot be settled from the
    data. Switched on by the operator 2026-10-14. Tennis never (a replaced
    opponent is the same hour's other match)."""
    from bet.sofa.fixture_status import NOT_AS_SCHEDULED

    expected = ("W" if "W" in (superbet_gender(board_side_a),
                               superbet_gender(board_side_b)) else "M")
    near: dict[int, dict[str, Any]] = {}
    for e in events:
        ts = e.get("startTimestamp")
        if not isinstance(ts, int) or not isinstance(e.get("id"), int):
            continue
        if abs(ts - kickoff_utc.timestamp()) > FOOTBALL_ANCHOR_WINDOW_S:
            continue
        if str((e.get("status") or {}).get("type") or "") in NOT_AS_SCHEDULED:
            continue
        if anchor_id not in (_team_id(e, "homeTeam"), _team_id(e, "awayTeam")):
            continue
        if sofascore_gender(e) != expected:
            continue
        near[int(e["id"])] = e
    if len(near) != 1:
        return None
    e = next(iter(near.values()))
    home, away = _team_id(e, "homeTeam"), _team_id(e, "awayTeam")
    if (home == anchor_id) != anchor_is_side_a:
        return None
    other = away if home == anchor_id else home
    if other_id is not None and other != other_id:
        return None
    return e


# epochs.FOOTBALL_SEARCHED_ANCHOR_FROM_UTC: the K8 anchor for a SEARCHED
# (unverified) side. The opponent's name only has to agree weakly - this score
# on `part_score`, or `shadow_opponent_agrees` - and the opponent's own search
# may veto. Measured 2026-10-21 (scripts/sofa/measure_searched_anchor.py,
# docs/sofa/history/RAPORT_RESOLVE_KOTWICA_WYSZUKANA_2026-10-21.md).
SEARCHED_ANCHOR_OPPONENT_SCORE = 65.0
# A searched candidate anchors only when its own name is the side's at this
# `part_score` - 82 let "Worcester City" (82.8) stand for Gloucester City and
# "Los Angeles FC" (88.0) for Los Angeles Galaxy in the backtest.
SEARCHED_ANCHOR_OWN_SCORE = 90.0
# Trailing squad words `normalize_name` leaves unmarked ("inter turku 2",
# "slavia praha c"): the side and the candidate must carry the same one.
_UNMARKED_SQUAD_TOKENS = frozenset({"2", "3", "4", "c", "d", "iii"})


def _unmarked_squad_token(norm: str) -> str:
    parts = norm.split()
    return parts[-1] if parts and parts[-1] in _UNMARKED_SQUAD_TOKENS else ""


def searched_anchor_event(
    candidates: list[tuple[dict[str, Any], list[dict[str, Any]]]],
    kickoff_utc: datetime,
    side: str,
    opponent: str,
    board_side_a: str,
    board_side_b: str,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """(candidate, event): the one football game within
    FOOTBALL_ANCHOR_WINDOW_S of Superbet's start that any searched candidate
    plays - a candidate (`candidates`: the side's fitting search results with
    their listings) counts only when its own name is the side's
    (`part_score` >= SEARCHED_ANCHOR_OWN_SCORE, the same squad level and
    unmarked squad word: never the senior club for "St. Pauli II"). Two
    games of two candidates in the window refuse, like two of one. The game
    must read the
    way Superbet orders the sides (F25), carry the board's gender, not be
    postponed / cancelled, and its other side must be of the opponent's squad
    level. The opponent's name is judged apart (`searched_anchor_agreement`).
    """
    from bet.sofa.fixture_status import NOT_AS_SCHEDULED

    norm_side, norm_opp = normalize_name(side), normalize_name(opponent)
    expected = ("W" if "W" in (superbet_gender(board_side_a),
                               superbet_gender(board_side_b)) else "M")
    near: dict[int, tuple[dict[str, Any], dict[str, Any]]] = {}
    for cand, events in candidates:
        cand_id = cand.get("id")
        if not isinstance(cand_id, int):
            continue
        cand_norm = normalize_name(cand.get("name") or "")
        if (part_score(norm_side, cand_norm) < SEARCHED_ANCHOR_OWN_SCORE
                or not levels_compatible(norm_side, cand_norm)
                or _unmarked_squad_token(norm_side)
                != _unmarked_squad_token(cand_norm)):
            continue
        for e in events:
            ts = e.get("startTimestamp")
            if not isinstance(ts, int) or not isinstance(e.get("id"), int):
                continue
            if abs(ts - kickoff_utc.timestamp()) > FOOTBALL_ANCHOR_WINDOW_S:
                continue
            if str((e.get("status") or {}).get("type") or "") in NOT_AS_SCHEDULED:
                continue
            if cand_id not in (_team_id(e, "homeTeam"), _team_id(e, "awayTeam")):
                continue
            if sofascore_gender(e) != expected or is_virtual_event(e):
                continue
            near.setdefault(int(e["id"]), (cand, e))
    if len(near) != 1:
        return None
    cand, e = next(iter(near.values()))
    side_is_a = norm_side == normalize_name(board_side_a)
    if (_team_id(e, "homeTeam") == cand["id"]) != side_is_a:
        return None
    other_key = "awayTeam" if _team_id(e, "homeTeam") == cand["id"] else "homeTeam"
    other = normalize_name((e.get(other_key) or {}).get("name") or "")
    if not levels_compatible(norm_opp, other):
        return None
    return cand, e


def searched_anchor_agreement(
    event: dict[str, Any],
    cand: dict[str, Any],
    kickoff_utc: datetime,
    side: str,
    opponent: str,
    opponent_candidates: list[dict[str, Any]],
) -> str | None:
    """How the board's opponent agrees with the anchored game's other side, or
    None (refused).

    - refused when one of the opponent's own fitting search results (or its
      verified entity, passed in the same list) names it strongly
      (`part_score` > NAME_MATCH_THRESHOLD, or verified) and is NOT the
      game's other side: Superbet's opponent is a team Sofascore knows, and
      the searched side plays someone else (Kelantan Red Warrior - Star City
      FC for Imigresen FC, 10-16; Sutton United - WBA U21 for Sutton Coldfield
      Town, 10-13);
    - "MUTUAL": one of those results IS the other side;
    - "NAME": `part_score` >= SEARCHED_ANCHOR_OPPONENT_SCORE;
    - "SHARED_WORD": `shadow_opponent_agrees` (a shared distinctive word when
      the clocks agree within 15 minutes)."""
    norm_side, norm_opp = normalize_name(side), normalize_name(opponent)
    home = _team_id(event, "homeTeam")
    other_key = "awayTeam" if home == cand.get("id") else "homeTeam"
    other_id = _team_id(event, other_key)
    other = normalize_name((event.get(other_key) or {}).get("name") or "")
    own = normalize_name(
        (event.get("homeTeam" if other_key == "awayTeam" else "awayTeam") or {})
        .get("name") or "")
    for oc in opponent_candidates:
        if oc.get("id") != other_id and (oc.get("verified") or part_score(
                norm_opp, normalize_name(oc.get("name") or "")) > NAME_MATCH_THRESHOLD):
            return None
    if any(oc.get("id") == other_id for oc in opponent_candidates):
        return "MUTUAL"
    if part_score(norm_opp, other) >= SEARCHED_ANCHOR_OPPONENT_SCORE:
        return "NAME"
    gap = abs(int(event.get("startTimestamp") or 0) - kickoff_utc.timestamp())
    if shadow_opponent_agrees(norm_opp, other, gap, norm_side, own):
        return "SHARED_WORD"
    return None


# epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_FROM_UTC: Superbet and Sofascore write one
# squad's level apart - Superbet's "Cosenza U19 - Frosinone U19" is
# Sofascore's "Cosenza U20 - Frosinone U20" (Italy's Primavera 2), "Kenkre FC
# II" an "U19", "CD Fas (R)" an "U20", MLS Next Pro's "Houston Dynamo II" a
# "Houston Dynamo 2". Measured 2026-10-21 (scripts/sofa/measure_squad_level_alias.py,
# docs/sofa/history/RAPORT_RESOLVE_POZIOM_2026-10-21.md).
#
# A reserve side's age band: "(R)" / "II" / "B" may be Sofascore's U19..U23.
SQUAD_ALIAS_RESERVE_AGES = frozenset({19, 20, 21, 22, 23})
_YOUTH_LEVEL = re.compile(r"^U(\d\d)$")
# Level words `level_free_name` removes before the names are compared.
_LEVEL_WORDS = re.compile(
    r"\bu ?-?(?:1[0-9]|2[0-3])\b|\(r\)|\breserves?\b|\bii\b|(?<=\s)2(?=\s*(?:\(w\))?$)")
_TRAILING_TWO = re.compile(r"\s2(?=(?:\s*\(w\))?$)")


def football_squad_levels(norm: str) -> frozenset[str]:
    """`names.team_levels` plus Sofascore's trailing "2" read as a reserve
    side. Sofascore names a second team "Houston Dynamo 2", "Caen 2", "Skeid
    2" (211 such football names 10-02..10-23, every one a club's second
    team); `normalize_name` does not mark it, so against Superbet's "II" the
    pair read reserve vs senior. The squad-level alias only - every other
    reader keeps `team_levels`."""
    levels = team_levels(norm)
    if levels == frozenset({"S"}) and _TRAILING_TWO.search(norm):
        return frozenset({"R"})
    return levels


def squad_level_alias(board_level: str, event_level: str) -> bool:
    """May Superbet's level name Sofascore's for one squad? The same
    non-senior level; two youth bands one year apart (U19 / U20); a reserve
    side and a U19..U23 band. Never the senior squad, either way."""
    if "S" in (board_level, event_level):
        return False
    if board_level == event_level:
        return True
    a, b = _YOUTH_LEVEL.match(board_level), _YOUTH_LEVEL.match(event_level)
    if a and b:
        return abs(int(a.group(1)) - int(b.group(1))) == 1
    youth = a or b
    if youth and "R" in (board_level, event_level):
        return int(youth.group(1)) in SQUAD_ALIAS_RESERVE_AGES
    return False


def _alias_pairs(board: frozenset[str], event: frozenset[str]) -> set[tuple[str, str]]:
    return {(x, y) for x in board for y in event if squad_level_alias(x, y)}


def squad_level_shift(
    norm_side: str, own: str, norm_opp: str, other: str, loose: bool = False
) -> str | None:
    """The one level shift both sides of the pair share ("U19->U20"), or None.

    Pair-consistent: when both board sides are below the senior squad, one
    (board level, Sofascore level) pair must hold for BOTH sides - "Pisa U19 -
    Ascoli U19" against Sofascore's "Pisa U19 - Ascoli U20" is refused. A
    senior board side must be a senior Sofascore side ("Leuven B - KRC
    Harelbeke": the reserve side shifts alone). Two senior board sides never
    shift (the ordinary match covers them).

    `loose` (epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_LOOSE_FROM_UTC): two non-senior
    board sides may each shift on their own ("Pisa U19 - Ascoli U19" as
    Sofascore's "Pisa U19 - Ascoli U20"); measured with the same 0 wrong picks
    on the real opponent and the same 10 decoys, F2 recall 20 of 23."""
    bs, es = football_squad_levels(norm_side), football_squad_levels(own)
    bo, eo = football_squad_levels(norm_opp), football_squad_levels(other)
    senior = frozenset({"S"})
    if bs == senior and bo == senior:
        return None
    if loose and bs != senior and bo != senior:
        own_pairs, opp_pairs = _alias_pairs(bs, es), _alias_pairs(bo, eo)
        if not own_pairs or not opp_pairs:
            return None
        (x, y), (u, v) = sorted(own_pairs)[0], sorted(opp_pairs)[0]
        return f"{x}->{y}" if (x, y) == (u, v) else f"{x}->{y},{u}->{v}"
    if bo == senior or bs == senior:
        moving, fixed = ((bs, es), (bo, eo)) if bo == senior else ((bo, eo), (bs, es))
        if fixed[1] != senior:
            return None
        pairs = _alias_pairs(*moving)
    else:
        pairs = _alias_pairs(bs, es) & _alias_pairs(bo, eo)
    if not pairs:
        return None
    x, y = sorted(pairs)[0]
    return f"{x}->{y}"


def level_free_name(norm: str) -> str:
    """A normalised name without its squad level words ("cosenza u20" ->
    "cosenza", "houston dynamo 2" -> "houston dynamo"); the women's marker
    stays. The names are compared on this, the levels apart
    (`squad_level_shift`)."""
    return re.sub(r"\s+", " ", _LEVEL_WORDS.sub(" ", norm)).strip()


# The searched side's own name against its side of the game, level words
# removed: 82 let "Independiente Rivadavia" stand for "CA Independiente"
# (89.7) in the decoy backtest; as SEARCHED_ANCHOR_OWN_SCORE.
SQUAD_ALIAS_OWN_SCORE = 90.0


def squad_alias_veto(
    event: dict[str, Any],
    kickoff_utc: datetime,
    opponent_listings: list[tuple[dict[str, Any], list[dict[str, Any]]]],
) -> bool:
    """Refuse the alias game when a team the board's opponent's own search
    names (its fitting / alias candidates, or its verified entity) is not the
    game's side and plays ANOTHER game within FOOTBALL_ANCHOR_WINDOW_S:
    Superbet's opponent is then a team Sofascore knows, playing elsewhere
    ("Zurich II" is FC Zürich II, not Grasshopper Club Zürich U19). A
    namesake with no game at that time ("Vicenza U19" beside L.R. Vicenza
    U20) does not veto."""
    from bet.sofa.fixture_status import NOT_AS_SCHEDULED

    in_game = {_team_id(event, "homeTeam"), _team_id(event, "awayTeam")}
    for oc, events in opponent_listings:
        oc_id = oc.get("id")
        if not isinstance(oc_id, int) or oc_id in in_game:
            continue
        for e in events:
            ts = e.get("startTimestamp")
            if (not isinstance(ts, int) or e.get("id") == event.get("id")
                    or abs(ts - kickoff_utc.timestamp()) > FOOTBALL_ANCHOR_WINDOW_S
                    or str((e.get("status") or {}).get("type") or "")
                    in NOT_AS_SCHEDULED):
                continue
            if oc_id in (_team_id(e, "homeTeam"), _team_id(e, "awayTeam")):
                return True
    return False


def squad_alias_candidate(norm_side: str, entity: dict[str, Any]) -> bool:
    """Is this football search result a squad the side may name under the
    alias: board gender, not simulated, a non-senior level the side's level
    may name, and the same club by name (`part_score` of the level-free names
    > NAME_MATCH_THRESHOLD)?"""
    name = normalize_name(str(entity.get("name") or ""))
    gender = entity_gender(entity)
    if gender is not None and gender != superbet_gender(norm_side):
        return False
    if _VIRTUAL_NAME.search(str(entity.get("name") or "")):
        return False
    if not _alias_pairs(football_squad_levels(norm_side), football_squad_levels(name)):
        return False
    return part_score(level_free_name(norm_side), level_free_name(name)) \
        > NAME_MATCH_THRESHOLD


def squad_level_alias_event(
    candidates: list[tuple[dict[str, Any], list[dict[str, Any]]]],
    kickoff_utc: datetime,
    side: str,
    opponent: str,
    board_side_a: str,
    board_side_b: str,
    loose: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], str] | None:
    """(candidate, event, shift): the one football game within
    FOOTBALL_ANCHOR_WINDOW_S of Superbet's start, among the searched
    candidates' listings, whose two sides are the board's two sides by name
    once the level words are removed (`level_free_name`; the searched side
    `part_score` >= SQUAD_ALIAS_OWN_SCORE, the opponent >
    NAME_MATCH_THRESHOLD) and by a pair-consistent level shift
    (`squad_level_shift`); the board's gender, not postponed, not simulated,
    read the way Superbet orders the sides (F25). Two such games refuse."""
    from bet.sofa.fixture_status import NOT_AS_SCHEDULED

    norm_side, norm_opp = normalize_name(side), normalize_name(opponent)
    if (football_squad_levels(norm_side) == frozenset({"S"})
            and football_squad_levels(norm_opp) == frozenset({"S"})):
        return None
    free_side, free_opp = level_free_name(norm_side), level_free_name(norm_opp)
    expected = ("W" if "W" in (superbet_gender(board_side_a),
                               superbet_gender(board_side_b)) else "M")
    near: dict[int, tuple[dict[str, Any], dict[str, Any], str]] = {}
    for cand, events in candidates:
        cand_id = cand.get("id")
        if not isinstance(cand_id, int):
            continue
        for e in events:
            ts = e.get("startTimestamp")
            if not isinstance(ts, int) or not isinstance(e.get("id"), int):
                continue
            if abs(ts - kickoff_utc.timestamp()) > FOOTBALL_ANCHOR_WINDOW_S:
                continue
            if str((e.get("status") or {}).get("type") or "") in NOT_AS_SCHEDULED:
                continue
            if _team_id(e, "homeTeam") == cand_id:
                own_key, other_key = "homeTeam", "awayTeam"
            elif _team_id(e, "awayTeam") == cand_id:
                own_key, other_key = "awayTeam", "homeTeam"
            else:
                continue
            if sofascore_gender(e) != expected or is_virtual_event(e):
                continue
            own = normalize_name(str((e.get(own_key) or {}).get("name") or ""))
            other = normalize_name(str((e.get(other_key) or {}).get("name") or ""))
            shift = squad_level_shift(norm_side, own, norm_opp, other, loose)
            if shift is None:
                continue
            if (part_score(free_side, level_free_name(own)) < SQUAD_ALIAS_OWN_SCORE
                    or part_score(free_opp, level_free_name(other))
                    <= NAME_MATCH_THRESHOLD):
                continue
            near.setdefault(int(e["id"]), (cand, e, shift))
    if len(near) != 1:
        return None
    cand, e, shift = next(iter(near.values()))
    side_is_a = norm_side == normalize_name(board_side_a)
    if (_team_id(e, "homeTeam") == cand["id"]) != side_is_a:
        return None
    return cand, e, shift


def split_match_name(match_name: str) -> tuple[str, str]:
    parts = match_name.split("·")
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return "", ""


class SofaResolver:
    def __init__(self, config: SofaConfig, client: SofascoreClient, cache: SofaCache):
        self.config = config
        self.client = client
        self.cache = cache
        # epochs.ENTITY_MISS_PER_DAY: the late RESOLVE pass re-asks names whose
        # miss is older than this many minutes (run_late_resolve sets it).
        self.miss_fresh_min: int | None = None
        # When this run started: the per-day miss bound never lies past it.
        self.run_started_at = now()
        # epochs.FOOTBALL_SHORT_NAME_SEARCH_FROM_UTC: the fitting candidates
        # (with listings) of a football side nothing matched, by (sport,
        # name, kickoff), for the pair step (bet.sofa.short_name_search).
        self.searched_listings: dict[
            tuple[str, str, int], list[tuple[dict[str, Any], list[dict[str, Any]]]]
        ] = {}

    def _fetch_events(
        self, entity_id: int, sport: str = "football"
    ) -> list[dict[str, Any]]:
        events = []
        for kind in LISTING_KINDS_BY_SPORT.get(sport, DEFAULT_LISTING_KINDS):
            for page in range(LISTING_PAGES_BY_SPORT.get(sport, DEFAULT_LISTING_PAGES)):
                data = self.cache.get_entity_events(entity_id, kind, page)
                if not data:
                    # A 404 is a fact worth remembering for the day. It was the
                    # one cost nobody counted, because a 404 does not look like
                    # a cost in the log: 242 of RESOLVE's ~870 requests, 28%,
                    # went on rediscovering the same absence — 225 of them
                    # already known from the previous run (F17).
                    if self.cache.get_listing_miss(entity_id, kind, page):
                        break
                    data = self.client.entity_events(entity_id, kind, page)
                    if data:
                        self.cache.save_entity_events(entity_id, kind, page, data)
                    else:
                        self.cache.save_listing_miss(entity_id, kind, page)
                if data and "events" in data:
                    events.extend(data["events"])
                    if not data.get("hasNextPage"):
                        break
                else:
                    break
        return events

    def match_quality(
        self,
        event: dict[str, Any],
        kickoff_utc: datetime,
        expected_opponent: str,
        *,
        sport: str = "tennis",
        superbet_side_a: str = "",
        superbet_side_b: str = "",
        check_orientation: bool = True,
        searched_team_id: int | None = None,
    ) -> float | None:
        """How well this event matches, or None if it does not.

        Kickoff and opponent were the two original conditions (E4 step 6), and
        both were satisfied by a match that was the wrong day, the wrong gender
        and the wrong way round: IF Gnistan · HJK Helsinki of the men's
        Veikkausliiga matched the women's Kansallinen Liiga fixture 23 h later,
        and was recorded CONFIRMED (F25). Two clubs that field both a men's and
        a women's side make the opponent's name useless on its own, and the
        window was wide enough to reach the next day.

        Two further conditions close it, either of which catches that case
        alone, and both cheap:

        - the gender implied by the competition must agree with the gender
          Superbet marks on the side name;
        - Superbet's (side_a, side_b) must not map to Sofascore's (away, home).
        """
        start_ts = event.get("startTimestamp")
        if not start_ts:
            return None

        if sport in SPORT_SCOPED_SEARCH and is_virtual_event(event):
            return None

        window = MATCH_WINDOW_S.get(sport, DEFAULT_MATCH_WINDOW_S)
        event_time = datetime.fromtimestamp(start_ts, UTC)
        if abs((event_time - kickoff_utc).total_seconds()) > window:
            return None

        if superbet_side_a or superbet_side_b:
            # Gender: TEAM_SPORTS only, and that is not caution, it is what the
            # two sources make possible. In football both sides of the gate
            # name a *team*, and Superbet marks a women's team "(K)" — 285
            # agreeing men, 4 agreeing women, one caught mismatch.
            #
            # In tennis Superbet's side is a *person*, and a person's name
            # carries no marker: "Yidi Yang" reads male to any rule built on
            # the name. Sofascore puts the marker on the tournament instead
            # ("ITF W15 Monastir 25 Women"). So the comparison is not merely
            # unreliable there, it mismatches on **every** women's match by
            # construction — measured: it removed women's tennis entirely,
            # recall 84.3% -> 58.4%, and all 133 surviving fixtures were male.
            #
            # F25's evidence was football and only football; applying it to
            # tennis was my over-generalisation, not the finding's.
            if sport in TEAM_SPORTS:
                expected = (
                    "W"
                    if "W"
                    in (
                        superbet_gender(superbet_side_a),
                        superbet_gender(superbet_side_b),
                    )
                    else "M"
                )
                if sofascore_gender(event) != expected:
                    return None
            # Orientation applies to both sports: it compares the two names to
            # the two names, so it needs no marker anywhere.
            # A caller that reads the orientation itself (SHADOW_SETTLE grades a
            # reversed listing from team1's side) turns the refusal off.
            if check_orientation and orientation_is_reversed(
                event, superbet_side_a, superbet_side_b
            ):
                return None

        home = normalize_name(event.get("homeTeam", {}).get("name", ""))
        away = normalize_name(event.get("awayTeam", {}).get("name", ""))

        # Squad level, on the same footing as gender and orientation, and for
        # the same reason: it is the one distinction a token-set score cannot
        # make. A senior club's name is a strict subset of its academy side's
        # — "Flamengo" inside "Flamengo de Guarulhos U20", "US Chaouia" inside
        # "US Chaouia U20" — so the subset reading scores those 100.0. Of the
        # 25 false pairs `name_score` admits on the 2026-09-18 slate, this gate
        # removes 14, taking the rate back to what `fuzz.ratio` alone ran at.
        candidates = [
            side for side in (home, away) if levels_compatible(expected_opponent, side)
        ]
        if not candidates:
            return None

        if sport in SPORT_SCOPED_SEARCH and (superbet_side_a or superbet_side_b):
            scoped = self._scoped_match(
                event,
                abs((event_time - kickoff_utc).total_seconds()),
                expected_opponent,
                candidates,
                superbet_side_a,
                superbet_side_b,
                searched_team_id,
            )
            if scoped is None:
                return None
            return float(fuzz.ratio(expected_opponent, scoped[1]))

        # The opponent must be the side the searched team is NOT on. Scored
        # against both sides, a board pair of one city matched a single side
        # twice: on 2026-11-21 "CD Tenerife C" (searched) found CD Tenerife -
        # Mallorca 4 h off, and its opponent "Real Union Tenerife" cleared the
        # threshold on CD Tenerife (84.2) - Mallorca was never compared; OFFER
        # then folded two Superbet events into sofa:16418334.
        # A same-city derby (LAFC - LA Galaxy, Riga FC - RFS, Como - FC Como)
        # also lands its opponent on the searched side, through the city's
        # name, but with both clocks agreeing: replayed on every football
        # fixture 10-10..11-21 (21,742 board pairs) the rule changed 7, the 6
        # derbies at 0.0 h and Tenerife at 4.0 h. So the own side is refused
        # only when the clocks disagree by more than 15 minutes.
        own_side = self._searched_side(
            home, away, expected_opponent, superbet_side_a, superbet_side_b
        )
        if (
            own_side is not None
            and abs((event_time - kickoff_utc).total_seconds())
            > SHADOW_EXACT_KICKOFF_S
        ):
            candidates = [side for side in candidates if side != own_side]
            if not candidates:
                return None
        best_side = max(
            candidates, key=lambda side: name_score(expected_opponent, side)
        )
        if name_score(expected_opponent, best_side) <= NAME_MATCH_THRESHOLD:
            return None

        # Report the STRICT similarity of the side that matched, not the score
        # that let it through. This number's only consumer is the CONFIRMED /
        # FUZZY field, which claims the two strings are the same; answering it
        # with a subset score would mark "Lens" ~ "RC Lens" as CONFIRMED.
        return float(fuzz.ratio(expected_opponent, best_side))

    @staticmethod
    def _searched_side(
        home: str,
        away: str,
        expected_opponent: str,
        superbet_side_a: str,
        superbet_side_b: str,
    ) -> str | None:
        """The event side the searched board team stands on, or None when it
        cannot be told (no board pair, both board sides the opponent, home ==
        away, or the searched name scoring both sides alike)."""
        if home == away:
            return None
        board = [normalize_name(x) for x in (superbet_side_a, superbet_side_b)]
        searched = [b for b in board if b and b != expected_opponent]
        if len(searched) != 1:
            return None
        to_home = name_score(searched[0], home)
        to_away = name_score(searched[0], away)
        # Only a side the searched name itself clears the threshold on: a
        # team found by alias or id ("Spurs" -> Tottenham) scores both sides
        # low, and guessing its side could drop the real opponent.
        if to_home == to_away or max(to_home, to_away) <= NAME_MATCH_THRESHOLD:
            return None
        return home if to_home > to_away else away

    def _scoped_match(
        self,
        event: dict[str, Any],
        gap_s: float,
        expected_opponent: str,
        candidates: list[str],
        superbet_side_a: str,
        superbet_side_b: str,
        searched_team_id: int | None = None,
    ) -> tuple[str, str] | None:
        """(match method, the event side that is the opponent), or None - the
        shadow sports' identity rule (SHADOW_SETTLE only; football and tennis
        never reach it).

        Both board sides must be confirmed (plan 2026-10-05, B2). The SEARCHED
        team - the board side that is not the opponent - against its own side
        of the event: the full score (`part_score` > NAME_MATCH_THRESHOLD, on
        the normalised names and on the elision-split raw ones). Its own side
        is the one carrying the searched candidate's team id when the caller
        knows it, else the one nearest its name. Until 2026-10-05 it was not
        checked at all: "U. De Santiago" was graded as Universidad Catolica -
        Colo Colo (basketball 17207292, 10-03), Colo Colo's name alone
        confirming it.

        The opponent against the OTHER side: the full score ("NAME"), or -
        when both clocks agree within 15 minutes - one shared word of 5+
        letters outside config/sofa_name_stopwords.json ("SHARED_WORD",
        `shadow_opponent_agrees`). A SHARED_WORD match is never cached as a
        verified name (`resolve_entity`).
        """
        home = normalize_name((event.get("homeTeam") or {}).get("name", "") or "")
        away = normalize_name((event.get("awayTeam") or {}).get("name", "") or "")
        raw_board = (superbet_side_a, superbet_side_b)
        board = [normalize_name(x) for x in raw_board]
        searched = [b for b in board if b and b != expected_opponent]
        if len(searched) == 2:
            # The opponent was passed in another spelling than the board's
            # (a caller that dropped the marker): the searched side is the
            # board side further from it.
            first, second = (part_score(expected_opponent, b) for b in board)
            if first == second:
                return None
            searched = [board[0] if first < second else board[1]]
        if len(searched) != 1:
            return None
        own_side: str | None = None
        if searched_team_id is not None:
            if _team_id(event, "homeTeam") == searched_team_id:
                own_side = home
            elif _team_id(event, "awayTeam") == searched_team_id:
                own_side = away
        if own_side is None:
            own_side = max((home, away), key=lambda side: name_score(searched[0], side))
        other = away if own_side == home else home
        if other not in candidates:
            return None
        # The relaxed checks read the raw names with an elision split
        # ("Gothiques d'Amiens" -> "gothiques d amiens"), so a word the
        # ASCII fold glued to its article still counts (2026-09-29/10-02:
        # Amiens Hockey Elite, C'Chartres Basket Feminin).
        raw_of = {
            home: str((event.get("homeTeam") or {}).get("name") or ""),
            away: str((event.get("awayTeam") or {}).get("name") or ""),
        }
        raw_searched = raw_board[board.index(searched[0])]
        raw_opponent = next(
            (
                r
                for r, b in zip(raw_board, board, strict=True)
                if b == expected_opponent
            ),
            expected_opponent,
        )

        def split(raw: str) -> str:
            return normalize_name(raw, split_elisions=True)

        if not (
            part_score(searched[0], own_side) > NAME_MATCH_THRESHOLD
            or part_score(split(raw_searched), split(raw_of[own_side]))
            > NAME_MATCH_THRESHOLD
        ):
            return None
        if part_score(expected_opponent, other) > NAME_MATCH_THRESHOLD:
            return "NAME", other
        if shadow_opponent_agrees(
            expected_opponent, other, gap_s, searched[0], own_side
        ) or shadow_opponent_agrees(
            split(raw_opponent),
            split(raw_of[other]),
            gap_s,
            split(raw_searched),
            split(raw_of[own_side]),
        ):
            return "SHARED_WORD", other
        return None

    def match_method(
        self,
        event: dict[str, Any],
        kickoff_utc: datetime,
        expected_opponent: str,
        *,
        sport: str,
        superbet_side_a: str,
        superbet_side_b: str,
        check_orientation: bool = True,
        searched_team_id: int | None = None,
    ) -> str | None:
        """How a shadow-sport event matched ("NAME" / "SHARED_WORD"), or None
        when `match_quality` refuses it."""
        if (
            self.match_quality(
                event,
                kickoff_utc,
                expected_opponent,
                sport=sport,
                superbet_side_a=superbet_side_a,
                superbet_side_b=superbet_side_b,
                check_orientation=check_orientation,
                searched_team_id=searched_team_id,
            )
            is None
        ):
            return None
        if sport not in SPORT_SCOPED_SEARCH:
            return "NAME"
        start = datetime.fromtimestamp(int(event.get("startTimestamp") or 0), UTC)
        gap = abs((start - kickoff_utc).total_seconds())
        home = normalize_name((event.get("homeTeam") or {}).get("name", "") or "")
        away = normalize_name((event.get("awayTeam") or {}).get("name", "") or "")
        candidates = [
            s for s in (home, away) if levels_compatible(expected_opponent, s)
        ]
        scoped = self._scoped_match(
            event,
            gap,
            expected_opponent,
            candidates,
            superbet_side_a,
            superbet_side_b,
            searched_team_id,
        )
        return None if scoped is None else scoped[0]

    def _is_match(
        self,
        event: dict[str, Any],
        kickoff_utc: datetime,
        expected_opponent: str,
        *,
        sport: str = "tennis",
        superbet_side_a: str = "",
        superbet_side_b: str = "",
        check_orientation: bool = True,
    ) -> bool:
        return (
            self.match_quality(
                event,
                kickoff_utc,
                expected_opponent,
                sport=sport,
                superbet_side_a=superbet_side_a,
                superbet_side_b=superbet_side_b,
                check_orientation=check_orientation,
            )
            is not None
        )

    def resolve_entity(
        self,
        sport: str,
        side: str,
        kickoff_utc: datetime,
        expected_opponent: str,
        *,
        board_side_a: str = "",
        board_side_b: str = "",
        record_miss: bool = True,
        check_orientation: bool = True,
    ) -> tuple[int | None, dict[str, Any] | None, bool]:
        """
        Returns (sofascore_id, matching_event, is_ambiguous).

        ``board_side_a``/``board_side_b`` are the board's sides in their
        original order, which ``side``/``expected_opponent`` lose because the
        caller retries with them swapped. The gender and orientation gates need
        the original order (F25).

        ``record_miss=False`` is for a caller that looks up one past game, not
        the team: SHADOW_SETTLE. A game missing from a listing there (not yet
        marked finished, rescheduled) says nothing about the team, and a
        recorded miss would block every game of it for a week.

        ``check_orientation=False`` keeps a listing that reads the other way
        round, for a caller that tells the orientation itself and grades
        from it (SHADOW_SETTLE). RESOLVE never passes it: a reversed football
        fixture would price the wrong team's sample.
        """
        norm_side = normalize_name(side)
        norm_opp = normalize_name(expected_opponent)

        cached = self.cache.get_entity(sport, norm_side)
        verified = bool(cached and cached["status"] == "verified")

        from bet.sofa import epochs

        # SHADOW_SETTLE (record_miss=False) grades only the pinned id, so it
        # reads the squad retry at once; RESOLVE from the switch's day.
        retry_queries = (
            squad_retry_queries(side, norm_side)
            if not record_miss or epochs.squad_search_retry(
                kickoff_utc.astimezone(UTC).strftime("%Y-%m-%d"))
            else []
        )
        # A name we recently failed to resolve costs a search plus up to three
        # listings. Paying that again every run, forever, was ~20% of the
        # request budget spent re-learning the same negative fact.
        #
        # Never for a VERIFIED name, though: its miss was "no event for that
        # one fixture yet", not "this team cannot be found", and checked first
        # it stopped RESOLVE asking the known id for seven days - on
        # 2026-10-01 ~26 tennis matches that had not started (Tien-Hurkacz),
        # and Croatia U19 / Jerash in football.
        #
        # A miss the marker-free search recorded before the squad retry
        # existed is evidence about the old search, not about the name.
        #
        # epochs.ENTITY_MISS_PER_DAY: a miss is a fact about the day it was
        # recorded, not about the next week - measured 2026-10-21 on the
        # football gaps of 10-13..10-20 with neither side known, 11 of 127
        # were names whose miss from an earlier fixture (up to 7 days old)
        # stopped the search while Sofascore had the game; the late pass also
        # re-asks a miss older than its own freshness (the ITF match the
        # morning could not see).
        day = kickoff_utc.astimezone(UTC).strftime("%Y-%m-%d")
        searched_anchor = (sport == "football" and record_miss
                           and epochs.football_searched_anchor(day))
        bounds: list[datetime] = []
        if retry_queries and epochs.SQUAD_SEARCH_RETRY_FROM_UTC is not None:
            bounds.append(epochs.SQUAD_SEARCH_RETRY_FROM_UTC)
        # Likewise a miss recorded before the searched anchor
        # (epochs.FOOTBALL_SEARCHED_ANCHOR_FROM_UTC) was judged without it.
        if searched_anchor and epochs.FOOTBALL_SEARCHED_ANCHOR_FROM_UTC is not None:
            bounds.append(epochs.FOOTBALL_SEARCHED_ANCHOR_FROM_UTC)
        # And a miss recorded before the squad-level alias
        # (epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_FROM_UTC).
        level_alias = (sport == "football" and record_miss
                       and epochs.football_squad_level_alias(day))
        if level_alias and epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_FROM_UTC is not None:
            bounds.append(epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_FROM_UTC)
        if (level_alias and epochs.football_squad_level_alias_loose(day)
                and epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_LOOSE_FROM_UTC is not None):
            bounds.append(epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_LOOSE_FROM_UTC)
        if epochs.entity_miss_per_day(day):
            day_start = kickoff_utc.astimezone(UTC).replace(
                hour=0, minute=0, second=0, microsecond=0)
            # A miss this run records blocks the rest of it, even when the
            # kickoff day is still ahead.
            bounds.append(min(day_start, self.run_started_at))
            if self.miss_fresh_min is not None:
                bounds.append(now() - timedelta(minutes=self.miss_fresh_min))
        if not verified and (
            self.cache.get_entity_miss(sport, norm_side, recorded_after=max(bounds))
            if bounds else self.cache.get_entity_miss(sport, norm_side)
        ):
            return None, None, False

        scoped = sport in SPORT_SCOPED_SEARCH and bool(board_side_a or board_side_b)

        def method_of(e: dict[str, Any], team_id: Any) -> str | None:
            """How `e` matched (None: it did not). Football and tennis go
            through `_is_match` exactly as before; a shadow sport also says
            whether a shared word confirmed the opponent (B2)."""
            if not scoped:
                matched = self._is_match(
                    e,
                    kickoff_utc,
                    norm_opp,
                    sport=sport,
                    superbet_side_a=board_side_a,
                    superbet_side_b=board_side_b,
                    check_orientation=check_orientation,
                )
                return "NAME" if matched else None
            return self.match_method(
                e,
                kickoff_utc,
                norm_opp,
                sport=sport,
                superbet_side_a=board_side_a,
                superbet_side_b=board_side_b,
                check_orientation=check_orientation,
                searched_team_id=team_id if isinstance(team_id, int) else None,
            )

        def tagged(e: dict[str, Any], method: str) -> dict[str, Any]:
            # A shadow sport's event carries how it matched (D-b); a copy, so
            # the cached listing is never written into.
            return {**e, "_match_method": method} if scoped else e

        verified_listing: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
        if cached and verified:
            # Just verify event exists
            events = self._fetch_events(cached["sofascore_id"], sport)
            verified_listing.append((
                {"id": int(cached["sofascore_id"]),
                 "name": cached.get("sofascore_name") or ""}, events))
            for e in events:
                method = method_of(e, cached["sofascore_id"])
                if method is not None:
                    return cached["sofascore_id"], tagged(e, method), False
            if sport == "football" and epochs.football_day_anchor(
                    kickoff_utc.astimezone(UTC).strftime("%Y-%m-%d")):
                opp = self.cache.get_entity(sport, norm_opp)
                other_id = (int(opp["sofascore_id"]) if opp
                            and opp["status"] == "verified" else None)
                anchored = football_day_anchor_event(
                    events, int(cached["sofascore_id"]), other_id, kickoff_utc,
                    norm_side == normalize_name(board_side_a or side),
                    board_side_a or side, board_side_b or expected_opponent)
                if anchored is not None:
                    return cached["sofascore_id"], anchored, False

        def search(q: str) -> Any:
            if sport in SPORT_SCOPED_SEARCH:
                return self.client.search(q, sport=sport)
            return self.client.search(q)

        def fitting(data: Any, keep: Any) -> list[dict[str, Any]]:
            found: list[dict[str, Any]] = []
            for r in (data or {}).get("results") or []:
                if (
                    r.get("type") == "team"
                    and r.get("entity", {}).get("sport", {}).get("slug") == sport
                    and candidate_fits(norm_side, r["entity"], sport)
                    and keep(r["entity"])
                ):
                    found.append(r["entity"])
                if len(found) == 3:
                    break
            return found

        # Miss -> search/all
        search_data = search(search_query(norm_side))
        payloads: list[Any] = [search_data]
        if (not search_data or "results" not in search_data) and not retry_queries:
            if record_miss and not verified:
                self.cache.save_entity_miss(sport, norm_side)
            return None, None, False

        candidates = fitting(search_data, lambda _e: True)

        matching_events: list[tuple[dict[str, Any], dict[str, Any], str]] = []

        listings: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []

        def try_candidates(cands: list[dict[str, Any]]) -> None:
            for cand in cands:
                events = self._fetch_events(cand["id"], sport)
                listings.append((cand, events))
                for e in events:
                    method = method_of(e, cand.get("id"))
                    if method is not None:
                        matching_events.append((cand, e, method))

        try_candidates(candidates)

        # epochs.SQUAD_SEARCH_RETRY_FROM_UTC: a reserve / youth side the
        # marker-free search did not find, with no candidate of its level
        # among the results, is searched again by the board's name; only
        # candidates of its own level are tried, never the senior club again.
        if (retry_queries and not matching_events
                and not any(squad_level_candidate(norm_side, c) for c in candidates)):
            tried = {c.get("id") for c in candidates}
            for q in retry_queries:
                payloads.append(search(q))
                extra = fitting(payloads[-1], lambda e: e.get("id") not in tried
                                and squad_level_candidate(norm_side, e))
                tried.update(c.get("id") for c in extra)
                try_candidates(extra)

        def remember(cand: dict[str, Any], method: str) -> None:
            # Only a match both names confirmed makes the searched name a
            # verified alias: a shared word, like TOURNAMENT and
            # MUTUAL_LISTING (settle_shadow, no cache writes), is evidence
            # about one game, not about the name (B2 - "u. de santiago" was
            # cached as Universidad Catolica, 233778, on 10-04).
            if method != "NAME":
                return
            self.cache.save_entity(
                sport=sport,
                query_key=norm_side,
                sofascore_id=cand["id"],
                sofascore_name=cand.get("name", ""),
                entity_type="team",
                country=cand.get("country", {}).get("name"),
                status="verified",
                source="resolve",
            )

        if len(matching_events) == 1:
            cand, evt, method = matching_events[0]
            remember(cand, method)
            if method == "NAME":
                self.cache.clear_entity_miss(sport, norm_side)
            return cand["id"], tagged(evt, method), False
        elif len(matching_events) > 1:
            # Check if all matching events are the SAME event (duplicate candidates)
            event_ids = {e["id"] for _, e, _ in matching_events}
            if len(event_ids) == 1:
                cand, evt, method = matching_events[0]
                remember(cand, method)
                return cand["id"], tagged(evt, method), False
            return None, None, True

        if searched_anchor:
            found_by_anchor = self._searched_anchor(
                listings, sport, side, expected_opponent, kickoff_utc,
                board_side_a or side, board_side_b or expected_opponent, search)
            if found_by_anchor is not None:
                return found_by_anchor

        # Last: the squad-level alias only adds a pair every rule above
        # refused - a fixture they bridge is never changed.
        if level_alias:
            found_by_alias = self._squad_level_alias(
                [*verified_listing, *listings], payloads, sport, side,
                expected_opponent, kickoff_utc, board_side_a or side,
                board_side_b or expected_opponent, search)
            if found_by_alias is not None:
                return found_by_alias

        if sport == "football":
            self.searched_listings[
                (sport, norm_side, int(kickoff_utc.timestamp()))] = listings
        # Nothing matched. Note this is only reached when the fixture was not
        # ambiguous: an ambiguous name may disambiguate tomorrow, so caching it
        # as a miss would suppress a resolution that is still possible. A
        # verified name is never recorded: one fixture's absence from its
        # listing is a fact about the fixture, not about the name.
        if record_miss and not verified:
            self.cache.save_entity_miss(sport, norm_side)
        return None, None, False

    def _squad_level_alias(
        self,
        listings: list[tuple[dict[str, Any], list[dict[str, Any]]]],
        payloads: list[Any],
        sport: str,
        side: str,
        opponent: str,
        kickoff_utc: datetime,
        board_side_a: str,
        board_side_b: str,
        search: Any,
    ) -> tuple[int, dict[str, Any], bool] | None:
        """epochs.FOOTBALL_SQUAD_LEVEL_ALIAS_FROM_UTC: the listings already
        read plus up to 3 search results of a level the side's level may name
        (`squad_alias_candidate`: "Cosenza U20" for "Cosenza U19", which
        `candidate_fits` keeps out) are read for the one game both board sides
        name under a pair-consistent level shift (`squad_level_alias_event`),
        unless the opponent's own search names a team playing elsewhere then
        (`squad_alias_veto`, one search and up to 3 listings).
        The event carries `_match_rule` ("SQUAD_LEVEL_ALIAS:<shift>", onto
        Fixture.match_rule); nothing is cached as a verified name."""
        norm_side = normalize_name(side)
        tried = {c.get("id") for c, _ in listings}
        extra: list[dict[str, Any]] = []
        for data in payloads:
            for r in (data or {}).get("results") or []:
                ent = r.get("entity") or {}
                if (len(extra) < 3 and r.get("type") == "team"
                        and isinstance(ent.get("id"), int)
                        and (ent.get("sport") or {}).get("slug") == sport
                        and ent.get("id") not in tried
                        and squad_alias_candidate(norm_side, ent)):
                    extra.append(ent)
                    tried.add(ent.get("id"))
        pool = [*listings, *((c, self._fetch_events(c["id"], sport)) for c in extra)]
        from bet.sofa import epochs

        day = kickoff_utc.astimezone(UTC).strftime("%Y-%m-%d")
        got = squad_level_alias_event(
            pool, kickoff_utc, side, opponent, board_side_a, board_side_b,
            loose=epochs.football_squad_level_alias_loose(day))
        if got is None:
            return None
        cand, event, shift = got
        # The opponent's own search, asked only once a game is found: a team
        # it names that plays elsewhere at that time refuses the game.
        norm_opp = normalize_name(opponent)
        opp_cands: list[dict[str, Any]] = []
        cached = self.cache.get_entity(sport, norm_opp)
        if cached and cached["status"] == "verified":
            opp_cands.append({"id": int(cached["sofascore_id"]),
                              "name": cached.get("sofascore_name") or ""})
        found = 0
        for r in (search(search_query(norm_opp)) or {}).get("results") or []:
            ent = r.get("entity") or {}
            if (found < 3 and r.get("type") == "team"
                    and (ent.get("sport") or {}).get("slug") == sport
                    and (candidate_fits(norm_opp, ent, sport)
                         or squad_alias_candidate(norm_opp, ent))):
                opp_cands.append(ent)
                found += 1
        opp_listings = [(c, self._fetch_events(int(c["id"]), sport))
                        for c in opp_cands if isinstance(c.get("id"), int)]
        if squad_alias_veto(event, kickoff_utc, opp_listings):
            logger.info("RESOLVE squad-level alias vetoed: %s v %s -> %s", side,
                        opponent, event.get("id"))
            return None
        logger.info("RESOLVE squad-level alias: %s v %s -> %s (%s)", side, opponent,
                    event.get("id"), shift)
        tagged = {**event, "_match_rule": f"SQUAD_LEVEL_ALIAS:{shift}"}
        return int(cand["id"]), tagged, False

    def _searched_anchor(
        self,
        listings: list[tuple[dict[str, Any], list[dict[str, Any]]]],
        sport: str,
        side: str,
        opponent: str,
        kickoff_utc: datetime,
        board_side_a: str,
        board_side_b: str,
        search: Any,
    ) -> tuple[int, dict[str, Any], bool] | None:
        """epochs.FOOTBALL_SEARCHED_ANCHOR_FROM_UTC: the searched side's one
        game at Superbet's start (`searched_anchor_event`), confirmed by the
        opponent (`searched_anchor_agreement`) - which costs the opponent's
        own search, asked only once a single game is anchored. The event
        carries `_match_rule` ("SEARCHED_ANCHOR:<how>", onto
        Fixture.match_rule); nothing is cached as a verified name."""
        got = searched_anchor_event(listings, kickoff_utc, side, opponent,
                                    board_side_a, board_side_b)
        if got is None:
            return None
        cand, event = got
        norm_opp = normalize_name(opponent)
        opp_cands: list[dict[str, Any]] = []
        cached = self.cache.get_entity(sport, norm_opp)
        if cached and cached["status"] == "verified":
            opp_cands.append({"id": int(cached["sofascore_id"]),
                              "name": cached["sofascore_name"], "verified": True})
        found = 0
        for r in (search(search_query(norm_opp)) or {}).get("results") or []:
            ent = r.get("entity") or {}
            if (r.get("type") == "team"
                    and (ent.get("sport") or {}).get("slug") == sport
                    and candidate_fits(norm_opp, ent, sport)):
                opp_cands.append(ent)
                found += 1
                if found == 3:
                    break
        how = searched_anchor_agreement(event, cand, kickoff_utc, side, opponent,
                                        opp_cands)
        if how is None:
            return None
        logger.info("RESOLVE searched anchor: %s v %s -> %s (%s)", side, opponent,
                    event.get("id"), how)
        tagged = {**event, "_match_rule": f"SEARCHED_ANCHOR:{how}"}
        return int(cand["id"]), tagged, False


def kickoff_gap_h(
    kickoff_utc: datetime, superbet_kickoff_utc: datetime | None
) -> float | None:
    """Hours between Sofascore's and Superbet's clocks, or None without the
    latter. Recomputed whenever either clock changes: on 2026-10-03 a second
    Superbet listing replaced a 00:00Z placeholder and the gap stayed at the
    placeholder's (Humbert - Lehecka: both clocks 08:10Z, gap 8.17 h)."""
    if superbet_kickoff_utc is None:
        return None
    return round(abs((kickoff_utc - superbet_kickoff_utc).total_seconds()) / 3600.0, 2)


def parse_fixture(
    event: dict[str, Any],
    sport: Sport,
    superbet_event_ids: list[str],
    client: SofascoreClient,
    identity: Literal["CONFIRMED", "FUZZY"] = "CONFIRMED",
    superbet_kickoff_utc: datetime | None = None,
    cache: SofaCache | None = None,
) -> Fixture:
    # /event/{id} carries what the listing does not: referee, round_number,
    # ground_type, default_period_count.
    #
    # Through the cache when one is supplied (F33). This was the only route in
    # the pipeline with no cache at all — one call per fixture, every run, 46%
    # of a whole RESOLVE stage's requests. A finished match's payload is kept
    # permanently; an unplayed one expires, because the referee is announced
    # late and a frozen empty referee is worse than the requests it saves.
    match_rule = event.get("_match_rule")
    details = cache.get_event_detail(event["id"]) if cache else None
    if details is not None and cached_detail_is_stale(details, event):
        # 2026-12-08: Millwall - Sheffield United (16391301) sat in the cache
        # as finished 1-2 on 11-13 (fetched 11-14) while the listing and
        # Sofascore said 12-08 19:45Z, not started; a finished payload is kept
        # for good, so the fixture took the 11-13 clock and status (600.75 h
        # clock gap, the whole match NO_PRICE). The fresh listing wins: ask.
        details = None
    if details is None:
        details = client.event(event["id"])
        if cache and details:
            cache.save_event_detail(
                event["id"],
                details,
                ((details.get("event") or {}).get("status") or {}).get("type"),
            )
    if details and "event" in details:
        event = details["event"]

    start_ts = event["startTimestamp"]
    kickoff_utc = datetime.fromtimestamp(start_ts, UTC)

    round_info = event.get("roundInfo", {})
    round_number = round_info.get("round")
    round_name = round_info.get("name")
    cup_round_type = round_info.get("cupRoundType")

    venue = event.get("venue", {}).get("name")

    referee_data = event.get("referee")
    referee = None
    if referee_data:
        referee = RefereeRecord(
            name=referee_data.get("name", ""),
            games=referee_data.get("games", 0),
            yellow_cards=referee_data.get("yellowCards", 0),
            red_cards=referee_data.get("redCards", 0),
            yellow_red_cards=referee_data.get("yellowRedCards", 0),
        )

    return Fixture(
        sofascore_event_id=event["id"],
        superbet_event_ids=superbet_event_ids,
        sport=sport,
        kickoff_utc=kickoff_utc,
        home_name=event.get("homeTeam", {}).get("name", ""),
        away_name=event.get("awayTeam", {}).get("name", ""),
        home_entity_id=event.get("homeTeam", {}).get("id", 0),
        away_entity_id=event.get("awayTeam", {}).get("id", 0),
        competition_name=event.get("tournament", {}).get("name", ""),
        competition_id=event.get("tournament", {})
        .get("uniqueTournament", {})
        .get("id", 0),
        season_id=event.get("season", {}).get("id", 0),
        category_name=event.get("tournament", {}).get("category", {}).get("name", ""),
        identity=identity,
        round_number=round_number,
        round_name=round_name,
        cup_round_type=cup_round_type,
        previous_leg_event_id=event.get("previousLegEventId"),
        venue_name=venue,
        referee=referee,
        ground_type=event.get("groundType"),
        default_period_count=event.get("defaultPeriodCount"),
        superbet_kickoff_utc=superbet_kickoff_utc,
        kickoff_disagreement_h=kickoff_gap_h(kickoff_utc, superbet_kickoff_utc),
        sofascore_status=(event.get("status") or {}).get("type"),
        national_teams=national_teams(event),
        match_rule=match_rule if isinstance(match_rule, str) else None,
    )


STALE_DETAIL_CLOCK_S = 15 * 60


def cached_detail_is_stale(details: dict[str, Any], event: dict[str, Any]) -> bool:
    """Does the cached /event payload contradict the event RESOLVE just found?

    The cache keeps a finished payload for good, which is right for a match
    that was played and wrong for one Sofascore has since rescheduled: the
    event found today (listing / search) carries its own startTimestamp and
    status. A cached start more than STALE_DETAIL_CLOCK_S away from it, or a
    cached "finished" beside a found "notstarted", is stale."""
    cached = details.get("event") if isinstance(details.get("event"), dict) else None
    if cached is None:
        return False
    found_ts, cached_ts = event.get("startTimestamp"), cached.get("startTimestamp")
    if (isinstance(found_ts, (int, float)) and isinstance(cached_ts, (int, float))
            and abs(found_ts - cached_ts) > STALE_DETAIL_CLOCK_S):
        return True
    found_status = (event.get("status") or {}).get("type")
    cached_status = (cached.get("status") or {}).get("type")
    return cached_status == "finished" and found_status == "notstarted"


def national_teams(event: dict[str, Any]) -> bool | None:
    """Are both sides of a Sofascore event national teams? None when the
    payload carries no `national` on either side."""
    flags = [(event.get(side) or {}).get("national")
             for side in ("homeTeam", "awayTeam")]
    if all(f is None for f in flags):
        return None
    return all(bool(f) for f in flags)


def resolve_league(
    name: str, expected_country: str, client: SofascoreClient
) -> int | None:
    """
    Used for backfill (E10) to find the correct uniqueTournament.id
    based on category.country, avoiding the 'results[0]' trap.
    """
    search_data = client.search(name)
    if not search_data or "results" not in search_data:
        return None

    for r in search_data["results"]:
        if r.get("type") == "uniqueTournament":
            entity = r.get("entity", {})
            country = entity.get("category", {}).get("name", "")
            # L23: match on category.country, never on results[0] — the
            # search returns FIFA World Cup for "championship" and Serie A for
            # "brazil serie b".
            if country.lower() == expected_country.lower():
                entity_id = entity.get("id")
                return int(entity_id) if entity_id is not None else None
    return None
