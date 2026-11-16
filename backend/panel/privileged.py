"""Allowlisted privileged operations.

Every system mutation the panel can perform goes through this module.  There is
no generic "run command" helper exposed to request handlers, every operation
validates its own arguments (unit names, domain names, paths under the panel
data directory) and executes an argv list without a shell.

The panel service runs as root by design because it manages system services.
It binds to loopback only and is published through Nginx with TLS, like
aaPanel/CloudPanel.  On non-Linux hosts (developer workstations) the operations
report ``UnsupportedPlatform`` so the UI can state that a feature needs Linux
instead of pretending to work.
"""

from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .config import settings

SYSTEMD_UNITS = {
    "nginx",
    "mysql",
    "mariadb",
    "postgresql",
    "php8.1-fpm",
    "php8.2-fpm",
    "php8.3-fpm",
    "php8.4-fpm",
    "fail2ban",
    "ssh",
    "sshd",
    "cron",
    "crond",
    "redis-server",
    "vpspanel",
}

SERVICE_ACTIONS = {"start", "stop", "restart", "reload", "enable", "disable"}

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,48}$")
_DOMAIN_RE = re.compile(r"^(?=.{1,253}$)(?!-)[a-z0-9-]{1,63}(?<!-)(\.(?!-)[a-z0-9-]{1,63}(?<!-))+$")
_UNIT_RE = re.compile(r"^[a-z0-9][a-z0-9@._-]{1,63}$")
_USER_RE = re.compile(r"^[a-z_][a-z0-9_-]{0,31}$")


class PrivilegedError(RuntimeError):
    """A privileged operation failed or was refused."""


class UnsupportedPlatform(PrivilegedError):
    """The operation needs a Linux host."""


def is_linux() -> bool:
    return platform.system() == "Linux"


def is_root() -> bool:
    return hasattr(os, "geteuid") and os.geteuid() == 0


def require_linux() -> None:
    if not is_linux():
        raise UnsupportedPlatform(
            "This operation requires a Linux server; it is disabled on this host."
        )


def require_root() -> None:
    require_linux()
    if not is_root():
        raise PrivilegedError("The panel service must run as root for this operation")


