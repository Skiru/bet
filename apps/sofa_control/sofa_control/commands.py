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


def get(command_id: str) -> Command | None:
    return REGISTRY.get(command_id)
