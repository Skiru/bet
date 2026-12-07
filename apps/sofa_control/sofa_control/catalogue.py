"""The script catalogue (K6): 117 entries from the research
(docs/sofa/history/sofa_control_research_2026-12-07/catalogue.jsonl) - argparse,
effect classes, by-hand rules. The panel runs from it only what is read-only and
"by hand: ok"; everything else is shown with its command line, never a Run button.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import commands
from .config import Settings
from .dates import valid_date

CATALOGUE_REL = "docs/sofa/history/sofa_control_research_2026-12-07/catalogue.jsonl"

# Never runnable from the panel whatever the catalogue says (plan section 5).
FORBIDDEN = re.compile(
    r"^(run_confidence|build_coupon\w*|run_sport_\w+|run_fixture_check|run_pipeline|prepare_refit|fit_\w+|install\w*"
    r"|capture_closing|purge_entity_alias|calibrate_from_cache|find_women_competitions|rebuild_day|merge_reads"
    r"|ensure_bridge|launch_bridge_browser|check_bridge|backfill_\w+|run_backfill|regrade_settled|record_results"
    r"|resettle_sweep|refresh_\w+)\.py$"
)
SAFE_VALUE = re.compile(r"^[\w .:,+\-/=@%]*$")


@dataclass(frozen=True)
class Entry:
    raw: dict[str, Any]

    @property
    def name(self) -> str:
        return str(self.raw["name"])

    @property
    def section(self) -> str:
        return str(self.raw.get("section") or "")

    @property
    def effects(self) -> list[str]:
        return list(self.raw.get("side_effects") or [])

    @property
    def by_hand(self) -> str:
        return str(self.raw.get("by_hand") or "")

    @property
    def arguments(self) -> list[dict[str, Any]]:
        return [a for a in self.raw.get("arguments") or [] if not a.get("hidden") and not a.get("subcommand")]

    @property
    def is_script(self) -> bool:
        return str(self.raw.get("path") or "").startswith("scripts/sofa/") and self.name.endswith(".py")

    @property
    def runnable(self) -> bool:
        return (
            self.is_script
            and self.effects == ["READ_ONLY"]
            and self.by_hand == "ok"
            and not self.raw.get("subcommands")
            and not FORBIDDEN.match(self.name)
        )

    @property
    def klass(self) -> str:
        if self.by_hand == "forbidden_normally":
            return "ZAKAZ"
        if self.by_hand == "needs_operator_go":
            return "ZGODA"
        if self.by_hand == "debug_only":
            return "DEBUG"
        if self.effects == ["READ_ONLY"]:
            return "CZYTA"
        return "PISZE"

    @property
    def heavy(self) -> bool:
        return self.name.startswith("measure_") or "HEAVY_MEMORY" in self.effects


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> tuple[Entry, ...]:
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    return tuple(Entry(r) for r in rows)


def load(settings: Settings) -> tuple[Entry, ...]:
    path = settings.repo_root / CATALOGUE_REL
    if not path.exists():
        return ()
    return _load(str(path), path.stat().st_mtime)


def find(settings: Settings, name: str) -> Entry | None:
    return next((e for e in load(settings) if e.name == name), None)


class FormError(ValueError):
    pass


def build_argv(settings: Settings, entry: Entry, form: dict[str, str]) -> tuple[list[str], str | None]:
    """argv for a runnable entry from a form; (argv, the --date value if any)."""
    if not entry.runnable:
        raise FormError("Ten skrypt nie jest uruchamiany z panelu (tylko komenda).")
    argv = [str(settings.pipeline_python), str(entry.raw["path"])]
    date: str | None = None
    for arg in entry.arguments:
        flag = str(arg["flag"])
        kind = str(arg.get("type") or "str")
        value = (form.get(flag) or "").strip()
        if kind == "bool":
            if value in ("on", "1", "true"):
                argv.append(flag)
            continue
        if not value:
            if arg.get("required"):
                raise FormError(f"Brak wymaganego {flag}.")
            continue
        if not SAFE_VALUE.match(value):
            raise FormError(f"Niedozwolone znaki w {flag}.")
        if kind.startswith("date") and "list" not in kind and "repeatable" not in kind:
            if not valid_date(value):
                raise FormError(f"{flag}: data YYYY-MM-DD.")
            if flag == "--date":
                date = value
        elif kind == "int":
            if not re.fullmatch(r"-?\d+", value):
                raise FormError(f"{flag}: liczba całkowita.")
        elif kind == "float":
            try:
                float(value)
            except ValueError as exc:
                raise FormError(f"{flag}: liczba.") from exc
        elif kind == "choice" and arg.get("choices") and value not in [str(c) for c in arg["choices"]]:
            raise FormError(f"{flag}: jedna z {arg['choices']}.")
        values = value.split() if ("list" in kind or "repeatable" in kind or "nargs" in kind) else [value]
        if arg.get("positional"):
            argv += values
        elif "repeatable" in kind:
            for v in values:
                argv += [flag, v]
        else:
            argv += [flag, *values]
    return argv, date


def command_for(entry: Entry) -> commands.Command:
    """A one-off READ command for a catalogue run (not in the static registry)."""
    return commands.Command(
        id=f"cat:{entry.name}",
        title=entry.name,
        effect=commands.READ,
        description=str(entry.raw.get("desc_pl") or ""),
        argv=lambda s, p, jd: [],
        resources=(lambda p: {commands.HEAVY}) if entry.heavy else (lambda p: set()),
        needs_date=False,
    )