def run(argv: list[str], timeout: int = 90) -> subprocess.CompletedProcess[str]:
    if not argv or not all(isinstance(part, str) and "\x00" not in part for part in argv):
        raise PrivilegedError("Invalid command arguments")
    try:
        return subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            shell=False,
            env={**os.environ, "LC_ALL": "C", "DEBIAN_FRONTEND": "noninteractive"},
        )
    except FileNotFoundError as exc:
        raise PrivilegedError(f"Required binary not found: {argv[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise PrivilegedError(f"Command timed out after {timeout}s: {argv[0]}") from exc


def _output(result: subprocess.CompletedProcess[str]) -> str:
    return (result.stdout + result.stderr).strip()


def validate_unit(unit: str) -> str:
    if not _UNIT_RE.match(unit) or unit not in SYSTEMD_UNITS:
        raise PrivilegedError(f"Service '{unit}' is not in the managed unit allowlist")
    return unit


def validate_domain(domain: str) -> str:
    domain = domain.strip().lower().rstrip(".")
    if not _DOMAIN_RE.match(domain):
        raise PrivilegedError(f"Invalid domain: {domain!r}")
    return domain


def validate_slug(slug: str) -> str:
    if not _SLUG_RE.match(slug):
        raise PrivilegedError("Invalid site identifier")
    return slug


def systemd_status(unit: str) -> dict:
    validate_unit(unit)
    if not is_linux():
        return {"unit": unit, "available": False, "reason": "Linux only"}
    active = run(["systemctl", "is-active", unit], timeout=15)
    enabled = run(["systemctl", "is-enabled", unit], timeout=15)
    return {
        "unit": unit,
        "available": True,
        "active": active.stdout.strip() or "unknown",
        "enabled": enabled.stdout.strip() or "unknown",
        "running": active.stdout.strip() == "active",
    }


def systemctl(action: str, unit: str) -> dict:
    if action not in SERVICE_ACTIONS:
        raise PrivilegedError("Unsupported service action")
    validate_unit(unit)
    require_root()
    result = run(["systemctl", action, unit], timeout=90)
    if result.returncode != 0:
        raise PrivilegedError(f"systemctl {action} {unit} failed: {_output(result)}")
    return {"unit": unit, "action": action, "output": _output(result)[:2000], "status": systemd_status(unit)}


def nginx_test() -> tuple[bool, str]:
    require_linux()
    if not shutil.which("nginx"):
        return False, "nginx is not installed on this server"
    result = run(["nginx", "-t"], timeout=30)
    return result.returncode == 0, _output(result)[:4000]


def nginx_reload() -> None:
    require_root()
    ok, output = nginx_test()
    if not ok:
        raise PrivilegedError(f"Refusing to reload invalid Nginx configuration: {output}")
    result = run(["systemctl", "reload", "nginx"], timeout=60)
    if result.returncode != 0:
        result = run(["nginx", "-s", "reload"], timeout=60)
    if result.returncode != 0:
        raise PrivilegedError(f"Nginx reload failed: {_output(result)}")


def _nginx_paths() -> tuple[Path, Path]:
    if Path("/etc/nginx/sites-available").is_dir():
        return Path("/etc/nginx/sites-available"), Path("/etc/nginx/sites-enabled")
    return Path("/etc/nginx/conf.d"), Path("/etc/nginx/conf.d")


def apply_nginx_site(name: str, content: str) -> dict:
    """Write a site config, validate it and reload Nginx with rollback."""
    validate_slug(name)
    require_root()
    if len(content) > 200_000 or "\x00" in content:
        raise PrivilegedError("Refusing to write oversized or malformed Nginx config")
    available, enabled = _nginx_paths()
    target = available / f"vpspanel-{name}.conf"
    backup = target.with_suffix(f".conf.bak-{int(time.time())}") if target.exists() else None
    if backup is not None:
        shutil.copy2(target, backup)
    try:
        target.write_text(content, encoding="utf-8")
        if available.name == "sites-available":
            link = enabled / f"vpspanel-{name}.conf"
            enabled.mkdir(parents=True, exist_ok=True)
            if link.exists() or link.is_symlink():
                link.unlink()
            link.symlink_to(target)
        ok, output = nginx_test()
        if not ok:
            raise PrivilegedError(f"Nginx rejected the configuration: {output}")
        nginx_reload()
        return {"applied": True, "path": str(target), "backup": str(backup) if backup else None}
    except Exception:
        if backup is not None and backup.exists():
            shutil.copy2(backup, target)
        elif target.exists():
            target.unlink()
        raise


def remove_nginx_site(name: str) -> dict:
    validate_slug(name)
    require_root()
    available, enabled = _nginx_paths()
    removed = []
    for path in (available / f"vpspanel-{name}.conf", enabled / f"vpspanel-{name}.conf"):
        if path.exists() or path.is_symlink():
            path.unlink()
            removed.append(str(path))
    ok, output = nginx_test()
    if ok:
        nginx_reload()
    return {"removed": removed, "config_valid": ok, "output": output}


def create_system_user(username: str, home: Path) -> None:
    if not _USER_RE.match(username):
        raise PrivilegedError("Invalid system user name")
    require_root()
    check = run(["id", username], timeout=15)
    if check.returncode != 0:
        result = run(
            [
                "useradd",
                "--system",
                "--shell",
                "/usr/sbin/nologin",
                "--home-dir",
                str(home),
                "--no-create-home",
                username,
            ],
            timeout=30,
        )
        if result.returncode != 0:
            raise PrivilegedError(f"Failed to create site user: {_output(result)}")
    run(["chown", "-R", f"{username}:{username}", str(home)], timeout=120)


def delete_system_user(username: str) -> None:
    if not _USER_RE.match(username):
        raise PrivilegedError("Invalid system user name")
    require_root()
    result = run(["userdel", username], timeout=30)
    if result.returncode != 0 and "does not exist" not in _output(result):
        raise PrivilegedError(f"Failed to remove site user: {_output(result)}")


def certbot_issue(domains: list[str], email: str, webroot: Path) -> dict:
    require_root()
    if not shutil.which("certbot"):
        raise PrivilegedError("certbot is not installed; install it with the panel installer")
    if not domains:
        raise PrivilegedError("At least one domain is required")
    cleaned = [validate_domain(d) for d in domains]
    if not email or "@" not in email or len(email) > 254:
        raise PrivilegedError("A valid ACME account email is required")
    webroot = webroot.resolve()
    if not webroot.is_dir() or not webroot.is_relative_to(settings.sites_dir.resolve()):
        raise PrivilegedError("Certificate webroot must be inside the panel sites directory")
    argv = [
        "certbot", "certonly", "--webroot", "-w", str(webroot),
        "--non-interactive", "--agree-tos", "--keep-until-expiring",
        "--expand", "-m", email,
    ]
    for domain in cleaned:
        argv += ["-d", domain]
    result = run(argv, timeout=600)
    if result.returncode != 0:
        raise PrivilegedError(f"certbot failed: {_output(result)[-3000:]}")
    live = Path("/etc/letsencrypt/live") / cleaned[0]
    return {
        "output": _output(result)[-3000:],
        "cert_path": str(live / "fullchain.pem"),
        "key_path": str(live / "privkey.pem"),
    }


def certbot_revoke(cert_path: str) -> None:
    require_root()
    if not cert_path.startswith("/etc/letsencrypt/"):
        raise PrivilegedError("Refusing to revoke a certificate outside /etc/letsencrypt")
    result = run(["certbot", "revoke", "--cert-path", cert_path, "--non-interactive"], timeout=300)
    if result.returncode != 0:
        raise PrivilegedError(f"Certificate revocation failed: {_output(result)}")


def apply_php_pool(version: str, name: str, content: str) -> dict:
    """Install a per-site PHP-FPM pool so sites never share a PHP worker."""
    validate_slug(name)
    if not re.match(r"^\d\.\d$", version or ""):
        raise PrivilegedError("Invalid PHP version")
    require_root()
    pool_dir = Path(f"/etc/php/{version}/fpm/pool.d")
    if not pool_dir.is_dir():
        raise PrivilegedError(f"PHP {version} FPM is not installed")
    target = pool_dir / f"vpspanel-{name}.conf"
    backup = target.with_suffix(f".conf.bak-{int(time.time())}") if target.exists() else None
    if backup is not None:
        shutil.copy2(target, backup)
    try:
        target.write_text(content, encoding="utf-8")
        binary = shutil.which(f"php-fpm{version}") or shutil.which("php-fpm")
        if binary:
            result = run([binary, "-t"], timeout=30)
            if result.returncode != 0:
                raise PrivilegedError(f"PHP-FPM rejected the pool configuration: {_output(result)}")
        result = run(["systemctl", "reload", f"php{version}-fpm"], timeout=60)
        if result.returncode != 0:
            raise PrivilegedError(f"PHP-FPM reload failed: {_output(result)}")
        return {"applied": True, "path": str(target)}
    except Exception:
        if backup is not None and backup.exists():
            shutil.copy2(backup, target)
        elif target.exists():
            target.unlink()
        raise


def remove_php_pool(version: str, name: str) -> None:
    validate_slug(name)
    if not re.match(r"^\d\.\d$", version or ""):
        raise PrivilegedError("Invalid PHP version")
    require_root()
    target = Path(f"/etc/php/{version}/fpm/pool.d/vpspanel-{name}.conf")
    if target.exists():
        target.unlink()
        run(["systemctl", "reload", f"php{version}-fpm"], timeout=60)


def install_cron(name: str, content: str) -> dict:
    validate_slug(name)
    require_root()
    if "\x00" in content or len(content) > 20_000:
        raise PrivilegedError("Invalid cron payload")
    target = Path("/etc/cron.d") / f"vpspanel-{name}"
    target.write_text(content, encoding="utf-8", newline="\n")
    os.chmod(target, 0o644)
    return {"path": str(target)}


def firewall_status() -> dict:
    if not is_linux():
        return {"available": False, "reason": "Linux only"}
    if shutil.which("ufw"):
        result = run(["ufw", "status", "verbose"], timeout=20)
        return {"available": True, "tool": "ufw", "status": _output(result)[:4000]}
    if shutil.which("firewall-cmd"):
        result = run(["firewall-cmd", "--list-all"], timeout=20)
        return {"available": True, "tool": "firewalld", "status": _output(result)[:4000]}
    return {"available": False, "reason": "No supported firewall frontend detected"}


def fail2ban_status() -> dict:
    if not is_linux():
        return {"available": False, "reason": "Linux only"}
    if not shutil.which("fail2ban-client"):
        return {"available": False, "reason": "fail2ban is not installed"}
    result = run(["fail2ban-client", "status"], timeout=20)
    return {
        "available": True,
        "installed": True,
        "status": _output(result)[:4000],
        "running": result.returncode == 0,
    }


def ssh_summary() -> dict:
    if not is_linux():
        return {"available": False, "reason": "Linux only"}
    path = Path("/etc/ssh/sshd_config")
    if not path.exists():
        return {"available": False, "reason": "sshd_config not found"}
    interests = ("permitrootlogin", "passwordauthentication", "pubkeyauthentication", "port", "x11forwarding")
    found: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() in interests:
            found[parts[0].lower()] = parts[1].strip()
    warnings = []
    if found.get("permitrootlogin", "yes").lower() == "yes":
        warnings.append("Root login is permitted over SSH.")
    if found.get("passwordauthentication", "yes").lower() == "yes":
        warnings.append("Password authentication is enabled; consider key-only SSH.")
    return {"available": True, "settings": found, "warnings": warnings}


def check_updates() -> dict:
    if not is_linux():
        return {"available": False, "reason": "Package update checks are Linux only"}
    if shutil.which("apt-get"):
        result = run(["apt-get", "-s", "upgrade"], timeout=120)
        packages = [l for l in result.stdout.splitlines() if l.startswith("Inst ")]
        security = [p for p in packages if "security" in p.lower()]
        return {"available": True, "manager": "apt", "count": len(packages), "security_count": len(security),
                "summary": f"{len(packages)} package updates pending ({len(security)} security)"}
    if shutil.which("dnf"):
        result = run(["dnf", "-q", "check-update"], timeout=120)
        lines = [l for l in result.stdout.splitlines() if l and not l.startswith("Last")]
        return {"available": True, "manager": "dnf", "count": len(lines), "summary": f"{len(lines)} updates pending"}
    return {"available": False, "reason": "No supported package manager detected"}


def capabilities() -> dict:
    linux = is_linux()
    root = is_root()
    return {
        "platform": platform.system(),
        "linux": linux,
        "root": root,
        "nginx": bool(shutil.which("nginx")) if linux else False,
        "certbot": bool(shutil.which("certbot")) if linux else False,
        "systemd": bool(shutil.which("systemctl")) if linux else False,
        "composer": bool(shutil.which("composer")),
        "php": _first_php_version(),
        "privileged_ready": linux and root,
        "notes": []
        if linux and root
        else [
            "Privileged system operations (Nginx apply, service control, certificates) "
            "require a Linux host with the panel running as root."
        ],
    }


def _first_php_version() -> str | None:
    for version in ("8.4", "8.3", "8.2", "8.1"):
        if shutil.which(f"php{version}"):
            return version
    if shutil.which("php"):
        return "system"
    return None


@dataclass
class OpResult:
    ok: bool
    detail: str = ""
    data: dict | None = None
