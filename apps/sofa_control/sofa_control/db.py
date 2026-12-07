"""The panel's own state: apps/sofa_control/state/control.sqlite (never the pipeline's DB)."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from .config import Settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    command_id TEXT NOT NULL,
    title TEXT NOT NULL,
    effect TEXT NOT NULL,             -- READ | WRITE | AGENT
    date TEXT,
    argv TEXT NOT NULL,               -- JSON list
    cwd TEXT NOT NULL,
    log_path TEXT,
    runner_pid INTEGER,
    runner_create_time REAL,
    child_pid INTEGER,
    child_pgid INTEGER,
    child_create_time REAL,
    started_utc TEXT NOT NULL,
    ended_utc TEXT,
    exit_code INTEGER,
    status TEXT NOT NULL,             -- RUNNING | DONE | LOST | ABORTED | ENDED
    resources TEXT NOT NULL,          -- JSON list
    origin TEXT NOT NULL,             -- panel | external
    note TEXT
);
CREATE INDEX IF NOT EXISTS jobs_date ON jobs(date);
CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status);
CREATE TABLE IF NOT EXISTS day_runs (
    date TEXT NOT NULL,
    mode TEXT NOT NULL,               -- shadow | execute
    created_utc TEXT NOT NULL,
    updated_utc TEXT NOT NULL,
    state TEXT NOT NULL,              -- JSON (machine state)
    decisions TEXT NOT NULL,          -- JSON list of {at, step, decision, reason}
    PRIMARY KEY (date, mode, created_utc)
);
CREATE TABLE IF NOT EXISTS agent_runs (
    job_id TEXT PRIMARY KEY,
    agent TEXT NOT NULL,
    session_id TEXT,
    cost_usd REAL,
    report_path TEXT,
    result TEXT
);
"""

_lock = threading.Lock()


@contextmanager
def connect(settings: Settings) -> Iterator[sqlite3.Connection]:
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(settings.db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        with _lock:
            conn.executescript(SCHEMA)
            _migrate(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


# Columns added after K8 (K12 conversations); an older control.sqlite gets them on connect.
ADDED_COLUMNS = {"agent_runs": (("date", "TEXT"), ("prompt", "TEXT"), ("created_utc", "TEXT"))}


def _migrate(conn: sqlite3.Connection) -> None:
    for table, cols in ADDED_COLUMNS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for name, kind in cols:
            if name not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")


def row_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    for key in ("argv", "resources"):
        if key in d and isinstance(d[key], str):
            d[key] = json.loads(d[key])
    return d
