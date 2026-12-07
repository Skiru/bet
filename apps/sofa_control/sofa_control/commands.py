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
    internal: bool = False  # started only by a flow / the day runner, never as a loose button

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
        internal=True,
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
        internal=True,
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
        internal=True,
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
        internal=True,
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
        internal=True,
    )
)


# ---------------------------------------------------------------- the day (K9 / K10)
# sofa-day's run order (plan section 2); each started only by day_runner / flows.


def flows_argv(settings: Settings, *args: str) -> list[str]:
    import sys

    return [sys.executable, "-m", "sofa_control.flows", *args]


def flow_settings(settings: Settings) -> str:
    """The settings file a flow / the day runner reads (written by the app before a start)."""
    return str(settings.state_dir / "settings.flow.json")


def settle_log(name: str) -> Callable[[Settings, dict[str, str]], Path | None]:
    """sofa-settler's outputs: apps/sofa_control/state/settle/<D-1>/<name>.txt (plan 2a)."""
    return lambda s, p: s.state_dir / "settle" / shift(p["date"], -1) / f"{name}.txt"


def _step(cid: str, title: str, description: str, argv: Callable[[Settings, dict[str, str], Path], list[str]],
          resources: Callable[[dict[str, str]], set[str]] = lambda p: set(),
          log: Callable[[Settings, dict[str, str]], Path | None] = lambda s, p: None,
          append_log: bool = False, cwd_app: bool = False, effect: str = WRITE) -> None:
    register(Command(id=cid, title=title, effect=effect, description=description, argv=argv, resources=resources,
                     log=log, append_log=append_log, group="dzień", internal=True, cwd_app=cwd_app))


def _prev(p: dict[str, str]) -> str:
    return shift(p["date"], -1)


_step("ensure_bridge", "0 Mostek (ensure_bridge)",
      "ensure_bridge.py - zawsze pierwszy; exit 1 zdegradowany, 2 = zamknij Chrome (Cmd+Q) i ponów.",
      lambda s, p, jd: py(s, "ensure_bridge.py"), resources=lambda p: {BRIDGE_DB})
_step("settle_flow", "1 Rozliczenie D-1 (lista settlera)",
      "Lista sofa-settler bez modelu (plan 2a): SETTLE, CS2/SHADOW_SETTLE wg sond, audyty, sweep, ledger.",
      lambda s, p, jd: flows_argv(s, "settle", "--date", p["date"], "--settings", flow_settings(s)),
      cwd_app=True)
_step("settle_main", "SETTLE D-1", "run_pipeline.py --date D-1 --only SETTLE",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", _prev(p), "--only", "SETTLE"),
      resources=lambda p: {day_res(_prev(p)), BRIDGE_DB}, log=settle_log("settle"))
_step("settle_cs2", "CS2_SETTLE D-1", "run_pipeline.py --date D-1 --only CS2_SETTLE (gdy pętla D-1 skończona / martwa)",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", _prev(p), "--only", "CS2_SETTLE"),
      resources=lambda p: {day_res(_prev(p)), BRIDGE_DB}, log=settle_log("cs2_settle"))
_step("settle_shadow", "SHADOW_SETTLE D-1", "run_pipeline.py --date D-1 --only SHADOW_SETTLE (gdy pętla D-1 nie żyje)",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", _prev(p), "--only", "SHADOW_SETTLE"),
      resources=lambda p: {day_res(_prev(p)), BRIDGE_DB}, log=settle_log("shadow_settle"))
_step("settle_identity", "audit_settle_identity D-1", "audit_settle_identity.py --from D-1 --to D-1 --sport all",
      lambda s, p, jd: py(s, "audit_settle_identity.py", "--from", _prev(p), "--to", _prev(p), "--sport", "all"),
      resources=lambda p: {BRIDGE_DB}, log=settle_log("identity"))
_step("settle_sweep", "resettle_sweep D-14..D-2 + D-5",
      "resettle_sweep.py --from D-14 --to D-2 --include-day D-5 (przed ledgerem)",
      lambda s, p, jd: py(s, "resettle_sweep.py", "--from", shift(p["date"], -14), "--to", shift(p["date"], -2),
                          "--include-day", shift(p["date"], -5)),
      resources=lambda p: {BRIDGE_DB, LEDGER}, log=settle_log("sweep"))
