"""Panel settings: where the repo, the runs and the panel's own state live.

The panel never writes into the pipeline's tree except through the pipeline's own
scripts; its state lives in ``apps/sofa_control/state`` (git-ignored).
"""

from __future__ import annotations

import json
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = APP_DIR.parent.parent

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8790
BRIDGE_HEALTH_URL = "http://127.0.0.1:8787/health"

# The stable claude binary (K0): the fnm "default" alias. fnm_multishells paths die
# with their shell; /opt/homebrew/bin/claude is an older install.
DEFAULT_CLAUDE_BIN = Path.home() / ".local/share/fnm/aliases/default/bin/claude"


@dataclass(frozen=True)
class Settings:
    repo_root: Path = REPO_ROOT
    state_dir: Path = APP_DIR / "state"
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    # Writing actions (rebuild, settle, day_runner execute mode) are off until the
    # operator turns this on in state/settings.json (decision after K0).
    execute_enabled: bool = False
    claude_bin: Path = DEFAULT_CLAUDE_BIN
    bridge_health_url: str = BRIDGE_HEALTH_URL
    extra_allowed_hosts: tuple[str, ...] = field(default_factory=tuple)

    @property
    def runs_dir(self) -> Path:
        return self.repo_root / "runs" / "sofa"

    @property
    def pipeline_python(self) -> Path:
        return self.repo_root / ".venv" / "bin" / "python"

    @property
    def probes_dir(self) -> Path:
        return APP_DIR / "probes"

    @property
    def db_path(self) -> Path:
        return self.state_dir / "control.sqlite"

    def day_dir(self, date: str) -> Path:
        return self.runs_dir / date

    @property
    def allowed_hosts(self) -> set[str]:
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}", *self.extra_allowed_hosts}

    @property
    def allowed_origins(self) -> set[str]:
        return {f"http://{h}" for h in self.allowed_hosts}


def settings_to_json(s: Settings) -> str:
    return json.dumps(
        {
            "repo_root": str(s.repo_root), "state_dir": str(s.state_dir), "port": s.port,
            "execute_enabled": s.execute_enabled, "claude_bin": str(s.claude_bin),
            "bridge_health_url": s.bridge_health_url,
        }
    )


def settings_from_json(text: str) -> Settings:
    d = json.loads(text)
    return Settings(
        repo_root=Path(d["repo_root"]), state_dir=Path(d["state_dir"]), port=int(d["port"]),
        execute_enabled=bool(d["execute_enabled"]), claude_bin=Path(d["claude_bin"]),
        bridge_health_url=str(d["bridge_health_url"]),
    )


def load_settings() -> Settings:
    """Settings from ``state/settings.json`` (operator-edited), defaults otherwise."""
    state_dir = Path(os.environ.get("SOFA_CONTROL_STATE_DIR", APP_DIR / "state"))
    raw: dict[str, object] = {}
    path = state_dir / "settings.json"
    if path.exists():
        loaded = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    claude = raw.get("claude_bin")
    return Settings(
        state_dir=state_dir,
        port=int(str(raw.get("port", DEFAULT_PORT))),
        execute_enabled=raw.get("execute_enabled") is True,
        claude_bin=Path(str(claude)) if claude else DEFAULT_CLAUDE_BIN,
    )


def panel_token(settings: Settings) -> str:
    """The per-install CSRF token (created once, kept in state/token)."""
    settings.state_dir.mkdir(parents=True, exist_ok=True)
    path = settings.state_dir / "token"
    if path.exists():
        token = path.read_text(encoding="utf-8").strip()
        if token:
            return token
    token = secrets.token_urlsafe(32)
    path.write_text(token, encoding="utf-8")
    path.chmod(0o600)
    return token
