"""DNS helpers.

The panel manages *domain mappings* (which names a website answers on) and can
verify that public DNS points at this server.  Managing authoritative DNS zones
requires a provider API token and is intentionally not part of the v1 release;
the UI states that explicitly instead of faking records.
"""

from __future__ import annotations

import ipaddress
import socket
from datetime import datetime

from ..models import Domain, utcnow


def resolve_host(hostname: str) -> list[str]:
    addresses: set[str] = set()
    try:
        for info in socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP):
            addresses.add(info[4][0])
    except socket.gaierror:
        return []
    return sorted(addresses)


def normalize_ip(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return str(ipaddress.ip_address(value.strip()))
    except ValueError:
        return None


def check_domain(domain: Domain | str, expected_ip: str | None) -> dict:
    name = domain.name if isinstance(domain, Domain) else domain
    addresses = resolve_host(name)
    expected = normalize_ip(expected_ip)
    matches = bool(expected and expected in addresses)
    detail = (
        f"Resolved to {', '.join(addresses)}"
        if addresses
        else "No A/AAAA record found yet (DNS may still be propagating)"
    )
    if expected:
        detail += f"; expected {expected}"
    return {
        "domain": name,
        "addresses": addresses,
        "expected_ip": expected,
        "matches": matches,
        "status": "ok" if matches else ("mismatch" if addresses else "pending"),
        "detail": detail,
        "checked_at": utcnow().isoformat(),
        "resolver_note": "Authoritative DNS zone management requires a connected DNS provider (planned module).",
    }
