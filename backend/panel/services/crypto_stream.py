"""Streaming AES-256-GCM file encryption for backups.

Format::

    MAGIC (8 bytes) | base nonce (4 bytes) | repeated:
        uint32 ciphertext length | ciphertext (plaintext chunk + 16 byte tag)

The per-chunk nonce is ``base nonce + 8 byte counter``.  The magic header is
authenticated as additional data, so truncated or reordered files fail
decryption instead of silently restoring partial data.
"""

from __future__ import annotations

import hashlib
import os
import struct
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..security import backup_stream_key

MAGIC = b"VPSPBK1\n"
CHUNK_SIZE = 1024 * 1024
MAX_CHUNK = CHUNK_SIZE + 64


class DecryptionError(ValueError):
    pass


def encrypt_file(source: Path, destination: Path, *, key: bytes | None = None) -> str:
    """Encrypt ``source`` into ``destination`` and return the plaintext SHA-256."""
    key = key or backup_stream_key()
    aes = AESGCM(key)
    digest = hashlib.sha256()
    base_nonce = os.urandom(4)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as reader, destination.open("wb") as writer:
        writer.write(MAGIC)
        writer.write(base_nonce)
        counter = 0
        while True:
            chunk = reader.read(CHUNK_SIZE)
            if not chunk:
                break
            digest.update(chunk)
            nonce = base_nonce + struct.pack(">Q", counter)
            encrypted = aes.encrypt(nonce, chunk, MAGIC)
            writer.write(struct.pack(">I", len(encrypted)))
            writer.write(encrypted)
            counter += 1
    return digest.hexdigest()


def decrypt_file(source: Path, destination: Path, *, key: bytes | None = None) -> str:
    """Decrypt ``source`` into ``destination`` and return the plaintext SHA-256."""
    key = key or backup_stream_key()
    aes = AESGCM(key)
    digest = hashlib.sha256()
    with source.open("rb") as reader, destination.open("wb") as writer:
        header = reader.read(len(MAGIC))
        base_nonce = reader.read(4)
        if header != MAGIC or len(base_nonce) != 4:
            raise DecryptionError("Not a VPS Panel backup file")
        counter = 0
        while True:
            length_raw = reader.read(4)
            if not length_raw:
                break
            if len(length_raw) != 4:
                raise DecryptionError("Backup file is truncated")
            length = struct.unpack(">I", length_raw)[0]
            if length == 0 or length > MAX_CHUNK:
                raise DecryptionError("Backup file is corrupted")
            payload = reader.read(length)
            if len(payload) != length:
                raise DecryptionError("Backup file is truncated")
            nonce = base_nonce + struct.pack(">Q", counter)
            try:
                plaintext = aes.decrypt(nonce, payload, MAGIC)
            except Exception as exc:
                raise DecryptionError("Backup integrity check failed (wrong key or corrupted data)") from exc
            digest.update(plaintext)
            writer.write(plaintext)
            counter += 1
    return digest.hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()
