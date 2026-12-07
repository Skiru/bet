"""K13: the macOS files (only files - nothing is installed by the build or the tests)."""

from __future__ import annotations

import os
import plistlib
import subprocess
from pathlib import Path

APP = Path(__file__).resolve().parent.parent


def test_plist_template_renders() -> None:
    text = (APP / "macos" / "local.sofa-control.plist.template").read_text(encoding="utf-8")
    doc = plistlib.loads(text.replace("@APP_DIR@", "/x/apps/sofa_control").replace("@HOME@", "/Users/u").encode())
    assert "@" not in plistlib.dumps(doc).decode()
    path = doc["EnvironmentVariables"]["PATH"]
    assert path.startswith("/Users/u/.local/share/fnm/aliases/default/bin:/opt/homebrew/bin")
    assert doc["Label"] == "local.sofa-control"
    assert doc["ProgramArguments"] == ["/x/apps/sofa_control/bin/sofa-control"]
    assert doc["KeepAlive"] == {"SuccessfulExit": False} and doc["RunAtLoad"] is True


def test_app_bundle() -> None:
    bundle = APP / "macos" / "Sofa Control.app" / "Contents"
    info = plistlib.loads((bundle / "Info.plist").read_bytes())
    exe = bundle / "MacOS" / info["CFBundleExecutable"]
    assert os.access(exe, os.X_OK)
    text = exe.read_text(encoding="utf-8")
    assert "http://127.0.0.1:8790/" in text and "local.sofa-control" in text
    assert "sudo" not in text and "kill" not in text


def test_install_dry_run_changes_nothing(tmp_path: Path) -> None:
    env = {**os.environ, "HOME": str(tmp_path)}
    for script in ("install-macos.sh", "uninstall-macos.sh"):
        out = subprocess.run([str(APP / "bin" / script), "--dry-run"], env=env, capture_output=True, text=True,
                             check=True, timeout=30)
        assert "DRY:" in out.stdout
        code = [ln for ln in (APP / "bin" / script).read_text(encoding="utf-8").splitlines()
                if not ln.lstrip().startswith("#")]
        assert not any("sudo" in ln for ln in code)
    assert list(tmp_path.iterdir()) == []