_step("settle_audit_shadow", "audit_shadow D-1", "audit_shadow.py --from D-1 --to D-1",
      lambda s, p, jd: py(s, "audit_shadow.py", "--from", _prev(p), "--to", _prev(p)), log=settle_log("shadow"))
_step("settle_audit_cs2", "audit_cs2 D-1", "audit_cs2.py --from D-1 --to D-1",
      lambda s, p, jd: py(s, "audit_cs2.py", "--from", _prev(p), "--to", _prev(p)), log=settle_log("cs2"))
_step("settle_record", "record_results",
      "record_results.py --from <od> --to D-1 (domyślnie D-8; starszy regrade = wcześniej)",
      lambda s, p, jd: py(s, "record_results.py", "--from", p.get("from") or shift(p["date"], -8), "--to", _prev(p)),
      resources=lambda p: {LEDGER}, log=settle_log("record"))
_step("settle_ledger", "audit_ledger D-7..D-1", "audit_ledger.py --from D-7 --to D-1; MISMATCH = defekt, STOP",
      lambda s, p, jd: py(s, "audit_ledger.py", "--from", shift(p["date"], -7), "--to", _prev(p)),
      log=settle_log("ledger"))
_step("settle_clv", "audit_clv D-2..D-1", "audit_clv.py --from D-2 --to D-1",
      lambda s, p, jd: py(s, "audit_clv.py", "--from", shift(p["date"], -2), "--to", _prev(p)), log=settle_log("clv"))
_step("settle_settlement", "audit_settlement D-1 (7c, 7i)",
      "audit_settlement.py --date D-1 --out <state>/settlement.md",
      lambda s, p, jd: py(s, "audit_settlement.py", "--date", _prev(p), "--out",
                          str(s.state_dir / "settle" / _prev(p) / "settlement.md")),
      log=settle_log("settlement_run"))
_step("settle_deep", "audit_day_deep D-1", "audit_day_deep.py --date D-1 --out <state>/deep.md",
      lambda s, p, jd: py(s, "audit_day_deep.py", "--date", _prev(p), "--out",
                          str(s.state_dir / "settle" / _prev(p) / "deep.md")),
      log=settle_log("deep_run"))
_step("settle_niches", "audit_niches", "audit_niches.py --from 2026-09-17 --to D-1",
      lambda s, p, jd: py(s, "audit_niches.py", "--from", "2026-09-17", "--to", _prev(p)), log=settle_log("niches"))
_step("board", "2 BOARD",
      "run_pipeline.py --date D --only BOARD > pipeline_board.log (tylko Superbet; obok rozliczenia)",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", p["date"], "--only", "BOARD"),
      resources=lambda p: {day_res(p["date"])}, log=day_log("pipeline_board.log"))
_step("paper", "1c Test papierowy", "paper_bb_handicap.py --date D-1 --pending --report (exit 1 = oczekujące)",
      lambda s, p, jd: py(s, "paper_bb_handicap.py", "--date", _prev(p), "--pending", "--report"),
      resources=lambda p: {BRIDGE_DB})
_step("bridge_part", "1a Mostek: historia i statystyki",
      "refresh_sport_history, 3x backfill_event_stats, backfill_referees, BRIDGE_PART_DONE > line_evidence_bridge.log",
      lambda s, p, jd: flows_argv(s, "bridge-part", "--date", p["date"], "--settings", flow_settings(s)),
      resources=lambda p: {BRIDGE_DB}, log=day_log("line_evidence_bridge.log"), cwd_app=True)
_step("loop_cs2", "1b Pętla CS2", "cs2_daily.py --date D --chain >> runs/sofa/cs2/daily_D.log (exit 2 = już działa)",
      lambda s, p, jd: py(s, "cs2_daily.py", "--date", p["date"], "--chain"),
      log=lambda s, p: Path("runs/sofa/cs2") / f"daily_{p['date']}.log", append_log=True)
_step("loop_shadow", "1b Pętla sportów", "shadow_daily.py --date D --chain >> runs/sofa/shadow/daily_D.log",
      lambda s, p, jd: py(s, "shadow_daily.py", "--date", p["date"], "--chain"),
      log=lambda s, p: Path("runs/sofa/shadow") / f"daily_{p['date']}.log", append_log=True)
