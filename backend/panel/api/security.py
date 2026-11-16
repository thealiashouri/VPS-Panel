"""Security center overview."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import privileged
from ..db import get_db
from ..deps import AuthContext, require_role
from ..models import AuditLog, SessionRecord, User, utcnow

router = APIRouter(prefix="/api/security", tags=["security"])


@router.get("/overview")
def overview(ctx: AuthContext = Depends(require_role("operator")), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(hours=24)
    failed = int(
        db.scalar(
            select(func.count(AuditLog.id)).where(
                AuditLog.action.in_(["auth.login", "setup.failed"]),
                AuditLog.success.is_(False),
                AuditLog.created_at >= since,
            )
        )
        or 0
    )
    locked = int(db.scalar(select(func.count(User.id)).where(User.locked_until.is_not(None), User.locked_until > utcnow())) or 0)
    mfa_users = int(db.scalar(select(func.count(User.id)).where(User.totp_enabled.is_(True))) or 0)
    total_users = int(db.scalar(select(func.count(User.id))) or 0)
    active_sessions = int(db.scalar(select(func.count(SessionRecord.id)).where(SessionRecord.expires_at > utcnow())) or 0)
    fail2ban = privileged.fail2ban_status()
    firewall = privileged.firewall_status()
    ssh = privileged.ssh_summary()
    capabilities = privileged.capabilities()

    recommendations: list[dict] = []
    if not fail2ban.get("available"):
        recommendations.append({
            "severity": "medium",
            "title": "Fail2ban is not available",
            "detail": fail2ban.get("reason", "Install fail2ban to throttle SSH and panel brute force attempts."),
        })
    if not firewall.get("available"):
        recommendations.append({
            "severity": "medium",
            "title": "No firewall frontend detected",
            "detail": "The installer configures UFW when available; otherwise configure nftables/firewalld manually.",
        })
    for warning in ssh.get("warnings", []) if ssh.get("available") else []:
        recommendations.append({"severity": "high", "title": "SSH hardening", "detail": warning})
    if total_users and mfa_users < total_users:
        recommendations.append({
            "severity": "medium",
            "title": "MFA is not enabled for every account",
            "detail": f"{mfa_users} of {total_users} accounts have TOTP enabled.",
        })
    if not capabilities.get("privileged_ready"):
        recommendations.append({
            "severity": "info",
            "title": "Privileged operations disabled",
            "detail": "This host is not Linux with root privileges; system changes are unavailable.",
        })

    return {
        "failed_logins_24h": failed,
        "locked_accounts": locked,
        "mfa_enabled_users": mfa_users,
        "total_users": total_users,
        "active_sessions": active_sessions,
        "fail2ban": fail2ban,
        "firewall": firewall,
        "ssh": ssh,
        "capabilities": capabilities,
        "recommendations": recommendations,
        "panel_hardening": {
            "password_hashing": "Argon2id",
            "session_cookie": "HttpOnly, SameSite=Lax, Secure on HTTPS deployments",
            "csrf": "Double-submit token required on cookie-authenticated mutations",
            "rate_limiting": "Login throttling with temporary account lockout",
            "privileged_execution": "Allowlisted system operations only; no web shell",
            "backup_encryption": "AES-256-GCM with key outside the backup directory",
        },
    }
