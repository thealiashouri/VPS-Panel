"""Installer script syntax and safety invariants."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ["install.sh", "uninstall.sh", "update.sh", "backup-panel.sh", "restore-panel.sh", "health-check.sh"]
BASH = shutil.which("bash")


@pytest.mark.parametrize("script", SCRIPTS)
def test_script_parses(script):
    if BASH is None:
        pytest.skip("bash is not available on this host")
    result = subprocess.run([BASH, "-n", str(ROOT / script)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("script", SCRIPTS)
def test_script_has_safety_header(script):
    text = (ROOT / script).read_text(encoding="utf-8")
    assert "set -Eeuo pipefail" in text or "set -uo pipefail" in text


def test_installer_verifies_checksum():
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "sha256sum -c" in text
    assert "refusing to install unverified code" in text
    assert "curl -fsSL https://raw.githubusercontent.com/vps-panel/vps-panel/main/install.sh | sudo bash" in text


def test_installer_generates_secrets():
    text = (ROOT / "install.sh").read_text(encoding="utf-8")
    assert "openssl rand" in text
    assert "chmod 600" in text
    assert "vpspanel-credentials.txt" in text


def test_update_has_rollback():
    text = (ROOT / "update.sh").read_text(encoding="utf-8")
    assert "rollback()" in text
    assert "sha256sum -c" in text


def test_uninstall_preserves_data_by_default():
    text = (ROOT / "uninstall.sh").read_text(encoding="utf-8")
    assert "--purge" in text
    assert "Type PURGE to confirm" in text
