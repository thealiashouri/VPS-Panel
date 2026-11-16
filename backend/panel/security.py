"""Security primitives: hashing, tokens, encryption, rate limiting."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import threading
import time
from collections import deque
from pathlib import Path

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.fernet import Fernet, InvalidToken

from .config import settings

_hasher = PasswordHasher(
    time_cost=3, memory_cost=65536, parallelism=4, hash_len=32, salt_len=16
)

MIN_PASSWORD_LENGTH = 12


class WeakPasswordError(ValueError):
    pass


def validate_password_strength(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise WeakPasswordError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters")
    if password.lower() in COMMON_PASSWORDS:
        raise WeakPasswordError("Password is too common")
    classes = sum(
        [
            any(c.islower() for c in password),
            any(c.isupper() for c in password),
            any(c.isdigit() for c in password),
            any(not c.isalnum() for c in password),
        ]
    )
    if classes < 3:
        raise WeakPasswordError(
            "Password must combine at least three of: lowercase, uppercase, digits, symbols"
        )


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:  # pragma: no cover
        return False


COMMON_PASSWORDS = {
    "password", "password123", "admin", "administrator", "letmein",
    "123456789012", "qwertyuiop12", "changeme", "welcome12345",
}


# --------------------------------------------------------------------------
# Tokens


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


# --------------------------------------------------------------------------
# TOTP


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_provisioning_uri(secret: str, username: str, issuer: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=issuer)


def verify_totp(secret: str, code: str) -> bool:
    if not code:
        return False
    code = code.strip().replace(" ", "")
    try:
        return bool(pyotp.TOTP(secret).verify(code, valid_window=1))
    except Exception:  # pragma: no cover - malformed secret
        return False


# --------------------------------------------------------------------------
# Symmetric encryption for recoverable secrets (panel key, backup key)

_key_lock = threading.Lock()


def _load_key_file(path: Path, *, generate: bool = True) -> bytes:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        data = path.read_bytes().strip()
        if data:
            return data
    if not generate:
        raise FileNotFoundError(path)
    key = Fernet.generate_key()
    fd_flags = __import__("os").O_WRONLY | __import__("os").O_CREAT | __import__("os").O_TRUNC
    fd = __import__("os").open(path, fd_flags, 0o600)
    with __import__("os").fdopen(fd, "wb") as handle:
        handle.write(key + b"\n")
    try:
        __import__("os").chmod(path, 0o600)
    except OSError:  # pragma: no cover
        pass
    return key


def _fernet_for(path: Path) -> Fernet:
    with _key_lock:
        return Fernet(_load_key_file(path))


def panel_fernet() -> Fernet:
    return _fernet_for(settings.secrets_dir / "panel.key")


def backup_fernet() -> Fernet:
    # Stored outside the backups directory on purpose.
    return _fernet_for(settings.secrets_dir / "backup.key")


def backup_stream_key() -> bytes:
    """32-byte key used for streaming AES-GCM backup encryption."""
    raw = _load_key_file(settings.secrets_dir / "backup.key")
    return hashlib.sha256(raw).digest()


def encrypt_secret(plaintext: str) -> str:
    return panel_fernet().encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt_secret(ciphertext: str) -> str:
    try:
        return panel_fernet().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError) as exc:
        raise ValueError("Unable to decrypt stored secret with the current panel key") from exc


# --------------------------------------------------------------------------
# Rate limiting (process-local, fixed-window counters)


class RateLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def allow(self, key: str, limit: int, window_seconds: int) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits.setdefault(key, deque())
            cutoff = now - window_seconds
            while bucket and bucket[0] < cutoff:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def reset(self, key: str) -> None:
        with self._lock:
            self._hits.pop(key, None)


rate_limiter = RateLimiter()


def generate_api_token() -> tuple[str, str, str]:
    """Return (raw_token, digest, prefix)."""
    raw = "vpsp_" + secrets.token_urlsafe(32)
    return raw, token_digest(raw), raw[:12]


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")