_step("resolve", "2 RESOLVE..COUPON",
      "run_pipeline.py --date D --from-stage <etap> --run-id <id> > pipeline_resolve.log",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", p["date"], "--from-stage", p.get("stage") or "RESOLVE",
                          "--run-id", p["run_id"]),
      resources=lambda p: {day_res(p["date"]), BRIDGE_DB}, log=day_log("pipeline_resolve.log"))
_step("fits", "1a Fity", "refresh_line_evidence.py --before D --skip-history; EXIT n > refresh_line_evidence.log",
      lambda s, p, jd: flows_argv(s, "fits", "--date", p["date"], "--settings", flow_settings(s)),
      log=day_log("refresh_line_evidence.log"), cwd_app=True)
_step("sport_shadow", "4 SHADOW", "run_pipeline.py --date D --only SHADOW",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", p["date"], "--only", "SHADOW"),
      resources=lambda p: {day_res(p["date"]), BRIDGE_DB})
_step("sport_cs2", "4 CS2", "run_pipeline.py --date D --only CS2",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", p["date"], "--only", "CS2"),
      resources=lambda p: {day_res(p["date"]), BRIDGE_DB})
_step("sport_cs2_next", "4 CS2 (D+1)", "run_pipeline.py --date D+1 --only CS2",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", shift(p["date"], 1), "--only", "CS2"),
      resources=lambda p: {day_res(shift(p["date"], 1)), BRIDGE_DB})
_step("sport_identity", "4 SPORT_IDENTITY", "run_pipeline.py --date D --only SPORT_IDENTITY (403 = stop, bez ponowień)",
      lambda s, p, jd: py(s, "run_pipeline.py", "--date", p["date"], "--only", "SPORT_IDENTITY"),
      resources=lambda p: {day_res(p["date"]), BRIDGE_DB})
_step("capture_closing", "9 capture_closing",
      "capture_closing.py --date D --loop - tylko na WARN loop:capture_closing (2b)",
      lambda s, p, jd: py(s, "capture_closing.py", "--date", p["date"], "--loop"),
      log=day_log("capture_closing.log"), append_log=True)


def _runner_argv(mode: str) -> Callable[[Settings, dict[str, str], Path], list[str]]:
    return lambda s, p, jd: [sys_python(), "-m", "sofa_control.day_runner", "--date", p["date"], "--mode", mode,
                             "--settings", flow_settings(s)]


register(Command(
    id="day_runner_shadow", title="Przebieg dnia - cień", effect=READ,
    description=("day_runner w trybie cienia: obserwuje prawdziwy dzień i zapisuje, co i kiedy by uruchomił "
                 "(plan 9 faza B). Nic nie uruchamia poza day_status."),
    argv=_runner_argv("shadow"), resources=lambda p: {f"PRZEBIEG({p['date']})"}, cwd_app=True, internal=True,
    group="dzień"))
register(Command(
    id="day_runner", title="Przebieg dnia - wykonanie", effect=WRITE,
    description="day_runner wykonuje sofa-day krok po kroku (plan 2, faza C). Zatrzymanie: po bieżącym kroku.",
    argv=_runner_argv("execute"), resources=lambda p: {f"PRZEBIEG({p['date']})"}, cwd_app=True, internal=True,
    group="dzień"))


for _cid, _title, _desc in (
    ("talk_kupon", "/kupon (rozmowa)", "claude -p \"/kupon <okno> ...\" --session-id: kupon z czatu wg kupon.md."),
    ("talk_analyze", "/sofa-analyze (rozmowa)",
     "claude -p \"/sofa-analyze D ...\" --session-id: analitycy, merge, przebudowa wg sofa-analyze.md."),
    ("talk_reply", "Odpowiedź w rozmowie", "claude -p --resume <sesja> \"<tekst>\" - następna tura tej samej rozmowy."),
):
    register(Command(id=_cid, title=_title, effect=AGENT, description=_desc, argv=lambda s, p, jd: [],
                     resources=lambda p: {day_res(p["date"]), BRIDGE_DB}, group="rozmowy", internal=True))


def sys_python() -> str:
    import sys

    return sys.executable


def get(command_id: str) -> Command | None:
    return REGISTRY.get(command_id)
