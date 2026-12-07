"""The registry of what the panel may start. Anything not here cannot be started.

Never here (plan section 5, a guard test checks): single coupon stages
(run_confidence, build_coupon*, run_sport_*, run_fixture_check, ``--only`` of a coupon
stage), refits / installs / fit_*, capture_closing outside rule 2b, purge_entity_alias,
calibrate_from_cache, find_women_competitions, anything with the frozen clock, any kill of a
loop or of Chrome.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .dates import shift

READ = "READ"  # read-only: no artifact of a day, no DB, no bridge
WRITE = "WRITE"  # writes artifacts / DB / coupon - needs execute_enabled
AGENT = "AGENT"  # claude -p (K8)

# Resources (plan section 5)
DAY = "DZIEŃ"
BRIDGE_DB = "MOSTEK+DB"
HEAVY = "CIĘŻKI"
LEDGER = "LEDGER"


def day_res(date: str | None) -> str:
    return f"{DAY}({date})"


@dataclass(frozen=True)
class Command:
    id: str
    title: str
    effect: str
    description: str
    argv: Callable[[Settings, dict[str, str], Path], list[str]]
    resources: Callable[[dict[str, str]], set[str]] = field(default=lambda p: set())
    # canonical log path (relative to the repo) when sofa-day.md names one; else the job dir
    log: Callable[[Settings, dict[str, str]], Path | None] = field(default=lambda s, p: None)
    append_log: bool = False
    confirm: str | None = None  # a sentence shown before a WRITE starts
    needs_date: bool = True
    # a refusal checked before start (sofa-rebuild section 0 and the like); None = go
    precheck: Callable[[Settings, dict[str, str]], str | None] = field(default=lambda s, p: None)
    group: str = "akcje"
    cwd_app: bool = False  # run in apps/sofa_control (panel modules: flows)
    needs_execute: bool | None = None  # None = by effect (WRITE yes, READ no, AGENT yes)

    @property
    def gated(self) -> bool:
        if self.needs_execute is not None:
            return self.needs_execute
        return self.effect in (WRITE, AGENT)

    @property
    def abortable(self) -> bool:
        return self.effect in (READ, AGENT)  # plan D5


def py(settings: Settings, script: str, *args: str) -> list[str]:
    return [str(settings.pipeline_python), f"scripts/sofa/{script}", *args]


REGISTRY: dict[str, Command] = {}


def register(cmd: Command) -> Command:
    if cmd.id in REGISTRY:
        raise ValueError(f"duplicate command {cmd.id}")
    REGISTRY[cmd.id] = cmd
    return cmd


register(
    Command(
        id="day_status",
        title="Status dnia",
        effect=READ,
        description="day_status.py --date D - offline, bez sieci; exit 0 OK / 1 WARN / 2 BROKEN.",
        argv=lambda s, p, jd: py(s, "day_status.py", "--date", p["date"]),
    )
)
register(
    Command(
        id="audit_ledger",
        title="Ledger D-7..D-1",
        effect=READ,
        description="audit_ledger.py --from D-7 --to D-1 - wariant x grupa epok, nigdy jedna suma.",
        argv=lambda s, p, jd: py(s, "audit_ledger.py", "--from", shift(p["date"], -7), "--to", shift(p["date"], -1)),
    )
)
register(
    Command(
        id="audit_clv",
        title="CLV D-2..D-1",
        effect=READ,
        description="audit_clv.py --from D-2 --to D-1 - CLV z closing.jsonl.",
        argv=lambda s, p, jd: py(s, "audit_clv.py", "--from", shift(p["date"], -2), "--to", shift(p["date"], -1)),
    )
)
register(
    Command(
        id="read_set_unread",
        title="Nogi bez odczytu",
        effect=READ,
        description=(
            "read_set.py --unread --no-dossier --no-forecast --out-dir <katalog joba>: lista nóg, których nikt nie "
            "przeczytał. Bez dossier (h2h pyta Sofascore) i z wyjściem do katalogu joba - nie dotyka "
            "runs/sofa/D/read_set/ analityków."
        ),
        argv=lambda s, p, jd: py(
            s, "read_set.py", "--date", p["date"], "--unread", "--no-dossier", "--no-forecast",
            "--out-dir", str(jd / "read_set"),
        ),
    )
)


NEVER_REBUILD = {"2026-10-08"}  # sofa-rebuild.md:31 - built under the old estimator


def rebuild_refusal(settings: Settings, p: dict[str, str]) -> str | None:
    """sofa-rebuild.md section 0: what refuses a rebuild before it starts."""
    date = p.get("date", "")
    if date in NEVER_REBUILD:
        return f"Dnia {date} nigdy się nie przebudowuje (zbudowany starym estymatorem; sofa-rebuild)."
    day = settings.day_dir(date)
    missing = [n for n in ("05_sheet.json", "02_fixtures.json") if not (day / n).exists()]
    if missing:
        return f"Brak {', '.join(missing)} - nie ma czego przebudować (sofa-rebuild 0)."
    return None


def day_log(name: str) -> Callable[[Settings, dict[str, str]], Path | None]:
    return lambda s, p: Path("runs/sofa") / p["date"] / name


REBUILD_CONFIRM = (
    "Zmienia kupon: 11_coupon.json, KUPON_<D>.pdf / .html, 12_printed.json (druk blokuje nogi, których mecz już "
    "się zaczął). Nogi wydrukowane przed startem zostają zablokowane. Po przebudowie: weryfikacja (sofa-day 8)."
)

register(
    Command(
        id="rebuild_dry",
        title="Plan przebudowy (dry-run)",
        effect=READ,
        description="rebuild_day.py --date D --dry-run - plan i notatki, offline (pliki + odczyt DB), exit 0.",
        argv=lambda s, p, jd: py(s, "rebuild_day.py", "--date", p["date"], "--dry-run"),
        precheck=rebuild_refusal,
        group="przebudowa",
    )
)
register(
    Command(
        id="rebuild",
        title="Przebudowa dnia",
        effect=WRITE,
        description="rebuild_day.py --date D > runs/sofa/D/rebuild_bg.log - jedyna droga przebudowy (10-42 min).",
        argv=lambda s, p, jd: py(s, "rebuild_day.py", "--date", p["date"]),
        resources=lambda p: {day_res(p["date"]), BRIDGE_DB},
        log=day_log("rebuild_bg.log"),
        confirm=REBUILD_CONFIRM,
        precheck=rebuild_refusal,
        group="przebudowa",
    )
)
register(
    Command(
        id="rebuild_evening",
        title="Wieczorna przebudowa",
        effect=WRITE,
        description=(
            "To samo rebuild_day.py --date D, ~20:00-21:00Z: odświeża SHADOW / CS2 / SPORT_IDENTITY i dokłada nogi "
            "sportów po północy (okno do D+1 05:00Z); poranne nogi zostają zablokowane (sofa-day 10)."
        ),
        argv=lambda s, p, jd: py(s, "rebuild_day.py", "--date", p["date"]),
        resources=lambda p: {day_res(p["date"]), BRIDGE_DB},
        log=day_log("rebuild_bg.log"),
        confirm=REBUILD_CONFIRM,
        precheck=rebuild_refusal,
        group="przebudowa",
    )
)
register(
    Command(
        id="coupon_html",
        title="Kopia iCloud (build_coupon_html)",
        effect=WRITE,
        description=(
            "build_coupon_html.py --date D - tylko na WARN icloud (sofa-day 9): przepisuje KUPON_<D>.html i kopiuje "
            "pdf + html do iCloud; bez rekordu druku, bezpieczne w dniu z wynikami."
        ),
        argv=lambda s, p, jd: py(s, "build_coupon_html.py", "--date", p["date"]),
        resources=lambda p: {day_res(p["date"])},
        confirm="Przepisuje KUPON_<D>.html i kopię iCloud (bez druku). Tylko gdy day_status icloud = WARN.",
        group="po przebudowie",
    )
)
register(
    Command(
        id="boosts",
        title="Boosty (run_boosts)",
        effect=WRITE,
        description=(
            "run_boosts.py --date D - boosty Superbetu względem kuponu (10_boosts.json / .md); kilka razy dziennie."
        ),
        argv=lambda s, p, jd: py(s, "run_boosts.py", "--date", p["date"]),
        resources=lambda p: {day_res(p["date"])},
        confirm="Pyta Superbet i zapisuje 10_boosts.json / .md dnia.",
        group="po przebudowie",
    )
)
register(
    Command(
        id="market_coverage",
        title="Pokrycie rynków (report_market_coverage)",
        effect=WRITE,
        description=(
            "report_market_coverage.py --date D - etykiety rynków, których OFFER nie przeczytał (market_coverage.json"
            " / .md); exit 1 = liczba UNCLASSIFIED, to raport (sofa-day 2). Wolno obok RESOLVE (gdy jest 04_offer)."
        ),
        argv=lambda s, p, jd: py(s, "report_market_coverage.py", "--date", p["date"]),
        precheck=lambda s, p: None if (s.day_dir(p["date"]) / "04_offer.json").exists() else "Brak 04_offer.json.",
        confirm="Zapisuje market_coverage.json / .md dnia (raport, nic nie drukuje).",
        group="po przebudowie",
    )
)


register(
    Command(
        id="merge_dry",
        title="merge_reads --dry-run",
        effect=READ,
        description="merge_reads.py --date D --report R --author verifier --dry-run - nic nie zapisuje.",
        argv=lambda s, p, jd: py(s, "merge_reads.py", "--date", p["date"], "--report", p["report"],
                                 "--author", "verifier", "--dry-run"),
        group="weryfikacja",
    )
)
register(
    Command(
        id="merge",
        title="merge_reads (weryfikator)",
        effect=WRITE,
        description=(
            "merge_reads.py --date D --report R --author verifier - odczyty i weta do reads.json / vetoes.json."
        ),
        argv=lambda s, p, jd: py(s, "merge_reads.py", "--date", p["date"], "--report", p["report"],
                                 "--author", "verifier"),
        resources=lambda p: {day_res(p["date"])},
        group="weryfikacja",
    )
)
register(
    Command(
        id="agent_verifier",
        title="Weryfikator (claude -p, podagent sofa-verifier)",
        effect=AGENT,
        description="Cienki dyspozytor (Opus) -> jeden podagent sofa-verifier z pełnym frontmatterem (wariant B').",
        argv=lambda s, p, jd: [],  # built by the flow (agents.dispatcher_argv)
        resources=lambda p: {day_res(p["date"])},
        group="weryfikacja",
    )
)
register(
    Command(
        id="verify_flow",
        title="Weryfikacja dnia",
        effect=WRITE,
        description=(
            "sofa-day 8: weryfikator -> merge_reads --dry-run -> merge_reads -> reguła przebudowy -> (przebudowa) -> "
            "day_status. Odmowa merge (exit 2): ponowienie weryfikatora z linią odmowy, najwyżej 2 razy."
        ),
        argv=lambda s, p, jd: [],  # built by the app (flows.flow_argv)
        confirm=(
            "Weryfikator kosztuje (Opus + podagent); merge pisze reads.json / vetoes.json; reguła może przebudować."
        ),
        group="weryfikacja",
        cwd_app=True,
    )
)
register(
    Command(
        id="diagnose",
        title="Diagnoza (Claude, tylko odczyt)",
        effect=AGENT,
        description="claude -p --tools Read,Grep,Glob --permission-mode dontAsk z kontekstem awarii - nic nie zmienia.",
        argv=lambda s, p, jd: [],
        group="diagnoza",
        needs_execute=False,
        needs_date=False,
    )
)


def get(command_id: str) -> Command | None:
    return REGISTRY.get(command_id)
